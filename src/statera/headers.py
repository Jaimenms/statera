"""Evidence of what the published files really have: the header of one file per period (`statera headers`).

The layout a producer publishes does not always follow the file: columns come, go and change name without
the layout changing, and there are years with no layout at all. The source of truth about what each file
has is the file. This module reads the header of ONE file per period of a table (the smallest that
matches), groups the consecutive periods with exactly the same header into "eras" and keeps them in the
product, `headers/<table>.yaml`:

    checked_on: "2026-12-01"
    files: ["ftp://host/data/{yyyy}/TABLE_{yyyy}.7z"]     the patterns read, for the next run
    eras:
      - from: "2015"            first and last period with this header (the last era's `to` is the last
        to: "2018"              period read, not the end of the series)
        separator: ";"
        encoding: utf-8
        line_terminator: "\r\n"  how its lines end
        file: TABLE_2015.7z     the file read for the first period of the era
        inner_extension: .txt
        sample: "..."           the first data row of that file
        columns: [...]

Validation compares the evidence with the contract: in every period of every era, the columns the contract
says the file has (`contracts.columns_at`, from each column's `periods`) are exactly the header read, and
what the contract's layout says about how the file is read (`contracts.reading_at`: delimiter, encoding,
line terminator) is what was read. A run
reads only the periods the evidence does not hold yet, unless told to read everything again, and writes the
file after each period, so a long harvest can be interrupted and resumed. Periods that were not read are
never assumed: two eras with the same header are not joined across a gap.

Archives: `.zip` and `.gz` are read with the standard library; `.7z` (and anything else `7z` opens) needs
the `7z` program on the PATH.
"""

from __future__ import annotations

import gzip
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

import yaml

from statera import access, contracts, coverage, ports
from statera.project import Project, Unit

FOLDER = "headers"
ERA_FIELDS = ("separator", "encoding", "line_terminator")  # how the file of an era is written
START = 60_000  # bytes read from the beginning of a file: the header and a few rows
SEPARATORS = (";", ",", "\t", "|")


class HeadersError(Exception):
    pass


# ---------------------------------------------------------------------------
# The beginning of a published file
# ---------------------------------------------------------------------------


