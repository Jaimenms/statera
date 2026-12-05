"""Roles, owners and CODEOWNERS generation.

`governance/roles.yaml` lists the roles (with SIORG organizational unit and team on the git platform).
`governance/shared-owners.yaml` and `<unit>/owners.yaml` say
who answers for which paths. In the units' files, paths are relative to the unit folder; the
framework prefixes them when generating `.github/CODEOWNERS`, which is the only output. The repository's
code package (`[project] code`), which is outside the content, answers to the shared technical owner.
"""

from __future__ import annotations

from pathlib import Path

from statera import generated
from statera.project import Project, current, read_yaml


def roles(project: Project | None = None) -> dict[str, dict]:
    data = read_yaml((project or current()).governance / "roles.yaml")
    return {p["id"]: p for p in data["roles"]}


def owners(project: Project | None = None) -> list[tuple[Path, dict]]:
    """Shared owners first: in CODEOWNERS, the last matching rule wins."""
    return [(c, read_yaml(c)) for c in (project or current()).owners()]


def _absolute_pattern(project: Project, file: Path, default: str) -> str:
    """Pattern relative to the git repository root (the content may be in a subfolder, such as content/)."""
    if default == "*":
        return default
    unit = project.unit_of(file)
    base = f"/{unit.relative}/{default.lstrip('/')}" if unit else default
    prefix = git_prefix(project)
    return (f"/{prefix}{base}" if prefix and base.startswith("/") else base).replace("//", "/")


def generate_codeowners(project: Project | None = None) -> str:
    project = project or current()
    mapping = roles(project)
    notice = generated.header(
        "statera codeowners",
        "governance/shared-owners.yaml, governance/roles.yaml and <unit>/owners.yaml",
        note="Fictional teams (@org-example) in this demo." if project.synthetic else None,
    )
    lines = [*notice.rstrip("\n").split("\n"), ""]
    for path, data in owners(project):
        lines.append(f"# --- {project.rel(path)}")
        for rule in data["paths"]:
            # nonexistent role: validation (references) reports it; here we just don't break generation
            teams = " ".join(mapping[p]["git_team"] for p in rule["roles"] if p in mapping) or "# unknown role"
            lines.append(f"{_absolute_pattern(project, path, rule['pattern']):<60} {teams}")
        lines.append("")
    lines += _code_package(project, mapping)
    return "\n".join(lines)


def _code_package(project: Project, mapping: dict[str, dict]) -> list[str]:
    """The rule of the code package: the content is reviewed by who answers for each product, the Python by
    the shared technical owner. Nothing when the repository has no code package, or no such owner."""
    shared = project.governance / "shared-owners.yaml"
    technical = (read_yaml(shared) or {}).get("technical_owner") if shared.exists() else None
    code, root = project.code, git_root(project)
    if code is None or technical not in mapping or not code.is_relative_to(root):
        return []
    pattern = f"/{code.relative_to(root).as_posix()}/"
    return [
        "# --- the code package (`[project] code` in statera.toml): the shared technical owner",
        f"{pattern:<60} {mapping[technical]['git_team']}",
        "",
    ]


def git_root(project: Project) -> Path:
    """The root of the repository holding the content (GitHub only reads CODEOWNERS from there): the one
    declared in `[project] repository_root` (relative to statera.toml; `statera init` writes "..");
    otherwise the git root; otherwise the content root itself."""
    declared = project._section("project").get("repository_root")
    if declared:
        return (project.root / declared).resolve()
    for folder in (project.root, *project.root.parents):
        if (folder / ".git").exists():
            return folder
    return project.root


def git_prefix(project: Project) -> str:
    """Path of the content inside the git repository ('' when the content is the root; otherwise e.g. 'content')."""
    rel = project.root.relative_to(git_root(project)).as_posix()
    return "" if rel == "." else rel


def codeowners_file(project: Project | None = None) -> Path:
    project = project or current()
    return git_root(project) / ".github" / "CODEOWNERS"


def write_codeowners(project: Project | None = None) -> Path:
    destination = codeowners_file(project)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(generate_codeowners(project), encoding="utf-8")
    return destination


def codeowners_up_to_date(project: Project | None = None) -> bool:
    destination = codeowners_file(project)
    return destination.exists() and destination.read_text(encoding="utf-8") == generate_codeowners(project)


def referenced_roles(data: dict) -> set[str]:
    in_use = {
        data["curator"],
        data["technical_owner"],
        data["data_protection_officer"],
        *data.get("deputies", []),
        *data["required_reviewers"],
    }
    for rule in data["paths"]:
        in_use.update(rule["roles"])
    return in_use


def role_name(role: str, project: Project | None = None) -> str:
    return roles(project).get(role, {}).get("name", role)


def _shared_owner(unit) -> str | None:
    """Who answers for a unit that has no owners.yaml of its own (a reference table): the roles the shared
    owners give its folder (the longest path that holds it, as CODEOWNERS reads them), else the shared
    technical owner or curator."""
    path = unit.project.governance / "shared-owners.yaml"
    data = read_yaml(path) if path.exists() else {}
    folder = f"/{unit.relative}/"
    rules = [r for r in data.get("paths") or [] if r.get("roles") and folder.startswith(str(r.get("pattern")))]
    if rules:
        return max(rules, key=lambda r: len(r["pattern"]))["roles"][0]
    return data.get("technical_owner") or data.get("curator")


def unit_owner(unit) -> dict:
    """The role that answers for a unit, with its name and git team: who to notify when something the unit
    reads changes, and who the catalog names as its owner. It is declared ONCE, in the unit's owners.yaml
    (`technical_owner`, else the curator); a unit without one answers to the shared owners. The `team` of
    a contract or of a descriptor is not read here: it may name who PRODUCES, which can be someone else."""
    path = unit.folder / "owners.yaml"
    data = read_yaml(path) if path.exists() else {}
    role = data.get("technical_owner") or data.get("curator") or _shared_owner(unit)
    if not role:
        return {"id": "", "name": "(no owner declared)", "git_team": ""}
    found = roles(unit.project).get(role, {})
    return {"id": role, "name": found.get("name", role), "git_team": found.get("git_team", "")}


def team_problems(project: Project, document: dict) -> list[str]:
    """The optional `team` of a contract or of a descriptor: a member written as `role:<id>` names a role
    of governance/roles.yaml. Nothing else is asked of it."""
    known = roles(project)
    members = (document.get("team") or {}).get("members") or [] if isinstance(document.get("team"), dict) else []
    named = [str(m.get("username", "")).removeprefix("role:") for m in members
             if isinstance(m, dict) and str(m.get("username", "")).startswith("role:")]  # fmt: skip
    return [f"team member 'role:{r}' is not a role of governance/roles.yaml" for r in named if r not in known]
