# 05 — Processes and execution

## Format

Each product has **one process**, `<product>/process/process.yaml`: a YAML file mirroring BPMN 2.0
one-to-one (schema `process`), from which `statera sync` generates, next to it, `process/process.bpmn`,
the diagram `process.svg` and the interactive viewer `process.html` (the documentation links to them).
There is no separate as-is and to-be: the process in the repository is the one the executor runs; the
history of how it was done before is in git.

The generated diagram uses the default BPMN sizes (tasks 100×80) and flows that run at least 20px straight
out of and into each shape, so it passes the layout rules of BPMN editors' linters. A data repository has a
`.bpmnlintrc` (created by `statera init`) that keeps the modeling defaults and turns off one layout hint,
`flow-target-alignment`: a flow from one lane to another always changes height, because each lane is a band.

Element types use the names from the OMG specification (`startEvent`, `serviceTask`, `userTask`,
`exclusiveGateway`, `dataStoreReference`…); what belongs to the standard goes in the `statera` block of
each task:

| Attribute | Values |
|---|---|
| `type` | `automatic` · `semi-automatic` · `manual`: who does the task. Not the `type` of the element, which is the BPMN one (`serviceTask`, `userTask`) |
| `gsbpm` | Sub-process(es): `4.3`, `5.1-5.7`, `6.4;7.2` |
| `durationMin` | Expected duration per edition (minutes) |
| `implementation` | The name of a `Task` class, the framework's or the product's (see Extension classes) |
| `models` | With `DbtBuild`: the models to build, with everything upstream of them |
| `exception` | `true` for tasks off the normal path |
| `awaits` | On an `intermediateCatchEvent`: the name of an `Await` class, which says whether the wait is over (e.g. `PinCut`, the cut released, 09) |
| `params` | Parameters given to the implementation (`ctx.params`) |
| `checks` | On a gate: the controls (ids in `controls.yaml`) it runs; all of them when absent |

Flows leaving gateways **must** have a `condition` (in an executable process): the status of the
last task that makes the executor follow that flow. In the generated BPMN it becomes
`<conditionExpression xsi:type="tFormalExpression">${status == 'ok'}</conditionExpression>`, which
comes back to the YAML on import. Data stores may have an `asset` (contract id), used for the
task's lineage datasets.

## Execution

The product's process (`process/process.yaml`) is the execution plan:

| Element | The executor |
|---|---|
| `startEvent` | Starts the edition (OpenLineage run of the edition) |
| Automatic task | Runs the `Task` class, whose outcome (`ok`, `failed` or another the class declares) is the status; records duration and events |
| `exclusiveGateway` | Follows the flow whose `condition` is the status of the last task; after a gate with no `warning` flow, a `warning` follows the `ok` flow |
| Human task (manual or semi-automatic) | Stops and saves the state (`waiting`); `statera resume` completes it with `approved` (or `rejected`, with `--reject`); a semi-automatic task runs its implementation when completed. Approving after an evaluation with alerts requires `--acknowledge-alerts "<note>"` (06) |
| Intermediate event with `awaits` | Asks the `Await` class; if it is not yet time, the edition stays `waiting` on it, and `statera resume` re-evaluates |
| Task with `exception: true` | The edition becomes `blocked`, with the failures recorded |
| `endEvent` | The edition is `done` |

The state of each run is saved in `<product>/data/runs/<period>.state.json` (for a cut, the cut-off date
in place of the period); the task log in `runs.jsonl` and the OpenLineage events in `events.jsonl`, in the
same folder. `statera status`
lists where every product's latest edition (or cut) is: the pending BPMN element, the role of its lane
and the evaluation alerts; `--product` lists every edition of one product.

The last column is the **next edition the calendar expects**: the first edition of the product's
`calendar.yaml` after the latest edition the product has, by run or in the editions register;
in an internal product, the first cut its consumers request after its latest cut, run or released. It is
never earlier than the edition on the same line: an earlier edition of the calendar with no run (the
product started later, or its runs were not kept) is not what comes next. It is read from the calendar
and the register, not from the runs alone, so a product whose runs were deleted (`statera clean`) still
says what comes next. It is marked `due` from its cut-off date on and, in a
dissemination product, `late` after its release date; for these `statera status` prints the `statera run`
that starts them. `—` means the calendar has nothing left to start.

