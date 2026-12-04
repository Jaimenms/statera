"""Tables of a presentation spreadsheet: one description, the contracts, ports and approvals from it."""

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
DESCRIPTOR = f"""
    apiVersion: v1.0.0
    kind: DataProduct
    id: sample
    name: Sample product
    status: active
    domain: commerce
    customProperties:
      - {{property: urn, value: org.example.sample}}
    outputPorts:
      # by hand, above the marks
      {presentation.BEGIN}
      {presentation.END}
"""
APPROVAL = f"""
    unit: sample
    reviewed_on: "2026-06-01"
    approved_by: team-x
    assets:
      {presentation.BEGIN}
      - {{contract: gone, sharing: broad, nature: aggregated, secrecy: none, legal_basis: old}}
      {presentation.END}
"""


@pytest.fixture
def described(minimal_project):
    unit = current().product("sample")
    for relative, text in {
        presentation.RELATIVE_PATH: TABLES,
        presentation.DESCRIPTOR: DESCRIPTOR,
        presentation.APPROVAL: APPROVAL,
    }.items():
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


def test_sync_writes_one_contract_per_table_with_the_repositorys_words(described):
    project = current()
    assert len(presentation.outdated(project)) == 4  # two contracts, the descriptor and the approval
    written = presentation.sync(project)
    assert {p.name for p in written} == {
        "sales_by_region.odcs.yaml", "sales_total.odcs.yaml", "product.odps.yaml", "classification.yaml",
    }  # fmt: skip
    assert presentation.outdated(project) == [] and presentation.sync(project) == []

    path, contract = contracts.all_(project)["sales-by-region"]
    assert presentation.is_generated(path) and path.parent == described.folder / "contracts/files"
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
    assert contracts.custom_property_of(contract, "urn") == contracts.expected_urn(described, contract)
    assert contracts.outside_production(contract).startswith("Made by the sales office")
    assert contracts.custom_property_of(contract, "externalProduction")
    assert presentation.of(contract) == {
        "tab": "Table 1", "shape": "one column per month", "checked": "Checked against the spreadsheet of 2026-06",
    }  # fmt: skip
    assert [f for f in validation.check_profile(project) if "sales" in f.message and not f.ok] == []


def test_ports_and_approvals_go_between_the_marks_and_the_rest_stays(described):
    project = current()
    presentation.sync(project)
    descriptor = (described.folder / presentation.DESCRIPTOR).read_text(encoding="utf-8")
    assert "# by hand, above the marks" in descriptor
    ports = yaml.safe_load(descriptor)["outputPorts"]
    assert [(p["name"], p["contractId"]) for p in ports] == [
        ("by-region", "sales-by-region"), ("total", "sales-total"),
    ]  # fmt: skip
    assert ports[0]["customProperties"] == [{"property": "spreadsheetTab", "value": "Table 1"}]
    approval = yaml.safe_load((described.folder / presentation.APPROVAL).read_text(encoding="utf-8"))
    assert [a["contract"] for a in approval["assets"]] == ["sales-by-region", "sales-total"]  # `gone` left
    assert not list(validation._validator("classification").iter_errors(approval))
    wrong = [f for f in validation._ref_units(project, contracts.all_(project)) if not f.ok]
    assert [f.message for f in wrong if "sales" in f.message or "sample" in f.message] == []


def test_validation_fails_while_what_is_generated_is_out_of_date(described):
    project = current()
    assert [f.ok for f in validation._presentation_tables(project)] == [False]
    presentation.sync(project)
    assert [f.ok for f in validation._presentation_tables(project)] == [True]

    _tables(described, lambda spec: spec["measures"]["amount"].update(description="Amount sold, in thousands."))
    (finding,) = validation._presentation_tables(project)
    assert not finding.ok and "sales_by_region.odcs.yaml" in finding.message and "statera sync" in finding.message

    (described.folder / "contracts/files/sales_total.odcs.yaml").write_text("edited by hand\n", encoding="utf-8")
    assert "sales_total.odcs.yaml" in validation._presentation_tables(project)[0].message
    presentation.sync(project)
    assert validation._presentation_tables(project)[0].ok


