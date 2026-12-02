"""Temporal coverage of what is published outside the process: the declared rule, the files pattern and
the check against the channel (`statera observe`). Nothing here writes what was observed."""

from datetime import date

import pytest
import yaml

from statera import access, coverage
from statera.project import current

MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
             "novembro", "dezembro"]  # fmt: skip


def _declare(project, name, value, product="sample"):
    """Adds a customProperty to a product's descriptor and returns the reloaded unit."""
    path = project.root / f"products/{product}/1-specify/product.odps.yaml"
    odps = yaml.safe_load(path.read_text(encoding="utf-8"))
    odps["customProperties"].append({"property": name, "value": value})
    path.write_text(yaml.safe_dump(odps, allow_unicode=True), encoding="utf-8")
    return current().product(product)


def _publish(root, *files):
    for file in files:
        path = root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 10)


# --- periods ---------------------------------------------------------------------------------------


def test_periods_between_two_months_quarters_halves_and_years():
    assert coverage.between("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert coverage.between("2025-Q4", "2026-Q1") == ["2025-Q4", "2026-Q1"]
    assert coverage.between("2024-S2", "2025-S2") == ["2024-S2", "2025-S1", "2025-S2"]
    assert coverage.between("1985", "1987") == ["1985", "1986", "1987"]
    with pytest.raises(coverage.CoverageError):
        coverage.between("2025", "2025-03")


def test_current_period_of_each_kind():
    today = date(2026, 8, 15)
    assert [coverage.current_period(k, today) for k in ("month", "quarter", "half", "year")] == [
        "2026-08", "2026-Q3", "2026-S2", "2026",
    ]  # fmt: skip


# --- the declaration: a rule, not a list ------------------------------------------------------------


def test_a_live_series_has_no_end_and_its_text_does_not_age():
    cov = coverage.of({"coverage": {"start": "2020-01", "frequency": "monthly"}})
    assert cov.live and cov.text() == "since 2020-01, monthly"
    assert cov.expected("2020-03") == ["2020-01", "2020-02", "2020-03"]


def test_a_closed_series_declares_its_end_and_its_holes():
    cov = coverage.of({"coverage": {"start": "2007-01", "end": "2007-04", "gaps": ["2007-02"]}})
    assert not cov.live and cov.text() == "2007-01 to 2007-04 (closed), monthly, except 2007-02"
    assert cov.expected("2026-12") == ["2007-01", "2007-03", "2007-04"]


def test_frequency_defaults_to_the_products(minimal_project):
    unit = _declare(minimal_project, "frequency", "annual")
    assert coverage.of({"coverage": {"start": "1985"}}, unit).frequency == "annual"


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        ({"coverage": {"frequency": "monthly"}}, "missing 'start'"),
        ({"coverage": {"start": "2020-13x"}}, "is not a period"),
        ({"coverage": {"start": "2020", "frequency": "monthly"}}, "periods by month, not by year"),
        ({"coverage": {"start": "2020-05", "end": "2020-01"}}, "is before start"),
        ({"coverage": {"start": "2020-01", "periods": ["2020-01"]}}, "unknown field 'periods'"),
        ({"coverage": {"start": "2020-01"}, "files": "ftp://h/a/FILE.7z"}, "has no year"),
        ({"coverage": {"start": "2020-01"}, "files": "ftp://h/{yyyy}/{week}.7z"}, "unknown token {week}"),
        ({"files": "ftp://h/{yyyy}.7z"}, "declared without 'coverage'"),
    ],
)
def test_declaration_problems(declared, expected):
    assert any(expected in p for p in coverage.declaration_problems(declared))


def test_a_complete_declaration_has_no_problems():
    declared = {"coverage": {"start": "2020-01", "frequency": "monthly", "note": "x"},
                "files": ["ftp://h/a/{yyyy}/{yyyy}{mm}/F{yyyy}{mm}.7z", "ftp://h/b/F_{mm}{yyyy}.7z"]}  # fmt: skip
    assert coverage.declaration_problems(declared) == []


# --- files patterns --------------------------------------------------------------------------------


