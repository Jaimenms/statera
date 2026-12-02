"""Published files: a table made outside the process is files in a channel, fetched and opened."""

import functools
import gzip
import http.server
import textwrap
import threading
import warnings
import zipfile

import pandas as pd
import pytest
import yaml

from statera import contracts, coverage, headers, validation
from statera.consume import catalog, files
from statera.project import current

DESCRIPTOR = """
    apiVersion: v1.0.0
    kind: DataProduct
    id: flows
    name: Flows
    status: active
    customProperties:
      - {property: urn, value: org.example.flows}
      - {property: frequency, value: monthly}
      - property: distributions
        value:
          - id: microdata
            title: Microdata
            format: delimited text, archived
            url: published/
            updated: monthly
            channel: file-share
            access: open
            files: "published/{yyyy}/flows_{yyyy}{mm}.{*}"
            coverage: {start: "2020-01"}
            ports: [flows]
          - id: late
            title: Late declarations
            format: csv
            url: published/
            updated: monthly
            channel: file-share
            access: open
            files: "published/{yyyy}/late_{yyyy}{mm}.csv"
            coverage: {start: "2021-01"}
            ports: [flows]
          - id: tables
            title: Tables of the release
            format: xlsx
            url: published/
            updated: monthly
            channel: file-share
            access: open
            files: "published/{yyyy}/tables_{yyyy}{mm}.xlsx"
            coverage: {start: "2021-01"}
            ports: [by-region]
          - id: release
            title: Everything of the release
            format: pdf, ods, parquet
            url: published/release/
            updated: monthly
            channel: file-share
            access: open
            files: "published/release/{yyyy}/{month}/{*}"
            coverage: {start: "2021-01"}
          - id: whole
            title: The whole series in one file
            format: csv
            url: published/whole.csv
            updated: monthly
            channel: portal
            access: open
            ports: [totals]
          - id: page
            title: The page of the release
            format: html
            url: https://example.org/flows
            updated: monthly
            channel: portal
            access: open
            ports: [nowhere]
    outputPorts:
      - {name: flows, version: 1.0.0, contractId: gold-flows}
      - {name: by-region, version: 1.0.0, contractId: gold-flows-by-region}
      - {name: totals, version: 1.0.0, contractId: gold-flows-totals}
      - {name: nowhere, version: 1.0.0, contractId: gold-flows-nowhere}
"""

FLOWS = """
    apiVersion: v3.1.0
    kind: DataContract
    id: gold-flows
    name: Flows (microdata)
    version: 1.0.0
    status: active
    description: {purpose: Every flow declared.}
    customProperties:
      - {property: layer, value: gold}
      - {property: externalProduction, value: Made by the producer.}
      - {property: classification, value: {sharing: broad, nature: deidentified, secrecy: none}}
      - property: layouts
        value:
          - from: "2020-01"
            to: "2020-12"
            format: text in a zip
            encoding: latin-1
            compression: zip
            innerPath: "*.txt"
            dialect: {delimiter: ";", lineTerminator: "\\r\\n", quoteChar: '"', header: true}
            decimalChar: ","
            groupChar: "."
            missingValues: ["{ñ class}"]
          - from: "2021-01"
            format: csv
            encoding: utf-8
            dialect: {delimiter: ","}
    schema:
      - name: flows
        physicalName: microdata.flows
        properties:
          - name: period
            logicalType: string
            customProperties:
              - {property: periods, value: [{from: "2020-01", to: "2020-12", name: PERIODO}, {from: "2021-01"}]}
          - name: region
            logicalType: string
            customProperties:
              - {property: periods, value: [{from: "2020-01", to: "2020-12", name: Região}, {from: "2021-01"}]}
          - name: amount
            logicalType: number
            customProperties:
              - {property: periods, value: [{from: "2020-01", to: "2020-12", name: VALOR}, {from: "2021-01"}]}
          - name: people
            logicalType: integer
            customProperties:
              - {property: periods, value: [{from: "2020-01", to: "2020-12", name: QTD}, {from: "2021-01"}]}
          - name: since
            logicalType: date
            customProperties:
              - {property: periods, value: [{from: "2021-01"}]}
"""

BY_REGION = """
    apiVersion: v3.1.0
    kind: DataContract
    id: gold-flows-by-region
    name: Flows by region
    version: 1.0.0
    status: active
    description: {purpose: Flows by region.}
    customProperties:
      - {property: layer, value: gold}
      - {property: manualProduction, value: A tab of a hand-built spreadsheet.}
      - {property: classification, value: {sharing: broad, nature: aggregated, secrecy: none}}
      - {property: presentation, value: {tab: Table 1, shape: one column per month}}
    schema:
      - name: flows_by_region
        physicalName: tables.flows_by_region
        properties:
          - {name: period, logicalType: string}
          - {name: region, logicalType: string}
          - {name: amount, logicalType: number}
"""

TOTALS = """
    apiVersion: v3.1.0
    kind: DataContract
    id: gold-flows-totals
    name: Totals
    version: 1.0.0
    status: active
    description: {purpose: The total of each month.}
    customProperties:
      - {property: layer, value: gold}
      - {property: externalProduction, value: Made by the producer.}
      - {property: classification, value: {sharing: broad, nature: aggregated, secrecy: none}}
    schema:
      - name: flows_totals
        physicalName: tables.flows_totals
        properties:
          - {name: period, logicalType: string}
          - {name: total, logicalType: integer}
"""

NOWHERE = TOTALS.replace("gold-flows-totals", "gold-flows-nowhere").replace("flows_totals", "flows_nowhere")


