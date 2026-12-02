"""Who answers for a unit is declared once, in its owners.yaml. The `team` of a contract or of a descriptor
is optional: it may name who produces, and a role it names has to exist."""

import yaml

from statera import governance
from statera.process import dbt
from statera.project import current


def _write(path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_owner_of_a_unit_is_the_role_of_its_owners_file(minimal_project):
    project = current()
    sample = project.unit("sample", "product")
    assert governance.unit_owner(sample)["id"] == ""  # nothing declared, nothing guessed from a `team`
    _write(sample.folder / "owners.yaml", "scope: product\nunit: sample\ncurator: team-x\npaths: []\n")
    assert governance.unit_owner(sample) == {"id": "team-x", "name": "Team X", "git_team": "@org/team-x"}


def test_a_unit_without_an_owners_file_answers_to_the_shared_owners(minimal_project):
    project = current()
    sample = project.unit("sample", "product")
    _write(
        project.governance / "shared-owners.yaml",
        "scope: shared\ncurator: curation\ntechnical_owner: data-team\n"
        'paths:\n  - {pattern: "*", roles: [curation]}\n  - {pattern: /products/, roles: [team-x]}\n',
    )
    assert governance.unit_owner(sample)["id"] == "team-x"  # the path that holds its folder
    _write(project.governance / "shared-owners.yaml", "scope: shared\ncurator: curation\npaths: []\n")
    assert governance.unit_owner(sample)["id"] == "curation"


def test_a_team_names_roles_that_exist(minimal_project):
    project = current()
    team = {"name": "The producer, observed from outside", "members": [
        {"username": "role:team-x", "role": "owner"}, {"username": "role:nobody", "role": "owner"},
        {"username": "someone@example.org", "role": "contact"}]}  # fmt: skip
    assert governance.team_problems(project, {"team": team}) == [
        "team member 'role:nobody' is not a role of governance/roles.yaml"
    ]
    assert governance.team_problems(project, {}) == []  # `team` is optional


def test_the_group_of_a_product_is_owned_by_who_answers_and_says_who_produces(minimal_project):
    project = current()
    sample = project.unit("sample", "product")
    _write(sample.folder / "owners.yaml", "scope: product\nunit: sample\ntechnical_owner: team-x\npaths: []\n")
    descriptor = yaml.safe_load((sample.folder / "product.odps.yaml").read_text(encoding="utf-8"))
    descriptor["team"] = {"name": "Agency Y"}
    _write(sample.folder / "product.odps.yaml", yaml.safe_dump(descriptor))
    groups = {g["name"]: g for g in yaml.safe_load(dbt.generate_groups())["groups"]}
    assert groups["sample"]["owner"] == {"name": "Team X"}
    assert groups["sample"]["description"].endswith("Produced by: Agency Y")
    assert "Produced by" not in groups["base-data"]["description"]  # no team declared: nothing to add
