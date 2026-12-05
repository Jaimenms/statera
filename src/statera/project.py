"""The content repository: `statera.toml` and the units it contains.

Structure (`specification/01-content-repository.md`):

    statera.toml              organization identity, namespace, engine, editions register
    governance/               roles, shared owners, ADRs, cross-cutting processes
    references/<name>/        official reference table: CSV + ODCS contract with authority and temporality
    products/<name>/          data products, each file and folder named after what it holds (LAYOUT). By
                              alignment:
                                source     internal, incremental extraction from a system (bronze)
                                aggregate  internal, canonical entities per cut (silver)
                                consumer   published, dissemination tables (gold)
    queries/                  recurring queries that span products
    recipes/                  executable, tested examples
    dbt_project.yml           the organization's dbt project, at the root (GENERATED), with packages.yml
                              and profiles.yml
    dbt/                      dbt infrastructure: macros/, generated/, dbt_packages/, data/ (engine)
    docs/                     GENERATED documentation

A UNIT is a product or a reference table. Each unit has an owner, contracts and one `data/` folder
(outside git) with what the runs produce. The domain (owning area) is the `domain` attribute of the ODPS
descriptor, not a folder (ADR 0016). The GSBPM phase each file belongs to is documentation (LAYOUT), not
a folder.

Environment variables:
    STATERA_PROJECT   content repository root (default: search for statera.toml, or content/statera.toml,
                      from the cwd upward, so commands work from any folder of the data repository)
    STATERA_DATA      moves the base of ALL data/ folders (useful in tests)
    STATERA_REGISTRY  changes the location of the editions register
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
import tomllib
from dataclasses import dataclass, field
from functools import cache, cached_property
from pathlib import Path

import yaml

PACKAGE = Path(__file__).resolve().parent
SCHEMAS = PACKAGE / "schemas"
STANDARD_SCHEMAS = SCHEMAS / "standards"
STATERA_SCHEMAS = SCHEMAS / "statera"
DBT_MACROS = PACKAGE / "dbt"

PHASES = {
    1: "Specify needs",
    2: "Design",
    3: "Build",
    4: "Collect",
    5: "Process",
    6: "Analyse",
    7: "Disseminate",
    8: "Evaluate",
}
# Where each thing of a product lives (specification 01): (path in the product, GSBPM phase that asks for
# it, what it is). A single file sits at the root of the product; what comes in several has a folder named
# after what it holds. The phase is documentation: it names no folder.
LAYOUT = (
    ("product.odps.yaml", 1, "the descriptor: what the product is, its ports, distributions and consumers"),
    ("owners.yaml", 1, "who answers for the product, when it is not the shared owners"),
    ("classification.yaml", 1, "the approved classification of each table the repository produces"),
    ("calendar.yaml", 1, "cut-off and release dates of each edition"),
    ("process/", 2, "process.yaml, the product's single process, and what is generated from it (.bpmn, .svg, .html)"),
    ("tables/", 3, "<distribution>.yaml: the tables of each published spreadsheet (contracts, ports, approvals)"),
    ("headers/", 3, "evidence of what the published files of a table really have, period by period"),
    ("contracts/", 5, "one ODCS contract per table, of any layer (4 for the bronze of a source-aligned product)"),
    ("models/", 5, "dbt models (SQL or Python; legacy SPSS or R called from Python)"),
    ("rules/", 5, "business rules, each with its cases"),
    ("macros/", 5, "dbt macros of the product"),
    ("metrics.yaml", 5, "metrics over the product's tables"),
    ("controls.yaml", 6, "controls across editions"),
    ("checks/", 6, "cases/ and dbt-tests/ of the product's checks"),
    ("series.yaml", 7, "the publication series"),
    ("summary.md.j2", 7, "template of the edition's summary"),
    ("indicators.yaml", 8, "quality indicators and action plan"),
    ("data/", None, "what the runs produce, outside version control"),
)
# The Python of a product is not content: it lives in the repository's code package (`[project] code` in
# statera.toml, for example "../src/acme"), in the subpackage named after the product in snake case
# (specification 01): (module, what it is). The package may hold anything else the code needs.
CODE = (
    ("tasks.py", "the product's own Task and Await classes, the steps its process names"),
    ("checks.py", "the product's own Check classes"),
    ("synthetic.py", "SyntheticSource classes that stand in for the source systems"),
)
# Where 0.17 and earlier kept those files, in the product's folder (validation says where each goes now)
OLD_CODE = {"tasks.py": "tasks.py", "checks/checks.py": "checks.py", "synthetic.py": "synthetic.py"}
# What `data/` holds, by what it is (never by phase)
DATA = ("source", "bronze", "work", "checks", "editions", "cuts", "evaluation", "runs")
# Phase folders of the layout before 0.12 (validation says how to move what is still in one)
OLD_PHASE_FOLDERS = ("1-specify", "2-design", "3-build", "4-collect", "5-process", "6-analyse", "7-disseminate",
                     "8-evaluate")  # fmt: skip
TYPE_FOLDERS = {"product": "products", "reference": "references"}
DESCRIPTORS = {"product": "product.odps.yaml"}
ALIGNMENTS = ("source", "aggregate", "consumer")
# Tableau 10 (distinguishable, colorblind-friendly); gray is reserved for reference tables
PRODUCT_PALETTE = (
    "#4E79A7", "#F28E2B", "#59A14F", "#E15759", "#B07AA1",
    "#76B7B2", "#EDC948", "#FF9DA7", "#9C755F", "#3D6B8E",
)  # fmt: skip
REFERENCE_COLOR = "#8C8C8C"
MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
               "october", "november", "december")  # fmt: skip
VISIBILITIES = ("internal", "public")


class ProjectError(RuntimeError):
    """Content repository missing or misconfigured."""


_CODE_PARENTS: dict[str, str] = {}  # code package -> the folder this module put on sys.path for it


def read_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# Product skeleton (specification 01): every product has these files, either with content or with
# `not_applicable: <reason>` or `not_accessible: <reason>`. That way the structure is the same in all of
# them, and a file without content says why, instead of being missing (absence is ambiguous: does it not
# apply, or was it forgotten?). `not_accessible` is for a repository that catalogs what someone else
# produces: the thing exists at the producer, and this repository cannot see it.
SKELETON = {
    "calendar.yaml": "calendar",
    "process/process.yaml": "process",
    "controls.yaml": "controls",
    "series.yaml": "series",
    "indicators.yaml": "indicators",
}


ABSENCES = ("not_applicable", "not_accessible")


def absence(path: Path) -> tuple[str, str] | None:
    """(kind, reason) of a skeleton file that has no content: `not_applicable` (it does not apply to the
    product) or `not_accessible` (it exists at the producer, but this repository cannot see it).
    None if the file does not exist or has content."""
    if not path.exists():
        return None
    data = read_yaml(path)
    if isinstance(data, dict) and len(data) == 1 and next(iter(data)) in ABSENCES:
        kind = next(iter(data))
        return kind, str(data[kind] or "")
    return None


def not_applicable(path: Path) -> str | None:
    """Reason declared in a file that does not apply to the product (`not_applicable: <reason>`);
    None if the file does not exist, has content or declares `not_accessible`."""
    found = absence(path)
    return found[1] if found and found[0] == "not_applicable" else None


@dataclass(frozen=True)
class Unit:
    """Product (dissemination or internal) or reference table."""

    kind: str
    name: str
    folder: Path
    project: Project = field(compare=False, repr=False)

    @property
    def data_root(self) -> Path:
        """The unit's `data/` folder (outside git). With STATERA_DATA, it lives under that base."""
        base = os.environ.get("STATERA_DATA")
        return Path(base).resolve() / TYPE_FOLDERS[self.kind] / self.name if base else self.folder / "data"

    def data(self, what: str) -> Path:
        """`data/<what>/`, by what it holds (DATA): `source` and `bronze` (extraction), `work` (files a task
        of the product writes for an edition), `checks` (results of the analysis), `editions` (the package
        of each edition), `cuts` (the cut manifests of an internal product), `evaluation` and `runs`."""
        if what not in DATA:
            raise ProjectError(f"data/{what}: not one of {', '.join(DATA)}")
        return self.data_root / what

    @property
    def output_data(self) -> Path:
        """Where what the product hands over is kept: `data/cuts/` (internal) or `data/editions/`."""
        return self.data("cuts" if self.internal else "editions")

    @property
    def relative(self) -> str:
        return self.folder.relative_to(self.project.root).as_posix()

    @property
    def urn(self) -> str:
        return f"{self.project.namespace}.{self.name}"

    @property
    def descriptor(self) -> Path | None:
        return self.folder / DESCRIPTORS[self.kind] if self.kind in DESCRIPTORS else None

    @property
    def odps(self) -> dict:
        return self.read(DESCRIPTORS["product"]) or {} if self.kind == "product" else {}

    def custom_property(self, name: str, default=None):
        for item in self.odps.get("customProperties", []) or []:
            if item.get("property") == name:
                return item.get("value")
        return default

    @property
    def alignment(self) -> str:
        """`source` | `aggregate` | `consumer` (default: `consumer`)."""
        return self.custom_property("alignment", "consumer") if self.kind == "product" else "reference"

    @property
    def internal(self) -> bool:
        return self.kind == "product" and self.custom_property("visibility", "public") == "internal"

    def read(self, relative: str):
        """Reads a YAML file of the unit (e.g. 'calendar.yaml'); None if it does not exist or
        declares `not_applicable` or `not_accessible`. The descriptor comes with the output ports of the
        product's presentation tables, which are derived from `tables/<distribution>.yaml` and not written in it,
        and each such distribution with the ports of its tables (04)."""
        path = self.folder / relative
        data = read_yaml(path) if self.has(relative) else None
        if isinstance(data, dict) and relative == DESCRIPTORS.get(self.kind):
            from statera import presentation

            data = presentation.with_ports(self, data)
        return data

    def has(self, relative: str) -> bool:
        """The file exists and has content (declares neither `not_applicable` nor `not_accessible`)."""
        path = self.folder / relative
        return path.exists() and absence(path) is None

    def not_applicable(self, relative: str) -> str | None:
        return not_applicable(self.folder / relative)

    def absence(self, relative: str) -> tuple[str, str] | None:
        """(`not_applicable` | `not_accessible`, reason) of a skeleton file without content."""
        return absence(self.folder / relative)

    def not_accessible(self, relative: str) -> str | None:
        found = self.absence(relative)
        return found[1] if found and found[0] == "not_accessible" else None

    def contracts(self) -> list[Path]:
        return sorted(c for c in self.folder.rglob("*.odcs.yaml") if "data" not in c.parts)

    def processes(self) -> list[Path]:
        """The product's process (one per product), when it has content."""
        return [self.process] if self.process.exists() and absence(self.process) is None else []

    @property
    def process(self) -> Path:
        """`process/process.yaml`: the product's single process, which is also the run plan (specification 05)."""
        return self.folder / "process" / "process.yaml"

    @property
    def runs_folder(self) -> Path:
        """Log of the process runs (duration, state, OpenLineage): input to the evaluation."""
        return self.data("runs")