def test_pattern_reads_the_period_from_folders_and_file_name():
    p = coverage.Pattern("ftp://ftp.example.org/pub/NEW DATA/{yyyy}/{yyyy}{mm}/MOV{yyyy}{mm}.7z")
    assert (p.scheme, p.host, p.root()) == ("ftp", "ftp.example.org", "/pub/NEW DATA")
    assert p.period_of("/pub/NEW DATA/2026/202610/MOV202610.7z") == "2026-10"
    assert p.period_of("/pub/new data/2026/202610/mov202610.7z") == "2026-10"  # servers differ in case
    assert p.period_of("/pub/NEW DATA/2026/202610/MOV202609.7z") is None  # the same token repeats the same text
    assert p.period_of("/pub/NEW DATA/2026/202613/MOV202613.7z") is None
    assert p.granularity == "month" and p.listable


def test_pattern_with_wildcards_two_digit_years_and_other_periods():
    by_state = coverage.Pattern("ftp://h/RAIS/{yyyy}/{??}{yyyy}.7z")
    assert by_state.period_of("/RAIS/1999/SP1999.7z") == "1999"
    assert by_state.period_of("/RAIS/1999/ESTB1999.7z") is None
    assert not by_state.listable and by_state.granularity == "year"
    assert coverage.Pattern("/data/q/{yyyy}T{q}.csv").period_of("/data/q/2025T3.csv") == "2025-Q3"
    assert coverage.Pattern("/data/s/{*}_{yyyy}_{s}.pdf").period_of("/data/s/report_2024_2.pdf") == "2024-S2"
    assert coverage.Pattern("/data/{yy}{mm}.txt").period_of("/data/9912.txt") == "1999-12"
    assert coverage.Pattern("/data/{yy}{mm}.txt").period_of("/data/2601.txt") == "2026-01"


def test_pattern_with_month_names_in_the_organizations_language():
    p = coverage.Pattern("https://portal.example.org/stats/{yyyy}/{month}/summary_{month}-de-{yyyy}.pdf", MONTHS_PT)
    assert p.period_of("/stats/2026/outubro/summary_outubro-de-2026.pdf") == "2026-10"
    assert p.period_of("/stats/2026/Março/summary_março-de-2026.pdf") == "2026-03"
    assert p.expand("2026-10") == "https://portal.example.org/stats/2026/outubro/summary_outubro-de-2026.pdf"
    # a portal writes its addresses without accents
    assert p.period_of("/stats/2026/marco/summary_marco-de-2026.pdf") == "2026-03"
    assert (
        p.expand("2026-03", plain_month=True) == "https://portal.example.org/stats/2026/marco/summary_marco-de-2026.pdf"
    )
    assert p.expand("2026-03").endswith("/março/summary_março-de-2026.pdf")


