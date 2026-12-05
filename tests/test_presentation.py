"""Tables of a presentation spreadsheet: one description; the contracts, ports and approvals are derived."""

import textwrap

import pytest
import yaml

from statera import contracts, presentation, validation
from statera.consume.catalog import Catalog
from statera.project import current

TABLES = """
    prefix: sales
    name: Sales
    checked: Checked against the spreadsheet of 2026-06
    spreadsheet: {url: "https://example.org/sales", file: "tables_*.xlsx, one per month"}
    external_production: Made by the sales office, in an environment the repository does not see.
    classification: {sharing: broad, nature: aggregated, secrecy: none}
    legal_basis: Aggregate table published by the producer.
    physical_schema: tables
    tags: [presentation-table]
    usage: 'Tab "{tab}" of the spreadsheet of each release. {checked}.'
    limitations: 'Presentation table: tab "{tab}", with {shape}.'
    grain: One row per {dimensions}
    definitions:
      - {type: Technical note, url: "https://example.org/note.pdf"}
    dimensions:
      period: {description: "Reference month, YYYY-MM. The header of each column."}
      region: {description: "Region, by name."}
    measures:
      amount: {description: Amount sold., type: number}
      orders: {description: Number of orders.}
    tables:
      - tab: Table 1
        id: by-region
        title: Sales by region
        shape: one column per month
        dimensions: [period, region]
        measures: [amount, orders]
        notes: The total row is not the sum of the regions {as published}.
        descriptions: {orders: Orders placed in the month.}
      - tab: Table 2
        id: total
        title: Total sales
        shape: one row per month
        dimensions: [period]
        measures: [amount]
"""
DESCRIPTOR = """
    apiVersion: v1.0.0
    kind: DataProduct
    id: sample
    name: Sample product
    status: active
    domain: commerce
    outputPorts:
      - {name: by-hand, contractId: sales-by-hand}
"""


@pytest.fixture
def described(minimal_project):
    unit = current().product("sample")
    for relative, text in {presentation.RELATIVE_PATH: TABLES, presentation.DESCRIPTOR: DESCRIPTOR}.items():
        path = unit.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return unit


def _tables(unit, change):
    path = unit.folder / presentation.RELATIVE_PATH
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(spec)
    path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_the_description_follows_its_schema(described):
    project = current()
    assert (described.folder / presentation.RELATIVE_PATH, "tables") in validation._targets(project)
    spec = yaml.safe_load((described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))
    assert not list(validation._validator("tables").iter_errors(spec))
    spec["manual_production"] = "also by hand"  # one way of being made, not two
    assert list(validation._validator("tables").iter_errors(spec))


def test_one_contract_per_table_is_derived_with_the_repositorys_words(described):
    project = current()
    path, contract = contracts.all_(project)["sales-by-region"]
    assert path == described.folder / presentation.RELATIVE_PATH  # the description is where the contract lives
    assert not (described.folder / "contracts").exists()  # and nothing is written
    assert not list(validation._validator("odcs").iter_errors(contract))
    assert contract["name"] == "Sales — Sales by region (Table 1)" and contract["domain"] == "commerce"
    assert contract["tags"] == ["gold", "sample", "presentation-table"]
    assert contract["description"] == {
        "purpose": "Sales by region.",
        "usage": 'Tab "Table 1" of the spreadsheet of each release. Checked against the spreadsheet of 2026-06.',
        "limitations": 'Presentation table: tab "Table 1", with one column per month. '
        "The total row is not the sum of the regions {as published}.",
    }
    schema = contract["schema"][0]
    assert schema["physicalName"] == "tables.sales_by_region"
    assert schema["dataGranularityDescription"] == "One row per period, region"
    assert [(c["name"], c["logicalType"], c.get("primaryKeyPosition")) for c in schema["properties"]] == [
        ("period", "string", 1), ("region", "string", 2), ("amount", "number", None), ("orders", "integer", None),
    ]  # fmt: skip
    assert schema["properties"][3]["description"] == "Orders placed in the month."
    assert contracts.custom_property_of(contract, "urn") is None  # derived, not written
    assert contracts.urn(described, contract) == "org.example.sample.gold.sales-by-region"
    assert contracts.outside_production(contract).startswith("Made by the sales office")
    assert presentation.of(contract) == {
        "tab": "Table 1", "shape": "one column per month", "checked": "Checked against the spreadsheet of 2026-06",
    }  # fmt: skip
    assert [f for f in validation.check_profile(project) if "sales" in f.message and not f.ok] == []
    owners = project.governance / "shared-owners.yaml"  # the schemas group reads it, like every file it checks
    owners.write_text("scope: shared\n", encoding="utf-8")
    assert [f.message for f in validation.check_schemas(project) if "tables.yaml (sales-" in f.message] == [
        "products/sample/tables.yaml (sales-by-region) conforms to odcs",
        "products/sample/tables.yaml (sales-total) conforms to odcs",
    ]


