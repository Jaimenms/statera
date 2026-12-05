"""Catalog of ODCS v3.1 contracts and the statera profile on top of them.

Contracts live with the unit that PRODUCES the dataset, in its `contracts/` folder; the layer is declared in
each contract and follows the product's alignment:

    products/<source>/contracts/      bronze (extractions; source-aligned internal product)
    products/<aggregate>/contracts/   silver (canonical entities; aggregate internal product)
    products/<consumer>/contracts/    gold (dissemination tables)
    references/<r>/                   ref (official reference tables)

statera profile (specification v0, `04-profiles.md`): besides the official ODCS schema, every
contract declares in `customProperties`:

    layer           bronze | silver | gold | ref
    urn             optional: it is derived (`contracts.urn`); when written, it must be the derived one
    classification  object with the four dimensions (see classification.py)
    dbtSource | dbtModel | dbtSeed   the dbt node that materializes the table
    manualProduction | externalProduction   instead of the dbt node, up to level 1: how the table is
                    produced outside the repository's process (by hand, or by a producer the repository
                    only observes)

A table published for decades changes: columns come and go, are renamed, the file format changes. One
contract still describes it. Each column may say in which periods the published files have it and under
which name (`periods`, in the column's `customProperties`), and the contract may list the file formats
it went through (`layouts`). As with the coverage of a distribution, what is still true has no end.

A layout also says HOW THE FILE IS READ in its span, in the words of the Data Package standard: the
`encoding`, the `dialect` (`delimiter`, `lineTerminator`, `quoteChar`, `header`), the `decimalChar` and
`groupChar` of its numbers, the `missingValues` (texts that mean "no value"), the `compression` around it
and the `innerPath` of the file inside. That is what the library follows to open a period's file
(`reading_at`), and what the catalog shows to someone who will open it with another tool.
"""

from __future__ import annotations

from pathlib import Path

from statera.project import Project, Unit, current, read_yaml

LAYERS = ("bronze", "silver", "gold", "ref")
# How a layout says its file is read (Data Package 2.0: resource `encoding`, Table Dialect, Table Schema)
READING_FIELDS = ("encoding", "compression", "innerPath", "dialect", "decimalChar", "groupChar", "missingValues")
DIALECT_FIELDS = ("delimiter", "lineTerminator", "quoteChar", "header")
LAYOUT_FIELDS = {"from", "to", "format", "definition", "note", *READING_FIELDS}
LINE_TERMINATORS = {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}
COMPRESSIONS = ("7z", "zip", "gz", "bz2", "xz", "rar", "tar", "none")


def custom_property_of(obj: dict, name: str, default=None):
    for item in obj.get("customProperties", []) or []:
        if item.get("property") == name:
            return item.get("value")
    return default


def files(project: Project | None = None) -> list[Path]:
    project = project or current()
    return [c for u in project.units for c in u.contracts()]


def of_unit(unit: Unit) -> list[tuple[Path, dict]]:
    """The contracts of a unit, each with the file that holds it: one per `*.odcs.yaml` and, for the tables of
    a presentation spreadsheet, the ones derived from the product's `tables.yaml` (that file is then their
    path: they are not written anywhere)."""
    found = [(path, read_yaml(path)) for path in unit.contracts()]
    if unit.kind == "product":
        from statera import presentation

        found += [(unit.folder / presentation.RELATIVE_PATH, c) for c in presentation.contracts(unit)]
    return found


def all_(project: Project | None = None) -> dict[str, tuple[Path, dict]]:
    """All contracts in the repository, indexed by id."""
    result = {}
    for unit in (project or current()).units:
        for path, data in of_unit(unit):
            result[data["id"]] = (path, data)
    return result


def layer(contract: dict) -> str | None:
    return custom_property_of(contract, "layer")


def physical_table(contract: dict) -> str:
    return contract["schema"][0]["physicalName"]


def urn(unit: Unit, contract: dict) -> str:
    """The identifier of a table: `<namespace>.<unit>.<layer>.<table>`, with hyphens. It is derived, never
    declared: a table named after its unit (`<unit>__<table>`) does not repeat the unit in it."""
    table = physical_table(contract).split(".")[-1]
    table = table.removeprefix(unit.name.replace("-", "_") + "__")
    return f"{unit.urn}.{layer(contract)}.{table.replace('_', '-')}"


expected_urn = urn  # the name it had while the urn was also written in the contract


def by_table(project: Project | None = None) -> dict[str, dict]:
    """Contract of each physical table ('gold.sales_monthly' -> contract)."""
    return {physical_table(c): c for _, c in all_(project).values()}