@pytest.fixture
def published(minimal_project, tmp_path, monkeypatch):
    """A product whose tables are files: archives of two eras, a workbook, a release folder, one whole file."""
    monkeypatch.setenv(files.CACHE_ENV, str(tmp_path / "cache"))
    project = current()
    root = project.root
    written = {
        "products/flows/product.odps.yaml": DESCRIPTOR,
        "products/flows/contracts/flows.odcs.yaml": FLOWS,
        "products/flows/contracts/flows_by_region.odcs.yaml": BY_REGION,
        "products/flows/contracts/flows_totals.odcs.yaml": TOTALS,
        "products/flows/contracts/flows_nowhere.odcs.yaml": NOWHERE,
    }
    for relative, text in written.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    channel = root / "published"
    (channel / "2020").mkdir(parents=True)
    (channel / "2021").mkdir()
    old = 'PERIODO;Região;VALOR;QTD\r\n202001;   Norte;1.234,50;  0010\r\n202001;{ñ class};0,75;{ñ class}\r\n202001;"Sul; Leste";;3\r\n'
    with zipfile.ZipFile(channel / "2020" / "flows_202001.zip", "w") as archive:
        archive.writestr("FLOWS_202001.txt", old.encode("latin-1"))
        archive.writestr("layout.pdf", b"%PDF-1.4 not a table")
    with gzip.open(channel / "2020" / "flows_202002.txt.gz", "wb") as out:
        out.write(old.replace("202001", "202002").encode("latin-1"))
    new = "period,region,amount,people,since,extra\n2021-01,North,10.5,7,31/01/2021,x\n2021-01,South,2,1,2021-01-15,y\n"
    (channel / "2021" / "flows_202101.csv").write_text(new, encoding="utf-8")
    (channel / "2021" / "flows_202102.csv").write_text(new.replace("2021-01", "2021-02"), encoding="utf-8")
    (channel / "2021" / "late_202101.csv").write_text(new.replace("North", "Late"), encoding="utf-8")
    with pd.ExcelWriter(channel / "2021" / "tables_202101.xlsx") as book:
        pd.DataFrame([["Flows by region", None], ["Region", "Jan"], ["North", 10.5]]).to_excel(
            book, sheet_name="Table 1", header=False, index=False
        )
        pd.DataFrame([["A note"]]).to_excel(book, sheet_name="Notes", header=False, index=False)
    release = channel / "release" / "2021" / "january"
    release.mkdir(parents=True)
    (release / "report.pdf").write_bytes(b"%PDF-1.4 the release")
    pd.DataFrame({"region": ["North"], "amount": [10.5]}).to_excel(release / "tables.ods", index=False, engine="odf")
    pd.DataFrame({"region": ["North", "South"], "amount": [10.5, 2.0]}).to_parquet(release / "flows.parquet")
    (channel / "whole.csv").write_text("period\ttotal\n2021-01\t8\n2021-02\t9\n", encoding="utf-8")
    from statera import project as projects

    return projects.current()


def _flows(cat, **options):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cat.table("microdata.flows", **options)


# --- what the channel holds ---------------------------------------------------------------------------


def test_the_files_of_a_table_are_listed_without_fetching_any(published):
    cat = catalog.open()
    listed = cat.files("microdata.flows")
    assert list(listed.columns) == ["product", "distribution", "period", "file", "bytes", "modified", "url"]
    assert listed[["distribution", "period", "file"]].values.tolist() == [
        ["microdata", "2020-01", "flows_202001.zip"],
        ["microdata", "2020-02", "flows_202002.txt.gz"],
        ["microdata", "2021-01", "flows_202101.csv"],
        ["late", "2021-01", "late_202101.csv"],
        ["microdata", "2021-02", "flows_202102.csv"],
    ] or sorted(listed["file"]) == sorted(
        ["flows_202001.zip", "flows_202002.txt.gz", "flows_202101.csv", "flows_202102.csv", "late_202101.csv"]
    )
    assert (listed["bytes"] > 0).all() and not (files.cache_root()).exists()
    assert cat.files("microdata.flows", period="2020-02")["file"].tolist() == ["flows_202002.txt.gz"]
    assert sorted(cat.files("microdata.flows", period="2020")["period"]) == ["2020-01", "2020-02"]  # a year: its months
    assert sorted(cat.files("microdata.flows", periods=("2020-02", "2021-01"))["period"]) == [
        "2020-02", "2021-01", "2021-01",
    ]  # fmt: skip
    assert cat.files("microdata.flows", period="2021-01", file="late*")["distribution"].tolist() == ["late"]
    assert cat.files("microdata.flows", period="2019-05").empty  # nothing published: an empty listing, not an error


def test_a_pattern_bound_to_a_period_walks_only_its_folders():
    pattern = coverage.Pattern("ftp://host/data/{yyyy}/{yyyy}{mm}/FILE{yyyy}{mm}.7z")
    one = pattern.bound(["2024-01"])
    assert (pattern.root(), one.root()) == ("/data", "/data/2024/202401")
    assert one.period_of("/data/2024/202401/FILE202401.7z") == "2024-01"
    year = pattern.bound(["2024"])  # a year for monthly files: the month stays free
    assert year.root() == "/data/2024" and year.segment_regexes[-1].match("FILE202411.7z")
    assert not year.segment_regexes[-1].match("FILE202311.7z")
    named = coverage.Pattern("ftp://host/{yyyy}/{month}/{*}", ["janeiro", "fevereiro", "março"] + ["x"] * 9)
    march = named.bound(["2018-03"])
    assert (
        march.root() == "/2018" and march.segment_regexes[1].match("Marco") and march.segment_regexes[1].match("março")
    )
    assert not march.segment_regexes[1].match("janeiro")


