"""The catalog in DCAT 3 (JSON-LD): what is public, in the words a data portal harvests (specification 04)."""

import json
import textwrap

import yaml

from statera import dcat
from statera.project import current

FREQUENCY = "http://publications.europa.eu/resource/authority/frequency/"
ACCESS = "http://publications.europa.eu/resource/authority/access-right/"

CONTRACT = """
    apiVersion: v3.1.0
    kind: DataContract
    id: {id}
    name: {id}
    version: 1.0.0
    status: active
    customProperties:
      - {{property: layer, value: gold}}
      - property: classification
        value: {{sharing: {sharing}, nature: aggregated, secrecy: none}}
    schema:
      - name: {table}
        physicalName: gold.{table}
        properties:
          - {{name: id, logicalType: string}}
"""

SERIES = """
    series: sample
    title: Sample
    product: sample
    frequency: monthly
    start: "2026-01"
    page: https://example.org/sample
    files_url: "https://data.example.org/{product}/{period}"
    license: {name: CC-BY-4.0, path: "https://creativecommons.org/licenses/by/4.0/", title: CC BY 4.0}
    files_per_edition: {tables: "{port}.csv", spreadsheet: "sample-{period}.xlsx", summary: summary.md, metadata: [datapackage.json]}
    main_resource: totals
    edition_registry: {edition: "sample/{period}.datapackage.json", index: sample/editions.csv}
"""

PACKAGE = {
    "name": "sample-2026-01",
    "title": "Sample — January 2026",
    "version": "1.1.0",
    "created": "2026-02-27T10:00:00+00:00",
    "resources": [
        {"name": "totals", "path": "totals.csv", "format": "csv", "mediatype": "text/csv", "bytes": 816,
         "hash": "sha256:551b0f", "x-statera": {"classification": "broad · aggregated · none"}},
        {"name": "by-firm", "path": "by-firm.csv", "format": "csv", "bytes": 10, "hash": "sha256:aa",
         "x-statera": {"classification": "restricted · aggregated · none"}},
    ],
    "x-statera": {"product": "sample", "period": "2026-01"},
}  # fmt: skip


def _write(project, relative: str, text: str) -> None:
    path = project.root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


def _descriptor(project, **changes) -> None:
    """Adds custom properties (and top-level keys, with a leading underscore) to the product `sample`."""
    path = project.root / "products/sample/product.odps.yaml"
    odps = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, value in changes.items():
        if name.startswith("_"):
            odps[name[1:]] = value
        else:
            odps["customProperties"].append({"property": name, "value": value})
    path.write_text(yaml.safe_dump(odps, allow_unicode=True), encoding="utf-8")


def _observed(project) -> None:
    """`sample` as a product published outside the process: two tables, three distributions, three visualizations."""
    _write(
        project,
        "products/sample/contracts/totals.odcs.yaml",
        CONTRACT.format(id="gold-totals", table="totals", sharing="broad"),
    )
    _write(
        project,
        "products/sample/contracts/by_firm.odcs.yaml",
        CONTRACT.format(id="gold-by-firm", table="by_firm", sharing="restricted"),
    )
    _descriptor(
        project,
        _description={"purpose": "Totals by   month."},
        _tags=["monthly"],
        _support=[{"channel": "help", "url": "mailto:stats@example.org"}],
        _outputPorts=[
            {"name": "totals", "version": "1.0.0", "contractId": "gold-totals"},
            {"name": "by-firm", "version": "1.0.0", "contractId": "gold-by-firm"},
        ],
        frequency="monthly",
        theme="labor",
        distributions=[
            {"id": "microdata", "title": "Microdata", "format": "txt in 7z", "url": "ftp://ftp.example.org/pub/", "updated": "monthly",
             "channel": "ftp", "access": "open", "ports": ["totals"], "coverage": {"start": "2020-01"}},
            {"id": "old-series", "title": "Series up to 2003", "format": "xls", "url": "ftp://ftp.example.org/old/", "updated": "closed",
             "access": "registration", "download": ["ftp://ftp.example.org/old/Brasil jan 1992 a dez 2003.xls"],
             "coverage": {"start": "1992", "end": "2003", "frequency": "annual"}},
            {"id": "firms", "title": "By firm", "format": "csv", "url": "https://example.org/firms", "updated": "monthly", "ports": ["by-firm"]},
        ],
        visualizations=[
            {"title": "Tabulator", "visualization": "application", "url": "https://example.org/t", "tool": "web",
             "reads": "current", "updated": "monthly", "access": "agreement"},
            {"title": "Dashboard", "visualization": "dashboard", "url": "https://example.org/d", "tool": "BI",
             "reads": "undeclared", "updated": "monthly"},
            {"title": "Firms panel", "visualization": "dashboard", "url": "https://example.org/f", "tool": "BI",
             "reads": "current", "updated": "monthly", "ports": ["by-firm"]},
        ],
    )  # fmt: skip


