"""How the public accesses a product: declared distributions and visualizations (dashboards and charts)."""

from statera import access
from statera.project import current


def _panel(**meta) -> dict:
    base = {"product": "sample", "tool": "Power BI", "reads": "published-edition", "updated": "monthly",
            "sharing": "broad", "visualization": "dashboard"}  # fmt: skip
    return {"name": "sample_dashboard", "url": "https://example.org/dashboard", "meta": {**base, **meta}}


def test_complete_dashboard_has_no_problems(minimal_project):
    assert access.visualization_problems(current(), _panel()) == []


def test_public_dashboard_reads_the_published_edition(minimal_project):
    problems = access.visualization_problems(current(), _panel(reads="current"))
    assert any("must read the published edition" in p for p in problems)


def test_internal_dashboard_may_read_the_engine(minimal_project):
    assert access.visualization_problems(current(), _panel(reads="current", sharing="restricted")) == []


def test_dashboard_without_url_or_tool(minimal_project):
    e = _panel(tool=None)
    e["url"] = None
    problems = access.visualization_problems(current(), e)
    assert any("url" in p for p in problems) and any("tool" in p for p in problems)


def test_chart_requires_alt_text_and_port_with_the_numbers(minimal_project):
    charts = [{"title": "Net change by UF", "port": "nonexistent"}]
    problems = access.visualization_problems(current(), _panel(visualization="chart", charts=charts))
    assert any("alt_text" in p for p in problems)
    assert any("port 'nonexistent'" in p for p in problems)


def test_dissemination_product_without_access_method(minimal_project):
    problems = access.distribution_problems(current().product("sample"))
    assert any("no means of access" in p for p in problems)


def test_visualization_with_author_without_name(minimal_project):
    problems = access.visualization_problems(current(), _panel(authors=[{"unit": "Advisory Office"}]))
    assert any("author without a name" in p for p in problems)


def test_recipe_records_authorship(tmp_path):
    from statera.consume import recipes

    file = tmp_path / "01-example.py"
    file.write_text("# Recipe: Example\n# Layers: gold\n# Classification: broad\n# Authors: Maria (Advisory Office)\n")
    assert recipes._header(file)["authors"] == "Maria (Advisory Office)"


# --- products that are only observed: declared visualizations and what cannot be seen -----------------


def _with(project, name, value):
    import yaml

    path = project.root / "products/sample/product.odps.yaml"
    odps = yaml.safe_load(path.read_text(encoding="utf-8"))
    odps["customProperties"].append({"property": name, "value": value})
    path.write_text(yaml.safe_dump(odps, allow_unicode=True), encoding="utf-8")
    return current().product("sample")


def test_declared_visualization_of_a_product_with_no_models(minimal_project):
    unit = _with(minimal_project, "visualizations", [
        {"title": "Dashboard", "visualization": "dashboard", "url": "https://example.org/d", "tool": "Power BI",
         "reads": "undeclared", "updated": "monthly", "coverage": {"start": "2020-01"}},
        {"title": "Tabulator", "visualization": "application", "url": "https://example.org/t", "tool": "web",
         "reads": "current", "updated": "frozen", "access": "registration"},
    ])  # fmt: skip
    assert access.declared_visualization_problems(unit) == []
    assert access.undeclared_reads(unit) == ["Dashboard"]


def test_declared_visualization_problems(minimal_project):
    unit = _with(minimal_project, "visualizations", [
        {"title": "Dashboard", "visualization": "hologram", "url": "https://example.org/d", "reads": "tea leaves",
         "updated": "monthly", "ports": ["nonexistent"], "coverage": {"start": "soon"}},
    ])  # fmt: skip
    problems = access.declared_visualization_problems(unit)
    for expected in ("missing 'tool'", "visualization 'hologram'", "reads 'tea leaves'", "port 'nonexistent'",
                     "is not a period"):  # fmt: skip
        assert any(expected in p for p in problems), expected


