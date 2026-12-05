"""Delivery of an edition's files to where they go (specification 05): the write side of the distributions (04).

A distribution says where the public finds a product's files, and `statera observe` reads it. A delivery says
which files of an edition are sent where, and the `Deliver` step of the process sends them. The product
declares its deliveries in `customProperties.deliveries`:

    - id: microdata                   # unique in the product
      files: "CAGEDMOV{yyyy}{mm}.7z"  # the edition's files it takes: a glob, with the period tokens
      target: ftp-pdet                # a target of the environment (statera.toml)
      path: "{yyyy}/{yyyy}{mm}"       # the folder under the target's root (optional)
      release: immediate              # when: as soon as the step runs (the only value, for now)
      distribution: microdata         # the public distribution it feeds, if any (optional)

Where each target is and how it is reached belongs to the environment, not to the product:
`[delivery.targets.<name>]` in statera.toml, with `channel`, `access` (`open`, `registration`, `agreement` or
`internal`) and whatever the channel needs. The `folder` channel is built in: it copies the file under `root`,
and `{data}` in the root is the product's data folder (the default root is `{data}/delivered/<target>`, outside
git). Any other channel (an FTP server, a SharePoint library) is a function of the repository,
`[delivery.channels] <name> = "package.module:function"`, or of a package, the `statera.delivery_channels`
entry point. A credential is never written in statera.toml: a key such as `password` or `token` must hold
`env:<VARIABLE>`, and the channel reads the variable.

A delivery never transforms a file: what arrives is the file whose SHA-256 the edition holds. A file that is
already at the destination with the same hash is left alone; one with another hash is replaced only with
`--force` (a correction). A file that reads a table not shared broadly does not go to an `open` target.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from statera import contracts, openlineage
from statera.classification import of_table
from statera.edition import Edition, EditionFailure, now
from statera.project import Project, Unit

RELEASES = ("immediate",)  # the release date of the calendar (an embargo) is not supported yet
ACCESS = ("open", "registration", "agreement", "internal")
SECRET_KEYS = re.compile(r"password|passwd|secret|token|credential|key", re.IGNORECASE)
TOKEN = re.compile(r"\{([a-z]+)\}")
TOKENS = ("yyyy", "yy", "mm", "month", "q", "s")
PERIOD = re.compile(r"^(\d{4})(?:-(\d{2}|Q[1-4]|S[12]))?$")


class DeliveryError(EditionFailure):
    """A delivery that cannot be made: no file matches, a file changed, a destination holds another file."""


# ---------------------------------------------------------------------------------------------------------
# Declarations
# ---------------------------------------------------------------------------------------------------------


def declared(unit: Unit) -> list[dict]:
    """The deliveries the product declares (`customProperties.deliveries`)."""
    return list(unit.custom_property("deliveries") or [])


def targets(project: Project) -> dict[str, dict]:
    """The targets of the environment (`[delivery.targets]` in statera.toml)."""
    return dict(project.config.get("delivery", {}).get("targets", {}))


def expand(text: str, period: str, month_names: list[str]) -> str:
    """The text with the period tokens of `period`: `{yyyy}`, `{yy}`, `{mm}`, `{month}`, `{q}`, `{s}`."""
    m = PERIOD.match(str(period))
    if not m:
        raise DeliveryError(f"'{period}' is not a period (YYYY, YYYY-MM, YYYY-Qn or YYYY-Sn)")
    year, part = m.group(1), m.group(2) or ""
    values = {"yyyy": year, "yy": year[2:]}
    if part.isdigit():
        values |= {"mm": part, "month": month_names[int(part) - 1]}
    elif part:
        values |= {"q": part[1:]} if part[0] == "Q" else {"s": part[1:]}

    def value(match: re.Match) -> str:
        token = match.group(1)
        if token not in values:
            raise DeliveryError(f"'{text}': the token {{{token}}} does not apply to the period {period}")
        return values[token]

    return TOKEN.sub(value, text)


def _channel(project: Project, name: str) -> Callable:
    if name in CHANNELS:
        return CHANNELS[name]
    declared_ = project.config.get("delivery", {}).get("channels", {})
    if name in declared_:
        return project.hook(declared_[name])
    from importlib.metadata import entry_points

    for point in entry_points(group="statera.delivery_channels"):
        if point.name == name:
            return point.load()
    raise DeliveryError(
        f"channel '{name}' is neither built in ({', '.join(CHANNELS)}) nor declared "
        "([delivery.channels] in statera.toml, or a statera.delivery_channels entry point)"
    )


def known_channels(project: Project) -> set[str]:
    from importlib.metadata import entry_points

    return (
        set(CHANNELS)
        | set(project.config.get("delivery", {}).get("channels", {}))
        | {p.name for p in entry_points(group="statera.delivery_channels")}
    )


# ---------------------------------------------------------------------------------------------------------
# The built-in channel: a folder
# ---------------------------------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def to_folder(target: dict, source: Path, destination: str, sha256: str, force: bool, project: Project) -> dict:
    """Copies the file to `<root>/<destination>`: through a temporary name, so a half-written file never
    shows. The same file already there is left alone; another one is replaced only with `force`."""
    final = Path(target["root"]) / destination
    status = "delivered"
    if final.exists():
        if _sha256(final) == sha256:
            return {"url": final.resolve().as_uri(), "status": "unchanged"}
        if not force:
            raise DeliveryError(
                f"{final} already holds another file: replacing a delivered file is a correction (--force)"
            )
        status = "replaced"
    final.parent.mkdir(parents=True, exist_ok=True)
    partial = final.with_name(final.name + ".part")
    partial.write_bytes(source.read_bytes())
    partial.replace(final)
    return {"url": final.resolve().as_uri(), "status": status}


CHANNELS: dict[str, Callable] = {"folder": to_folder}


# ---------------------------------------------------------------------------------------------------------
# The files of an edition
# ---------------------------------------------------------------------------------------------------------


def edition_files(ed: Edition) -> list[dict]:
    """What an edition has to deliver: the files its tasks wrote (`Edition.files`) and, after `Package`, the
    files of the Data Package. Each with `path`, `source`, `sha256`, `bytes` and `inputs` (the tables it reads).
    """
    import json

    project = ed.project
    out = []
    for f in ed.files:
        folder = Path(f["folder"])
        folder = folder if folder.is_absolute() else project.root / folder
        out.append({**f, "source": folder / f["path"]})
    package = ed.data_folder("output") / "datapackage.json"
    if package.exists():
        datapackage = json.loads(package.read_text(encoding="utf-8"))
        by_id = contracts.all_(project)
        tables = [
            contracts.physical_table(by_id[r["x-statera"]["contract"]][1])
            for r in datapackage.get("resources", [])
            if r.get("x-statera", {}).get("contract") in by_id
        ]
        known = {f["source"].resolve() for f in out}
        for r in datapackage.get("resources", []):
            source = package.parent / r["path"]
            if source.resolve() in known or not source.is_file():
                continue
            contract = r.get("x-statera", {}).get("contract")
            inputs = [contracts.physical_table(by_id[contract][1])] if contract in by_id else tables
            out.append(
                {
                    "path": r["path"],
                    "source": source,
                    "sha256": _sha256(source),
                    "bytes": source.stat().st_size,
                    "inputs": r.get("x-statera", {}).get("inputs", inputs),
                }  # fmt: skip
            )
        out.append(
            {
                "path": package.name,
                "source": package,
                "sha256": _sha256(package),
                "bytes": package.stat().st_size,
                "inputs": tables,
            }  # fmt: skip
        )
    return out


def _not_broad(inputs: list[str], by_table: dict[str, dict]) -> list[str]:
    """The tables among `inputs` whose classification does not share them broadly."""
    return [t for t in inputs if t in by_table and of_table(by_table[t]).get("sharing", "broad") != "broad"]


# ---------------------------------------------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------------------------------------------


def _target(project: Project, unit: Unit, name: str) -> dict:
    conf = targets(project)
    if name not in conf:
        raise DeliveryError(f"target '{name}' is not declared ([delivery.targets.{name}] in statera.toml)")
    target = {"name": name, **conf[name]}
    if target.get("channel") == "folder":
        root = target.get("root") or "{data}/delivered/{target}"
        root = root.replace("{data}", str(unit.data_root)).replace("{target}", name)
        target["root"] = str(Path(os.path.expandvars(root)).expanduser())
    return target


def deliver(ed: Edition, only: list[str] | None = None) -> str:
    """Delivers the edition's files: the product's deliveries, or those named in `only`. Records each file in
    the edition (`deliveries`) and as an output of the step's OpenLineage run.

    Raises:
        DeliveryError: A delivery not declared or matching no file, a file changed since it was recorded, a
            file that reads a restricted table bound to an `open` target, a destination that holds another file.
    """
    unit, project = ed.unit, ed.project
    by_id = {d["id"]: d for d in declared(unit)}
    if not by_id:
        raise DeliveryError(f"{unit.name} declares no deliveries (customProperties.deliveries)")
    chosen = list(only or by_id)
    if unknown := [d for d in chosen if d not in by_id]:
        raise DeliveryError(f"deliveries not declared by {unit.name}: {', '.join(unknown)}")
    files = edition_files(ed)
    by_table = {contracts.physical_table(c): c for _, c in contracts.all_(project).values()}
    records: list[dict] = []
    try:
        for name in chosen:
            d = by_id[name]
            if d.get("release") not in RELEASES:
                raise DeliveryError(f"{name}: release '{d.get('release')}' is not one of {', '.join(RELEASES)}")
            target = _target(project, unit, d["target"])
            send = _channel(project, target.get("channel", ""))
            pattern = expand(d["files"], ed.period, project.month_names)
            matched = [
                f for f in files if fnmatch(f["path"], pattern) or fnmatch(PurePosixPath(f["path"]).name, pattern)
            ]
            if not matched:
                raise DeliveryError(f"{name}: no file of the edition matches '{pattern}'")
            folder = expand(d.get("path", ""), ed.period, project.month_names).strip("/")
            names = [PurePosixPath(f["path"]).name for f in matched]
            if len(set(names)) != len(names):
                raise DeliveryError(f"{name}: two files with the same name would land in the same folder")
            counts: dict[str, int] = {}
            for f in matched:
                if target.get("access") == "open" and (restricted := _not_broad(f.get("inputs", []), by_table)):
                    raise DeliveryError(
                        f"{name}: {f['path']} reads {', '.join(restricted)}, not shared broadly: it does not go to "
                        f"an open target ({d['target']})"
                    )
                if _sha256(f["source"]) != f["sha256"]:
                    raise DeliveryError(f"{name}: {f['path']} changed after it was recorded in the edition")
                destination = "/".join(p for p in (folder, PurePosixPath(f["path"]).name) if p)
                result = send(target, f["source"], destination, f["sha256"], ed.force, project)
                counts[result["status"]] = counts.get(result["status"], 0) + 1
                records.append(
                    {
                        "delivery": name,
                        "target": d["target"],
                        "channel": target["channel"],
                        "release": d["release"],
                        "file": f["path"],
                        "path": destination,
                        "destination": result["url"],
                        "sha256": f["sha256"],
                        "bytes": f["bytes"],
                        "status": result["status"],
                        "at": now(),
                    }  # fmt: skip
                )
            summary = ", ".join(f"{n} {status}" for status, n in sorted(counts.items()))
            ed.log(f"  {name} → {d['target']} ({target['channel']}): {summary}")
    finally:
        done = {r["delivery"] for r in records}
        ed.deliveries = [r for r in ed.deliveries if r["delivery"] not in done] + records
        ed.ctx["outputs"] = [
            *ed.ctx.get("outputs", []),
            *(openlineage.dataset(r["path"], f"delivery://{r['target']}") for r in records),
        ]
    return "ok"


# ---------------------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------------------


def target_problems(project: Project) -> list[str]:
    """The targets of statera.toml: a known channel, a declared access, no credential written in the file."""
    out = []
    channels = known_channels(project)
    for name, target in targets(project).items():
        if not isinstance(target, dict):
            out.append(f"[delivery.targets.{name}] is not a table")
            continue
        if target.get("channel") not in channels:
            out.append(f"target {name}: channel '{target.get('channel')}' is not one of {', '.join(sorted(channels))}")
        if target.get("access") not in ACCESS:
            out.append(f"target {name}: access must be one of {', '.join(ACCESS)}")
        for key, value in target.items():
            if SECRET_KEYS.search(key) and not str(value).startswith("env:"):
                out.append(f"target {name}: {key} must come from the environment (env:VARIABLE), never statera.toml")
    return out


def _deliver_steps(unit: Unit) -> list[dict]:
    from statera.project import read_yaml

    try:
        process = read_yaml(unit.process) or {}
    except Exception:  # noqa: BLE001 - a product without a process is another group's problem
        return []
    return [
        e
        for e in process.get("elements", [])
        if (e.get("statera") or {}).get("implementation") in ("Deliver", "statera.Deliver")
    ]


def problems(unit: Unit) -> list[str]:
    """A product's deliveries: unique, to declared targets, with a known release and tokens, feeding a declared
    distribution; made by a `Deliver` step of its process, whose `params.deliveries` name deliveries it has."""
    out = []
    deliveries = declared(unit)
    steps = _deliver_steps(unit)
    if unit.internal and deliveries:
        return [f"{unit.name}: an internal product delivers no files; its consumers read its cuts (09)"]
    conf = targets(unit.project)
    distributions = {d.get("id") for d in unit.custom_property("distributions") or []}
    ids = [d.get("id") for d in deliveries]
    if repeated := sorted({i for i in ids if ids.count(i) > 1}):
        out.append(f"{unit.name}: repeated delivery ids: {', '.join(repeated)}")
    for d in deliveries:
        name = d.get("id")
        if d.get("target") not in conf:
            out.append(f"{unit.name}: delivery {name} goes to target '{d.get('target')}', not in [delivery.targets]")
        if d.get("release") not in RELEASES:
            out.append(f"{unit.name}: delivery {name}: release must be one of {', '.join(RELEASES)}")
        if d.get("distribution") and d["distribution"] not in distributions:
            out.append(f"{unit.name}: delivery {name} feeds distribution '{d['distribution']}', not declared")
        for key in ("files", "path"):
            if stray := sorted(set(TOKEN.findall(str(d.get(key, "")))) - set(TOKENS)):
                out.append(f"{unit.name}: delivery {name}: unknown token(s) in {key}: {', '.join(stray)}")
    if deliveries and not steps:
        out.append(f"{unit.name}: declares deliveries, but no Deliver step of its process makes them")
    for e in steps:
        named = ((e.get("statera") or {}).get("params") or {}).get("deliveries") or []
        if unknown := [n for n in named if n not in ids]:
            out.append(f"{unit.name}: {e['id']} names deliveries it does not declare: {', '.join(unknown)}")
        if not deliveries:
            out.append(f"{unit.name}: {e['id']} is a Deliver step, but the product declares no deliveries")
    return out
