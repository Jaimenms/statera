"""The Copier template generates a product born at level 1 (catalogued), except for what only the team knows."""

from copier import run_copy

from statera import conformance, validation
from statera.project import PACKAGE, SKELETON, current, read_yaml


def test_new_product_only_asks_where_it_is_accessed(minimal_project):
    destination = minimal_project.root / "products" / "monthly-rais"
    data = {
        "product": "monthly-rais",
        "title": "Monthly RAIS",
        "namespace": "org.example",
        "curator": "team-x",
        "technical_owner": "team-x",
        "data_protection_officer": "team-x",
    }
    run_copy(str(PACKAGE / "templates" / "product"), str(destination), data=data, defaults=True, quiet=True)
    assert (destination / ".copier-answers.yml").exists()  # allows `copier update` when the template evolves
    odps = read_yaml(destination / "1-specify" / "product.odps.yaml")
    assert list(validation._validator("odps").iter_errors(odps)) == []
    for file, schema in (("classification.yaml", "classification"), ("owners.yaml", "owners")):
        assert list(validation._validator(schema).iter_errors(read_yaml(destination / "1-specify" / file))) == []
    unit = current().product("monthly-rais")
    outstanding = conformance.REQUIREMENTS[1](unit, {"contracts": {}})
    assert len(outstanding) == 1 and "distributions" in outstanding[0]  # level 1 requires where the public accesses it
    # only what level 1 asks for: no file is created to say that it has nothing yet
    for rel in SKELETON:
        assert not (destination / rel).exists(), rel
    assert sorted(p.name for p in destination.iterdir() if p.is_dir()) == ["1-specify"]


def test_internal_product_asks_for_authorized_consumers(minimal_project):
    destination = minimal_project.root / "products" / "employment-links"
    data = {"product": "employment-links", "title": "Employment links", "namespace": "org.example",
            "alignment": "aggregate", "curator": "team-x", "technical_owner": "team-x",
            "data_protection_officer": "team-x"}  # fmt: skip
    run_copy(str(PACKAGE / "templates" / "product"), str(destination), data=data, defaults=True, quiet=True)
    odps = read_yaml(destination / "1-specify" / "product.odps.yaml")
    assert list(validation._validator("odps").iter_errors(odps)) == []
    unit = current().product("employment-links")
    assert (unit.alignment, unit.internal) == ("aggregate", True)
    outstanding = conformance.INTERNAL_REQUIREMENTS[1](unit, {"contracts": {}})
    assert any("authorizedConsumers" in p for p in outstanding)  # level 1 requires who may read it
    assert not (destination / "7-disseminate").exists()  # an internal product is not disseminated
    assert not (destination / "1-specify/calendar.yaml").exists()  # generated from the consumers (sync)
