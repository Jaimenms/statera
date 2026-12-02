"""The schemas, where an editor finds them.

A data repository's `.vscode/settings.json` maps each YAML file to its JSON Schema, so that the editor
validates and completes as one types. The schemas belong to the installed package, and where a package is
installed depends on the computer: `.venv/lib/python3.12/site-packages/…` on Linux and Mac with one Python
version, `.venv\\Lib\\site-packages\\…` on Windows. A path written in the settings cannot follow that.

So the schemas are copied to ONE place, the same on every computer: `<repository>/.statera/schemas/`, with
the layout of the package (`standards/` and `statera/`), which the profiles' relative `$ref` relies on. The
folder is outside git: `statera doctor`, `statera sync` and `statera init` write it, and write it again when
the installed version brings other schemas.
"""

from __future__ import annotations

from pathlib import Path

from statera.project import SCHEMAS

FOLDER = Path(".statera") / "schemas"


def schemas() -> dict[str, Path]:
    """The schemas of the installed package, by their path under `.statera/schemas/`."""
    return {path.relative_to(SCHEMAS).as_posix(): path for path in sorted(SCHEMAS.glob("*/*.json"))}


def write_schemas(root: Path) -> list[Path]:
    """Makes `<root>/.statera/schemas/` equal to the installed schemas and returns the files it wrote: those
    that were missing or different. A schema the installed version no longer has is removed."""
    target = root / FOLDER
    installed = schemas()
    written = []
    for relative, source in installed.items():
        destination, content = target / relative, source.read_bytes()
        if not destination.is_file() or destination.read_bytes() != content:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            written.append(destination)
    for stale in target.glob("*/*.json") if target.is_dir() else ():
        if stale.relative_to(target).as_posix() not in installed:
            stale.unlink()
    return written


def repository_root(project) -> Path:
    """Where the editor's settings are: the root of the uv project (pyproject.toml), else of the git repository."""
    from statera import governance, launcher

    return launcher.repository_root(project.root) or governance.git_root(project)
