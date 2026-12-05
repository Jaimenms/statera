"""Finding the classes a process names: in the product first, then in the framework (specification 05).

A product's classes are found in fixed files only: `tasks.py` (Task, Await), `checks/checks.py`
(Check) and `synthetic.py` (SyntheticSource). A class name is unique in its product; a product class
with the name of a framework class must subclass it.

The product's folder is a Python package (`statera_products.<name>_<hash of the folder>`): the extension
files are its modules, so they import the product's other modules with relative imports
(`from .channels import spreadsheet`, `from .tasks import Source` in synthetic.py). A class defined in one of
those modules and imported into an extension file counts as the product's.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.machinery
import importlib.util
import inspect
import re
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path

from statera.extend import framework
from statera.extend.base import ABSTRACTIONS, Await, Check, SyntheticSource, Task


class ExtensionError(LookupError):
    """A process or a control names a class that does not exist, or of the wrong kind."""


@dataclass
class ProductClasses:
    classes: dict[str, type] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)  # class name -> file that defines it
    problems: list[str] = field(default_factory=list)  # duplicates, shadowing, import errors


def product_files(unit) -> list[Path]:
    files = (unit.folder / "tasks.py", unit.folder / "checks" / "checks.py", unit.folder / "synthetic.py")
    return [f for f in files if f.exists()]


PACKAGES = "statera_products"  # the parent of every product's package
_STAMPS: dict[str, int | None] = {}  # module of a product's package -> mtime (ns) of its file when imported


def package_name(unit) -> str:
    """The product's package: its name, made an identifier, and the hash of its folder (two projects with a
    product of the same name, as in the tests, do not share modules)."""
    folder = str(unit.folder.resolve())
    identifier = re.sub(r"\W", "_", unit.name)
    return f"{PACKAGES}.{identifier}_{hashlib.sha1(folder.encode()).hexdigest()[:8]}"


def _package(unit) -> str:
    """Registers the product's folder as a package (without importing anything in it) and gives its name."""
    if PACKAGES not in sys.modules:
        root = types.ModuleType(PACKAGES)
        root.__path__ = []
        sys.modules[PACKAGES] = root
    name = package_name(unit)
    if name not in sys.modules:
        spec = importlib.machinery.ModuleSpec(name, None, is_package=True)
        spec.submodule_search_locations = [str(unit.folder.resolve())]
        sys.modules[name] = importlib.util.module_from_spec(spec)
    return name


def _module_name(unit, path: Path) -> str:
    relative = path.resolve().relative_to(unit.folder.resolve()).with_suffix("")
    return ".".join([_package(unit), *relative.parts])


def _mtime(module) -> int | None:
    file = getattr(module, "__file__", None)
    return Path(file).stat().st_mtime_ns if file and Path(file).exists() else None


def _modules_of(package: str) -> list[str]:
    return [n for n in list(sys.modules) if n.startswith(package + ".")]


def _forget_if_changed(package: str) -> None:
    """If a module of the product's package changed (or vanished) since it was imported, forgets them all: the
    next import reads the product's code again, as it is now."""
    names = _modules_of(package)
    if any(_mtime(sys.modules[n]) != _STAMPS.get(n) for n in names):
        for n in names:
            sys.modules.pop(n, None)
            _STAMPS.pop(n, None)
        importlib.invalidate_caches()


def _load(unit, path: Path):
    """Imports an extension file as a module of the product's package (once, until the product's code changes)."""
    package = _package(unit)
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
    package = _package(unit)
    for path in product_files(unit):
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
        raise ExtensionError(f"{unit.name}: no class {name} (in the product's tasks/checks files or the framework)")
    if not issubclass(cls, kind):
        raise ExtensionError(f"{unit.name}: {name} is not a {KIND_NAME[kind]}")
    return cls


def check_class(unit, control: dict) -> type:
    """The Check of a control in controls.yaml: `check: <Class>`."""
    name = control.get("check")
    if not name:
        raise ExtensionError(f"{unit.name}: control {control.get('id')} declares no `check` (the Check class it runs)")
    return resolve(unit, name, Check)