def test_known_consumers_read_distributions(minimal_project):
    _with(minimal_project, "distributions", [
        {"id": "files", "title": "Files", "format": "csv", "url": "https://example.org/f", "updated": "monthly"},
    ])  # fmt: skip
    unit = _with(minimal_project, "knownConsumers", [
        {"title": "fetcher", "consumer": "library", "url": "https://example.org/lib", "distributions": ["files"],
         "maintainer": "someone else", "reliesOn": ["the file names"]},
        {"title": "Portal X", "consumer": "hologram", "distributions": ["files", "nonexistent"], "reliesOn": "names"},
    ])  # fmt: skip
    assert access.readers(unit, "files") == ["fetcher", "Portal X"]
    assert access.readers(unit, "other") == []
    problems = access.known_consumer_problems(unit)
    assert not any(p.startswith("fetcher") for p in problems)
    for expected in ("Portal X: missing 'url'", "consumer 'hologram'", "distribution 'nonexistent' does not exist",
                     "reliesOn should be a list"):  # fmt: skip
        assert any(expected in p for p in problems), expected


def test_gaps_are_what_does_not_apply_and_what_cannot_be_seen(minimal_project):
    root = minimal_project.root / "products/sample"
    (root / "process/process.yaml").write_text("not_accessible: internal to the producer\n", encoding="utf-8")
    (root / "controls.yaml").write_text("not_applicable: a single table, nothing to compare\n", encoding="utf-8")
    unit = _with(minimal_project, "notAccessible", {"bronze": "the extractions are not public", "build": "no code"})
    assert unit.not_accessible("process/process.yaml") == "internal to the producer"
    assert unit.not_applicable("process/process.yaml") is None and not unit.has("process/process.yaml")
    assert unit.processes() == []
    assert access.gaps(unit) == [
        ("bronze", "not_accessible", "the extractions are not public"),
        ("build", "not_accessible", "no code"),
        ("process", "not_accessible", "internal to the producer"),
        ("controls", "not_applicable", "a single table, nothing to compare"),
    ]
    assert access.gap_problems(unit) == []


def test_gap_problems(minimal_project):
    unit = _with(minimal_project, "notAccessible", {"platinum": "x y z", "silver": ""})
    problems = access.gap_problems(unit)
    assert any("'platinum' should be one of" in p for p in problems) and any(
        "'silver' has no reason" in p for p in problems
    )


def test_column_categories_and_the_producers_definition():
    from statera import contracts

    column = {
        "name": "sex",
        "customProperties": [
            {
                "property": "categories",
                "value": [
                    {"value": 1, "label": "Man"},
                    {"value": 3, "label": "Woman  "},
                    {"value": "9", "label": "Unknown"},
                ],
            }
        ],
    }
    assert contracts.categories(column) == {"1": "Man", "3": "Woman", "9": "Unknown"}
    assert contracts.categories({"name": "age"}) == {}
    contract = {"schema": [{"authoritativeDefinitions": [{"type": "layout", "url": "ftp://h/layout.xlsx"}]}],
                "customProperties": [{"property": "externalProduction", "value": "by the producer"}]}  # fmt: skip
    assert contracts.definitions(contract) == [{"type": "layout", "url": "ftp://h/layout.xlsx"}]
    assert contracts.outside_production(contract) == "by the producer"


# --- a table published for decades: the periods of each column and the layouts of the file -----------


def _dated_contract() -> dict:
    def column(name, *spans):
        return (
            {"name": name, "customProperties": [{"property": "periods", "value": list(spans)}]}
            if spans
            else {"name": name}
        )

    return {
        "customProperties": [{"property": "layouts", "value": [
            {"from": "1985", "to": "2022", "format": 'text, ";"', "definition": "ftp://h/layout.xls"},
            {"from": "2023", "format": 'text, ","', "note": "no layout published"},
        ]}],
        "schema": [{"properties": [
            column("Reason - Code", {"from": "1985", "to": "2022", "name": "Reason", "position": 2}, {"from": 2023, "position": 1}),
            column("Sector", {"from": "1985", "to": "1993", "position": 1}),
            column("Abandoned", {"from": "2023", "position": 2}),
            column("Always"),
        ]}],
    }  # fmt: skip


