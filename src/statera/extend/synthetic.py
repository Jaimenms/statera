"""Running the synthetic sources of the products (`statera synthetic`, `statera demo`; specification 05).

Each product may stand in for its source systems with `SyntheticSource` classes in its `synthetic.py`, in the
repository's code package (`[project] code`).
They run in dependency order (the internal products a product reads come first), and a `fault` is given only
to the sources that declare it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from statera.extend.base import SyntheticContext, SyntheticSource
from statera.extend.registry import extension_file, product_classes


class SyntheticError(ValueError):
    """No synthetic source to run, a fault no source declares, or a synthetic.py that does not import."""


@dataclass
class Generated:
    """What one synthetic source generated: rows written per table."""

    product: str
    source: str
    counts: dict[str, int] = field(default_factory=dict)
    fault: str | None = None


def ordered_products(project) -> list:
    """The project's products, each after the internal products it reads (ODPS input ports)."""
    from statera.ports import input_products

    ordered, visiting, done = [], set(), set()

    def visit(unit) -> None:
        if unit.name in done or unit.name in visiting:  # a cycle is validation's to report
            return
        visiting.add(unit.name)
        for dependency in input_products(unit):
            visit(dependency)
        visiting.discard(unit.name)
        done.add(unit.name)
        ordered.append(unit)

    for unit in project.products():
        visit(unit)
    return ordered


def sources(project, product: str | None = None) -> list[tuple[object, type[SyntheticSource]]]:
    """(unit, class) of every synthetic source, in dependency order, of the project or of one product."""
    from statera.project import ProjectError

    try:
        units = [project.product(product)] if product else ordered_products(project)
    except ProjectError as error:
        raise SyntheticError(str(error)) from error
    found = []
    for unit in units:
        file = extension_file(unit, "synthetic.py")
        if file is None or not file.exists():
            continue
        classes = product_classes(unit)
        broken = [p for p in classes.problems if project.rel(file) in p]
        if broken:
            raise SyntheticError("; ".join(broken))
        found += [(unit, c) for c in classes.classes.values() if issubclass(c, SyntheticSource)]
    return found


def declared_faults(project, product: str | None = None) -> set[str]:
    return {f for _, cls in sources(project, product) for f in cls.faults}


def run(
    project,
    product: str | None = None,
    fault: str | None = None,
    references: bool = False,
    log: Callable[[str], None] = print,
) -> list[Generated]:
    """Runs the synthetic sources (of every product, or of one) and returns what each generated."""
    found = sources(project, product)
    if not found:
        where = f"product {product} has no" if product else "no product has"
        raise SyntheticError(
            f"{where} synthetic sources: write SyntheticSource classes in the product's synthetic.py, in the code "
            "package (`[project] code` in statera.toml; statera.extend)"
        )
    declared = {f for _, cls in found for f in cls.faults}
    if fault and fault not in declared:
        where = f"product {product}" if product else "any product"
        raise SyntheticError(
            f"fault {fault!r} is not declared by any synthetic source of {where}"
            + (f" (declared: {', '.join(sorted(declared))})" if declared else " (none declares faults)")
        )
    generated = []
    for unit, cls in found:
        injected = fault if fault in cls.faults else None
        ctx = SyntheticContext(project, unit, references=references, log=log)
        counts = cls().generate(ctx, injected) or {}
        generated.append(Generated(unit.name, cls.__name__, dict(counts), injected))
    return generated