def test_a_table_that_leaves_the_description_takes_its_contract_along(described):
    project = current()
    presentation.sync(project)
    by_hand = described.folder / "contracts/files/microdata.odcs.yaml"
    by_hand.write_text("id: gold-microdata\n", encoding="utf-8")
    _tables(described, lambda spec: spec["tables"].pop())
    gone = described.folder / "contracts/files/sales_total.odcs.yaml"
    assert gone in presentation.outdated(project)
    presentation.sync(project)
    assert not gone.exists() and by_hand.exists()
    assert presentation.outdated(project) == []


def test_what_the_schema_cannot_say_is_said_when_reading(described):
    _tables(described, lambda spec: spec["tables"][1].update(id="by-region", dimensions=["period", "branch"]))
    with pytest.raises(presentation.PresentationError) as error:
        presentation.load(described)
    assert "two tables with the id 'by-region'" in str(error.value) and "branch" in str(error.value)
    (finding,) = validation._presentation_tables(current())
    assert not finding.ok and "branch" in finding.message


def test_without_the_marks_nothing_is_written_and_the_message_says_what_to_put(described):
    project = current()
    path = described.folder / presentation.DESCRIPTOR
    path.write_text(path.read_text(encoding="utf-8").replace(presentation.END, ""), encoding="utf-8")
    with pytest.raises(presentation.PresentationError) as error:
        presentation.sync(project)
    assert presentation.BEGIN in str(error.value) and "product.odps.yaml" in str(error.value)
    assert not (described.folder / "contracts").exists()
    assert not validation._presentation_tables(project)[0].ok


def test_a_repository_with_no_presentation_spreadsheet_has_no_finding(minimal_project):
    assert validation._presentation_tables(current()) == [] and presentation.sync(current()) == []


def test_the_catalog_says_the_contract_is_the_logical_table(described):
    project = current()
    presentation.sync(project)
    notes = Catalog(project).notes("tables.sales_by_region")
    assert any(n.startswith('presentation table: in the published spreadsheet it is the tab "Table 1"') for n in notes)
    assert presentation.note({"customProperties": [{"property": "layer", "value": "gold"}]}) is None


def test_a_table_may_name_the_several_tabs_it_is_spread_over(described):
    project = current()
    _tables(described, lambda spec: spec["tables"][0].update(tab=["Region {yyyy}", "Total {yyyy}"]))
    assert not list(validation._validator("tables").iter_errors(yaml.safe_load(
        (described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))))  # fmt: skip
    presentation.sync(project)
    _, contract = contracts.all_(project)["sales-by-region"]
    assert not list(validation._validator("odcs").iter_errors(contract))
    assert contract["name"] == "Sales — Sales by region (Region {yyyy}, Total {yyyy})"
    assert contract["description"]["usage"].startswith('Tab "Region {yyyy}, Total {yyyy}" of the spreadsheet')
    assert presentation.of(contract)["tab"] == ["Region {yyyy}", "Total {yyyy}"]
    assert 'the tabs "Region {yyyy}, Total {yyyy}"' in presentation.note(contract)
    _tables(described, lambda spec: spec["tables"][0].update(tab=[]))  # a table is in at least one tab
    assert list(validation._validator("tables").iter_errors(yaml.safe_load(
        (described.folder / presentation.RELATIVE_PATH).read_text(encoding="utf-8"))))  # fmt: skip


def test_sync_moves_a_generated_contract_out_of_the_former_flat_folder(described):
    """Before 0.14 the contracts of a presentation spreadsheet were written in contracts/; now in
    contracts/files/. A sync after the upgrade writes the new ones and removes the old."""
    project = current()
    presentation.sync(project)
    new = next((described.folder / "contracts/files").glob("*.odcs.yaml"))
    old = described.folder / "contracts" / new.name
    old.write_text(new.read_text(encoding="utf-8"), encoding="utf-8")
    assert old in presentation.outdated(project)
    presentation.sync(project)
    assert not old.exists() and new.exists()