def test_columns_of_a_period_come_with_the_names_and_order_they_had_then():
    from statera import contracts

    c = _dated_contract()
    assert contracts.period_problems(c) == []
    assert contracts.columns_at(c, "1990") == ["Sector", "Reason", "Always"]
    assert contracts.columns_at(c, "2010") == ["Reason", "Always"]
    assert contracts.columns_at(c, "2031") == ["Reason - Code", "Abandoned", "Always"]  # what is still true has no end
    assert contracts.layout_at(c, "2000")["definition"] == "ftp://h/layout.xls"
    assert contracts.layout_at(c, "2031")["note"] == "no layout published"
    first, second, third, always = c["schema"][0]["properties"]
    assert contracts.periods_text(first) == '1985 to 2022 as "Reason"; since 2023'
    assert contracts.periods_text(second) == "1985 to 1993" and contracts.periods_text(third) == "since 2023"
    assert contracts.periods_text(always) == ""


def test_period_problems_of_columns_and_layouts():
    from statera import contracts

    def with_periods(*spans):
        return {
            "schema": [
                {"properties": [{"name": "x", "customProperties": [{"property": "periods", "value": list(spans)}]}]}
            ]
        }

    assert any(
        "only the last span" in p for p in contracts.period_problems(with_periods({"from": "1985"}, {"from": "1990"}))
    )
    assert any(
        "overlaps" in p
        for p in contracts.period_problems(with_periods({"from": "1985", "to": "1990"}, {"from": "1990"}))
    )
    assert any("is before" in p for p in contracts.period_problems(with_periods({"from": "1990", "to": "1985"})))
    assert any(
        "different kinds" in p for p in contracts.period_problems(with_periods({"from": "1985", "to": "1990-03"}))
    )
    assert any(
        "unknown field 'until'" in p for p in contracts.period_problems(with_periods({"from": "1985", "until": "1990"}))
    )
    assert any("no 'from'" in p for p in contracts.period_problems(with_periods({"to": "1990"})))
    bad_layouts = {
        "customProperties": [{"property": "layouts", "value": [{"from": "soon"}]}],
        "schema": [{"properties": []}],
    }
    assert any("layouts" in p and "is not a period" in p for p in contracts.period_problems(bad_layouts))


def test_a_product_that_is_only_dashboards_says_the_tables_are_not_published(minimal_project):
    unit = _with(
        minimal_project, "notAccessible", {"gold": "the dashboard publishes no file", "attic": "nothing there"}
    )
    problems = access.gap_problems(unit)
    assert len(problems) == 1 and problems[0].startswith(
        "notAccessible: 'attic' should be one of ['bronze', 'silver', 'gold'"
    )
    assert ("gold", "not_accessible", "the dashboard publishes no file") in access.gaps(unit)


def test_a_dashboard_is_a_means_of_access(minimal_project):
    import yaml

    path = minimal_project.root / "products/sample/product.odps.yaml"
    odps = yaml.safe_load(path.read_text(encoding="utf-8"))
    odps["customProperties"] = [p for p in odps["customProperties"] if p["property"] != "distributions"]
    path.write_text(yaml.safe_dump(odps, allow_unicode=True), encoding="utf-8")
    series = minimal_project.root / "products/sample/series.yaml"
    if series.exists():
        series.unlink()
    assert any("no means of access" in p for p in access.distribution_problems(current().product("sample")))
    unit = _with(minimal_project, "visualizations", [
        {"title": "Dashboard", "visualization": "dashboard", "url": "https://example.org/d", "tool": "Power BI",
         "reads": "undeclared", "updated": "unknown"},
    ])  # fmt: skip
    assert not any("no means of access" in p for p in access.distribution_problems(unit))


