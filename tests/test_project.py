"""Project discovery: units, namespace, product mesh and data folders."""

import pytest

from statera import project


def test_discovers_units_and_namespace(minimal_project):
    p = minimal_project
    assert [(u.kind, u.name) for u in p.units] == [
        ("product", "base-data"), ("product", "consumer"), ("product", "sample"),
    ]  # fmt: skip
    assert p.product("sample").urn == "org.example.sample"
    assert p.processes()[-1] == p.root / "products/sample/process/process.yaml"


def test_product_alignment_and_visibility(minimal_project):
    from statera import ports

    base, consumer = minimal_project.product("base-data"), minimal_project.product("consumer")
    assert (base.alignment, base.internal) == ("source", True)
    assert (consumer.alignment, consumer.internal) == ("consumer", False)
    assert [u.name for u in ports.input_products(consumer)] == ["base-data"]
    assert ports.authorized_consumers(base) == {"consumer": "test"}


def test_data_folders_by_what_they_hold_and_isolation_in_tests(minimal_project, tmp_path, monkeypatch):
    u = minimal_project.product("sample")
    assert u.data("editions") == u.folder / "data" / "editions"
    monkeypatch.setenv("STATERA_DATA", str(tmp_path / "isolated"))
    isolated = project.current()
    assert (
        isolated.product("sample").data("editions")
        == (tmp_path / "isolated" / "products" / "sample" / "editions").resolve()
    )
    assert isolated.warehouse.parent == (tmp_path / "isolated" / "engine").resolve()


def test_a_product_keeps_each_thing_under_the_name_of_what_it_is(minimal_project):
    u = minimal_project.product("sample")
    assert u.descriptor == u.folder / "product.odps.yaml" and u.process == u.folder / "process" / "process.yaml"
    assert u.data("runs") == u.runs_folder == u.folder / "data" / "runs"
    assert u.output_data == u.folder / "data" / "editions"  # a dissemination product hands over editions
    assert minimal_project.product("base-data").output_data.name == "cuts"  # an internal one, cuts
    with pytest.raises(project.ProjectError, match="data/7-disseminate"):
        u.data("7-disseminate")
    places = {place for place, _, _ in project.LAYOUT}
    assert {"product.odps.yaml", "contracts/", "process/", "checks/", "data/"} <= places
    assert all(phase is None or phase in project.PHASES for _, phase, _ in project.LAYOUT)