`statera tasks` lists the human tasks of **every edition still open**, in the order of the process, with
the role of the task's lane: `approved` or `rejected` (and when), `waiting` or `blocked` where the edition
stopped (and since when), `not reached` for the ones still to come. Where an edition stopped is listed even
when it is not a human task (the event it awaits, the automatic task that blocked it), and an exception
task only when the edition is blocked at it. For where each edition stopped it gives, by role (with the
role's name and git team, from `governance/roles.yaml`), the command that takes it on: `statera resume`
(with `--acknowledge-alerts` when the evaluation has alerts nobody acknowledged), or `statera run` again
for a blocked edition. `--role` and `--product` narrow the list; `--all` includes the editions done. The
time is that of the last task recorded in `runs.jsonl` (of the edition's start, when it has none yet).

An automatic task that fails with no gateway after it also blocks the edition. Framework tasks:
`Extract` (4.3), `DbtBuild` (5), `Gate` (controls, 6.2), `Package` (6.4, 7.1-7.2), `Deliver` (7.3, below),
`Evaluate` (8.1-8.2) and `Publish` (7.3-7.5). In an internal product, the run is a **cut** (`--cut-date` is given, not the
reference month), and its own steps are the `MarkCut` task and the consumer's `PinCut` await, 09. With
`--with-dependencies`, the run first releases the missing cuts in the input internal products and reuses
those already released. An organization adds its own steps as classes of the product (below).

### Delivering the edition's files

`Deliver` sends the edition's files where the product's **deliveries** say (04): the files its tasks wrote
(`ctx.file`) and, after `Package`, those of the Data Package. Without `params.deliveries` it makes all the
product's deliveries; with it, only those named, so one process can hand the team a copy right after the
approval and send the public channels later. For each delivery it takes the files whose path or name matches
`files` (with the period tokens of the edition), and hands each to the channel of the delivery's target, under
`path`. It fails, and the edition blocks, when a delivery matches no file, when a file changed after the task
recorded it (its SHA-256), when a file reads a table that is not `sharing: broad` and the target's `access`
is `open`, or when the destination already holds another file and the run has no `--force` (replacing a
delivered file is a correction; the same file is left alone). Each file sent goes to the edition's state
(`deliveries`: the delivery, target, channel, destination, SHA-256 and status `delivered`, `unchanged` or
`replaced`) and is an output of the step's OpenLineage run (namespace `delivery://<target>`).

A delivery never transforms a file: what arrives is what the edition holds. A format the channel needs (a PDF
of a slide deck) is produced by a task, recorded like any other file and then delivered.

A target is the environment's, in `statera.toml` (`[delivery.targets.<name>]`, 01), and its `channel` says
how it is reached. `folder` is built in: it copies the file under `root` (default `{data}/delivered/<target>`,
the product's data folder), through a temporary name. Any other channel is a function of the repository
(`[delivery.channels] <name> = "path/file.py:function"`) or of a package (the `statera.delivery_channels`
entry point):

```python
def send(target: dict, source: Path, destination: str, sha256: str, force: bool, project) -> dict:
    """`target`: the target's table of statera.toml, with its `name`; `destination`: the path under it.
    Returns {"url": where the file is now, "status": "delivered" | "unchanged" | "replaced"}."""
```

A credential is never written in `statera.toml`: validation fails when a key such as `password`, `token` or
`secret` does not hold `env:<VARIABLE>`, and the channel reads the variable.

`release: immediate` is the only release a delivery has for now: the files go as soon as the step runs. A
delivery that waits for the release date and time of the calendar (an embargo) is not supported yet.

## Extension classes

Every step of a process, the framework's and the products', is a **class** that extends one of four
abstractions. The class declares what it does (GSBPM sub-process, tables read and written, possible
outcomes); validation checks those declarations against the process and the contracts **without
running anything**, and the executor gives the class a context instead of the whole edition.

| Abstraction | BPMN element | Method | Lives in |
|---|---|---|---|
| `Task` | `serviceTask`; the automatic part of a semi-automatic `userTask` | `run(ctx) -> TaskResult` | `tasks.py` |
| `Check` | none: it runs inside a `Gate` (a `Task`) | `evaluate(ctx) -> CheckResult` | `checks.py` |
| `Await` | `intermediateCatchEvent` | `ready(ctx) -> bool` | `tasks.py` |
| `SyntheticSource` | none: it feeds tests and demos | `generate(ctx, fault) -> dict[str, int]` | `synthetic.py` |

Those modules are **not in the content**: they are in the product's subpackage of the repository's code
package (01, "The code package"): for the product `monthly-sales` and `code = "../src/acme"`,
`src/acme/monthly_sales/tasks.py`. It is an ordinary package, so the modules import one another as usual
(`from .channels import workbook` in `tasks.py`, `from ..common import land` for what products share).
Code too large for one file (the renderers of a workbook, a slide deck and a report, say) lives in other
modules of the subpackage; a class defined there and imported into one of the three is the product's.
Validation and the executor import the product's modules again when one of them changes. What the code
reads of the product's configuration (YAML, templates) stays in the content: `ctx.content` is the
product's folder.

The four classes, their contexts and results are the **public extension API**, exported by
`statera.extend`. It follows semantic versioning: a name is removed or a signature changes
only after one minor version in which the old form still works and raises a deprecation warning.

### Task

```python
from statera.extend import Task, TaskContext, TaskResult


class Deduplicate(Task):
    """Removes the records sent twice by the source system."""

    gsbpm = "5.3"
    inputs = ["bronze.records"]  # contract tables read (physical names)
    outputs = ["silver.records_unique"]  # contract tables written
    outcomes = {"ok", "failed"}  # the default; a task may declare others, e.g. "partial"

    def run(self, ctx: TaskContext) -> TaskResult:
        records = ctx.read("bronze.records")
        ...
        ctx.write("silver.records_unique", unique)
        return TaskResult.ok(rows=len(unique))
```

- `TaskContext` is read-only about the run (`product`, `period`, `cut_date`, `run_id`, `params` from the
  task's `statera.params` in the process) and gives `read(table, columns=None, where=None)`,
  `write(table, df)`, `folder` (the task's folder for the edition, in the product's `data/`, 01),
  `file(name, title, description)` and `log(message)`. `read` and `write` **must** refuse tables the class
  did not declare: OpenLineage inputs and outputs come from the declarations, so lineage is right by
  construction.
- `file(name)` gives the path where the task writes a file of the edition (`folder / name`). When the task
  ends without failing, the executor records each file handed out that exists — task, path, size, SHA-256
  and the tables the task declares reading — in the edition's state (`files`) and as outputs of the task's
  OpenLineage run. The files of a dissemination task (phase 7) are in the edition's package, and the
  `Package` step keeps them and lists them in the Data Package (04), so a product's own tasks that write a
  workbook, a slide deck or a report run before it. A document is not a table: it has no contract.
- `TaskResult` carries the `outcome` (one of `outcomes`), a message and metrics recorded in
  `runs.jsonl`. An outcome outside `outcomes` fails the task. A raised exception is outcome `failed`
  with the message.
- A task **must** be idempotent for the same product, period and cut-off date: running it again gives
  the same result.
- Tables in the engine that come from SQL or from a transformation of other tables **should** be dbt
  models (phase 5); a `Task` is for what is not a model (extraction, packaging, publication, calls to
  other systems).

### Check and Gate

```python
from statera.extend import Check, CheckContext, CheckResult


class SeasonalityBreak(Check):
    """The month deviates from the same month in previous years beyond the tolerance."""

    severity = "warning"  # "error" blocks the edition; "warning" is recorded

    def evaluate(self, ctx: CheckContext) -> CheckResult:
        current, previous = ctx.current("by-uf"), ctx.previous("by-uf")
        ...
        return CheckResult.warn("SP deviates 34% from the 3-year mean", rows=deviating)
```

Checks are not nodes of the process: a **gate** is a `Task` (the framework's `Gate`, or a subclass)
followed by an exclusive gateway, and it runs a list of checks. A gate's outcomes are `ok`, `warning`
and `failed`: `failed` when any check of severity `error` fails, `warning` when any check warns or a
check of severity `warning` fails, `ok` otherwise. The framework's gate of phase 6 also runs the contract
verifications and reads the dbt test results.

Checks are configured in `controls.yaml`, by class and with their parameters:

```yaml
controls:
  - {id: CK-01, check: RevisionBetweenEditions, port: by-uf, key: [period, uf_abbr], measures: [records]}
  - {id: CK-02, check: SeasonalityBreak, port: by-uf, tolerance: 0.25}
```

and the gate lists them in the process: `statera: {implementation: Gate, checks: [CK-01, CK-02]}`.
`CheckContext` adds `current(port)` and `previous(port)` (the same port in the previous published
edition) and `params` (the control's entry in controls.yaml). The framework has two checks of its own,
`RevisionBetweenEditions` and `Outlier` (06).

Each check of a product **must** have cases in `checks/cases/<Check>.yaml`: input tables, the
control's parameters and the expected verdict. `statera validate` (group `checks`), and so `statera check`,
runs them like the rule cases (01), without the engine:

```yaml
check: NoRecordsLost                # optional; default: the file stem
cases:
  - id: records-lost
    period: "2026-02"
    params: {port: by-uf, key: [period, uf_abbr], measure: records}   # as in controls.yaml
    current: {by-uf: [{period: "2026-01", uf_abbr: SP, records: 150}]}
    previous: {by-uf: [{period: "2026-01", uf_abbr: SP, records: 192}]}  # omitted port: no previous edition
    expected: failed                # ok | warning | failed: the CheckResult verdict
    message: "192 -> 150"           # optional: must appear in the message
```

The framework's checks need no cases.

### Await

```python
class PartnerFileArrived(Await):
    """The partner's monthly file is in the inbox."""

    def ready(self, ctx: TaskContext) -> bool:
        return (ctx.folder / "inbox" / f"{ctx.period}.csv").exists()
```

While `ready` returns `False`, the edition stays `waiting` on the event and `statera resume`
re-evaluates it. The framework's cut wait becomes the `PinCut` await (09).

### SyntheticSource

```python
class FooSystem(SyntheticSource):
    """The Foo System: one record per request, some received after the cut."""

    sources = ["bronze.foo_records"]  # the bronze contracts it stands in for
    faults = {"distribution"}  # faults it can inject to exercise the checks

    def generate(self, ctx, fault: str | None = None) -> dict[str, int]: ...
```

`SyntheticContext` gives `project`, `product`, `references` (also regenerate the synthetic reference
tables) and `source_folder` (`data/source`, where the extraction reads). `statera synthetic`
runs the synthetic sources of every product (or `--product <name>`), in dependency order (the internal
products a product reads come first), and prints what each generated; `statera demo` runs it first.
`--fault` accepts only faults that some source declares, and is given only to the sources that declare it.

### Binding to the process

The process refers to a class **by name** (`implementation: Deduplicate`, `awaits: PartnerFileArrived`).
The name is resolved in the product first (the files listed in the table above), then in the framework.
Classes are discovered from those fixed files only; a class name is unique in its product.

A product **may** override a framework class: a product class with the same name as a framework class
**must** subclass it, so the declarations and the contract of the step are kept. A product class with
any other name is a new step.

### Validation

Validation **must** fail, without running any class, when:

- an `implementation` or `awaits` names no class, a class of the wrong abstraction, or anything that is not
  a class name (a function, a command);
- a product class shadows a framework class without subclassing it;
- the `gsbpm` of the class differs from the task's in the process;
- a gateway after a task tests a condition that is not among the task's `outcomes` (for a gate: `ok`,
  `warning`, `failed`);
- a declared input or output table has no contract, or the task writes to a layer the product does not
  own (09);
- a check listed by a gate has no entry in controls.yaml, or a product check has no cases;
- a `--fault` used in CI is not declared by any synthetic source.
