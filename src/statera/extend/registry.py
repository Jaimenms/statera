"""Finding the classes a process names: in the product first, then in the framework (specification 05).

A product's classes are found in fixed modules only: `tasks.py` (Task, Await), `checks.py` (Check) and
`synthetic.py` (SyntheticSource). A class name is unique in its product; a product class with the name of
a framework class must subclass it.

Those modules are not in the content repository: they are in the repository's code package (`[project] code`
in statera.toml, for example "../src/acme"), in the subpackage named after the product in snake case
(`acme/monthly_sales/tasks.py`). It is an ordinary package, imported by its own name: its modules import
one another as usual (`from .channels import spreadsheet`, `from ..common import landing`), and the
repository's tests import the same modules the process runs. A class defined in another module of the
product's subpackage and imported into one of the three counts as the product's.
"""

from __future__ import annotations

import importlib
import inspect
import sys
from dataclasses import dataclass, field
from pathlib import Path

from statera.extend import framework
from statera.extend.base import ABSTRACTIONS, Await, Check, SyntheticSource, Task
from statera.project import CODE, OLD_CODE


class ExtensionError(LookupError):
    """A process or a control names a class that does not exist, or of the wrong kind."""


@dataclass
class ProductClasses:
    classes: dict[str, type] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)  # class name -> file that defines it
    problems: list[str] = field(default_factory=list)  # duplicates, shadowing, import errors


EXTENSION_FILES = tuple(name for name, _ in CODE)  # tasks.py, checks.py, synthetic.py


def code_folder(unit) -> Path | None:
    """The product's subpackage of the repository's code package: `<code>/<product in snake case>/`. None when
    the repository declares no code package."""
    code = unit.project.code
    return code / unit.name.replace("-", "_") if code else None


def extension_file(unit, name: str) -> Path | None:
    """Where the product's `tasks.py`, `checks.py` or `synthetic.py` is (whether or not it exists)."""
    folder = code_folder(unit)
    return folder / name if folder else None


def product_files(unit) -> list[Path]:
    folder = code_folder(unit)
    return [folder / name for name in EXTENSION_FILES if (folder / name).exists()] if folder else []


def misplaced(unit) -> list[tuple[Path, str]]:
    """(file, where it goes) of the Python that 0.17 and earlier kept in the product's folder."""
    folder = code_folder(unit)
    target = unit.project.rel(folder) if folder else f"<code>/{unit.name.replace('-', '_')}"
    return [(unit.folder / old, f"{target}/{new}") for old, new in OLD_CODE.items() if (unit.folder / old).exists()]


_STAMPS: dict[str, int | None] = {}  # module of a product's package -> mtime (ns) of its file when imported


def package_name(unit) -> str:
    """The product's package: `<code package>.<product in snake case>`."""
    return f"{unit.project.code_package()}.{unit.name.replace('-', '_')}"


def _module_name(unit, path: Path) -> str:
    return f"{package_name(unit)}.{path.stem}"


def _mtime(module) -> int | None:
    file = getattr(module, "__file__", None)
    return Path(file).stat().st_mtime_ns if file and Path(file).exists() else None


def _modules_of(package: str) -> list[str]:
    return [n for n in list(sys.modules) if n.startswith(package + ".")]


def _forget_if_changed(package: str) -> None:
    """If a module of the product's package changed (or vanished) since this registry imported it, forgets them
    all: the next import reads the product's code again, as it is now. A module somebody else imported (the
    repository's tests) and that this registry never loaded has no stamp, and is left alone."""
    names = _modules_of(package)
    for gone in [n for n in _STAMPS if n.startswith(package + ".") and n not in sys.modules]:
        _STAMPS.pop(gone)
    if any(n in _STAMPS and _mtime(sys.modules[n]) != _STAMPS[n] for n in names):
        for n in names:
            sys.modules.pop(n, None)
            _STAMPS.pop(n, None)
        importlib.invalidate_caches()


def _load(unit, path: Path):
    """Imports an extension file as a module of the product's package (once, until the product's code changes)."""
    package = package_name(unit)
    _forget_if_changed(package)
    module = importlib.import_module(_module_name(unit, path))  # defines the classes; runs no step
    for n in _modules_of(package):
        _STAMPS.setdefault(n, _mtime(sys.modules[n]))
    return module


def _own(obj: type, module, package: str) -> bool:
    """A class of the product: defined in the extension file or in another module of the product's package."""
    return obj.__module__ == module.__name__ or obj.__module__.startswith(package + ".")


def _file_of(obj: type, default: Path) -> Path:
    try:
        return Path(inspect.getfile(obj))
    except (TypeError, OSError):
        return default


def _add(found: ProductClasses, unit, obj: type, path: Path) -> None:
    """Records a class found through the extension file `path` (or the problem with it)."""
    if found.classes.get(obj.__name__) is obj:  # the same class, imported by two extension files
        return
    if obj.__name__ in found.classes:
        found.problems.append(
            f"{unit.name}: class {obj.__name__} defined twice ({unit.project.rel(found.files[obj.__name__])}, "
            f"{unit.project.rel(_file_of(obj, path))}); a class name is unique in its product"
        )
        return
    base = framework.FRAMEWORK.get(obj.__name__)
    if base is not None and not issubclass(obj, base):
        found.problems.append(
            f"{unit.name}: class {obj.__name__} has the name of a framework class but does not subclass it "
            f"(class {obj.__name__}(statera.extend.{base.__name__}))"
        )
    found.classes[obj.__name__] = obj
    found.files[obj.__name__] = path


def product_classes(unit) -> ProductClasses:
    found = ProductClasses()
    files = product_files(unit)
    if not files:
        return found
    package = package_name(unit)
    for path in files:
        try:
            module = _load(unit, path)
        except Exception as error:  # noqa: BLE001 - reported by validation
            found.problems.append(f"{unit.project.rel(path)} does not import: {error}")
            continue
        for obj in vars(module).values():
            if isinstance(obj, type) and issubclass(obj, ABSTRACTIONS) and _own(obj, module, package):
                _add(found, unit, obj, path)
    return found


KIND_NAME = {Task: "Task", Await: "Await", Check: "Check", SyntheticSource: "SyntheticSource"}


def resolve(unit, name: str, kind: type) -> type:
    """The class `name` of the given abstraction: the product's, else the framework's."""
    cls = product_classes(unit).classes.get(name) or framework.FRAMEWORK.get(name)
    if cls is None:
        raise ExtensionError(f"{unit.name}: no class {name} (in the product's tasks.py or checks.py, or the framework)")
    if not issubclass(cls, kind):
        raise ExtensionError(f"{unit.name}: {name} is not a {KIND_NAME[kind]}")
    return cls


def check_class(unit, control: dict) -> type:
    """The Check of a control in controls.yaml: `check: <Class>`."""
    name = control.get("check")
    if not name:
        raise ExtensionError(f"{unit.name}: control {control.get('id')} declares no `check` (the Check class it runs)")
    return resolve(unit, name, Check)
