"""The changelog keeps up with the versions: whoever pins Statera reads it to move to a newer one."""

import re
import subprocess
from pathlib import Path

import statera

ROOT = Path(__file__).parents[1]
ENTRY = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2}|unreleased)$", re.MULTILINE)


def _entries() -> list[tuple[str, str]]:
    return ENTRY.findall((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def test_the_current_version_has_an_entry_and_it_is_the_first():
    versions = [version for version, _ in _entries()]
    assert versions[0] == statera.__version__, "CHANGELOG.md: add the entry of this version at the top"


def test_entries_are_newest_first_and_only_the_first_may_be_unreleased():
    entries = _entries()
    versions = [version for version, _ in entries]
    assert versions == sorted(versions, key=_key, reverse=True) and len(set(versions)) == len(versions)
    assert all(when != "unreleased" for _, when in entries[1:])


def test_every_tagged_version_has_a_dated_entry():
    try:
        tags = subprocess.run(["git", "tag", "-l", "v*"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return  # not a git checkout (an installed package, a source archive)
    dated = {version for version, when in _entries() if when != "unreleased"}
    missing = sorted({tag.removeprefix("v") for tag in tags.split()} - dated, key=_key)
    assert not missing, f"CHANGELOG.md: tagged versions with no dated entry: {missing}"


def test_the_example_repository_accepts_this_version():
    """The example runs with the Statera it ships with: its required_version follows each minor version."""
    import tomllib

    from packaging.specifiers import SpecifierSet

    toml = tomllib.loads((ROOT / "examples/foo-bar/content/statera.toml").read_text(encoding="utf-8"))
    required = toml["project"]["required_version"]
    assert statera.__version__ in SpecifierSet(required), f"examples/foo-bar: required_version {required}"