def test_without_a_prefix_the_tables_are_named_after_the_product(described):
    _tables(described, lambda spec: spec.pop("prefix"))
    assert not list(validation._validator("tables").iter_errors(yaml.safe_load(
        (described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))))  # fmt: skip
    found = contracts.all_(current())
    assert {"sample-by-region", "sample-total"} <= set(found)
    _, contract = found["sample-by-region"]
    assert contract["schema"][0]["physicalName"] == "tables.sample__by_region"
    assert contracts.urn(described, contract) == "org.example.sample.gold.by-region"  # the product is said once


def test_the_ports_and_the_approvals_are_derived_too(described):
    project = current()
    written = yaml.safe_load((described.folder / presentation.DESCRIPTOR).read_text(encoding="utf-8"))
    assert written["outputPorts"] == [{"name": "by-hand", "contractId": "sales-by-hand"}]
    ports = described.read(presentation.DESCRIPTOR)["outputPorts"]  # as the framework reads the descriptor
    assert [(p["name"], p["contractId"]) for p in ports] == [
        ("by-hand", "sales-by-hand"), ("by-region", "sales-by-region"), ("total", "sales-total"),
    ]  # fmt: skip
    assert ports[1]["customProperties"] == [{"property": "spreadsheetTab", "value": "Table 1"}]
    assert not (described.folder / presentation.APPROVAL).exists()
    from statera import classification

    assert classification.approvals(described) == {
        cid: {"sharing": "broad", "nature": "aggregated", "secrecy": "none",
              "legal_basis": "Aggregate table published by the producer."}
        for cid in ("sales-by-region", "sales-total")
    }  # fmt: skip
    wrong = [f.message for f in validation._ref_units(project, contracts.all_(project)) if not f.ok]
    assert [m for m in wrong if "sales" in m or "sample" in m] == [
        "sample: port points to nonexistent contract 'sales-by-hand'"  # only the one written by hand
    ]


def test_a_table_someone_else_produces_needs_no_approval(described):
    from statera import classification

    _, external = contracts.all_(current())["sales-total"]
    assert not classification.needs_approval(external) and classification.approval_matches(external, None) == []
    produced = {**external, "customProperties": [
        p for p in external["customProperties"] if p["property"] != "externalProduction"
    ]}  # fmt: skip
    assert classification.approval_matches(produced, None) == ["no approval in classification.yaml"]
    approved = {"sharing": "restricted", "nature": "aggregated", "secrecy": "none"}
    assert classification.approval_matches(external, approved)[0].startswith("sharing: contract says 'broad'")