# --- the table over the files ---------------------------------------------------------------------------


def test_a_table_is_fetched_opened_and_given_the_contracts_columns(published):
    cat = catalog.open()
    t = _flows(cat, period="2020-01")
    assert list(t.columns) == ["period", "region", "amount", "people", "since"]
    assert [str(t.schema()[c]) for c in t.columns] == ["string", "string", "float64", "int64", "date"]
    rows = t.to_pandas()
    assert rows["period"].tolist() == ["202001"] * 3
    assert rows["region"].tolist()[0] == "Norte" and rows["region"].isna().tolist() == [
        False,
        True,
        False,
    ]  # trimmed; "{ñ class}" is no value
    assert rows["region"].tolist()[2] == "Sul; Leste"  # the quote character of the dialect
    assert rows["amount"].tolist()[:2] == [1234.5, 0.75] and pd.isna(
        rows["amount"][2]
    )  # "1.234,50": the layout's marks
    assert rows["people"].tolist()[0] == 10 and pd.isna(rows["people"][1]) and rows["people"].tolist()[2] == 3
    assert rows["since"].isna().all()  # the column did not exist in 2020: NULL, not missing
    assert (files.cache_root() / "file" / "local" / "published" / "2020" / "flows_202001.zip").exists()


def test_each_period_is_read_by_its_own_layout_and_periods_are_put_together(published):
    cat = catalog.open()
    with pytest.warns(
        catalog.ContractWarning, match=r"columns the contract does not describe for 2021-01: \['extra'\]"
    ):
        new = cat.table("microdata.flows", period="2021-01", distribution="microdata")
    rows = new.to_pandas()
    assert rows["amount"].tolist() == [10.5, 2.0] and rows["people"].tolist() == [7, 1]
    assert [str(d)[:10] for d in rows["since"]] == ["2021-01-31", "2021-01-15"]  # two ways of writing a date
    assert list(new.columns) == ["period", "region", "amount", "people", "since", "extra"]  # kept, after the contract's

    both = _flows(cat, period=["2020-02", "2021-02"], origin=True)
    found = both.order_by("_period").to_pandas()
    assert found["_period"].tolist() == ["2020-02"] * 3 + ["2021-02"] * 2
    assert set(found["_file"]) == {"flows_202002.txt.gz/flows_202002.txt", "flows_202102.csv"}
    assert found["amount"].tolist()[:2] == [1234.5, 0.75] and found["amount"].tolist()[3:] == [10.5, 2.0]
    assert _flows(cat, periods=("2020-01", "2020-02")).count().execute() == 6
    assert _flows(cat, period="2020").count().execute() == 6


def test_of_several_distributions_the_first_declared_is_read_and_the_others_are_named(published):
    cat = catalog.open()
    with pytest.warns(
        files.DistributionChoice, match=r"read from the distribution 'microdata'.*\['late'\] also publish it"
    ):
        chosen = cat.table("microdata.flows", period="2021-01")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", catalog.ContractWarning)
        warnings.simplefilter("error", files.DistributionChoice)
        assert chosen.to_pandas()["region"].tolist() == ["North", "South"]
        cat.table("microdata.flows", period="2021-01", distribution="microdata")  # said: nothing to warn about
        cat.table("microdata.flows", period="2020-01")  # `late` starts in 2021: it does not publish 2020
    assert files.covers({"coverage": {"start": "2021-01", "end": "2021-06", "gaps": ["2021-03"]}}, None, "2021-02")
    assert not files.covers({"coverage": {"start": "2021-01", "end": "2021-06", "gaps": ["2021-03"]}}, None, "2021-03")
    assert not files.covers({"coverage": {"start": "2021-01", "end": "2021-06"}}, None, "2021-07")
    assert files.covers({"coverage": {"start": "2021-01"}}, None, "2021") and files.covers({}, None, "1999")


def test_raw_gives_the_file_as_it_is(published):
    raw = _flows(catalog.open(), period="2020-01", raw=True).to_pandas()
    assert list(raw.columns) == ["PERIODO", "Região", "VALOR", "QTD"]
    assert raw["Região"].tolist() == ["   Norte", "{ñ class}", "Sul; Leste"] and raw["VALOR"].tolist()[0] == "1.234,50"


def test_what_cannot_be_read_says_why(published):
    cat = catalog.open()
    with pytest.raises(files.FilesError, match="one period at a time.*say which"):
        cat.table("microdata.flows")
    assert _flows(cat, period="2021-01", distribution="late").to_pandas()["region"].tolist() == ["Late", "South"]
    with pytest.raises(files.FilesError, match=r"no file for \['2019-05'\]"):
        cat.table("microdata.flows", period="2019-05")
    with pytest.raises(files.NotPublishedAsFiles, match="distribution 'tables' does not carry it"):
        cat.table("microdata.flows", period="2021-01", distribution="tables")
    with pytest.raises(files.NotPublishedAsFiles, match=r"\['page'\]\) do not say where their files are"):
        cat.table("tables.flows_nowhere")
    with pytest.raises(files.FilesError, match="it has periods, not cut-off dates"):
        cat.table("microdata.flows", cut_date="2021-02-20", period="2021-01")
    with pytest.raises(files.FilesError, match="is produced by the process: it is read from the engine"):
        cat.table("bronze.records", period="2021-01")
    with pytest.raises(coverage.CoverageError):
        cat.table("microdata.flows", period="january")