def dbt_node(contract: dict) -> tuple[str, str] | None:
    """('source'|'model'|'seed', name) of the dbt node that materializes the table."""
    for key, kind in (("dbtSource", "source"), ("dbtModel", "model"), ("dbtSeed", "seed")):
        value = custom_property_of(contract, key)
        if value:
            return kind, value
    return None


FILES_FOLDER = "files"


def expected_folder(contract: dict) -> str | None:
    """The subfolder of `contracts/` where a product keeps the contract (01): the layer, for a table in the
    engine (a dbt node builds it); `files`, for a table published in files by someone else or by hand. None
    when the contract says neither (the profile reports that)."""
    if dbt_node(contract):
        return layer(contract)
    if outside_production(contract):
        return FILES_FOLDER
    return None


def outside_production(contract: dict) -> str | None:
    """How a table that no dbt node materializes is produced: by hand (`manualProduction`) or by a
    producer whose process this repository does not see (`externalProduction`). Level 1 only (08)."""
    return custom_property_of(contract, "manualProduction") or custom_property_of(contract, "externalProduction")


def categories(column: dict) -> dict[str, str]:
    """{code: label} of a coded column, declared in the column's `customProperties` as `categories`: a list
    of `{value, label}`, the word and the form of the Data Package Table Schema. For the short lists that
    belong to one table; a classification shared by many is a reference table."""
    declared = custom_property_of(column, "categories", []) or []
    if not isinstance(declared, list):
        return {}
    return {
        str(item["value"]): " ".join(str(item.get("label", "")).split())
        for item in declared
        if isinstance(item, dict) and "value" in item
    }


def category_problems(contract: dict) -> list[str]:
    """A coded column says what its codes mean as `categories`, a list of `{value, label}` with no value
    repeated; `codes`, the mapping of statera 0.11, is refused with what to write instead."""
    problems = []
    for column in contract["schema"][0].get("properties") or []:
        where = f"column '{column.get('name')}'"
        if custom_property_of(column, "codes") is not None:
            problems.append(
                f"{where}: `codes` is no longer accepted: write `categories`, a list of {{value, label}} "
                "(the Table Schema word), one item per code"
            )
        declared = custom_property_of(column, "categories")
        if declared is None:
            continue
        if not isinstance(declared, list):
            problems.append(f"{where}: `categories` must be a list of {{value, label}}")
            continue
        seen: set[str] = set()
        for n, item in enumerate(declared, start=1):
            if not isinstance(item, dict) or "value" not in item or "label" not in item:
                problems.append(f"{where}: `categories` item {n} must be {{value, label}}")
                continue
            if extra := sorted(set(item) - {"value", "label"}):
                problems.append(f"{where}: `categories` item {n} has unknown keys: {', '.join(extra)}")
            if str(item["value"]) in seen:
                problems.append(f"{where}: `categories` repeats the value '{item['value']}'")
            seen.add(str(item["value"]))
    return problems


def definitions(contract: dict) -> list[dict]:
    """Where the table is defined by its producer (layout, data dictionary, technical note): the ODCS
    `authoritativeDefinitions` of the contract and of its schema object, as {type, url}."""
    found = [
        *(contract.get("authoritativeDefinitions") or []),
        *(contract["schema"][0].get("authoritativeDefinitions") or []),
    ]
    return [{"type": d.get("type", ""), "url": d.get("url", "")} for d in found if d.get("url")]


# ---------------------------------------------------------------------------
# A published table over time: the periods of each column and the layouts of the file
# ---------------------------------------------------------------------------


def periods(column: dict) -> list[dict]:
    """The spans in which the published files have the column: `{from, to, name, position}`, in order.
    No `to` in the last span means the column is still published; `name` is the header in that span, when
    it is not the column's name; `position` (from 1) is where it comes in the file. A column that
    declares none is in every file."""
    declared = custom_property_of(column, "periods", []) or []
    return [{k: (str(v) if k in ("from", "to") else v) for k, v in span.items()} for span in declared]


def layouts(contract: dict) -> list[dict]:
    """The formats the published file went through: `{from, to, format, definition, note}`, in order, each
    with how the file is read in that span (`READING_FIELDS`). `definition` is the producer's layout for
    that span, when it published one."""
    declared = custom_property_of(contract, "layouts", []) or []
    return [{k: (str(v) if k in ("from", "to") else v) for k, v in span.items()} for span in declared]


