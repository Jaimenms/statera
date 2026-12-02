"""Product skeleton: each thing in the same place when it exists, and the generated calendar of internal products."""

import yaml

from statera import generated, release_calendar, validation
from statera.project import current


def test_internal_product_calendar_comes_from_consumers(minimal_project):
    p = current()
    requested_cuts = release_calendar.requested_cuts(p, p.product("base-data"))
    assert requested_cuts == {"2026-02-20": ["consumer 2026-01", "consumer 2026-02"]}  # one cut, two editions
    text = release_calendar.generate(p, p.product("base-data"))
    assert text.startswith(f"# {generated.MARKER}") and yaml.safe_load(text)["cuts"][0]["cut_date"] == "2026-02-20"


def test_not_applicable_counts_as_present_but_without_content(minimal_project):
    p = current()
    u = p.product("base-data")
    file = u.folder / "series.yaml"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('not_applicable: "internal product: not disseminated"\n', encoding="utf-8")
    assert u.read("series.yaml") is None and not u.has("series.yaml")
    assert u.not_applicable("series.yaml") == "internal product: not disseminated"


def test_what_has_nothing_yet_has_no_file(minimal_project):
    u = current().product("base-data")
    assert not (u.folder / "controls.yaml").exists()
    assert not [a.message for a in validation.check_skeleton(current()) if not a.ok and "missing" in a.message]
    empty = u.folder / "controls.yaml"
    empty.parent.mkdir(parents=True, exist_ok=True)
    empty.write_text('not_applicable: ""\n', encoding="utf-8")
    assert any("without a reason" in a.message for a in validation.check_skeleton(current()) if not a.ok)


# --- the editor validates the skeleton files with these schemas: a file without content must pass ------


def test_skeleton_schemas_accept_a_file_without_content_and_still_check_one_with_content():
    import json

    from jsonschema import Draft202012Validator

    from statera.project import STATERA_SCHEMAS

    for name in ("calendar", "process", "controls", "publication-series", "indicators"):
        schema = json.loads((STATERA_SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        errors = lambda doc, s=schema: list(Draft202012Validator(s).iter_errors(doc))  # noqa: E731
        assert not errors({"not_applicable": "to be defined: quality indicators"}), name
        assert not errors({"not_accessible": "internal to the producer"}), name
        assert errors({"not_accessible": ""}), name  # a reason is required
        assert errors({"not_accessible": "internal to the producer", "product": "x"}), name  # nothing else with it
        assert errors({"anything": "else"}), name  # a file with content is still checked


def test_a_phase_folder_of_the_earlier_layout_is_refused(minimal_project):
    assert not [a.message for a in validation.check_skeleton(current()) if "phase folders" in a.message]
    (current().product("sample").folder / "5-process" / "contracts").mkdir(parents=True)
    messages = [a.message for a in validation.check_skeleton(current()) if not a.ok]
    assert any("products/sample/5-process/" in m and "phase folders ended in 0.12" in m for m in messages)
