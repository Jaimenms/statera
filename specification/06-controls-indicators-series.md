# 06 — Controls, indicators and series

## Controls (`controls.yaml`)

The identity controls of the current edition are dbt SQL tests (`checks/dbt-tests/`).
Those that compare with the previous edition or with the history are declared (`controls`, each with
`id`, `name`, `check` and the check's parameters). `check` names a `Check` class (05): one of the
product's (`checks.py`, in its subpackage of the code package) or one of the framework's:

| Check | Parameters | Result |
|---|---|---|
| `RevisionBetweenEditions` | `port`, `key`, `measures`, `relative_base`, `warning_threshold`, `error_threshold` | Revision per key against the previous published edition; above the error threshold, it blocks |
| `Outlier` | `port`, `measure`, `factor`, `severity` (`warning` · `error`) | Value for the reference month against the historical mean |

The `Gate` task of the process runs them, all or the ones it lists (`checks: [CK-01, CK-02]`).

The revisions table of the first revision control goes into the summary and into the revision
indicator.

## Indicators (`indicators.yaml`)

Each indicator declares a `calculation`, with no product code:

- `{function: <name>, ...}`: generic framework function (`dissemination_lag`,
  `cut_date_lag`, `max_relative_revision` with `control`, `check_failures`,
  `checks_run`, `open_format_files`, `relative_automated_duration`,
  `modeled_manual_hours`);
- `{sql: ...}`: query on the engine, with `{{ period }}`, `{{ cut_date }}` and
  `{{ published('<port>') }}` (the edition's published file).

Alerts (`alert`, with `operator` and `value`) and the action plan (`action_plan`, GSBPM 8.3) go in the
same file; each indicator's `dimension` is one of the quality dimensions of statistical output in the
[European Statistics Code of Practice](https://ec.europa.eu/eurostat/web/quality/european-quality-standards/european-statistics-code-of-practice)
(principles 11 to 15: `relevance`, `accuracy-and-reliability`, `timeliness-and-punctuality`,
`coherence-and-comparability`, `accessibility-and-clarity`), or `efficiency`, for what the edition cost to
make. The evaluation goes to the editions register together
with the approved edition.

### What an alert does

The evaluation task (`Evaluate`, 05) runs in every edition, before the human review. An
indicator in alert:

- **does not stop the edition** by default. The alerts are kept in the edition, shown by
  `statera status` and listed in `evaluation.md`; the next human task **cannot approve** the edition
  until someone **acknowledges** them with a note: `statera resume --acknowledge-alerts "<why the
  edition goes on>"` (rejecting needs no acknowledgement). The acknowledgement (note, who, when, which
  task) goes to the edition's state and to its `evaluation.json`/`.md`, which are published with the
  edition; a new evaluation needs a new acknowledgement. `statera demo` acknowledges as simulated.
- **stops the edition** when the alert is declared `blocking: true`. The evaluation task then
  returns `failed`: the edition follows the exception path modeled after it (a gateway with
  `condition: failed`), or is `blocked`, with the alert among its failures.

```yaml
- id: QI-03
  name: Late declarations in the period
  unit: "%"
  alert: {operator: ">", value: 10}                  # shown; approving requires acknowledging it
- id: QI-07
  name: Published files in open formats
  unit: "%"
  alert: {operator: "<", value: 100, blocking: true}  # the edition does not go on
```

## Series (`series.yaml`)

They describe what **every** edition publishes: file names (`files_per_edition`, with `{port}` and
`{period}`: `tables`, one CSV per output port; `spreadsheet` and `summary`, the workbook and the report the
framework generates, which a product whose own tasks write its workbook and report leaves out), `license`, destination on the open data portal (`open_data_portal`, e.g. a CKAN instance), `main_resource` (the
port that summarizes the edition: its hash goes into the index), revision and correction policies
(`revision_policy`, `correction_policy`) and the path in the editions register (`edition_registry`).
The summary is a Jinja2 template (`summary.md.j2`) that receives the published tables
(`tables[<port>]`), the edition (`edition`), the product (`product`), the revisions (`revisions`) and
the disclosure controls (`controls`), with formatting filters (`thousands` thousands separator, `signed`
explicit sign, `pct` percentage, `brl` Brazilian real currency) and `in_period` (the rows for the edition's
reference month), and the functions `top(rows, column, n)` and `bottom(rows, column, n)` (the n rows with
the largest or smallest values).