def test_sync_removes_what_earlier_versions_generated(described):
    """Before 0.17 the contracts were files, and the ports and approvals lines between two marks."""
    project = current()
    notice = presentation.generated.header("statera sync", presentation.RELATIVE_PATH)
    old = described.folder / "contracts/files/sales_total.odcs.yaml"
    by_hand = described.folder / "contracts/files/microdata.odcs.yaml"
    old.parent.mkdir(parents=True)
    old.write_text(notice + "id: sales-total\n", encoding="utf-8")
    by_hand.write_text("id: gold-microdata\n", encoding="utf-8")
    descriptor = described.folder / presentation.DESCRIPTOR
    marked = f"  {presentation.BEGIN}\n  - {{name: total, contractId: sales-total}}\n  {presentation.END}\n"
    descriptor.write_text(descriptor.read_text(encoding="utf-8") + marked, encoding="utf-8")
    (finding,) = validation._presentation_tables(project)
    assert not finding.ok and "sales_total.odcs.yaml" in finding.message and "statera sync" in finding.message
    assert set(presentation.sync(project)) == {old, descriptor}
    assert not old.exists() and by_hand.exists()
    assert presentation.BEGIN not in descriptor.read_text(encoding="utf-8")
    assert "by-hand" in descriptor.read_text(encoding="utf-8")  # what was outside the marks stays
    approval = described.folder / presentation.APPROVAL  # a key left with nothing gets an empty list
    approval.write_text(f"unit: sample\nassets:\n  {presentation.BEGIN}\n  - {{contract: x}}\n  {presentation.END}\n")
    assert presentation.sync(project) == [approval] and yaml.safe_load(approval.read_text()) == {
        "unit": "sample", "assets": [],
    }  # fmt: skip
    approval.unlink()
    by_hand.unlink()
    assert validation._presentation_tables(project)[0].ok and presentation.sync(project) == []


def test_the_derived_contracts_can_be_exported_as_files(described, tmp_path):
    written = presentation.export(tmp_path / "out", current())
    assert [p.relative_to(tmp_path).as_posix() for p in written] == [
        "out/sample/sales_by_region.odcs.yaml", "out/sample/sales_total.odcs.yaml",
    ]  # fmt: skip
    assert yaml.safe_load(written[0].read_text(encoding="utf-8"))["id"] == "sales-by-region"


def test_what_the_schema_cannot_say_is_said_when_reading(described):
    _tables(described, lambda spec: spec["tables"][1].update(id="by-region", dimensions=["period", "branch"]))
    with pytest.raises(presentation.PresentationError) as error:
        presentation.load(described)
    assert "two tables with the id 'by-region'" in str(error.value) and "branch" in str(error.value)
    (finding,) = validation._presentation_tables(current())
    assert not finding.ok and "branch" in finding.message


def test_a_repository_with_no_presentation_spreadsheet_has_no_finding(minimal_project):
    assert validation._presentation_tables(current()) == [] and presentation.sync(current()) == []


def test_the_catalog_says_the_contract_is_the_logical_table(described):
    project = current()
    notes = Catalog(project).notes("tables.sales_by_region")
    assert any(n.startswith('presentation table: in the published spreadsheet it is the tab "Table 1"') for n in notes)
    assert presentation.note({"customProperties": [{"property": "layer", "value": "gold"}]}) is None


def test_a_table_may_name_the_several_tabs_it_is_spread_over(described):
    project = current()
    _tables(described, lambda spec: spec["tables"][0].update(tab=["Region {yyyy}", "Total {yyyy}"]))
    assert not list(validation._validator("tables").iter_errors(yaml.safe_load(
        (described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))))  # fmt: skip
    _, contract = contracts.all_(project)["sales-by-region"]
    assert not list(validation._validator("odcs").iter_errors(contract))
    assert contract["name"] == "Sales — Sales by region (Region {yyyy}, Total {yyyy})"
    assert contract["description"]["usage"].startswith('Tab "Region {yyyy}, Total {yyyy}" of the spreadsheet')
    assert presentation.of(contract)["tab"] == ["Region {yyyy}", "Total {yyyy}"]
    assert 'the tabs "Region {yyyy}, Total {yyyy}"' in presentation.note(contract)
    _tables(described, lambda spec: spec["tables"][0].update(tab=[]))  # a table is in at least one tab
    assert list(validation._validator("tables").iter_errors(yaml.safe_load(
        (described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))))  # fmt: skip