def test_the_descriptor_says_why_a_phase_is_missing(minimal_project):
    from statera import conformance

    unit = _with(minimal_project, "notAccessible", {"indicators": "the producer publishes none"})
    assert access.gap_problems(unit) == []
    assert ("indicators", "not_accessible", "the producer publishes none") in access.gaps(unit)
    file = unit.folder / "indicators.yaml"
    if file.exists():
        file.unlink()
    pending = conformance._missing(unit, "indicators.yaml", "quality indicators")
    assert pending == ["indicators.yaml is not accessible to this repository (the producer publishes "
                       "none); the level requires quality indicators"]  # fmt: skip


def test_categories_are_a_list_of_value_and_label():
    from statera import contracts

    def problems(*properties):
        column = {"name": "sex", "customProperties": [{"property": k, "value": v} for k, v in properties]}
        return contracts.category_problems({"schema": [{"properties": [column, {"name": "age"}]}]})

    assert problems(("categories", [{"value": "1", "label": "Man"}, {"value": "3", "label": "Woman"}])) == []
    (old,) = problems(("codes", {"1": "Man"}))
    assert "column 'sex': `codes` is no longer accepted: write `categories`, a list of {value, label}" in old
    assert problems(("categories", {"1": "Man"})) == ["column 'sex': `categories` must be a list of {value, label}"]
    assert problems(("categories", [{"value": "1"}, "3"])) == [
        "column 'sex': `categories` item 1 must be {value, label}",
        "column 'sex': `categories` item 2 must be {value, label}",
    ]
    assert problems(("categories", [{"value": 1, "label": "Man"}, {"value": "1", "label": "Male", "note": "x"}])) == [
        "column 'sex': `categories` item 2 has unknown keys: note",
        "column 'sex': `categories` repeats the value '1'",
    ]


def test_the_server_of_a_table_made_outside_the_process_is_a_declared_distribution(minimal_project):
    import yaml

    folder = minimal_project.root / "products/sample"
    descriptor = folder / "product.odps.yaml"
    odps = yaml.safe_load(descriptor.read_text(encoding="utf-8"))
    odps["outputPorts"] = [{"name": "flows", "version": "1.0.0", "contractId": "gold-flows"}]
    odps["customProperties"].append({"property": "distributions", "value": [
        {"id": "microdata", "title": "Microdata", "format": "csv", "url": "ftp://h/pub/flows/", "updated": "monthly",
         "ports": ["flows"]},
        {"id": "notes", "title": "Notes", "format": "pdf", "url": "ftp://h/pub/notes", "updated": "monthly",
         "ports": ["other"]},
        {"id": "series", "title": "Series", "format": "csv", "url": "ftp://h/pub/series/", "updated": "monthly",
         "download": "ftp://h/pub/series/all.csv"},
    ]})  # fmt: skip
    descriptor.write_text(yaml.safe_dump(odps, allow_unicode=True), encoding="utf-8")

    def problems(location, production="externalProduction"):
        contract = {"id": "gold-flows", "servers": [{"server": "ftp", "type": "custom", "location": location}],
                    "customProperties": [{"property": production, "value": "by the producer"}]}  # fmt: skip
        (folder / "contracts").mkdir(exist_ok=True)
        (folder / "contracts/flows.odcs.yaml").write_text(yaml.safe_dump(contract), encoding="utf-8")
        return access.server_problems(current().product("sample"))

    assert problems("ftp://h/pub/flows") == []  # a trailing slash aside
    assert problems("ftp://h/pub/series/all.csv", "manualProduction") == []  # the file a distribution downloads
    (elsewhere,) = problems("ftp://h/old/flows/")
    assert (
        "flows.odcs.yaml: server 'ftp' is at ftp://h/old/flows, which is the `url` (or `download`) of no" in elsewhere
    )
    assert "ftp://h/pub/flows" in elsewhere
    (other,) = problems("ftp://h/pub/notes/")
    assert other.endswith("the address of notes, which does not list the port 'flows' in `ports`")
    assert problems("ftp://h/old/flows/", "dbtModel") == []  # a table the process makes is in the engine
