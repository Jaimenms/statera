# Extending

This guide covers the classes a product writes against `statera.extend` and what each module of the
framework does; it is for those who write a product's own tasks and checks, or work on the framework.

Back to the [README](../README.md).

A process names its steps by class: the framework's (`Extract`, `DbtBuild`, `Gate`, `Package`, `Publish`,
`Evaluate`, `MarkCut`, `PinCut`) or the product's own, written against `statera.extend`
([specification 05](../specification/05-processes-and-execution.md)):

```python
from statera.extend import Check, CheckContext, CheckResult


class NoRecordsLost(Check):  # products/bar/checks/checks.py, with cases in checks/cases/NoRecordsLost.yaml
    """For every key released in the previous edition, the number of records must not decrease."""

    def evaluate(self, ctx: CheckContext) -> CheckResult: ...
```

`Task` and `Await` classes go in `tasks.py`, `Check` classes in `checks/checks.py` (listed in
`controls.yaml` and run by a `Gate`) and `SyntheticSource` classes in `synthetic.py`
(`statera synthetic`). Validation checks what the classes declare (GSBPM sub-process, tables, outcomes)
against the process and the contracts without running them.

## What the framework does

| GSBPM phase | Module | What |
|---|---|---|
| 1 | `project`, `contracts`, `classification`, `governance` | Reads `statera.toml`, discovers the products; ODCS contracts; classification; generated CODEOWNERS |
| 2 | `design` | One process per product, in YAML mirroring BPMN 2.0 (`process/process.yaml`); generated `.bpmn`, SVG and viewer |
| 4 | `collect` | Incremental extraction in batches; immutable cuts with a manifest |
| 5 | `process` | dbt project generated from the products; rules with cases (SQL and Python); legacy code (SPSS via PSPP, R) |
| 6 | `analyse` | Contracts checked against the engine; controls; statistical disclosure control (cell suppression, k-anonymity) |
| 7 | `disseminate` | Edition package (CSV, xlsx, summary, Data Package, CKAN) and editions register |
| 8 | `evaluate` | Quality indicators and action plan; alerts acknowledged before approval, or blocking |
| — | `extend` | The public extension API: `Task`, `Check`, `Await` and `SyntheticSource`, the classes every process step extends (the framework's and the products') |
| — | `consume` | Library (Ibis): catalog, published editions, cuts, metrics, queries, recipes |
| — | `copilot` | Optional: plain-language questions answered with a checked command or SQL, by a local model |