def _decode(data: bytes) -> tuple[str, str]:
    for encoding in ("utf-8", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            # the cut at START bytes may fall inside a character: try again without the last few bytes
            try:
                return data[:-3].decode(encoding), encoding
            except UnicodeDecodeError:
                continue
    return data.decode("latin-1", errors="replace"), "latin-1"


def read_start(file: Path) -> dict:
    """Encoding, inner file names and first lines of a published file: plain, or the first file inside a
    zip, gz or 7z archive, without extracting it all."""
    suffix = file.suffix.lower()
    inner: list[str] = []
    if suffix == ".zip":
        with zipfile.ZipFile(file) as archive:
            inner = [n for n in archive.namelist() if not n.endswith("/")]
            with archive.open(inner[0]) as member:
                data = member.read(START)
    elif suffix == ".gz":
        with gzip.open(file) as member:
            data = member.read(START)
        inner = [file.stem]
    elif suffix in (".csv", ".txt", ".tsv", ".dat"):
        data = file.read_bytes()[:START]
    else:
        if not shutil.which("7z"):
            raise HeadersError(f"{file.name}: reading this archive needs the `7z` program on the PATH")
        process = subprocess.Popen(["7z", "x", "-so", str(file)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        data = process.stdout.read(START)
        process.kill()
        process.wait()
        listing = subprocess.run(["7z", "l", "-slt", str(file)], capture_output=True, text=True, errors="replace")
        inner = re.findall(r"^Path = (.+)$", listing.stdout, flags=re.M)[1:]
    text, encoding = _decode(data)
    ending = "\r\n" if b"\r\n" in data else "\n" if b"\n" in data else "\r" if b"\r" in data else None
    return {"encoding": encoding, "inner": inner, "lines": text.splitlines()[:3], "line_terminator": ending}


def columns_of(header: str) -> tuple[list[str], str]:
    """Column names and separator of a header line: the separator is the candidate that appears most."""
    header = header.lstrip("﻿")
    separator = max(SEPARATORS, key=header.count)
    return [c.strip().strip('"') for c in header.split(separator)], separator


class _Dumper(yaml.SafeDumper):
    """Writes a text made only of line endings or tabs between double quotes ("\\n"), so that it can be read."""


def _text(dumper: yaml.SafeDumper, value: str):
    blank = bool(value) and not value.strip()
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style='"' if blank else None)


_Dumper.add_representer(str, _text)


def _download(url: str, destination: Path, project: Project) -> None:
    """Fetches a published file the way the library that reads them does (statera.consume.files)."""
    from statera.consume import files

    try:
        files.download(url, destination, project)
    except files.FilesError as error:
        raise HeadersError(str(error)) from error


# ---------------------------------------------------------------------------
# The evidence kept in the product
# ---------------------------------------------------------------------------


def evidence_files(unit: Unit) -> list[Path]:
    """The evidence of a product, one file per table. Hand-written companions (`<table>.map.yaml`, that a
    repository may keep to say which column of today was which column before) are not evidence."""
    folder = unit.folder / FOLDER
    return sorted(f for f in folder.glob("*.yaml") if not f.name.endswith(".map.yaml")) if folder.is_dir() else []


def read(file: Path) -> dict:
    return yaml.safe_load(file.read_text(encoding="utf-8")) or {}


def _records(evidence: dict) -> dict[str, dict]:
    """One record per period the evidence holds: what was read for it (the era's header)."""
    found = {}
    for era in evidence.get("eras") or []:
        for period in coverage.between(str(era["from"]), str(era["to"])):
            found[period] = {k: era.get(k) for k in (*ERA_FIELDS, "file", "inner_extension", "sample")}
            found[period]["columns"] = list(era["columns"])
            if period != str(era["from"]):  # the file and its sample are those of the era's first period
                found[period]["file"] = found[period]["sample"] = None
    return found


def eras(records: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Groups the consecutive periods with exactly the same header. Also returns the periods in between
    that were not read: the eras around them are not joined on a guess."""
    groups: list[dict] = []
    not_read: list[str] = []
    for period in sorted(records, key=coverage.ordinal):
        record = records[period]
        consecutive = bool(groups) and coverage.ordinal(period) == coverage.ordinal(groups[-1]["to"]) + 1
        if groups and not consecutive:
            not_read += coverage.between(groups[-1]["to"], period)[1:-1]
        same = consecutive and (groups[-1]["columns"], groups[-1]["separator"]) == (
            record["columns"], record["separator"],
        )  # fmt: skip
        if same:
            groups[-1]["to"] = period
            continue
        groups.append({
            "from": period, "to": period, "separator": record["separator"], "encoding": record["encoding"],
            **({"line_terminator": record["line_terminator"]} if record.get("line_terminator") else {}),
            "file": record.get("file") or "", "inner_extension": record.get("inner_extension") or "",
            "sample": record.get("sample") or "", "columns": list(record["columns"]),
        })  # fmt: skip
    return groups, not_read


def write(file: Path, patterns: list[str], records: dict[str, dict], today: date | None = None) -> list[dict]:
    groups, _ = eras(records)
    header = (
        "# Written by `statera headers` from the published files themselves. Do not edit by hand.\n"
        "# Each era is a run of consecutive periods whose files have exactly the same header.\n"
        "# The `to` of the last era is the last period read, not the end of the series.\n"
    )
    content = {"checked_on": str(today or date.today()), "files": patterns, "eras": groups}
    file.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.dump(content, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=1000)
    file.write_text(header + text, encoding="utf-8")
    return groups


# ---------------------------------------------------------------------------
# The harvest
# ---------------------------------------------------------------------------


def tables(unit: Unit, all_contracts: dict | None = None) -> dict[str, tuple[str, dict]]:
    """{table name: (output port, contract)} of the tables a product publishes."""
    by_id = {c["id"]: c for _, c in (all_contracts or contracts.all_(unit.project)).values()}
    found = {}
    for port in ports.output_ports(unit):
        if (contract := by_id.get(port.get("contractId"))) and contract.get("schema"):
            found[contract["schema"][0]["name"]] = (port["name"], contract)
    return found


def patterns_of(unit: Unit, table: str, distributions: list[str] | None = None) -> list[str]:
    """The `files` patterns of the distributions that carry the table (those named, when given)."""
    known = tables(unit)
    if table not in known:
        raise HeadersError(f"{unit.name}: no published table '{table}' (tables: {sorted(known)})")
    port = known[table][0]
    found: list[str] = []
    for d in access.declared_distributions(unit):
        if distributions and d.get("id") not in distributions:
            continue
        if distributions or port in (d.get("ports") or []):
            found += coverage.patterns(d)
    return found


def harvest(
    project: Project,
    unit: Unit,
    table: str,
    patterns: list[str] | None = None,
    distributions: list[str] | None = None,
    refresh: bool = False,
    report: Callable[[str], None] = print,
    today: date | None = None,
) -> tuple[Path, list[dict], list[str]]:
    """Reads the header of one file per period of a table and keeps the evidence in the product. Returns
    the evidence file, its eras and the periods in between that could not be read."""
    file = unit.folder / FOLDER / f"{table}.yaml"
    evidence = read(file) if file.exists() else {}
    patterns = patterns or (None if distributions else evidence.get("files")) or patterns_of(unit, table, distributions)
    if not patterns:
        raise HeadersError(
            f"{unit.name}/{table}: no pattern to read. Declare `files` in the distribution that carries the "
            "table, or give the patterns (--files)"
        )
    records = {} if refresh else _records(evidence)
    chosen: dict[str, coverage.Entry] = {}
    for entry, period in coverage.entries(project, unit, {"files": patterns}, today):
        if period in records:
            continue
        if period not in chosen or (entry.bytes or 0) < (chosen[period].bytes or 0):
            chosen[period] = entry
    total = sum(e.bytes or 0 for e in chosen.values())
    report(f"{unit.name}/{table}: {len(chosen)} period(s) to read, {total / 1e6:.1f} MB (one file at a time)")
    with tempfile.TemporaryDirectory(prefix="statera-headers-") as folder:
        for period, entry in sorted(chosen.items(), key=lambda item: item[1].bytes or 0):
            name = Path(coverage.split(entry.url)[2]).name
            local = Path(folder) / name
            try:
                _download(entry.url, local, project)
                start = read_start(local)
            finally:
                local.unlink(missing_ok=True)
            if not start["lines"]:
                report(f"    {period}  {name}: empty file, not recorded")
                continue
            columns, separator = columns_of(start["lines"][0])
            records[period] = {
                "columns": columns, "separator": separator, "encoding": start["encoding"],
                "line_terminator": start.get("line_terminator"), "file": name,
                "inner_extension": Path((start["inner"] or [""])[0]).suffix,
                "sample": start["lines"][1] if len(start["lines"]) > 1 else "",
            }  # fmt: skip
            write(file, patterns, records, today)  # after each period: an interrupted harvest is resumed
            report(f"    {period}  {name}: {len(columns)} columns")
    if not records:
        raise HeadersError(f"{unit.name}/{table}: the patterns matched no file ({patterns})")
    groups = write(file, patterns, records, today)
    return file, groups, eras(records)[1]


# ---------------------------------------------------------------------------
# The check: the contract against the evidence
# ---------------------------------------------------------------------------


def problems(project: Project, all_contracts: dict | None = None) -> list[str]:
    """Where a contract disagrees with the header read from the published files: in each period of each
    era, the columns the contract says the file has are exactly the columns it has."""
    found = []
    all_contracts = all_contracts or contracts.all_(project)
    by_table = {c["schema"][0]["name"]: c for _, c in all_contracts.values() if c.get("schema")}
    for unit in project.products():
        for file in evidence_files(unit):
            label = f"{unit.name}: {FOLDER}/{file.name}"
            contract = by_table.get(file.stem)
            if contract is None:
                found.append(f"{label}: no contract describes a table named '{file.stem}'")
                continue
            for era in read(file).get("eras") or []:
                for period in coverage.between(str(era["from"]), str(era["to"])):
                    declared, real = Counter(contracts.columns_at(contract, period)), Counter(era["columns"])
                    if declared != real:
                        only_file = sorted((real - declared).elements())
                        only_contract = sorted((declared - real).elements())
                        found.append(
                            f"{label}: in {period} the file and the contract {contract['id']} disagree "
                            f"(only in the file: {only_file}; only in the contract: {only_contract})"
                        )
                        break  # one finding per era: the other periods of the era have the same header
                found += [f"{label}: {problem}" for problem in reading_problems(contract, era)]
                found += [f"{label}: {problem}" for problem in sample_problems(contract, era)]
    return found


NUMBER = re.compile(r"^[+-]?(\d+([.,]\d*)?|[.,]\d+)$")


def sample_problems(contract: dict, era: dict) -> list[str]:
    """Where the first data row of an era is not what the contract says its columns are: a column declared
    `integer` whose value has decimals, a `number` that is no number. One row is little, but it is of the
    file itself, and a type that the very first row contradicts would turn the whole column into NULL when
    the file is read as the table (statera.consume.files). The layout's `missingValues` and empty cells are
    no values, and are not compared."""
    sample, separator = str(era.get("sample") or ""), era.get("separator")
    names = list(era.get("columns") or [])
    values = [v.strip().strip('"').strip() for v in sample.split(separator)] if sample and separator else []
    if not values or len(values) != len(names):
        return []  # no sample kept, or a row with the separator inside a value: nothing to compare safely
    reading = contracts.reading_at(contract, str(era["from"]))
    missing = {str(v).strip() for v in reading.get("missingValues") or []}
    decimal, group = reading.get("decimalChar"), reading.get("groupChar")
    plain = [" ".join(coverage.plain(n).strip().casefold().split()) for n in names]
    taken: set[int] = set()
    problems = []
    for column, header, logical, position in contracts.headers_at(contract, str(era["from"])):
        if header is None:
            continue
        wanted = " ".join(coverage.plain(header).strip().casefold().split())
        if position and 1 <= position <= len(names) and plain[position - 1] == wanted:
            index = position - 1
        else:
            index = next((i for i, n in enumerate(plain) if n == wanted and i not in taken), None)
        if index is None:
            continue
        taken.add(index)
        value = values[index]
        if logical not in ("integer", "number") or not value or value in missing:
            continue
        text = value.replace(group, "") if group else value
        whole = bool(re.fullmatch(r"[+-]?\d+", text))
        ok = whole if logical == "integer" else bool(NUMBER.match(text.replace(decimal, ".") if decimal else text))
        if not ok:
            problems.append(
                f"from {era['from']} the column '{column}' of {contract['id']} is declared {logical}, and the "
                f"first row of the file read has {value!r} in it (another type, or a text to declare in the "
                "layout's missingValues)"
            )
    return problems


def reading_problems(contract: dict, era: dict) -> list[str]:
    """Where the contract's layout says the files of an era are read in a way the file read was not: the
    delimiter, the encoding or the line terminator. What the layout does not declare is not compared."""
    import codecs

    declared = contracts.reading_at(contract, str(era["from"]))
    dialect = declared.get("dialect") or {}
    problems = []
    pairs = (
        ("delimiter", dialect.get("delimiter"), era.get("separator")),
        ("lineTerminator", dialect.get("lineTerminator"), era.get("line_terminator")),
    )
    for name, said, read_ in pairs:
        if said is not None and read_ is not None and said != read_:
            problems.append(
                f"from {era['from']} the layout of {contract['id']} declares dialect.{name} {said!r}, and the "
                f"file read has {read_!r}"
            )
    said, read_ = declared.get("encoding"), era.get("encoding")
    if said and read_:
        try:
            same = codecs.lookup(str(said)).name == codecs.lookup(str(read_)).name
        except LookupError:
            same = True  # an encoding Python does not know: said by the profile check
        # a file of plain ASCII reads as UTF-8 whatever it is declared to be: that is no disagreement
        if not same and codecs.lookup(str(read_)).name != "utf-8":
            problems.append(
                f"from {era['from']} the layout of {contract['id']} declares encoding {said}, and the file "
                f"read is {read_}"
            )
    return problems


def evidence_count(project: Project) -> tuple[int, int]:
    """(tables with evidence, periods the evidence covers)."""
    files = [f for unit in project.products() for f in evidence_files(unit)]
    periods = sum(len(_records(read(f))) for f in files)
    return len(files), periods


def run(project: Project, product: str | None, table: str | None, distributions: list[str] | None,
        patterns: list[str] | None, refresh: bool, report: Callable[[str], None] = print) -> int:  # fmt: skip
    """`statera headers`: one table (named), or every table that already has evidence."""
    targets: list[tuple[Unit, str]] = []
    for unit in project.products():
        if product and unit.name != product:
            continue
        if table:
            if table in tables(unit):
                targets.append((unit, table))
        else:
            targets += [(unit, f.stem) for f in evidence_files(unit)]
    if not targets:
        raise HeadersError(
            "nothing to read: name a published table (--product and --table), or run where a product "
            f"already keeps evidence in {FOLDER}/"
        )
    for unit, name in targets:
        file, groups, not_read = harvest(project, unit, name, patterns, distributions, refresh, report)
        summary = ", ".join(f"{g['from']}–{g['to']} ({len(g['columns'])})" for g in groups)
        report(f"{file.relative_to(project.root)}: {len(groups)} era(s): {summary}")
        if not_read:
            report(f"    periods not read (the eras around them were not joined): {not_read}")
    disagreements = [
        p for p in problems(project) if any(p.startswith(f"{u.name}: {FOLDER}/{t}.yaml") for u, t in targets)
    ]
    for p in disagreements:
        report(f"DISAGREES  {p}")
    return 1 if disagreements else 0