def test_the_limit_refuses_to_fetch_more_than_it_was_told(published):
    cat = catalog.open()
    with pytest.raises(files.TooLarge, match=r"flows_202001.zip.*\n.*Pick some with `file`"):
        cat.table("microdata.flows", period="2020-01", max_mb=0.0001)
    assert not (files.cache_root()).exists()
    _flows(cat, period="2020-01", max_mb=None)
    _flows(cat, period="2020-01", max_mb=0.0001)  # already here: nothing to fetch


def test_the_cache_keeps_one_copy_and_fetches_again_when_the_channel_changes(published):
    cat = catalog.open()
    (one,) = cat.published("microdata.flows", period="2021-02")
    path = one.fetch()
    first = path.stat().st_mtime_ns
    assert one.fetch().stat().st_mtime_ns == first  # the copy is used
    source = published.root / "published" / "2021" / "flows_202102.csv"
    source.write_text(source.read_text(encoding="utf-8") + "2021-02,West,1,1,2021-02-01,z\n", encoding="utf-8")
    (again,) = catalog.open().published("microdata.flows", period="2021-02")  # a new listing: another size
    assert again.fetch().read_text(encoding="utf-8").endswith("z\n")
    assert _flows(catalog.open(), period="2021-02", distribution="microdata").count().execute() == 3
    assert one.fetch(refresh=True).stat().st_mtime_ns != first


# --- workbooks ---------------------------------------------------------------------------


def test_a_presentation_table_is_the_tab_as_published(published):
    cat = catalog.open()
    with pytest.raises(files.FilesError, match=r"presentation table.*cat\.sheet\(name, period=…\)"):
        cat.table("tables.flows_by_region", period="2021-01")
    sheet = cat.sheet("tables.flows_by_region", period="2021-01")
    assert sheet.values.tolist()[1:] == [["Region", "Jan"], ["North", 10.5]] and sheet.iat[0, 0] == "Flows by region"
    assert cat.sheet("tables.flows_by_region", period="2021-01", tab="notes").iat[0, 0] == "A note"  # whatever the case
    assert cat.sheet("tables.flows_by_region", period="2021-01", tab=1).iat[0, 0] == "A note"
    with pytest.raises(files.FilesError, match=r"has no tab 'Table 9'.*tabs: \['Table 1', 'Notes'\]"):
        cat.sheet("tables.flows_by_region", period="2021-01", tab="Table 9")
    every = cat.sheet("tables.flows_by_region", period="2021-01", tab="*")  # a table spread over several tabs
    assert list(every) == ["Table 1", "Notes"] and every["Notes"].iat[0, 0] == "A note"
    with pytest.raises(files.FilesError, match="say which"):
        cat.sheet("tables.flows_by_region")
    path = published.root / "products/flows/contracts/flows_by_region.odcs.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("tab: Table 1", "tab: 'Table {mm}'"), encoding="utf-8")
    with pytest.raises(files.FilesError, match=r"has no tab 'Table 01'"):  # the tab is named after the period
        catalog.open().sheet("tables.flows_by_region", period="2021-01")


def test_a_table_spread_over_several_tabs_names_them_and_comes_as_one_frame_per_tab(published):
    path = published.root / "products/flows/contracts/flows_by_region.odcs.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("tab: Table 1", "tab: ['Table 1', notes, 'Table 7']"), encoding="utf-8")
    with pytest.warns(catalog.ContractWarning, match=r"has no tab \['Table 7'\]"):  # another period may have it
        tabs = catalog.open().sheet("tables.flows_by_region", period="2021-01")
    assert list(tabs) == ["Table 1", "Notes"]  # under the names the workbook has
    assert tabs["Notes"].iat[0, 0] == "A note" and tabs["Table 1"].iat[0, 0] == "Flows by region"
    assert catalog.open().sheet("tables.flows_by_region", period="2021-01", tab="notes").iat[0, 0] == "A note"
    path.write_text(text.replace("tab: Table 1", "tab: ['Table 7', 'Table 8']"), encoding="utf-8")
    with pytest.raises(files.FilesError, match=r"none of the tabs the contract names \(\['Table 7', 'Table 8'\]\)"):
        catalog.open().sheet("tables.flows_by_region", period="2021-01")


def test_any_file_of_any_distribution_is_fetched_and_opened_by_what_it_is(published):
    cat = catalog.open()
    found = {f.name: f for f in cat.published(product="flows", distribution="release", period="2021-01")}
    assert sorted(found) == ["flows.parquet", "report.pdf", "tables.ods"]
    assert found["flows.parquet"].read()["amount"].tolist() == [10.5, 2.0]
    assert list(found["tables.ods"].read()) == ["Sheet1"]  # a workbook: every tab, as published
    assert found["tables.ods"].read(sheet=0).values.tolist() == [["region", "amount"], ["North", 10.5]]
    assert found["report.pdf"].fetch().read_bytes().startswith(b"%PDF")
    with pytest.raises(files.NotTabular, match="report.pdf is not delimited text.*open it from its path"):
        found["report.pdf"].read()
    (archive,) = cat.published("microdata.flows", period="2020-01")
    assert [m.name for m in archive.members()] == ["FLOWS_202001.txt", "layout.pdf"]
    assert archive.read(rows=1).values.tolist() == [["202001", "   Norte", "1.234,50", "  0010"]]
    assert archive.read(member="*.txt")["QTD"].tolist()[2] == "3"
    everything = cat.files(product="flows")
    assert set(everything["distribution"]) == {"microdata", "late", "tables", "release", "whole"}


def test_an_r_file_is_read_when_its_reader_is_installed(published):
    pyreadr = pytest.importorskip("pyreadr")
    source = published.root / "published" / "whole.rds"
    pyreadr.write_rds(str(source), pd.DataFrame({"period": ["2021-01", "2021-02"], "total": [8, 9]}))
    _distribution(published, "whole", download="published/whole.rds", url="published/")
    cat = catalog.open()
    assert cat.published(product="flows", distribution="whole")[0].read()["total"].tolist() == [8, 9]
    assert cat.table("tables.flows_totals").to_pandas().values.tolist() == [["2021-01", 8], ["2021-02", 9]]


