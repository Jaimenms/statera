"""The Statera profiles of ODCS and ODPS are schemas: the official one plus the shape of what the profile
keeps in customProperties. And the schemas are copied to one place where the editor finds them."""

import copy
import json
import re
from pathlib import Path

import pytest
import yaml

from statera import editor, validation
from statera.project import PACKAGE

EXAMPLE = Path(__file__).parents[1] / "examples" / "foo-bar" / "content"


def _errors(kind: str, document: dict) -> list[str]:
    return [validation.schema_error(e, document) for e in validation._validator(kind).iter_errors(document)]


def _custom(document: dict, name: str) -> dict:
    return next(item for item in document["customProperties"] if item["property"] == name)


@pytest.fixture
def descriptor() -> dict:
    return yaml.safe_load((EXAMPLE / "products" / "qux" / "product.odps.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def contract() -> dict:
    path = EXAMPLE / "products" / "qux" / "contracts" / "files" / "qux_records.odcs.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_the_example_is_valid_in_the_profiles():
    for kind, pattern in (("odps", "products/*/product.odps.yaml"), ("odcs", "*/*/**/*.odcs.yaml")):
        files = sorted(EXAMPLE.glob(pattern))
        assert files
        for path in files:
            assert _errors(kind, yaml.safe_load(path.read_text(encoding="utf-8"))) == [], path


def test_a_profile_is_the_official_schema_plus_what_statera_adds(descriptor, contract):
    del descriptor["status"]  # required by ODPS itself: the official schema is reached through the $ref
    assert any("'status' is a required property" in e for e in _errors("odps", descriptor))
    contract["kind"] = "Contract"  # not what ODCS accepts
    assert any("kind" in e for e in _errors("odcs", contract))


def test_a_property_the_profile_does_not_know_is_allowed(descriptor, contract):
    descriptor["customProperties"].append({"property": "costCenter", "value": {"anything": [1, 2]}})
    contract["customProperties"].append({"property": "steward", "value": "someone"})
    assert _errors("odps", descriptor) == [] and _errors("odcs", contract) == []


def test_what_every_file_must_declare_is_named_when_missing(descriptor, contract):
    descriptor["customProperties"] = [p for p in descriptor["customProperties"] if p["property"] != "urn"]
    assert not any("urn" in e for e in _errors("odps", descriptor))  # derived from the namespace: optional
    contract["customProperties"] = [p for p in contract["customProperties"] if p["property"] != "layer"]
    assert any("no `layer`" in e for e in _errors("odcs", contract))


def test_the_value_of_a_known_property_has_a_shape(descriptor, contract):
    bad = copy.deepcopy(descriptor)
    _custom(bad, "alignment")["value"] = "producer"
    assert any("(alignment)" in e and "'producer' is not one of" in e for e in _errors("odps", bad))

    bad = copy.deepcopy(descriptor)
    first = _custom(bad, "distributions")["value"][0]
    first["channel"], first["coverage"]["until"] = "carrier-pigeon", "2030"
    del first["title"]
    errors = _errors("odps", bad)
    assert any("'title' is a required property" in e for e in errors)
    assert any("'carrier-pigeon' is not one of" in e for e in errors)
    assert any("until" in e for e in errors)  # the coverage is a rule with known fields
    assert all(f"distributions, {first['id']}" in e for e in errors), errors  # named, not only counted

    bad = copy.deepcopy(contract)
    _custom(bad, "layer")["value"] = "platinum"
    _custom(bad, "layouts")["value"][0]["dialect"]["delimiter"] = ";;"
    column = bad["schema"][0]["properties"][0]
    del column["classification"]
    column.setdefault("customProperties", []).append({"property": "categories", "value": [{"value": "1"}]})
    errors = _errors("odcs", bad)
    assert any("'platinum' is not one of" in e for e in errors)
    assert any("';;' is too long" in e for e in errors)
    assert any("'classification' is a required property" in e and column["name"] in e for e in errors)
    assert any("'label' is a required property" in e for e in errors)


# ---- where the editor finds them ------------------------------------------------------------------------


def test_the_schemas_are_copied_where_the_editor_reads_them(tmp_path):
    written = editor.write_schemas(tmp_path)
    folder = tmp_path / ".statera" / "schemas"
    assert {p.relative_to(folder).as_posix() for p in written} == set(editor.schemas())
    assert (folder / "statera" / "odcs-profile.schema.json").is_file()
    assert (folder / "standards" / "odcs-json-schema-v3.1.0.json").is_file()  # what the profile's $ref names
    assert editor.write_schemas(tmp_path) == []  # nothing to do when they are the installed ones


def test_the_copy_follows_the_installed_version(tmp_path):
    editor.write_schemas(tmp_path)
    folder = tmp_path / ".statera" / "schemas" / "statera"
    (folder / "owners.schema.json").write_text("{}", encoding="utf-8")  # of another version
    (folder / "gone.schema.json").write_text("{}", encoding="utf-8")  # a schema this version no longer has
    written = editor.write_schemas(tmp_path)
    assert [p.name for p in written] == ["owners.schema.json"]
    assert (folder / "owners.schema.json").read_bytes() == editor.schemas()["statera/owners.schema.json"].read_bytes()
    assert not (folder / "gone.schema.json").exists()


def test_every_schema_the_editor_settings_name_is_there(tmp_path):
    """The settings of a new repository name each schema by a path of the repository, the same on Windows,
    Linux and Mac and under any Python version: no path into the environment (.venv/lib/python3.12/…)."""
    settings = (PACKAGE / "templates" / "repository" / ".vscode" / "settings.json").read_text(encoding="utf-8")
    assert "site-packages" not in settings and ".venv" not in json.dumps(json.loads(settings)["yaml.schemas"])
    editor.write_schemas(tmp_path)
    named = re.findall(r'"\.?/?(\.statera/schemas/[^"]+\.json)"', settings)
    assert len(named) >= 16
    for path in named:
        assert (tmp_path / path).is_file(), path
    schemas = json.loads(settings)["yaml.schemas"]
    assert schemas[".statera/schemas/statera/odcs-profile.schema.json"] == ["**/*.odcs.yaml"]
    assert schemas[".statera/schemas/statera/odps-profile.schema.json"] == "content/products/*/product.odps.yaml"


def test_the_profiles_resolve_from_the_copy_as_the_editor_resolves_them(tmp_path, contract):
    """The editor follows a relative $ref from the file that holds it: the copy keeps the package's layout."""
    from jsonschema import Draft201909Validator
    from referencing import Registry, Resource

    editor.write_schemas(tmp_path)
    folder = tmp_path / ".statera" / "schemas" / "statera"
    profile = json.loads((folder / "odcs-profile.schema.json").read_text(encoding="utf-8"))
    references = [part["$ref"] for part in profile["allOf"] if "$ref" in part]
    assert references == ["../standards/odcs-json-schema-v3.1.0.json"] and (folder / references[0]).is_file()

    def retrieve(reference):
        return Resource.from_contents(json.loads((folder / reference).resolve().read_text(encoding="utf-8")))

    assert list(Draft201909Validator(profile, registry=Registry(retrieve=retrieve)).iter_errors(contract)) == []