def test_http_channel_asks_for_each_period_with_head_then_get(monkeypatch):
    import urllib.error
    import urllib.request
    from urllib.parse import unquote

    published = {
        "https://portal.example.org/stats/2026/janeiro/page",
        "https://portal.example.org/stats/2026/marco/page",
    }
    asked = []

    class Answer:
        headers = {"Content-Length": "120", "Last-Modified": "Mon, 30 Nov 2026 14:28:00 GMT"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(request, timeout=None):
        url = unquote(request.full_url)
        asked.append((request.get_method(), url))
        if request.get_method() == "HEAD":  # this server refuses HEAD
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
        if url not in published:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    p = coverage.Pattern("https://portal.example.org/stats/{yyyy}/{month}/page", MONTHS_PT)
    found = coverage.list_http(p, ["2026-01", "2026-02", "2026-03"])
    assert [p.period_of(coverage.split(e.url)[2]) for e in found] == ["2026-01", "2026-03"]
    assert found[0].bytes == 120
    assert ("GET", "https://portal.example.org/stats/2026/março/page") in asked  # tried with the accent first


def test_ftp_list_lines_of_windows_and_unix_servers():
    assert coverage.parse_list_line("11-30-26  02:28PM       <DIR>          2026") == (
        "2026",
        True,
        None,
        "2026-11-30T14:28",
    )
    assert coverage.parse_list_line("06-05-20  05:49PM               345046 Notice - Groups.pdf") == (
        "Notice - Groups.pdf", False, 345046, "2020-06-05T17:49",
    )  # fmt: skip
    assert coverage.parse_list_line("-rw-r--r--   1 ftp ftp      1084 Nov 30  2021 README.txt") == (
        "README.txt", False, 1084, "Nov 30 2021",
    )  # fmt: skip
    assert coverage.parse_list_line("drwxr-xr-x   2 ftp ftp      4096 Jan 29 14:31 2025")[:2] == ("2025", True)
    assert coverage.parse_list_line("total 12") is None


def test_ftp_folder_names_are_tried_as_utf8_and_as_latin1():
    assert coverage.raw_candidates("/pub/NEW DATA") == ["/pub/NEW DATA"]
    as_utf8, as_latin1 = coverage.raw_candidates("/pub/Movimentações")
    assert as_utf8.encode("latin-1") == "/pub/Movimentações".encode()
    assert as_latin1.encode("latin-1") == "/pub/Movimentações".encode("latin-1")
    assert coverage._readable(as_utf8) == coverage._readable(as_latin1) == "/pub/Movimentações"


# --- the check: the rule against what is published --------------------------------------------------


def test_compare_accepts_a_live_series_up_to_the_last_period_published():
    live = coverage.Coverage("2026-01", "monthly")
    assert coverage.compare(live, ["2026-01", "2026-02", "2026-03"]) == []
    assert coverage.compare(live, []) == ["nothing published matches the declared files"]


def test_compare_says_where_the_channel_disagrees():
    live = coverage.Coverage("2026-01", "monthly")
    assert any("2026-02" in p and "not published" in p for p in coverage.compare(live, ["2026-01", "2026-03"]))
    assert any("published since 2025-12" in p for p in coverage.compare(live, ["2025-12", "2026-01"]))
    closed = coverage.Coverage("2019-10", "monthly", end="2019-12")
    assert any(
        "declared closed at 2019-12" in p
        for p in coverage.compare(closed, ["2019-10", "2019-11", "2019-12", "2020-01"])
    )
    assert any("2019-12" in p for p in coverage.compare(closed, ["2019-10", "2019-11"]))
    holed = coverage.Coverage("2026-01", "monthly", gaps=("2026-02",))
    assert coverage.compare(holed, ["2026-01", "2026-03"]) == []
    assert any(
        "declared as gaps but published" in p for p in coverage.compare(holed, ["2026-01", "2026-02", "2026-03"])
    )


def test_observe_lists_a_folder_and_writes_nothing(minimal_project, tmp_path):
    channel = tmp_path / "channel"
    _publish(channel, "micro/2026/202601/MOV202601.7z", "micro/2026/202602/MOV202602.7z",
             "micro/2026/202602/README.txt", "micro/layout.xlsx", "other/2026/202603/MOV202603.7z")  # fmt: skip
    _declare(minimal_project, "distributions", [{
        "id": "microdata", "title": "Microdata", "format": "7z", "url": str(channel), "updated": "monthly",
        "channel": "file-share", "access": "open", "coverage": {"start": "2026-01", "frequency": "monthly"},
        "files": f"{channel}/micro/{{yyyy}}/{{yyyy}}{{mm}}/MOV{{yyyy}}{{mm}}.7z",
    }])  # fmt: skip
    before = sorted(p for p in minimal_project.root.rglob("*") if p.is_file())
    [seen] = coverage.observe(current())
    assert (seen.first, seen.last, seen.files, seen.bytes, seen.problems) == ("2026-01", "2026-02", 2, 20, [])
    assert "ok" in coverage.report([seen]) and "since 2026-01, monthly" in coverage.report([seen])
    assert sorted(p for p in minimal_project.root.rglob("*") if p.is_file()) == before


def test_observe_reports_a_hole_and_a_series_that_is_not_closed(minimal_project, tmp_path):
    channel = tmp_path / "channel"
    _publish(channel, "a/EST_012019.7z", "a/EST_032019.7z", "b/2018.zip", "b/2019.zip", "b/2020.zip")
    _declare(minimal_project, "distributions", [
        {"id": "monthly", "title": "Monthly", "format": "7z", "url": "x", "updated": "closed",
         "coverage": {"start": "2019-01", "end": "2019-03"}, "files": f"{channel}/a/EST_{{mm}}{{yyyy}}.7z"},
        {"id": "annual", "title": "Annual", "format": "zip", "url": "x", "updated": "closed",
         "coverage": {"start": "2018", "end": "2019", "frequency": "annual"}, "files": f"{channel}/b/{{yyyy}}.zip"},
        {"id": "pdf", "title": "No pattern", "format": "pdf", "url": "x", "updated": "monthly"},
    ])  # fmt: skip
    monthly, annual = coverage.observe(current())
    assert any("2019-02" in p for p in monthly.problems)
    assert any("declared closed at 2019" in p for p in annual.problems)
    assert [r.distribution for r in coverage.observe(current(), distribution="annual")] == ["annual"]


def test_observe_skips_a_channel_that_does_not_answer_and_uses_a_declared_lister(minimal_project, tmp_path):
    (minimal_project.root / "listers").mkdir()
    (minimal_project.root / "listers/drive.py").write_text(
        "def listing(distribution, project):\n"
        "    return [{'url': 'https://drive.example.org/f/tables-2026-01.xlsx', 'bytes': 5},\n"
        "            {'url': 'https://drive.example.org/f/tables-2026-02.xlsx'},\n"
        "            {'url': 'https://drive.example.org/f/readme.txt'}]\n", encoding="utf-8")  # fmt: skip
    with (minimal_project.root / "statera.toml").open("a", encoding="utf-8") as f:
        f.write('\n[observation.listers]\ndrive = "listers/drive.py:listing"\n')
    _declare(minimal_project, "distributions", [
        {"id": "tables", "title": "Tables", "format": "xlsx", "url": "x", "updated": "monthly", "lister": "drive",
         "coverage": {"start": "2026-01"}, "files": "https://drive.example.org/f/tables-{yyyy}-{mm}.xlsx"},
        {"id": "gone", "title": "Gone", "format": "7z", "url": "x", "updated": "monthly",
         "coverage": {"start": "2026-01"}, "files": "ftp://127.0.0.1:1/x/{yyyy}{mm}.7z"},
        {"id": "wild", "title": "Wild", "format": "pdf", "url": "x", "updated": "monthly",
         "coverage": {"start": "2026-01"}, "files": "https://portal.example.org/{yyyy}/{*}{mm}.pdf"},
    ])  # fmt: skip
    from statera import project

    project._load.cache_clear()
    tables, gone, wild = coverage.observe(current())
    assert (tables.periods, tables.files, tables.problems) == (["2026-01", "2026-02"], 2, [])
    assert gone.skipped and not gone.problems  # the network is not the declaration's fault
    assert any("cannot be listed" in p for p in wild.problems)


def test_distribution_fields_are_checked_and_shown(minimal_project):
    unit = _declare(minimal_project, "distributions", [
        {"id": "a", "title": "A", "format": "7z", "url": "ftp://h/a", "updated": "monthly", "channel": "ftp",
         "access": "open", "coverage": {"start": "2020-01"}, "files": "ftp://h/a/{yyyy}{mm}.7z"},
        {"id": "a", "title": "B", "format": "csv", "url": "x", "updated": "x", "channel": "carrier-pigeon",
         "access": "secret", "coverage": {"start": "2020"}},
    ])  # fmt: skip
    problems = access.distribution_problems(unit)
    assert any("id 'a' is repeated" in p for p in problems)
    assert any("channel 'carrier-pigeon'" in p for p in problems) and any("access 'secret'" in p for p in problems)
    assert any("periods by month, not by year" in p for p in problems)
    first = access.distributions(unit)[0]
    assert (first.channel, first.access, first.coverage) == ("ftp", "open", "since 2020-01, monthly")