class Project:
    def __init__(self, root: Path):
        self.root = root.resolve()
        file = self.root / "statera.toml"
        if not file.exists():
            raise ProjectError(f"{file} not found")
        self.config = tomllib.loads(file.read_text(encoding="utf-8"))

    def __repr__(self) -> str:
        return f"Project({self.root})"

    # --- identity --------------------------------------------------------------------------
    def _section(self, name: str) -> dict:
        return self.config.get(name, {})

    @property
    def name(self) -> str:
        return self._section("project").get("name", self.root.name)

    @property
    def organization(self) -> str:
        return self._section("project").get("organization", "")

    @property
    def acronym(self) -> str:
        return self._section("project")["acronym"]

    @property
    def namespace(self) -> str:
        return self._section("project")["namespace"]

    @property
    def required_version(self) -> str | None:
        """Statera versions this repository accepts (`[project] required_version`, e.g. ">=0.4,<0.5")."""
        return self._section("project").get("required_version")

    @property
    def conventions(self) -> dict:
        """Data convention columns ([conventions] in statera.toml): the reference period column and the
        cut-off date column. Column names belong to the content (in its language); the default is English."""
        c = self._section("conventions")
        return {
            "period_column": c.get("period_column", "period"),
            "cut_date_column": c.get("cut_date_column", "cut_date"),
            "valid_from_column": c.get("valid_from_column", "valid_from"),
            "valid_to_column": c.get("valid_to_column", "valid_to"),
        }

    @property
    def month_names(self) -> list[str]:
        """The twelve month names as the organization writes them in file and folder names
        ([conventions] month_names; default English). Used by the `{month}` token of a distribution's
        `files` pattern (statera.coverage)."""
        return [str(m) for m in self._section("conventions").get("month_names", MONTH_NAMES)]

    @property
    def synthetic(self) -> bool:
        return bool(self._section("project").get("synthetic", False))

    @property
    def code(self) -> Path | None:
        """The repository's Python package: `[project] code`, a folder relative to this root (for example
        "../src/acme"). Each product's own classes are in the subpackage named after it, in snake case
        (`acme/monthly_sales/tasks.py`); the content repository holds no Python of the process (01). None
        when the repository has no code of its own."""
        declared = self._section("project").get("code")
        return (self.root / declared).resolve() if declared else None

    def code_package(self) -> str | None:
        """The name of the code package, made importable: its parent folder goes on `sys.path`, so the
        process and the repository's own tests import the same modules (`acme.monthly_sales.tasks`). When a
        package of the same name was imported from another place (two repositories in one process, as in
        the framework's tests), its modules are forgotten first."""
        code = self.code
        if code is None:
            return None
        name, parent = code.name, str(code.parent)
        if _CODE_PARENTS.get(name) != parent:
            if _CODE_PARENTS.get(name) in sys.path:
                sys.path.remove(_CODE_PARENTS[name])
            loaded = sys.modules.get(name)
            elsewhere = str(code) not in {str(Path(p).resolve()) for p in getattr(loaded, "__path__", [])}
            if loaded is not None and elsewhere:
                for module in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
                    del sys.modules[module]
            if parent not in sys.path:
                sys.path.insert(0, parent)
            _CODE_PARENTS[name] = parent
            importlib.invalidate_caches()
        return name

    # --- units -----------------------------------------------------------------------------
    @cached_property
    def units(self) -> list[Unit]:
        found = []
        for kind, folder in TYPE_FOLDERS.items():
            base = self.root / folder
            if not base.is_dir():
                continue
            for sub in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
                if kind in DESCRIPTORS and not (sub / DESCRIPTORS[kind]).exists():
                    continue
                if kind == "reference" and not any(sub.glob("*.odcs.yaml")):
                    continue
                found.append(Unit(kind, sub.name, sub, self))
        return found

    def _of_type(self, kind: str) -> list[Unit]:
        return [u for u in self.units if u.kind == kind]

    def products(self) -> list[Unit]:
        return self._of_type("product")

    def references(self) -> list[Unit]:
        return self._of_type("reference")

    def unit(self, name: str, kind: str | None = None) -> Unit:
        for u in self.units:
            if u.name == name and (kind is None or u.kind == kind):
                return u
        raise ProjectError(f"Unit '{name}' ({kind or 'any kind'}) not found in {self.root}")

    def product(self, name: str) -> Unit:
        return self.unit(name, "product")

    def unit_of(self, path: Path) -> Unit | None:
        path = path.resolve()
        for u in self.units:
            if path == u.folder or u.folder in path.parents:
                return u
        return None

    def product_colors(self) -> dict[str, str]:
        """One color per product (alphabetical order over a colorblind-safe palette), the same in the dbt
        catalog (`docs.node_color`) and in the generated lineage; reference tables are gray."""
        return {u.name: PRODUCT_PALETTE[i % len(PRODUCT_PALETTE)] for i, u in enumerate(self.products())}

    # --- cross-cutting folders ------------------------------------------------------------
    @property
    def governance(self) -> Path:
        return self.root / "governance"

    @property
    def docs(self) -> Path:
        """Where the generated documentation goes: `docs/`, or the folder `[docs] folder` names (a repository
        whose content is at its root keeps `docs/` for what people write)."""
        return self.root / str(self._section("docs").get("folder", "docs"))

    @property
    def recipes(self) -> Path:
        return self.root / "recipes"

    def query_folders(self) -> list[Path]:
        """`queries/`: every recurring query, by theme; the product it serves is its `product` axis."""
        return [self.root / "queries"]

    def legacy_query_folders(self) -> list[Path]:
        """`products/<p>/queries/` of statera 0.6 and earlier: no longer read (validation says how to move)."""
        return [p.folder / "queries" for p in self.products() if (p.folder / "queries").is_dir()]

    def processes(self) -> list[Path]:
        cross_cutting = sorted((self.governance / "processes").glob("*.yaml"))
        return [*(c for u in self.units for c in u.processes()), *cross_cutting]

    def rule_folders(self) -> list[Path]:
        return [u.folder / "rules" for u in self.units if (u.folder / "rules").is_dir()]

    def owners(self) -> list[Path]:
        """shared-owners.yaml and the owners.yaml of each unit that has one."""
        units = [u.folder / "owners.yaml" for u in self.units]
        return [self.governance / "shared-owners.yaml", *(c for c in units if c.exists())]

    # --- engine and dbt --------------------------------------------------------------------
    @property
    def engine(self) -> dict:
        return {"type": "duckdb", "path": "dbt/data/warehouse.duckdb", **self._section("engine")}

    @property
    def consumption(self) -> dict:
        """[consumption]: where those who only read the data read it from (statera.consume.connection)."""
        return self._section("consumption")

    @property
    def warehouse(self) -> Path:
        base = os.environ.get("STATERA_DATA")
        name = Path(self.engine["path"]).name
        return Path(base).resolve() / "engine" / name if base else self.root / self.engine["path"]

    @property
    def dbt_project(self) -> Path:
        """Folder of dbt_project.yml, packages.yml and profiles.yml: the repository root.

        Models, seeds and tests live in the units; with the project at the root, they are all INSIDE
        the dbt project, as the dbt guide and the tooling (dbt Power User) expect (ADR 0017).
        """
        return self.root

    @property
    def dbt_folder(self) -> Path:
        """dbt infrastructure that does not belong to the units: macros/, generated/, dbt_packages/."""
        return self.root / self._section("dbt").get("folder", "dbt")

    @property
    def dbt_name(self) -> str:
        return self._section("dbt").get("project", self.name.replace("-", "_"))

    @property
    def dbt_profile(self) -> str:
        return self._section("dbt").get("profile", self.name.replace("-", "_"))

    @property
    def dbt_manifest(self) -> Path:
        return self.dbt_project / "target" / "manifest.json"

    @property
    def dbt_results(self) -> Path:
        return self.dbt_project / "target" / "run_results.json"

    # --- register, lineage -------------------------------------------------------------------
    @property
    def edition_registry(self) -> Path:
        default = self._section("registry").get("editions", "../publications")
        return Path(os.environ.get("STATERA_REGISTRY") or self.root / default).resolve()

    @property
    def openlineage_namespace(self) -> str:
        return self._section("openlineage").get("namespace", self.namespace)

    @property
    def data_namespace(self) -> str:
        return f"{self.engine['type']}://{Path(self.engine['path']).name}"

    # --- utilities -------------------------------------------------------------------------
    def rel(self, path: Path) -> str:
        """Path relative to the root; a file of the code package, which is outside it, from the root too
        (`../src/acme/sales/tasks.py`); any other path outside the root, absolute (as in tests)."""
        resolved = path.resolve()
        try:
            return resolved.relative_to(self.root).as_posix()
        except ValueError:
            code = self.code
            if code is not None and resolved.is_relative_to(code):
                return Path(os.path.relpath(resolved, self.root)).as_posix()
            return str(path)

    def data_folders(self) -> list[Path]:
        """What `statera clean` empties: each unit's `data/` and the engine's folder."""
        return [*(u.data_root for u in self.units if u.data_root.exists()), self.warehouse.parent]

    def old_layout(self) -> list[Path]:
        """Phase folders of the layout before 0.12 still in a product folder (specification 01)."""
        base = self.root / TYPE_FOLDERS["product"]
        return sorted(p for name in OLD_PHASE_FOLDERS for p in base.glob(f"*/{name}") if p.is_dir())

    def hook_file(self, specification: str) -> Path | None:
        """The file of a function declared as 'package.module:function' (a module of the code package) or
        'path/file.py:function' (a file, relative to this root); None when it names no existing file."""
        file, _, _ = str(specification).partition(":")
        if file.endswith(".py"):
            path = self.root / file
        elif self.code is not None and file.split(".")[0] == self.code.name:
            path = self.code.parent.joinpath(*file.split(".")).with_suffix(".py")
        else:
            return None
        return path if path.is_file() else None

    def hook(self, specification: str):
        """Loads a function of the repository declared as 'package.module:function' (a module of the code
        package, `[project] code`) or as 'path/file.py:function' (a file, relative to this root)."""
        file, _, function = specification.partition(":")
        if not file.endswith(".py"):
            self.code_package()
            return getattr(importlib.import_module(file), function)
        path = self.root / file
        spec = importlib.util.spec_from_file_location(f"statera_hook_{path.stem}", path)
        if spec is None or spec.loader is None:
            raise ProjectError(f"Hook {specification} could not be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclasses and annotations need the module registered
        spec.loader.exec_module(module)
        return getattr(module, function)

    @property
    def demo(self) -> dict:
        return self._section("demo")


def discover_root(start: Path | None = None) -> Path:
    if os.environ.get("STATERA_PROJECT"):
        return Path(os.environ["STATERA_PROJECT"]).resolve()
    current_ = (start or Path.cwd()).resolve()
    for folder in (current_, *current_.parents):
        if (folder / "statera.toml").exists():
            return folder
        if (folder / "content" / "statera.toml").exists():
            return folder / "content"
    raise ProjectError("statera.toml not found: run the command inside a data repository (or set STATERA_PROJECT)")


@cache
def _load(root: Path, _data: str | None, _registry: str | None) -> Project:
    return Project(root)


def current() -> Project:
    """The project of the current directory. Reloads if the environment variables change (tests)."""
    return _load(discover_root(), os.environ.get("STATERA_DATA"), os.environ.get("STATERA_REGISTRY"))
