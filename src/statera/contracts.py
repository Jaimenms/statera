"""Catalog of ODCS v3.1 contracts and the statera profile on top of them.

Contracts live with the unit and the phase that PRODUCE the dataset:

    products/<source>/4-collect/contracts/      bronze (extractions; source-aligned internal product)
    products/<aggregate>/5-process/contracts/   silver (canonical entities; aggregate internal product)
    products/<consumer>/5-process/contracts/    gold (dissemination tables)
    references/<r>/                             ref (official reference tables)

statera profile (specification v0, `04-profiles.md`): besides the official ODCS schema, every
contract declares in `customProperties`:

    layer           bronze | silver | gold | ref
    urn             <namespace>.<unit>.<layer>.<table with hyphens>
    classification  object with the four dimensions (see classification.py)
    dbtSource | dbtModel | dbtSeed   the dbt node that materializes the table
    manualProduction | externalProduction   instead of the dbt node, up to level 1: how the table is
                    produced outside the repository's process (by hand, or by a producer the repository
                    only observes)

A table published for decades changes: columns come and go, are renamed, the file format changes. One
contract still describes it. Each column may say in which periods the published files have it and under
which name (`periods`, in the column's `customProperties`), and the contract may list the file formats
it went through (`layouts`). As with the coverage of a distribution, what is still true has no end.
"""

from __future__ import annotations

from pathlib import Path

from statera.project import Project, Unit, current, read_yaml

LAYERS = ("bronze", "silver", "gold", "ref")


def custom_property_of(obj: dict, name: str, default=None):
    for item in obj.get("customProperties", []) or []:
        if item.get("property") == name:
            return item.get("value")
    return default


def files(project: Project | None = None) -> list[Path]:
    project = project or current()
    return [c for u in project.units for c in u.contracts()]


def all_(project: Project | None = None) -> dict[str, tuple[Path, dict]]:
    """All contracts in the repository, indexed by id."""
    result = {}
    for path in files(project):
        data = read_yaml(path)
        result[data["id"]] = (path, data)
    return result


def layer(contract: dict) -> str | None:
    return custom_property_of(contract, "layer")


def physical_table(contract: dict) -> str:
    return contract["schema"][0]["physicalName"]


def expected_urn(unit: Unit, contract: dict) -> str:
    table = physical_table(contract).split(".")[-1].replace("_", "-")
    return f"{unit.urn}.{layer(contract)}.{table}"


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


def outside_production(contract: dict) -> str | None:
    """How a table that no dbt node materializes is produced: by hand (`manualProduction`) or by a
    producer whose process this repository does not see (`externalProduction`). Level 1 only (08)."""
    return custom_property_of(contract, "manualProduction") or custom_property_of(contract, "externalProduction")


def codes(column: dict) -> dict[str, str]:
    """{code: label} of a coded column, declared in the column's `customProperties` (`codes`). For the
    short lists that belong to one table; a classification shared by many is a reference table."""
    declared = custom_property_of(column, "codes", {}) or {}
    return {str(k): " ".join(str(v).split()) for k, v in declared.items()} if isinstance(declared, dict) else {}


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
    """The formats the published file went through: `{from, to, format, definition, note}`, in order.
    `definition` is the producer's layout for that span, when it published one."""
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
    problems = _span_problems(layouts(contract), "layouts", {"from", "to", "format", "definition", "note"})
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


def layout_at(contract: dict, period: str) -> dict | None:
    return next((span for span in layouts(contract) if _in_span(span, period)), None)


def periods_text(column: dict) -> str:
    """One line for the catalog: `1985 to 2022 as "Old name"; since 2023`."""
    parts = []
    for span in periods(column):
        when = f"{span['from']} to {span['to']}" if span.get("to") and span["to"] != span["from"] else span["from"]
        when = f"since {span['from']}" if not span.get("to") else when
        named = f' as "{span["name"]}"' if span.get("name") and span["name"] != column["name"] else ""
        parts.append(when + named)
    return "; ".join(parts)