def _graph(project=None) -> dict[str, dict]:
    return {node["@id"]: node for node in dcat.build(project or current())["@graph"]}


def _references(value):
    """Every `@id` a node points to (not its own)."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "@id" and len(value) == 1:
                yield inner
            elif key != "@id":
                yield from _references(inner)
    elif isinstance(value, list):
        for item in value:
            yield from _references(item)


def test_a_public_product_is_a_dataset_and_an_internal_one_is_left_out(minimal_project):
    _observed(minimal_project)
    graph = _graph()
    catalog = graph["urn:statera:org.example"]
    assert catalog["@type"] == "dcat:Catalog" and catalog["dct:title"] == "Example organization"
    listed = {d["@id"] for d in catalog["dcat:dataset"]}
    assert listed == {"urn:statera:org.example.sample", "urn:statera:org.example.consumer"}
    assert not any("base-data" in iri for iri in graph)

    sample = graph["urn:statera:org.example.sample"]
    assert sample["@type"] == "dcat:Dataset" and sample["dct:identifier"] == "org.example.sample"
    assert sample["dct:description"] == "Totals by month."
    assert sample["dcat:keyword"] == ["monthly", "labor"]
    assert sample["dct:accrualPeriodicity"] == {"@id": FREQUENCY + "MONTHLY"}
    assert sample["dct:publisher"]["foaf:name"] == "Example organization"
    assert sample["dcat:contactPoint"] == [{"@type": "vcard:Kind", "vcard:fn": "help", "vcard:hasEmail": {"@id": "mailto:stats@example.org"}}]  # fmt: skip


def test_a_declared_distribution_reads_as_the_specification_maps_it(minimal_project):
    _observed(minimal_project)
    graph = _graph()
    sample = graph["urn:statera:org.example.sample"]
    base = "urn:statera:org.example.sample:distribution:"
    assert [d["@id"] for d in sample["dcat:distribution"]] == [base + "microdata", base + "old-series"]

    live = graph[base + "microdata"]
    assert (
        live["@type"] == "dcat:Distribution" and live["dct:title"] == "Microdata" and live["dct:format"] == "txt in 7z"
    )
    assert live["dcat:accessURL"] == {"@id": "ftp://ftp.example.org/pub/"}
    assert live["dct:accessRights"] == {"@id": ACCESS + "PUBLIC"}
    assert live["dct:temporal"] == {"@type": "dct:PeriodOfTime", "dcat:startDate": {"@value": "2020-01-01", "@type": "xsd:date"}}  # fmt: skip

    closed = graph[base + "old-series"]
    assert closed["dct:accessRights"] == {"@id": ACCESS + "RESTRICTED"}
    assert closed["dct:temporal"]["dcat:startDate"]["@value"] == "1992-01-01"
    assert closed["dct:temporal"]["dcat:endDate"]["@value"] == "2003-12-31"
    assert closed["dcat:downloadURL"] == [{"@id": "ftp://ftp.example.org/old/Brasil%20jan%201992%20a%20dez%202003.xls"}]

    # the dataset covers what its distributions cover together: from the first, with no end while one is open
    assert sample["dct:temporal"] == {"@type": "dct:PeriodOfTime", "dcat:startDate": {"@value": "1992-01-01", "@type": "xsd:date"}}  # fmt: skip


def test_what_carries_a_table_that_is_not_broad_is_left_out(minimal_project):
    _observed(minimal_project)
    text = json.dumps(dcat.build(current()))
    assert "firms" not in text and "By firm" not in text and "Firms panel" not in text


def test_an_application_is_a_data_service_and_a_dashboard_a_page(minimal_project):
    _observed(minimal_project)
    graph = _graph()
    service = graph["urn:statera:org.example.sample:service:tabulator"]
    assert service["@type"] == "dcat:DataService" and service["dct:title"] == "Tabulator"
    assert service["dcat:endpointURL"] == {"@id": "https://example.org/t"}
    assert service["dcat:servesDataset"] == [{"@id": "urn:statera:org.example.sample"}]
    assert service["dct:accessRights"] == {"@id": ACCESS + "RESTRICTED"}
    assert graph["urn:statera:org.example"]["dcat:service"] == [{"@id": service["@id"]}]
    assert graph["urn:statera:org.example.sample"]["foaf:page"] == [
        {"@id": "https://example.org/d", "@type": "foaf:Document", "dct:title": "Dashboard"}
    ]


def test_a_series_with_a_registered_edition(minimal_project):
    _write(minimal_project, "products/sample/series.yaml", SERIES)
    register = minimal_project.edition_registry / "sample"
    register.mkdir(parents=True)
    (register / "2026-01.datapackage.json").write_text(json.dumps(PACKAGE), encoding="utf-8")
    graph = _graph()

    series = graph["urn:statera:org.example.sample"]
    assert series["@type"] == "dcat:DatasetSeries"
    assert series["dcat:landingPage"] == {"@id": "https://example.org/sample"}
    assert (
        series["dct:temporal"]["dcat:startDate"]["@value"] == "2026-01-01"
        and "dcat:endDate" not in series["dct:temporal"]
    )
    edition = graph["urn:statera:org.example.sample:edition:2026-01"]
    assert series["dcat:first"] == series["dcat:last"] == {"@id": edition["@id"]}
    assert edition["@type"] == "dcat:Dataset" and edition["dcat:inSeries"] == {"@id": series["@id"]}
    assert edition["dcat:version"] == "1.1.0"
    assert edition["dct:issued"] == {"@value": "2026-02-27T10:00:00+00:00", "@type": "xsd:dateTime"}
    assert edition["dct:temporal"]["dcat:endDate"]["@value"] == "2026-01-31"
    assert edition["dct:license"] == {"@id": "https://creativecommons.org/licenses/by/4.0/"}

    # one distribution per published file, with what proves it; the table that is not broad is not listed
    assert edition["dcat:distribution"] == [{"@id": edition["@id"] + ":distribution:totals"}]
    file = graph[edition["@id"] + ":distribution:totals"]
    assert file["dcat:byteSize"] == {"@value": "816", "@type": "xsd:nonNegativeInteger"}
    assert file["spdx:checksum"]["spdx:checksumValue"]["@value"] == "551b0f"
    assert file["spdx:checksum"]["spdx:algorithm"]["@id"].endswith("checksumAlgorithm_sha256")
    assert file["dcat:mediaType"] == {"@id": "https://www.iana.org/assignments/media-types/text/csv"}
    assert file["dcat:downloadURL"] == {"@id": "https://data.example.org/sample/2026-01/totals.csv"}
    assert file["dcat:accessURL"] == {"@id": "https://example.org/sample"}


def test_a_series_that_does_not_say_where_its_files_are_gives_no_download_address(minimal_project):
    _write(
        minimal_project,
        "products/sample/series.yaml",
        SERIES.replace('    files_url: "https://data.example.org/{product}/{period}"\n', ""),
    )
    register = minimal_project.edition_registry / "sample"
    register.mkdir(parents=True)
    (register / "2026-01.datapackage.json").write_text(json.dumps(PACKAGE), encoding="utf-8")
    file = _graph()["urn:statera:org.example.sample:edition:2026-01:distribution:totals"]
    assert "dcat:downloadURL" not in file and file["dcat:accessURL"] == {"@id": "https://example.org/sample"}


def test_the_same_repository_gives_the_same_file_and_every_reference_is_there(minimal_project):
    _observed(minimal_project)
    _write(minimal_project, "products/consumer/series.yaml", SERIES.replace("sample", "consumer"))
    register = minimal_project.edition_registry / "consumer"
    register.mkdir(parents=True)
    (register / "2026-01.datapackage.json").write_text(
        json.dumps(PACKAGE).replace("sample", "consumer"), encoding="utf-8"
    )

    first = dcat.write(current())
    text = first.read_text(encoding="utf-8")
    assert first == current().docs / "catalog.jsonld"
    assert dcat.write(current()).read_text(encoding="utf-8") == text

    document = json.loads(text)
    assert set(document["@context"]) >= {"dcat", "dct"}
    graph = {node["@id"]: node for node in document["@graph"]}
    assert len(graph) == len(document["@graph"]), "an @id is repeated"
    assert all(iri.startswith("urn:statera:org.example") for iri in graph)
    for node in graph.values():
        for reference in _references(node):
            assert ":" in reference and " " not in reference, reference  # an IRI
            if reference.startswith("urn:statera:"):
                assert reference in graph, f"{node['@id']} points to {reference}, which is not in the catalog"
