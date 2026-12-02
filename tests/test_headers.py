"""`statera headers`: the header of one published file per period, kept in the product as evidence."""

import zipfile

from statera import contracts, headers, validation
from statera.project import current


def _published(root, year, columns, zipped=False):
    folder = root / "published"
    folder.mkdir(exist_ok=True)
    text = ";".join(columns) + "\n" + ";".join("1" for _ in columns) + "\n"
    if zipped:
        with zipfile.ZipFile(folder / f"table_{year}.zip", "w") as archive:
            archive.writestr(f"table_{year}.txt", text.encode("latin-1"))
    else:
        (folder / f"table_{year}.csv").write_text(text, encoding="utf-8")


def test_columns_and_separator_of_a_header():
    assert headers.columns_of('\ufeff"a";"b c";d') == (["a", "b c", "d"], ";")
    assert headers.columns_of("a,b;x,c") == (["a", "b;x", "c"], ",")


def test_harvest_groups_equal_headers_and_does_not_join_across_what_was_not_read(minimal_project):
    project = current()
    unit = project.product("base-data")
    table, (_, contract) = next(iter(headers.tables(unit).items()))
    columns = contracts.columns_at(contract, "2020")
    _published(project.root, 2020, columns)
    _published(project.root, 2021, columns, zipped=True)
    _published(project.root, 2023, columns)  # 2022 was never published
    said = []
    patterns = ["published/table_{yyyy}.{*}"]
    file, eras, not_read = headers.harvest(project, unit, table, patterns, report=said.append)
    assert file == unit.folder / "3-build/headers" / f"{table}.yaml"
    assert [(e["from"], e["to"]) for e in eras] == [("2020", "2021"), ("2023", "2023")] and not_read == ["2022"]
    assert eras[0]["columns"] == columns and eras[0]["separator"] == ";"
    assert headers.read(file)["files"] == patterns
    assert headers.problems(project) == []
    assert any(f.group == "headers" and f.ok for f in validation.check_headers(project))

    # a new period with another header: only it is read, and the contract no longer agrees
    _published(project.root, 2024, [*columns, "new_column"])
    said.clear()
    _, eras, _ = headers.harvest(project, unit, table, report=said.append)  # the patterns come from the evidence
    assert "1 period(s) to read" in said[0]
    assert [(e["from"], e["to"], len(e["columns"])) for e in eras][-1] == ("2024", "2024", len(columns) + 1)
    found = headers.problems(project)
    assert len(found) == 1 and "in 2024" in found[0] and "only in the file: ['new_column']" in found[0]
    assert [f for f in validation.check_headers(project) if not f.ok]


def test_evidence_of_a_table_no_contract_describes(minimal_project):
    project = current()
    folder = project.product("sample").folder / "3-build/headers"
    folder.mkdir(parents=True)
    (folder / "ghost.yaml").write_text("eras: [{from: '2020', to: '2020', columns: [a]}]\n", encoding="utf-8")
    (folder / "ghost.map.yaml").write_text("renamed: {}\n", encoding="utf-8")  # a companion, not evidence
    assert headers.problems(project) == [
        "sample: 3-build/headers/ghost.yaml: no contract describes a table named 'ghost'"
    ]