def _span_problems(spans: list[dict], label: str, allowed: set[str]) -> list[str]:
    from statera import coverage

    problems = []
    kinds, previous_end = set(), None
    for i, span in enumerate(spans):
        problems += [f"{label}: unknown field '{k}'" for k in sorted(set(span) - allowed)]
        if not span.get("from"):
            problems.append(f"{label}: span {i + 1} has no 'from'")
            continue
        try:
            kinds.add(coverage.granularity(span["from"]))
            start = coverage.ordinal(span["from"])
            end = coverage.ordinal(span["to"]) if span.get("to") else None
            if span.get("to"):
                kinds.add(coverage.granularity(span["to"]))
        except coverage.CoverageError as error:
            problems.append(f"{label}: {error}")
            continue
        if len(kinds) > 1:
            problems.append(f"{label}: periods of different kinds ({sorted(kinds)})")
            break
        if end is not None and end < start:
            problems.append(f"{label}: {span['to']} is before {span['from']}")
        if end is None and i < len(spans) - 1:
            problems.append(f"{label}: only the last span may have no 'to' (the one still true)")
        if previous_end is not None and start <= previous_end:
            problems.append(f"{label}: span from {span['from']} overlaps the one before it")
        previous_end = end if end is not None else start
    return problems


def period_problems(contract: dict) -> list[str]:
    """What is wrong in the `periods` of the columns and in the `layouts` of the contract."""
    problems = _span_problems(layouts(contract), "layouts", LAYOUT_FIELDS)
    for span in layouts(contract):
        problems += reading_problems(span, f"layouts from {span.get('from')}")
    for column in contract["schema"][0].get("properties", []):
        spans = periods(column)
        problems += _span_problems(spans, f"column {column['name']}: periods", {"from", "to", "name", "position"})
    return problems


def _in_span(span: dict, period: str) -> bool:
    from statera import coverage

    at = coverage.ordinal(period)
    return coverage.ordinal(span["from"]) <= at and (not span.get("to") or at <= coverage.ordinal(span["to"]))


def columns_at(contract: dict, period: str) -> list[str]:
    """The header of the published file of a period: the columns it has, under the names they had then,
    in the file's order (by `position`, when declared)."""
    found = []
    for index, column in enumerate(contract["schema"][0].get("properties", [])):
        spans = periods(column)
        if not spans:
            found.append((index, index, column["name"]))
            continue
        for span in spans:
            if _in_span(span, period):
                found.append((span.get("position", index + 1) - 1, index, span.get("name") or column["name"]))
                break
    return [name for _, _, name in sorted(found)]


def headers_at(contract: dict, period: str | None) -> list[tuple[str, str | None, str | None, int | None]]:
    """For reading a period's published file as the table the contract describes: of each column, (its
    name, the header it has in that file or None when the period does not have it, its logical type, its
    declared position in the file or None). A period finer than the spans (a month, when the columns are
    dated by year) is read at their grain; without a period (one file for the whole series), the span that
    is still true answers."""
    from statera import coverage

    found = []
    for column in contract["schema"][0].get("properties", []):
        spans = periods(column)
        header: str | None = column["name"]
        position = None
        if spans:
            if period is None:
                span = spans[-1] if not spans[-1].get("to") else None
            else:
                try:
                    span = next((s for s in spans if _in_span(s, _at_grain(spans, period))), None)
                except coverage.CoverageError:
                    span = spans[-1]
            header = (span.get("name") or column["name"]) if span else None
            position = span.get("position") if span else None
        found.append((column["name"], header, column.get("logicalType"), position))
    return found


def layout_at(contract: dict, period: str) -> dict | None:
    return next((span for span in layouts(contract) if _in_span(span, period)), None)