def test_one_file_for_the_whole_series_is_read_without_a_period(published):
    cat = catalog.open()
    t = cat.table("tables.flows_totals")
    assert t.to_pandas().values.tolist() == [
        ["2021-01", 8],
        ["2021-02", 9],
    ]  # a tab between columns: read from the file
    assert cat.files("tables.flows_totals")["period"].tolist() == [None]
    with pytest.raises(files.FilesError, match="is not published by period"):
        cat.published(product="flows", distribution="whole", period="2021-01")
    _distribution(published, "whole", download=["published/whole.csv", "published/2021/flows_202101.csv"])
    assert catalog.open().files(product="flows", distribution="whole")["file"].tolist() == [
        "whole.csv",
        "flows_202101.csv",
    ]


def test_a_file_is_told_by_what_is_inside_when_its_name_does_not_say(published, tmp_path):
    book = tmp_path / "export"  # an address that ends in export?format=xlsx names no type
    book.write_bytes((published.root / "published" / "2021" / "tables_202101.xlsx").read_bytes())
    assert (files.form(book), files.kind(book)) == (".xlsx", "workbook") and files.tabs(book) == ["Table 1", "Notes"]
    strange = tmp_path / "DATA.COMT"
    strange.write_text("a,b\n1,2\n", encoding="utf-8")
    assert files.kind(strange) == "unknown" and files.tabular(strange) and files.read(strange)["b"].tolist() == ["2"]
    workbook = b"\xd0\xcf\x11\xe0\xa1" + b"\x00" * 8 + "Workbook".encode("utf-16-le")
    thumbnails = b"\xd0\xcf\x11\xe0\xa1" + b"\x00" * 8 + "Catalog".encode("utf-16-le")  # a Thumbs.db is OLE too
    for content, form in (
        (b"7z\xbc\xaf\x27\x1c..", ".7z"),
        (b"%PDF-1.7", ".pdf"),
        (workbook, ".xls"),
        (thumbnails, ""),
    ):
        unnamed = tmp_path / "unnamed"
        unnamed.write_bytes(content)
        assert files.form(unnamed) == form
    binary = tmp_path / "image"
    binary.write_bytes(b"\x89PNG\x00\x00")
    assert not files.tabular(binary)


def test_the_encoding_is_told_by_the_first_character_that_is_not_ascii(tmp_path):
    late = tmp_path / "late.txt"  # the accent comes long after the beginning
    late.write_bytes(b"code;name\r\n" + b"1;plain\r\n" * 20000 + "2;São Paulo\r\n".encode("latin-1"))
    assert files.sniff(late).encoding == "latin-1" and files.read(late)["name"].tolist()[-1] == "São Paulo"
    late.write_bytes(b"code;name\r\n" + b"1;plain\r\n" * 20000 + "2;São Paulo\r\n".encode())
    assert files.sniff(late).encoding == "utf-8" and files.read(late)["name"].tolist()[-1] == "São Paulo"
    late.write_bytes(b"code;name\r\n1;plain\r\n")
    assert files.encoding_of(late) == "utf-8"  # nothing but ASCII: the same in both


def test_the_cache_says_its_size_and_frees_what_was_taken_out_of_archives(published):
    cat = catalog.open()
    _flows(cat, period="2020-01")
    (archive,) = cat.published("microdata.flows", period="2020-01")
    full = files.cache_size()
    assert full > archive.cached.stat().st_size
    assert files.clear_cache(extracted_only=True) == full - archive.cached.stat().st_size
    assert archive.cached.exists() and not archive.cached.with_name(archive.cached.name + ".d").exists()
    assert _flows(catalog.open(), period="2020-01").count().execute() == 3  # taken out again, nothing fetched
    assert files.clear_cache() > 0 and files.cache_size() == 0


# --- archives ---------------------------------------------------------------------------


def test_archives_are_taken_out_once_and_never_outside_their_folder(published, tmp_path):
    cat = catalog.open()
    (archive,) = cat.published("microdata.flows", period="2020-01")
    first = archive.members()[0]
    stamp = first.stat().st_mtime_ns
    assert archive.members()[0].stat().st_mtime_ns == stamp
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as made:
        made.writestr("../outside.txt", "x")
    with pytest.raises(files.FilesError, match="outside its own folder"):
        files.extract(evil)
    assert not (tmp_path / "outside.txt").exists()
    broken = tmp_path / "broken.7z"
    broken.write_bytes(b"7z\xbc\xaf\x27\x1c not really")
    with pytest.raises(files.FilesError, match="broken.7z"):
        files.extract(broken)


def _seven_zip_archive(folder, name="flows_202003.7z"):
    py7zr = pytest.importorskip("py7zr")
    inner = folder / "FLOWS_202003.txt"
    inner.write_bytes("PERIODO;Região;VALOR;QTD\r\n202003;Norte;2,5;4\r\n".encode("latin-1"))
    with py7zr.SevenZipFile(folder / name, "w") as archive:
        archive.write(inner, inner.name)
    inner.unlink()
    return folder / name


def test_a_7z_archive_is_opened_with_the_program_or_with_py7zr(published, monkeypatch):
    _seven_zip_archive(published.root / "published" / "2020")
    if files.seven_zip():
        assert _flows(catalog.open(), period="2020-03").to_pandas()["amount"].tolist() == [2.5]
    monkeypatch.setattr(files, "seven_zip", lambda: None)  # no program on the PATH: the package opens it
    monkeypatch.setenv(files.CACHE_ENV, str(published.root / "another-cache"))
    assert _flows(catalog.open(), period="2020-03").to_pandas()["people"].tolist() == [4]


