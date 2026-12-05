"""statera.extend — the public extension API (specification 05, "Extension classes").

Every step of a process, the framework's and the products', is a class that extends one of four abstractions:

    Task             run(ctx: TaskContext) -> TaskResult          tasks.py
    Check            evaluate(ctx: CheckContext) -> CheckResult   checks.py (run by a Gate)
    Await            ready(ctx: TaskContext) -> bool              tasks.py
    SyntheticSource  generate(ctx, fault) -> dict[str, int]       synthetic.py

The files are the product's, in the repository's code package (`[project] code` in statera.toml): for the
product `monthly-sales` and the package `src/acme`, `src/acme/monthly_sales/tasks.py`. No Python of the
process is in the content repository.

The process names a class (`implementation: Deduplicate`, `awaits: PartnerFileArrived`), resolved in the
product first, then in the framework (Gate, DbtBuild, Extract, Package, Deliver, Publish, MarkCut, Evaluate, PinCut;
checks RevisionBetweenEditions and Outlier). This API follows semantic versioning: a name is removed
or a signature changes only after one minor version in which the old form still works and warns.
"""

from statera.extend.base import (
    Await,
    Check,
    CheckContext,
    CheckResult,
    SyntheticContext,
    SyntheticSource,
    Task,
    TaskContext,
    TaskResult,
    UndeclaredTable,
)
from statera.extend.framework import (
    DbtBuild,
    Deliver,
    Evaluate,
    Extract,
    Gate,
    MarkCut,
    Outlier,
    Package,
    PinCut,
    Publish,
    RevisionBetweenEditions,
)

__all__ = [
    "Await", "Check", "CheckContext", "CheckResult", "SyntheticContext", "SyntheticSource", "Task", "TaskContext",
    "TaskResult", "UndeclaredTable",
    "DbtBuild", "Deliver", "Evaluate", "Extract", "Gate", "MarkCut", "Outlier", "Package", "PinCut", "Publish",
    "RevisionBetweenEditions",
]  # fmt: skip