def reading_problems(span: dict, label: str) -> list[str]:
    """What is wrong in how a layout says its file is read."""
    import codecs

    problems = []
    if (encoding := span.get("encoding")) is not None:
        try:
            codecs.lookup(str(encoding))
        except LookupError:
            problems.append(f"{label}: encoding '{encoding}' is not one Python knows")
    if (compression := span.get("compression")) is not None and compression not in COMPRESSIONS:
        problems.append(f"{label}: compression '{compression}' should be one of {list(COMPRESSIONS)}")
    dialect = span.get("dialect")
    if dialect is not None and not isinstance(dialect, dict):
        return [*problems, f"{label}: dialect should be a mapping ({', '.join(DIALECT_FIELDS)})"]
    dialect = dialect or {}
    problems += [f"{label}: dialect: unknown field '{k}'" for k in sorted(set(dialect) - set(DIALECT_FIELDS))]
    if "delimiter" in dialect and (not isinstance(dialect["delimiter"], str) or len(dialect["delimiter"]) != 1):
        problems.append(f"{label}: dialect.delimiter should be one character")
    if "quoteChar" in dialect and (not isinstance(dialect["quoteChar"], str) or len(dialect["quoteChar"]) > 1):
        problems.append(f"{label}: dialect.quoteChar should be one character (or empty: no quoting)")
    if "lineTerminator" in dialect and dialect["lineTerminator"] not in LINE_TERMINATORS:
        problems.append(f'{label}: dialect.lineTerminator should be "\\r\\n", "\\n" or "\\r"')
    if "header" in dialect and not isinstance(dialect["header"], bool):
        problems.append(f"{label}: dialect.header should be true or false")
    for key in ("decimalChar", "groupChar"):
        if key in span and (not isinstance(span[key], str) or len(span[key]) != 1):
            problems.append(f"{label}: {key} should be one character")
    if span.get("decimalChar") and span.get("decimalChar") == span.get("groupChar"):
        problems.append(f"{label}: decimalChar and groupChar are the same character")
    missing = span.get("missingValues")
    if missing is not None and (not isinstance(missing, list) or not all(isinstance(v, str) for v in missing)):
        problems.append(f"{label}: missingValues should be a list of texts")
    if span.get("innerPath") is not None and not isinstance(span["innerPath"], str):
        problems.append(f"{label}: innerPath should be a file name or a pattern of it (*.txt)")
    return problems


def _at_grain(spans: list[dict], period: str) -> str:
    """The period at the grain of the spans: a month is read by a layout dated by year."""
    from statera import coverage

    try:
        return period[:4] if spans and coverage.granularity(str(spans[0]["from"])) == "year" else period
    except coverage.CoverageError:
        return period


def reading_at(contract: dict, period: str | None) -> dict:
    """How the published file of a period is read, as its layout declares (`READING_FIELDS`); empty when
    no layout covers the period or says it. Without a period (one file for the whole series), the layout
    that is still true answers."""
    from statera import coverage

    spans = layouts(contract)
    if not spans:
        return {}
    if period is None:
        span = spans[-1] if not spans[-1].get("to") else None
    else:
        try:
            span = next((s for s in spans if _in_span(s, _at_grain(spans, period))), None)
        except coverage.CoverageError:
            span = None
    return {key: span[key] for key in READING_FIELDS if span and span.get(key) is not None}


def reading_text(reading: dict) -> str:
    """One line for the catalog, for someone who will open the file with another tool: `delimited by ";" ·
    latin-1 · lines end in CRLF · decimal mark "," · inside a 7z`."""
    dialect = reading.get("dialect") or {}
    parts = []
    if "delimiter" in dialect:
        shown = {"\t": "a tab"}.get(dialect["delimiter"], f'"{dialect["delimiter"]}"')
        parts.append(f"delimited by {shown}")
    if reading.get("encoding"):
        parts.append(str(reading["encoding"]))
    if dialect.get("lineTerminator") in LINE_TERMINATORS:
        parts.append(f"lines end in {LINE_TERMINATORS[dialect['lineTerminator']]}")
    if "quoteChar" in dialect:
        parts.append(f"quoted with {dialect['quoteChar']}" if dialect["quoteChar"] else "no quoting")
    if dialect.get("header") is False:
        parts.append("no header row")
    if reading.get("decimalChar"):
        parts.append(f'decimal mark "{reading["decimalChar"]}"')
    if reading.get("groupChar"):
        parts.append(f'thousands mark "{reading["groupChar"]}"')
    if reading.get("missingValues"):
        parts.append("no value: " + ", ".join(f'"{v}"' for v in reading["missingValues"]))
    if reading.get("compression") and reading["compression"] != "none":
        inner = f" (the file inside: {reading['innerPath']})" if reading.get("innerPath") else ""
        parts.append(f"inside a {reading['compression']}{inner}")
    return " · ".join(parts)


def periods_text(column: dict) -> str:
    """One line for the catalog: `1985 to 2022 as "Old name"; since 2023`."""
    parts = []
    for span in periods(column):
        when = f"{span['from']} to {span['to']}" if span.get("to") and span["to"] != span["from"] else span["from"]
        when = f"since {span['from']}" if not span.get("to") else when
        named = f' as "{span["name"]}"' if span.get("name") and span["name"] != column["name"] else ""
        parts.append(when + named)
    return "; ".join(parts)
