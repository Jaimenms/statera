"""`statera init`: a new data repository starts out valid, and so does a new product."""

import os
import tomllib
from pathlib import Path

import pytest

from statera import cli, validation


@pytest.fixture
def new_repo(tmp_path: Path, monkeypatch):
    destination = tmp_path / "example-stats"
    assert cli.main([
        "init", str(destination), "--organization", "Example statistics", "--namespace", "org.example", "--no-git",
    ]) == 0  # fmt: skip
    monkeypatch.chdir(destination / "content")
    return destination


def test_init_creates_the_layout(new_repo: Path):
    for rel in (
        "README.md",
        ".github/workflows/ci.yml",
        ".gitattributes",
        ".vscode/tasks.json",
        "pyproject.toml",
        "content/statera.toml",
        "publications/README.md",
        "docs/README.md",
    ):
        assert (new_repo / rel).is_file(), rel
    # every folder of the layout is there from the start, each with a file that says what goes in it
    for folder in ("content/products", "content/references", "content/queries", "content/recipes",
                   "content/governance", "content/engine", "content/dbt", "src/example_stats", "src/tests",
                   "publications", "docs"):  # fmt: skip
        assert (new_repo / folder).is_dir() and any((new_repo / folder).iterdir()), folder
    assert (new_repo / "content/engine/README.md").is_file() and not list(new_repo.rglob(".gitkeep"))
    toml = tomllib.loads((new_repo / "content/statera.toml").read_text())
    assert toml["project"]["namespace"] == "org.example"
    assert toml["registry"]["editions"] == "../publications"
    assert toml["project"]["code"] == "../src/example_stats"
    answers = (new_repo / ".copier-answers.yml").read_text()
    assert str(Path(cli.__file__).parent) not in answers  # no absolute path of whoever created it
    deps = tomllib.loads((new_repo / "pyproject.toml").read_text())["tool"]["uv"]["sources"]["statera"]
    assert deps["tag"].startswith("v")
    assert toml["project"]["required_version"] == f"~={deps['tag'][1:]}"
    assert "eol=lf" in (new_repo / ".gitattributes").read_text()
    assert not (new_repo / "Makefile").exists() and not (new_repo / "content/pyproject.toml").exists()


def test_new_repository_and_product_validate(new_repo: Path):
    assert cli.main(["new-product", "my-statistic"]) == 0
    assert cli.main(["sync"]) == 0
    failures = [a for a in validation.collect_findings() if not a.ok]
    assert not failures, failures


def test_init_refuses_folder_with_content(tmp_path: Path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "something.txt").write_text("")
    assert cli.main(["init", str(tmp_path / "x"), "--no-git"]) == 1
    assert os.listdir(tmp_path / "x") == ["something.txt"]


def test_statera_comes_by_https_and_ci_asks_for_a_key_only_for_an_ssh_source(new_repo: Path, tmp_path: Path):
    source = tomllib.loads((new_repo / "pyproject.toml").read_text())["tool"]["uv"]["sources"]["statera"]
    assert source["git"].startswith("https://")  # the repository is public: reading it needs no key
    ci = (new_repo / ".github/workflows/ci.yml").read_text()
    assert "ssh-agent" not in ci and "STATERA_SSH_KEY" not in ci

    private = tmp_path / "from-a-private-fork"
    assert cli.main([
        "init", str(private), "--organization", "Example", "--namespace", "org.example", "--no-git",
        "--statera-source", "ssh://git@example.org/acme/statera.git",
    ]) == 0  # fmt: skip
    ci = (private / ".github/workflows/ci.yml").read_text()
    assert "webfactory/ssh-agent" in ci and "secrets.STATERA_SSH_KEY" in ci