def test_without_a_way_to_open_7z_the_message_says_what_to_install(published, monkeypatch):
    archive = _seven_zip_archive(published.root / "published" / "2020")
    monkeypatch.setattr(files, "seven_zip", lambda: None)
    import builtins

    real = builtins.__import__

    def no_py7zr(name, *args, **kwargs):
        if name == "py7zr":
            raise ImportError(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_py7zr)
    with pytest.raises(files.FilesError, match=r"needs the `7z` program on the PATH.*or the\s+py7zr package"):
        files.extract(archive)


# --- channels ---------------------------------------------------------------------------


@pytest.fixture
def served(published):
    """The same files behind an HTTP address, as a portal would serve them."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(published.root / "published"))
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _distribution(project, name, **changes):
    path = project.root / "products/flows/product.odps.yaml"
    descriptor = yaml.safe_load(path.read_text(encoding="utf-8"))
    declared = next(p for p in descriptor["customProperties"] if p["property"] == "distributions")["value"]
    found = next(d for d in declared if d["id"] == name)
    for key, value in changes.items():
        if value is None:
            found.pop(key, None)
        else:
            found[key] = value
    declared[:] = [d for d in declared if d["id"] != "late" or name == "late"]
    path.write_text(yaml.safe_dump(descriptor, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_an_http_channel_is_asked_for_the_period_and_fetched(published, served):
    _distribution(published, "microdata", files=f"{served}/{{yyyy}}/flows_{{yyyy}}{{mm}}.csv", channel="portal")
    cat = catalog.open()
    assert cat.files("microdata.flows", period="2021-01")["url"].tolist() == [f"{served}/2021/flows_202101.csv"]
    assert _flows(cat, period="2021-01").to_pandas()["region"].tolist() == ["North", "South"]
    assert cat.files("microdata.flows", period="2019-01").empty  # the address answers 404: not published
    with pytest.raises(files.FilesError, match="one file per month.*ask for periods of that kind"):
        cat.files("microdata.flows", period="2021")
    _distribution(published, "microdata", files=f"{served}/{{yyyy}}/flows_{{yyyy}}{{mm}}.{{*}}")
    with pytest.raises(files.FilesError, match="cannot be listed"):
        catalog.open().files("microdata.flows", period="2021-01")


def test_a_lister_names_the_files_of_a_channel_that_cannot_be_listed(published, served):
    """A shared drive has no addresses by name: its lister gives each file the name the pattern describes
    and, apart, the address it is fetched from."""
    (published.root / "listers").mkdir()
    (published.root / "listers" / "drive.py").write_text(
        textwrap.dedent(f"""
        def listing(distribution, project):
            return [
                {{"url": "https://drive.example/folders/abc/2021/flows_202101.csv",
                  "download": "{served}/2021/flows_202101.csv?id=42"}},
                {{"url": "https://drive.example/folders/abc/notes.txt"}},
            ]
        """),
        encoding="utf-8",
    )
    toml = published.root / "statera.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8") + '\n[observation.listers]\ndrive = "listers/drive.py:listing"\n',
        encoding="utf-8",
    )
    _distribution(
        published, "microdata", lister="drive", files="https://drive.example/folders/abc/{yyyy}/flows_{yyyy}{mm}.csv"
    )
    from statera import project as projects

    projects.current.cache_clear() if hasattr(projects.current, "cache_clear") else None
    cat = catalog.open(projects.Project(published.root))
    (one,) = cat.published("microdata.flows", period="2021-01")
    assert one.url.endswith("/2021/flows_202101.csv") and one.address.endswith("?id=42")
    assert _flows(cat, period="2021-01").count().execute() == 2
    assert one.cached.name == "flows_202101.csv"  # kept under the name it is known by


def test_a_reader_fetches_from_a_channel_statera_does_not_know(published):
    (published.root / "readers.py").write_text(
        "def read(url, project):\n    return b'period,total\\n2021-03,5\\n'\n", encoding="utf-8"
    )
    toml = published.root / "statera.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8") + '\n[consumption.readers]\nvault = "readers.py:read"\n', encoding="utf-8"
    )
    _distribution(published, "whole", download="vault://bucket/whole.csv")
    from statera import project as projects

    cat = catalog.open(projects.Project(published.root))
    assert cat.table("tables.flows_totals").to_pandas().values.tolist() == [["2021-03", 5]]
    _distribution(published, "whole", download="unknown://bucket/whole.csv")
    with pytest.raises(files.FilesError, match="declare a reader for 'unknown'"):
        catalog.open(projects.Project(published.root)).table("tables.flows_totals", refresh=True)


def test_a_failed_fetch_leaves_nothing_behind_and_the_network_is_tried_again(published, tmp_path, monkeypatch, served):
    import time

    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    target = tmp_path / "cache" / "x.csv"
    asked = []
    real = files._download

    def flaky(address, destination, project=None):
        asked.append(address)
        if len(asked) < 3:
            try:
                raise TimeoutError("timed out")
            except TimeoutError as error:
                raise files.FilesError(f"{address} could not be fetched: {error}") from error
        return real(address, destination, project)

    monkeypatch.setattr(files, "_download", flaky)
    assert files.download(f"{served}/whole.csv", target, published).read_text(encoding="utf-8").startswith("period")
    assert len(asked) == 3  # two failures of the network, then the file
    monkeypatch.setattr(files, "_download", real)
    asked.clear()
    with pytest.raises(files.FilesError, match="could not be fetched"):  # the server answers 404: not tried again
        files.download(f"{served}/none.csv", tmp_path / "cache" / "none.csv", published)
    assert not (tmp_path / "cache" / "none.csv").exists() and not list(target.parent.glob("*.part"))


def test_a_pattern_whose_folder_is_missing_for_the_period_does_not_hide_the_others(published, monkeypatch):
    """A distribution with two patterns (the folder was renamed along the years): for one period, only one
    of them is there."""
    import ftplib

    listed = []

    def list_ftp(pattern, timeout=60):
        listed.append(pattern.root())
        if "old name" in pattern.text:
            raise ftplib.error_perm("550 The system cannot find the path specified.")
        return [coverage.Entry("ftp://host/data/2021/january/new name/report.xls", 10)]

    monkeypatch.setattr(coverage, "list_ftp", list_ftp)
    _distribution(
        published, "release",
        files=["ftp://host/data/{yyyy}/{month}/old name/{*}", "ftp://host/data/{yyyy}/{month}/new name/{*}"],
    )  # fmt: skip
    found = catalog.open().published(product="flows", distribution="release", period="2021-01")
    assert [f.name for f in found] == ["report.xls"] and listed == [
        "/data/2021/january/old name",
        "/data/2021/january/new name",
    ]
    with pytest.raises(files.FilesError, match="the channel refused the declared files"):  # the whole channel: said
        catalog.open().published(product="flows", distribution="release")


# --- how a period's file is read: declared in the layout, checked against the file ----------------------


def test_the_layout_says_how_each_periods_file_is_read(published):
    _, contract = contracts.all_(published)["gold-flows"]
    assert contracts.reading_at(contract, "2020-06") == {
        "encoding": "latin-1", "compression": "zip", "innerPath": "*.txt", "decimalChar": ",", "groupChar": ".",
        "dialect": {"delimiter": ";", "lineTerminator": "\r\n", "quoteChar": '"', "header": True},
        "missingValues": ["{ñ class}"],
    }  # fmt: skip
    assert contracts.reading_at(contract, "2023-01") == {"encoding": "utf-8", "dialect": {"delimiter": ","}}
    assert (
        contracts.reading_at(contract, "2019-12") == {} and contracts.reading_at(contract, None)["encoding"] == "utf-8"
    )
    assert contracts.reading_text(contracts.reading_at(contract, "2020-06")) == (
        'delimited by ";" · latin-1 · lines end in CRLF · quoted with " · decimal mark "," · thousands mark "." · '
        'no value: "{ñ class}" · inside a zip (the file inside: *.txt)'
    )
    assert contracts.period_problems(contract) == []
    assert contracts.headers_at(contract, "2020-06")[1:3] == [
        ("region", "Região", "string", None),
        ("amount", "VALOR", "number", None),
    ]
    assert contracts.headers_at(contract, "2020-06")[4] == ("since", None, "date", None)


@pytest.mark.parametrize(
    "span, problem",
    [
        ({"encoding": "klingon"}, "encoding 'klingon' is not one Python knows"),
        ({"compression": "arj"}, "compression 'arj' should be one of"),
        ({"dialect": ";"}, "dialect should be a mapping"),
        ({"dialect": {"delimiter": ";;"}}, "dialect.delimiter should be one character"),
        ({"dialect": {"lineTerminator": "CRLF"}}, "dialect.lineTerminator should be"),
        ({"dialect": {"header": "yes"}}, "dialect.header should be true or false"),
        ({"dialect": {"separator": ";"}}, "dialect: unknown field 'separator'"),
        ({"decimalChar": ",", "groupChar": ","}, "decimalChar and groupChar are the same character"),
        ({"missingValues": "-"}, "missingValues should be a list of texts"),
    ],
)
def test_a_layout_that_cannot_be_followed_is_refused(span, problem):
    assert any(problem in found for found in contracts.reading_problems(span, "layouts from 2020"))


def test_validation_holds_the_declared_reading_to_the_file_read(published):
    _, contract = contracts.all_(published)["gold-flows"]
    era = {"from": "2020-01", "to": "2020-12", "separator": ";", "encoding": "latin-1", "line_terminator": "\r\n"}
    assert headers.reading_problems(contract, era) == []
    said = headers.reading_problems(contract, era | {"separator": ",", "line_terminator": "\n", "encoding": "utf-16"})
    assert len(said) == 3 and "declares dialect.delimiter ';', and the file read has ','" in said[0]
    assert headers.reading_problems(contract, era | {"encoding": "utf-8"}) == []  # plain ASCII reads as UTF-8
    assert headers.reading_problems(contract, {"from": "2019-01", "separator": "|"}) == []  # nothing declared then
    path = published.root / "products/flows/contracts/flows.odcs.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace('delimiter: ";"', 'delimiter: ";;"'), encoding="utf-8")
    failed = [f.message for f in validation.check_profile(published) if not f.ok]
    assert any("layouts from 2020-01: dialect.delimiter should be one character" in m for m in failed)


def test_validation_holds_the_declared_types_to_the_first_row_read(published):
    """A column declared integer whose file has decimals would be all NULL when read as the table: the
    first row kept with the headers says so without fetching anything."""
    _, contract = contracts.all_(published)["gold-flows"]
    era = {"from": "2020-01", "to": "2020-12", "separator": ";", "columns": ["PERIODO", "Região", "VALOR", "QTD"]}
    assert headers.sample_problems(contract, era | {"sample": "202001;Norte;1.234,50;0010"}) == []
    assert headers.sample_problems(contract, era | {"sample": "202001;Norte;;{ñ class}"}) == []  # no value
    (said,) = headers.sample_problems(contract, era | {"sample": "202001;Norte;abc;12"})
    assert "the column 'amount' of gold-flows is declared number" in said and "'abc'" in said
    (said,) = headers.sample_problems(contract, era | {"sample": "202001;Norte;1,5;0000012,50"})
    assert "the column 'people' of gold-flows is declared integer" in said and "'0000012,50'" in said
    assert headers.sample_problems(contract, era | {"sample": "202001;Norte;1,5"}) == []  # not the header's width
    assert headers.sample_problems(contract, era) == []  # no sample kept


def test_the_evidence_of_a_header_records_how_the_lines_end(published):
    start = headers.read_start(published.root / "published" / "2021" / "flows_202101.csv")
    assert start["line_terminator"] == "\n" and start["encoding"] == "utf-8"
    unit = published.product("flows")
    _, eras, _ = headers.harvest(
        published, unit, "flows", ["published/{yyyy}/flows_{yyyy}{mm}.{*}"], report=lambda _: None
    )
    assert [(e["from"], e["to"], e["separator"], e["line_terminator"]) for e in eras] == [
        ("2020-01", "2020-02", ";", "\r\n"), ("2021-01", "2021-02", ",", "\n"),
    ]  # fmt: skip
    kept = headers.read(unit.folder / "headers/flows.yaml")
    assert kept["eras"][0]["line_terminator"] == "\r\n"  # survives the YAML


def test_a_header_the_file_repeats_goes_to_the_columns_in_order_or_by_position(tmp_path):
    """A producer may call two columns the same (a code and its name, both "Kind"): the contract's columns
    that answer to that header take its occurrences in order, unless one declares its position."""
    import duckdb

    source = tmp_path / "repeated.csv"
    source.write_text("Kind;Kind;Amount\n7;Factory;1,5\n", encoding="utf-8")
    con = duckdb.connect()
    sql = files.source_sql(source, con)
    written = files.header_of(source)
    assert written == ("Kind", "Kind", "Amount")
    in_order = [
        ("kind_code", "Kind", "integer", None),
        ("kind_name", "Kind", "string", None),
        ("amount", "Amount", "number", None),
    ]
    query, strangers = files.select_sql(sql, in_order, con, written=written)
    assert con.execute(query).fetchall() == [(7, "Factory", 1.5)] and strangers == []
    by_position = [("kind_name", "Kind", "string", 2), ("kind_code", "Kind", "integer", 1)]
    query, strangers = files.select_sql(sql, by_position, con, written=written)
    assert con.execute(query).fetchall() == [("Factory", 7, "1,5")] and strangers == ["Amount"]
    one = [("kind_code", "Kind", "integer", None)]  # the contract knows one of the two: the other is a stranger
    assert files.select_sql(sql, one, con, written=written)[1] == ["Kind_1", "Amount"]


def test_a_file_with_no_header_row_takes_the_contracts_names(published):
    source = published.root / "published" / "2021" / "flows_202103.csv"
    source.write_text("2021-03,North,1.5,2,01/03/2021\n", encoding="utf-8")
    path = published.root / "products/flows/contracts/flows.odcs.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'dialect: {delimiter: ","}', 'dialect: {delimiter: ",", header: false}'
        ),
        encoding="utf-8",
    )
    rows = _flows(catalog.open(), period="2021-03").to_pandas()
    assert rows.values.tolist()[0][:4] == ["2021-03", "North", 1.5, 2] and str(rows["since"][0])[:10] == "2021-03-01"


# --- the catalog says how each table is read ---------------------------------------------------------------------------


def test_the_catalog_says_where_each_table_is_read_from(published):
    cat = catalog.open()
    assert cat.reading("bronze.records") == {
        "mode": "engine",
        "distributions": [],
        "call": 'cat.table("bronze.records")',
        "note": "",
    }
    flows = cat.reading("microdata.flows")
    assert (flows["mode"], flows["distributions"]) == ("files", ["microdata", "late"])
    assert flows["call"] == 'cat.table("microdata.flows", period="2020-01")'
    assert cat.reading("tables.flows_by_region")["call"] == 'cat.sheet("tables.flows_by_region", period="2021-01")'
    assert cat.reading("tables.flows_totals")["call"] == 'cat.table("tables.flows_totals")'
    nowhere = cat.reading("tables.flows_nowhere")
    assert nowhere["mode"] == "nowhere" and "do not say where their files are" in nowhere["note"]
    assert any(n.startswith("read from published files, not from an engine") for n in cat.notes("microdata.flows"))
    described = str(cat.describe("microdata.flows"))
    assert 'read with: cat.table("microdata.flows", period="2020-01")' in described
    assert 'file 2020-01 to 2020-12: delimited by ";" · latin-1 · lines end in CRLF' in described
    assert "file since 2021-01: delimited by" in described


def test_the_page_and_the_document_show_how_to_read_it(published):
    from statera import documentation
    from statera.page import _tables

    cat = catalog.open()
    shown = {t["name"]: t for t in _tables(published, cat)}
    assert shown["microdata.flows"]["reading"]["mode"] == "files"
    assert shown["microdata.flows"]["layouts"][0]["read"].startswith('delimited by ";" · latin-1')
    assert shown["tables.flows_by_region"]["reading"]["call"].startswith("cat.sheet(")
    path, contract = contracts.all_(published)["gold-flows"]
    text = "\n".join(documentation._section_contract(published, "gold-flows", path, contract))
    assert '- **Read with:** `cat.table("microdata.flows", period="2020-01")`' in text
    assert 'Read as: delimited by ";" · latin-1 · lines end in CRLF' in text
