# Extending

This guide covers the classes a product writes against `statera.extend` and what each module of the
framework does; it is for those who write a product's own tasks and checks, or work on the framework.

Back to the [README](../README.md).

A process names its steps by class: the framework's (`Extract`, `DbtBuild`, `Gate`, `Package`, `Deliver`, `Publish`,
`Evaluate`, `MarkCut`, `PinCut`) or the product's own, written against `statera.extend`
([specification 05](../specification/05-processes-and-execution.md)):

```python
from statera.extend import Check, CheckContext, CheckResult


class NoRecordsLost(Check):  # src/foo_bar/bar/checks.py, with cases in products/bar/checks/cases/NoRecordsLost.yaml
    """For every key released in the previous edition, the number of records must not decrease."""

    def evaluate(self, ctx: CheckContext) -> CheckResult: ...
```

`Task` and `Await` classes go in `tasks.py`, `Check` classes in `checks.py` (listed in `controls.yaml` and
run by a `Gate`) and `SyntheticSource` classes in `synthetic.py` (`statera synthetic`). None of them is in
`content/`: they are in the product's subpackage of the repository's code package, which `statera.toml`
names (`[project] code = "../src/foo_bar"`; the product `bar` is `src/foo_bar/bar/`). It is an ordinary
package: the rest of the product's code goes in other modules of the subpackage
(`from .channels import workbook`), a class defined there and imported into `tasks.py` is the product's,
and the repository's tests import the same modules (`from foo_bar.bar.checks import NoRecordsLost`, with
`pythonpath = ["src"]` in pytest's configuration). The configuration the code reads (YAML, templates)
stays in the product's folder, which a task finds in `ctx.content`.

A task that writes a document of the edition asks the context where to write it, so the edition records it
with its lineage and the `Package` step lists it in the Data Package:

```python
class WriteWorkbook(Task):  # src/foo_bar/bar/tasks.py, or a module it imports
    gsbpm = "7.2"
    inputs = ["gold.bar_by_region", "ref.region"]  # a dissemination task reads only gold and reference tables

    def run(self, ctx: TaskContext) -> TaskResult:
        data = ctx.read("gold.bar_by_region", where=f"period <= '{ctx.period}'")
        workbook.write(ctx.file(f"bar-{ctx.period}.xlsx", title="Tables"), data)
        return TaskResult.ok()
``` Validation checks what the classes declare (GSBPM sub-process, tables, outcomes)
against the process and the contracts without running them.

The task writes the file; it does not send it anywhere. Where the files go is declared in the product
(`deliveries`), and the `Deliver` step sends them after the approval. A channel the framework does not have (an
SFTP server, a SharePoint library) is a function of the repository, named in `statera.toml`:

```python
def send(target, source, destination, sha256, force, project) -> dict:  # channels/sharepoint.py
    """Uploads `source` to `destination` under the target; the credential comes from os.environ."""
    ...
    return {"url": url, "status": "delivered"}
```

## What the framework does

| GSBPM phase | Module | What |
|---|---|---|
| 1 | `project`, `contracts`, `classification`, `governance` | Reads `statera.toml`, discovers the products; ODCS contracts; classification; generated CODEOWNERS |
| 2 | `design` | One process per product, in YAML mirroring BPMN 2.0 (`process/process.yaml`); generated `.bpmn`, SVG and viewer |
| 4 | `collect` | Incremental extraction in batches; immutable cuts with a manifest |
| 5 | `process` | dbt project generated from the products; rules with cases (SQL and Python); legacy code (SPSS via PSPP, R) |
| 6 | `analyse` | Contracts checked against the engine; controls; statistical disclosure control (cell suppression, k-anonymity) |
| 7 | `disseminate` | Edition package (CSV, xlsx, summary, Data Package, CKAN), delivery of the edition's files to their targets and editions register |
| 8 | `evaluate` | Quality indicators and action plan; alerts acknowledged before approval, or blocking |
| — | `extend` | The public extension API: `Task`, `Check`, `Await` and `SyntheticSource`, the classes every process step extends (the framework's and the products') |
| — | `consume` | Library (Ibis): catalog, published editions, cuts, metrics, queries, recipes |
| — | `copilot` | Optional: plain-language questions answered with a checked command or SQL, by a local model |
