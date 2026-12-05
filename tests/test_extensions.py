"""Extension classes (specification 05): the executor runs Task, Await and Gate classes; validation checks their
declarations without running them; the check cases run like the rule cases."""

import json
import sys
import textwrap

import duckdb
import pytest

from statera import execution, validation
from statera.edition import Edition, read_jsonl
from statera.extend import cases
from statera.extend import checks as extension_checks

TASKS = """
from statera.extend import Await, Task, TaskResult


class Copy(Task):
    \"\"\"Copies the records, multiplying the value by the `factor` parameter.\"\"\"

    gsbpm = "5.3"
    inputs = ["gold.records"]
    outputs = ["gold.records_copy"]

    def run(self, ctx):
        df = ctx.read("gold.records")
        df["value"] = df["value"] * ctx.params["factor"]
        ctx.write("gold.records_copy", df)
        mode = ctx.params.get("mode")
        if mode == "undeclared":
            ctx.read("bronze.records")
        if mode == "outcome":
            return TaskResult.of("partial")
        if mode == "raise":
            raise ValueError("the source system is down")
        return TaskResult.ok(rows=len(df))


class FileArrived(Await):
    \"\"\"The partner's file is in the edition's folder.\"\"\"

    def ready(self, ctx):
        return (ctx.folder / "inbox.csv").exists()
"""

CHECKS = """
from statera.extend import Check, CheckResult


class Threshold(Check):
    \"\"\"The verdict the control asks for (`verdict`), or: the sum of `value` in port `port` up to `limit`.\"\"\"

    severity = "warning"

    def evaluate(self, ctx):
        if "verdict" in ctx.params:
            verdict = ctx.params["verdict"]
            return {"ok": CheckResult.ok("fine"), "warning": CheckResult.warn("look at it"),
                    "failed": CheckResult.fail("too far")}[verdict]
        current, previous = ctx.current(ctx.params["port"]), ctx.previous(ctx.params["port"])
        total = int(current["value"].sum())
        if previous is not None and total < int(previous["value"].sum()):
            return CheckResult.fail(f"{ctx.period}: total fell to {total}")
        if total > ctx.params["limit"]:
            return CheckResult.warn(f"{ctx.period}: total {total} above {ctx.params['limit']}")
        return CheckResult.ok(f"total {total}")
"""

CASES = """
check: Threshold
cases:
  - id: within-the-limit
    period: "2026-01"
    params: {port: totals, limit: 100}
    current: {totals: [{value: 10}, {value: 20}]}
    expected: ok
  - id: above-the-limit
    period: "2026-01"
    params: {port: totals, limit: 10}
    current: {totals: [{value: 10}, {value: 20}]}
    expected: warning
    message: "above 10"
  - id: total-falls
    period: "2026-02"
    params: {port: totals, limit: 100}
    current: {totals: [{value: 1}]}
    previous: {totals: [{value: 5}]}
    expected: failed
"""

CONTRACT = """
apiVersion: v3.1.0
kind: DataContract
id: {id}
name: {table}
version: 1.0.0
status: active
customProperties:
  - {{property: layer, value: {layer}}}
schema:
  - name: {name}
    physicalName: {table}
    properties:
      - {{name: id, logicalType: integer}}
"""


def process(*elements: str, flows: list[str]) -> str:
    lines = [
        "id: Ext_Process",
        "name: Extension classes",
        "lanes:",
        "  - {id: L1, name: Pipeline, role: team-x}",
        "elements:",
        "  - {id: Start, type: startEvent, name: Start, lane: L1}",
        "  - {id: T_X, type: userTask, name: Investigate, lane: L1, statera: {type: manual, gsbpm: '5.3', "
        "durationMin: 60, exception: true}}",
        "  - {id: End, type: endEvent, name: End, lane: L1}",
        *(f"  - {e}" for e in elements),
        "flows:",
        *(f"  - {f}" for f in flows),
    ]
    return "\n".join(lines) + "\n"


def task(tid: str, implementation: str, gsbpm: str = "5.3", extra: str = "", kind: str = "automatic") -> str:
    return (
        f"{{id: {tid}, type: serviceTask, name: {tid}, lane: L1, statera: {{type: {kind}, gsbpm: '{gsbpm}', "
        f"durationMin: 1, implementation: {implementation}{', ' + extra if extra else ''}}}}}"
    )


def write(project, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = project.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


def contract(cid: str, table: str, layer: str) -> str:
    return CONTRACT.format(id=cid, table=table, layer=layer, name=table.split(".")[-1])


SAMPLE = "products/sample"
CODE = "../src/example_org/sample"  # the product's subpackage of the code package


def copy_process(params: str) -> str:
    return process(
        task("T_Copy", "Copy", extra=f"params: {params}"),
        "{id: G, type: exclusiveGateway, name: 'OK?', lane: L1}",
        flows=[
            "{from: Start, to: T_Copy}",
            "{from: T_Copy, to: G}",
            "{from: G, to: End, condition: ok}",
            "{from: G, to: T_X, condition: failed}",
        ],
    )


@pytest.fixture
def warehouse(minimal_project):
    minimal_project.warehouse.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(minimal_project.warehouse))
    con.execute("create schema gold; create schema bronze")
    con.execute("create table gold.records as select * from (values (1, 10), (2, 20)) t(id, value)")
    con.execute("create table bronze.records as select 1 as id")
    con.close()
    write(minimal_project, {f"{CODE}/tasks.py": TASKS})
    return minimal_project


def run_copy(project, params: str):
    write(project, {f"{SAMPLE}/process/process.yaml": copy_process(params)})
    return execution.run("sample", "2026-01")


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------


def test_task_class_reads_and_writes_declared_tables_with_params(warehouse):
    ed = run_copy(warehouse, "{factor: 2}")
    assert ed.status == "done", ed.failures
    con = duckdb.connect(str(warehouse.warehouse), read_only=True)
    assert con.execute("select value from gold.records_copy order by id").fetchall() == [(20,), (40,)]
    con.close()
    runs = read_jsonl(warehouse.product("sample").runs_folder / "runs.jsonl")
    assert next(r for r in runs if r["bpmn_task"] == "T_Copy")["metrics"] == {"rows": 2}


def test_lineage_of_the_task_comes_from_its_declarations(warehouse):
    run_copy(warehouse, "{factor: 2}")
    events = read_jsonl(warehouse.product("sample").runs_folder / "events.jsonl")
    task_events = [ev for ev in events if ev["job"]["name"] == "sample.T_Copy"]
    assert task_events
    for ev in task_events:
        assert [d["name"] for d in ev["inputs"]] == ["gold.records"]
        assert [d["name"] for d in ev["outputs"]] == ["gold.records_copy"]


def test_undeclared_table_fails_the_task(warehouse):
    ed = run_copy(warehouse, "{factor: 2, mode: undeclared}")
    assert (ed.status, ed.pending) == ("blocked", "T_X")
    assert any("UndeclaredTable" in f and "bronze.records" in f for f in ed.failures)


def test_outcome_outside_outcomes_fails(warehouse):
    ed = run_copy(warehouse, "{factor: 2, mode: outcome}")
    assert (ed.status, ed.pending) == ("blocked", "T_X")
    assert any("outcome 'partial' is not among" in f for f in ed.failures)


def test_exception_fails_with_its_message(warehouse):
    ed = run_copy(warehouse, "{factor: 2, mode: raise}")
    assert (ed.status, ed.pending) == ("blocked", "T_X")
    assert any("ValueError: the source system is down" in f for f in ed.failures)


def test_await_class_waits_then_resumes(minimal_project):
    write(
        minimal_project,
        {
            f"{CODE}/tasks.py": TASKS,
            f"{SAMPLE}/process/process.yaml": process(
                "{id: Ev, type: intermediateCatchEvent, name: File, lane: L1, event: message, "
                "statera: {awaits: FileArrived}}",
                flows=["{from: Start, to: Ev}", "{from: Ev, to: End}"],
            ),
        },
    )
    ed = execution.run("sample", "2026-01")
    assert (ed.status, ed.pending) == ("waiting", "Ev")
    folder = minimal_project.product("sample").data("work") / "2026-01"  # no gsbpm on the event: work
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "inbox.csv").write_text("id\n1\n")
    ed = execution.resume("sample", "2026-01")
    assert ed.status == "done"
    assert [h["task"] for h in ed.history] == ["Ev"]


def gate_project(project, controls: str, warning_flow: bool, gate_class: str = "Gate", tasks: str | None = None):
    flows = [
        "{from: Start, to: T_Gate}",
        "{from: T_Gate, to: G}",
        "{from: G, to: End, condition: ok}",
        "{from: G, to: T_X, condition: failed}",
    ]
    elements = [
        task("T_Gate", gate_class, gsbpm="6.2", extra="checks: [CK-01]"),
        "{id: G, type: exclusiveGateway, name: 'OK?', lane: L1}",
    ]
    if warning_flow:
        elements.append(
            "{id: T_W, type: userTask, name: Review, lane: L1, statera: {type: manual, gsbpm: '6.5', "
            "durationMin: 30, exception: true}}"
        )
        flows.append("{from: G, to: T_W, condition: warning}")
    files = {
        f"{SAMPLE}/process/process.yaml": process(*elements, flows=flows),
        f"{CODE}/checks.py": CHECKS,
        f"{SAMPLE}/controls.yaml": f"controls:\n  - {controls}\n",
    }
    if tasks:
        files[f"{CODE}/tasks.py"] = tasks
    write(project, files)


@pytest.mark.parametrize(
    ("controls", "warning_flow", "status", "pending"),
    [
        ("{id: CK-01, check: Threshold, verdict: warning}", True, "blocked", "T_W"),
        ("{id: CK-01, check: Threshold, verdict: warning}", False, "done", None),
        ("{id: CK-01, check: Threshold, verdict: failed}", True, "blocked", "T_W"),  # severity warning: warns
        ("{id: CK-01, check: Threshold, verdict: failed, severity: error}", True, "blocked", "T_X"),
        ("{id: CK-01, check: Threshold, verdict: ok}", True, "done", None),
    ],
)
def test_gate_with_a_product_check(warehouse, controls, warning_flow, status, pending):
    gate_project(warehouse, controls, warning_flow)
    ed = execution.run("sample", "2026-01")
    assert (ed.status, ed.pending) == (status, pending)
    if pending == "T_X":  # the check of severity error failed (not something else)
        assert any("CK-01" in f and "too far" in f for f in ed.failures), ed.failures


OVERRIDE = """
import statera.extend

CALLS = []


class Gate(statera.extend.Gate):
    def run(self, ctx):
        CALLS.append(ctx.period)
        return super().run(ctx)
"""


def test_product_class_overrides_a_framework_class(warehouse):
    from statera.extend import registry

    gate_project(warehouse, "{id: CK-01, check: Threshold, verdict: ok}", False, tasks=OVERRIDE)
    ed = execution.run("sample", "2026-01")
    assert ed.status == "done"
    cls = registry.resolve(warehouse.product("sample"), "Gate", registry.Task)
    assert cls.__module__ != "statera.extend.framework"
    assert sys.modules[cls.__module__].CALLS == ["2026-01"]


def test_a_function_or_dbt_build_as_implementation_does_not_run(minimal_project):
    """Up to 0.11 a step could be `py:<module>.<function>` or `dbt:build`: only a class name runs."""
    edit(minimal_project, PROCESS_FILE, "implementation: Record", "implementation: 'py:testing_steps.record'")
    with pytest.raises(execution.InvalidProcess, match="no longer accepted.*a Task class"):
        execution.run("sample", "2026-01", approve=True)


# ---------------------------------------------------------------------------
# Static validation
# ---------------------------------------------------------------------------


def failures(project) -> list[str]:
    return [message for ok, message in extension_checks.findings(project) if not ok]


def clean_project(project):
    """A consistent product: a Task with contracts in the layer it owns, a gate with a cased check."""
    write(
        project,
        {
            f"{CODE}/tasks.py": TASKS,
            f"{SAMPLE}/contracts/records.odcs.yaml": contract("gold-records", "gold.records", "gold"),
            f"{SAMPLE}/contracts/copy.odcs.yaml": contract("gold-copy", "gold.records_copy", "gold"),
            f"{SAMPLE}/checks/cases/Threshold.yaml": CASES,
        },
    )
    gate_project(project, "{id: CK-01, check: Threshold, verdict: ok}", True)
    proc = (project.root / SAMPLE / "process/process.yaml").read_text()
    proc = proc.replace(
        "  - {from: Start, to: T_Gate}", "  - {from: Start, to: T_Copy}\n  - {from: T_Copy, to: T_Gate}"
    )
    proc = proc.replace("flows:", "  - " + task("T_Copy", "Copy", extra="params: {factor: 2}") + "\nflows:")
    write(project, {f"{SAMPLE}/process/process.yaml": proc})


def edit(project, rel: str, old: str, new: str) -> None:
    path = project.root / rel
    text = path.read_text()
    assert old in text, old
    path.write_text(text.replace(old, new))


PROCESS_FILE = f"{SAMPLE}/process/process.yaml"


def test_clean_extensions_have_no_failures(minimal_project):
    clean_project(minimal_project)
    assert failures(minimal_project) == []
    oks = [m for ok, m in extension_checks.findings(minimal_project) if ok]
    assert any("sample: extension classes declared consistently" in m for m in oks)


def test_the_fixture_project_has_no_failures(minimal_project):
    assert failures(minimal_project) == []


@pytest.mark.parametrize(
    "key, old, message",
    [
        ("implementation", "dbt:build", "`implementation: dbt:build` is no longer accepted, a step is named by "
         "its class: use DbtBuild"),
        ("implementation", "dbt:bar_uf_monthly", "use DbtBuild, with the models to build in `models`"),
        ("implementation", "py:statera.disseminate.step", "`implementation: py:statera.disseminate.step` is no "
         "longer accepted, a step is named by its class: use Package"),
        ("implementation", "py:testing_steps.record", "use the name of a Task class (statera.extend) written in "
         "the product's tasks.py (in the code package)"),
        ("awaits", "py:statera.collect.pin_cut", "`awaits: py:statera.collect.pin_cut` is no longer accepted, a "
         "step is named by its class: use PinCut"),
        ("awaits", "py:inbox.arrived", "use the name of an Await class (statera.extend) written in the product's "
         "tasks.py"),
    ],
)  # fmt: skip
def test_a_function_or_dbt_build_is_refused_with_what_to_write_instead(minimal_project, key, old, message):
    """The forms of statera 0.5 (`py:<module>.<function>`, `dbt:build`) fail validation, naming the class."""
    from statera.design import processes

    rel = "products/consumer/process/process.yaml"
    current = "awaits: PinCut" if key == "awaits" else "implementation: Record"
    edit(minimal_project, rel, current, f"{key}: '{old}'")
    errors = processes.validate_structure(processes.load(minimal_project.root / rel))
    assert len(errors) == 1 and message in errors[0], errors
    manifest = {"nodes": {}, "sources": {}}
    reported = [f.message for f in validation.check_processes(minimal_project, manifest) if not f.ok]
    assert any(rel in m and message in m for m in reported), reported


def test_a_control_type_is_refused_with_the_check_to_name(minimal_project):
    """`type: revision-between-editions` (statera 0.5) is no longer an alias of `check:`."""
    write(minimal_project, {f"{SAMPLE}/controls.yaml": "controls:\n  - {id: CK-01, type: outlier, port: p}\n"})
    expected = "CK-01 `type: outlier` is no longer accepted: use `check: Outlier`"
    assert any(expected in m for m in failures(minimal_project)), failures(minimal_project)
    write(minimal_project, {f"{SAMPLE}/controls.yaml": "controls:\n  - {id: CK-01, port: p}\n"})
    assert any("CK-01 declares no `check`" in m for m in failures(minimal_project))


def test_rule_implementation_names_no_class(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "implementation: Copy", "implementation: Kopy")
    assert any("`implementation: Kopy` names no class" in m for m in failures(minimal_project))


def test_rule_implementation_of_the_wrong_abstraction(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "implementation: Copy", "implementation: FileArrived")
    assert any("`implementation: FileArrived` is an Await, not a Task" in m for m in failures(minimal_project))


def test_rule_shadowing_without_subclassing(minimal_project):
    clean_project(minimal_project)
    write(
        minimal_project,
        {f"{CODE}/tasks.py": "from statera.extend import Task\n\n\nclass Publish(Task):\n    pass\n"},
    )
    assert any(
        "class Publish has the name of a framework class but does not subclass it" in m
        for m in failures(minimal_project)
    )


def test_rule_gsbpm_differs(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "id: T_Copy, type: serviceTask, name: T_Copy, lane: L1, statera: {type: "
         "automatic, gsbpm: '5.3'", "id: T_Copy, type: serviceTask, name: T_Copy, lane: L1, statera: {type: "
         "automatic, gsbpm: '7.3'")  # fmt: skip
    assert any("Copy is GSBPM 5.3, the task in the process is 7.3" in m for m in failures(minimal_project))


def test_rule_condition_outside_outcomes(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "{from: T_Copy, to: T_Gate}",
         "{from: T_Copy, to: G0}\n  - {from: G0, to: T_Gate, condition: ok}\n  - {from: G0, to: T_X, condition: partial}")  # fmt: skip
    edit(
        minimal_project,
        PROCESS_FILE,
        "flows:",
        "  - {id: G0, type: exclusiveGateway, name: 'Copied?', lane: L1}\nflows:",
    )
    assert any(
        "gateway G0 after T_Copy tests 'partial', which is not among Copy.outcomes ['failed', 'ok']" in m
        for m in failures(minimal_project)
    )


def test_rule_table_without_contract(minimal_project):
    clean_project(minimal_project)
    (minimal_project.root / SAMPLE / "contracts/records.odcs.yaml").unlink()
    assert any("Copy reads gold.records, which has no contract" in m for m in failures(minimal_project))


def test_rule_output_of_another_product(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, f"{CODE}/tasks.py", 'outputs = ["gold.records_copy"]',
         'outputs = ["gold.records_copy", "bronze.records"]')  # fmt: skip
    assert any(
        "Copy writes bronze.records, whose contract belongs to base-data" in m for m in failures(minimal_project)
    )


def test_rule_output_in_a_layer_the_product_does_not_own(minimal_project):
    clean_project(minimal_project)
    write(minimal_project, {f"{SAMPLE}/contracts/copy.odcs.yaml": contract("x", "gold.records_copy", "bronze")})
    assert any(
        "Copy writes gold.records_copy (layer bronze): a consumer product writes the silver or gold layer" in m
        for m in failures(minimal_project)
    )


def test_rule_a_consumer_product_writes_its_own_silver(minimal_project):
    """A dissemination product contracts the silver tables it builds for its own gold (09)."""
    clean_project(minimal_project)
    write(minimal_project, {f"{SAMPLE}/contracts/copy.odcs.yaml": contract("x", "gold.records_copy", "silver")})
    assert not [m for m in failures(minimal_project) if "layer" in m]


# ---------------------------------------------------------------------------
# Layers a product contracts (09): a consumer may contract its own silver, never as a port nor read by others
# ---------------------------------------------------------------------------


def _layer_problems(project) -> list[str]:
    from statera import validation

    return [f.message for f in validation.check_profile(project) if not f.ok and "layer" in f.message]


def test_a_consumer_product_may_contract_silver_but_not_bronze(minimal_project):
    write(minimal_project, {f"{SAMPLE}/contracts/base.odcs.yaml": contract("silver-base", "silver.base", "silver")})
    assert _layer_problems(minimal_project) == []
    write(minimal_project, {f"{SAMPLE}/contracts/base.odcs.yaml": contract("silver-base", "silver.base", "bronze")})
    assert any("the contracts of this product are 'silver' or 'gold'" in m for m in _layer_problems(minimal_project))


def _port_problems(project) -> list[str]:
    from statera import contracts, validation

    return [f.message for f in validation._ref_units(project, contracts.all_(project)) if not f.ok]


def test_the_silver_of_a_consumer_product_is_not_an_output_port(minimal_project):
    write(
        minimal_project,
        {
            f"{SAMPLE}/contracts/base.odcs.yaml": contract("silver-base", "silver.base", "silver"),
            f"{SAMPLE}/product.odps.yaml": """
                apiVersion: v1.0.0
                kind: DataProduct
                id: sample
                name: Sample product
                status: active
                customProperties:
                  - {property: urn, value: org.example.sample}
                outputPorts:
                  - {name: base, version: 1.0.0, contractId: silver-base}
            """,
        },
    )
    assert any("output 'base' is a silver table; the outputs of a consumer product are gold" in m
               for m in _port_problems(minimal_project))  # fmt: skip


def test_another_product_does_not_read_the_silver_of_a_consumer_product(minimal_project):
    write(minimal_project, {f"{SAMPLE}/contracts/base.odcs.yaml": contract("silver-base", "silver.base", "silver")})
    descriptor = minimal_project.root / "products/consumer/product.odps.yaml"
    descriptor.write_text(
        descriptor.read_text() + "inputPorts:\n  - {name: base, version: 1.0.0, contractId: silver-base}\n"
    )
    assert any("input 'base' reads the silver of the dissemination product sample" in m
               for m in _port_problems(minimal_project))  # fmt: skip


def test_the_layer_of_a_contract_is_the_layer_of_its_dbt_model(minimal_project):
    from statera import contracts, validation

    text = contract("silver-base", "silver.base", "silver").replace(
        "  - {property: layer, value: silver}",
        "  - {property: layer, value: silver}\n  - {property: dbtModel, value: base}",
    )
    write(minimal_project, {f"{SAMPLE}/contracts/base.odcs.yaml": text})
    manifest = {
        "sources": {},
        "nodes": {"model.p.base": {"resource_type": "model", "name": "base", "config": {"meta": {"layer": "gold"}}}},
    }
    messages = [
        f.message for f in validation._ref_contracts(minimal_project, manifest, contracts.all_(minimal_project))
    ]
    assert any("layer 'silver', but dbt model 'base' is in the 'gold' layer" in m for m in messages)
    manifest["nodes"]["model.p.base"]["config"]["meta"]["layer"] = "silver"
    messages = [
        f.message for f in validation._ref_contracts(minimal_project, manifest, contracts.all_(minimal_project))
    ]
    assert not any("dbt model 'base' is in the" in m for m in messages)


def test_rule_gate_lists_a_check_without_control(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "checks: [CK-01]", "checks: [CK-01, CK-09]")
    assert any("T_Gate lists check CK-09, which has no entry in" in m for m in failures(minimal_project))


def test_rule_control_does_not_resolve_to_a_check(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, f"{SAMPLE}/controls.yaml", "check: Threshold", "check: Copy")
    assert any("CK-01 `check: Copy` does not resolve to a Check" in m for m in failures(minimal_project))


def test_rule_product_check_without_cases(minimal_project):
    clean_project(minimal_project)
    (minimal_project.root / SAMPLE / "checks/cases/Threshold.yaml").unlink()
    assert any("sample: check Threshold has no cases" in m for m in failures(minimal_project))


SYNTHETIC = """
from statera.extend import SyntheticSource


class BaseSystem(SyntheticSource):
    sources = ["bronze.records"]
    faults = {"distribution"}

    def generate(self, ctx, fault=None):
        return {}
"""


def test_rule_fault_used_in_ci_is_declared(minimal_project):
    clean_project(minimal_project)
    (minimal_project.root / ".git").mkdir()  # the repository root: where .github/workflows lives
    workflow = "jobs:\n  demo:\n    steps:\n      - run: statera synthetic --fault distribution\n"
    write(
        minimal_project,
        {"../src/example_org/base_data/synthetic.py": SYNTHETIC, ".github/workflows/ci.yml": workflow},
    )
    assert failures(minimal_project) == []
    write(minimal_project, {".github/workflows/demo.yml": "steps:\n  - run: statera synthetic --fault=missing\n"})
    assert any(
        ".github/workflows/demo.yml: `--fault missing` is not declared by any synthetic source" in m
        for m in failures(minimal_project)
    )


def test_validation_puts_the_findings_in_the_processes_group(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, PROCESS_FILE, "implementation: Copy", "implementation: Kopy")
    manifest = {"nodes": {}, "sources": {}}
    found = [f for f in validation.check_processes(minimal_project, manifest) if "Kopy" in f.message]
    assert found and all(f.group == "processes" and not f.ok for f in found)


def test_the_models_of_a_dbt_build_step_exist_in_the_dbt_project(minimal_project):
    """What `dbt:build` checked up to 0.11, now on any step that lists `models` (DbtBuild)."""
    from statera.design import processes

    rel = "products/consumer/process/process.yaml"
    edit(minimal_project, rel, "implementation: Record", "implementation: DbtBuild, models: [stg_a, '+mart_b']")
    processes.sync()  # the links to the dbt project are checked on the generated .bpmn
    manifest = {"nodes": {"model.x.stg_a": {"name": "stg_a", "resource_type": "model"}}, "sources": {}}
    reported = [f.message for f in validation.check_processes(minimal_project, manifest) if not f.ok]
    assert any("T_Compute points to nonexistent dbt model '+mart_b'" in m for m in reported), reported
    assert not any("stg_a" in m for m in reported)


# ---------------------------------------------------------------------------
# Check cases
# ---------------------------------------------------------------------------


def test_check_cases_pass(minimal_project):
    clean_project(minimal_project)
    results = cases.run_check_cases(minimal_project)
    assert [(r.case, r.status) for r in results] == [
        ("within-the-limit", "ok"),
        ("above-the-limit", "ok"),
        ("total-falls", "ok"),
    ]
    findings = validation.check_check_cases(minimal_project)
    assert [(f.group, f.ok) for f in findings] == [("checks", True)]
    assert "3 case(s) of 1 check(s) passed" in findings[0].message


def test_check_cases_fail(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, f"{SAMPLE}/checks/cases/Threshold.yaml", 'message: "above 10"', 'message: "below"')
    edit(minimal_project, f"{SAMPLE}/checks/cases/Threshold.yaml", "expected: failed", "expected: ok")
    edit(minimal_project, f"{SAMPLE}/checks/cases/Threshold.yaml", "current: {totals: [{value: 1}]}",
         "current: {other: [{value: 1}]}")  # fmt: skip
    results = {r.case: r for r in cases.run_check_cases(minimal_project)}
    assert results["within-the-limit"].status == "ok"
    assert results["above-the-limit"].status == "failed"
    assert "does not contain 'below'" in results["above-the-limit"].message
    assert results["total-falls"].status == "failed"
    assert "KeyError" in results["total-falls"].message  # an exception in evaluate fails the case
    findings = validation.check_check_cases(minimal_project)
    assert [f.ok for f in findings] == [False, False]
    assert findings[0].message.startswith("sample: Threshold / above-the-limit:")


def test_check_case_with_a_wrong_verdict(minimal_project):
    clean_project(minimal_project)
    edit(minimal_project, f"{SAMPLE}/checks/cases/Threshold.yaml", "expected: warning", "expected: ok")
    results = {r.case: r for r in cases.run_check_cases(minimal_project)}
    assert results["above-the-limit"].status == "failed"
    assert "verdict 'warning', expected 'ok'" in results["above-the-limit"].message


# ---------------------------------------------------------------------------
# Where a product keeps each contract (01): contracts/<layer>/ for the engine, contracts/files/ for files
# ---------------------------------------------------------------------------


def _folder_problems(project) -> list[str]:
    from statera import validation

    return [f.message for f in validation.check_profile(project) if not f.ok and "move it to contracts/" in f.message]


def _with(table: str, layer: str, production: str) -> str:
    return contract(table.replace(".", "-"), table, layer).replace(
        f"  - {{property: layer, value: {layer}}}", f"  - {{property: layer, value: {layer}}}\n  - {production}"
    )


def test_a_table_in_the_engine_lives_in_the_folder_of_its_layer(minimal_project):
    engine = _with("silver.base", "silver", "{property: dbtModel, value: base}")
    write(minimal_project, {f"{SAMPLE}/contracts/silver/base.odcs.yaml": engine})
    assert _folder_problems(minimal_project) == []
    (minimal_project.root / SAMPLE / "contracts/silver/base.odcs.yaml").unlink()
    write(minimal_project, {f"{SAMPLE}/contracts/gold/base.odcs.yaml": engine})
    assert any("a table in the engine: move it to contracts/silver/base.odcs.yaml" in m
               for m in _folder_problems(minimal_project))  # fmt: skip


def test_a_table_published_in_files_lives_in_contracts_files(minimal_project):
    published = _with("tables.sales", "gold", "{property: externalProduction, value: by the agency}")
    write(minimal_project, {f"{SAMPLE}/contracts/sales.odcs.yaml": published})
    assert any("a table published in files: move it to contracts/files/sales.odcs.yaml" in m
               for m in _folder_problems(minimal_project))  # fmt: skip
    (minimal_project.root / SAMPLE / "contracts/sales.odcs.yaml").unlink()
    write(minimal_project, {f"{SAMPLE}/contracts/files/sales.odcs.yaml": published})
    assert _folder_problems(minimal_project) == []


# ---------------------------------------------------------------------------
# The product's package (05): extension files import the product's other modules
# ---------------------------------------------------------------------------

HELPERS = """
FACTOR = 3


def triple(df):
    df["value"] = df["value"] * FACTOR
    return df
"""

STEPS = """
from statera.extend import Task, TaskResult


class Report(Task):
    \"\"\"Writes a document of the edition from the gold.\"\"\"

    gsbpm = "7.2"
    inputs = ["gold.records"]

    def run(self, ctx):
        df = ctx.read("gold.records", columns=["id"], where="value > 10")
        ctx.file("report/records.csv", title="Records").write_text(df.to_csv(index=False))
        ctx.file("never-written.txt")  # handed out, not written: not recorded
        return TaskResult.ok(rows=len(df))
"""

PACKAGED_TASKS = """
from statera.extend import Task, TaskResult

from .lib.helpers import triple
from .lib.steps import Report  # a class of another module of the product counts as the product's


class Copy(Task):
    gsbpm = "5.3"
    inputs = ["gold.records"]
    outputs = ["gold.records_copy"]

    def run(self, ctx):
        ctx.write("gold.records_copy", triple(ctx.read("gold.records")))
        return TaskResult.ok()
"""

SYNTHETIC_FROM_TASKS = """
from statera.extend import SyntheticSource

from .lib.helpers import FACTOR
from .tasks import Copy


class Records(SyntheticSource):
    \"\"\"Imports from tasks.py, as a module of the same package.\"\"\"

    def generate(self, ctx, fault=None):
        return {"records": FACTOR}
"""


def packaged(project, *steps: str, flows: list[str]):
    write(
        project,
        {
            f"{CODE}/tasks.py": PACKAGED_TASKS,
            f"{CODE}/lib/helpers.py": HELPERS,
            f"{CODE}/lib/steps.py": STEPS,
            f"{CODE}/synthetic.py": SYNTHETIC_FROM_TASKS,
            f"{SAMPLE}/process/process.yaml": process(*steps, flows=flows),
        },
    )
    return execution.run("sample", "2026-01")


def test_extension_files_import_the_products_other_modules(warehouse):
    from statera.extend import registry

    ed = packaged(warehouse, task("T_Copy", "Copy"), flows=["{from: Start, to: T_Copy}", "{from: T_Copy, to: End}"])
    assert ed.status == "done", ed.failures
    con = duckdb.connect(str(warehouse.warehouse), read_only=True)
    assert con.execute("select value from gold.records_copy order by id").fetchall() == [(30,), (60,)]
    con.close()
    found = registry.product_classes(warehouse.product("sample"))
    assert found.problems == []
    assert {"Copy", "Report", "Records"} <= set(found.classes)
    assert found.classes["Copy"].__module__.startswith(registry.package_name(warehouse.product("sample")))


def test_a_task_records_the_files_it_produced_with_their_lineage(warehouse):
    ed = packaged(
        warehouse,
        task("T_Report", "Report", gsbpm="7.2"),
        flows=["{from: Start, to: T_Report}", "{from: T_Report, to: End}"],
    )
    assert ed.status == "done", ed.failures
    [produced] = ed.files
    folder = warehouse.root / produced["folder"]
    assert produced["path"] == "report/records.csv"
    assert (folder / produced["path"]).read_text() == "id\n2\n"  # the read took the columns and the condition
    assert produced["task"] == "T_Report" and produced["inputs"] == ["gold.records"] and produced["phase"] == 7
    assert len(produced["sha256"]) == 64 and produced["bytes"] == 5
    assert folder == warehouse.product("sample").output_data / "2026-01"  # phase 7: the edition's package
    events = read_jsonl(warehouse.product("sample").runs_folder / "events.jsonl")
    done = next(ev for ev in events if ev["job"]["name"] == "sample.T_Report" and ev["eventType"] == "COMPLETE")
    assert [d["name"] for d in done["outputs"]] == ["sample/2026-01/report/records.csv"]
    saved = json.loads(Edition.state_file(warehouse.product("sample"), "2026-01").read_text())
    assert [f["path"] for f in saved["files"]] == ["report/records.csv"]  # survives a resume


def test_the_package_keeps_the_tasks_files_and_lists_them(tmp_path):
    from statera import disseminate
    from statera.disseminate import dissemination

    folder = tmp_path / "2026-01"
    (folder / "deck").mkdir(parents=True)
    (folder / "deck" / "Apresentação de Outubro.pptx").write_bytes(b"pptx")
    (folder / "old.csv").write_text("left over from a previous package")
    disseminate._clear(folder, keep={folder / "deck" / "Apresentação de Outubro.pptx"})
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == [
        "deck",
        "deck/Apresentação de Outubro.pptx",
    ]
    document = {"task": "T_Deck", "path": "deck/Apresentação de Outubro.pptx", "title": "Deck", "description": "",
                "bytes": 4, "sha256": "ab" * 32, "inputs": ["gold.records"]}  # fmt: skip
    context = {"product": {"id": "sample", "name": "Sample", "description": {"purpose": "x"}},
               "edition": {"period": "2026-01", "period_long": "January 2026", "version": "1.0.0",
                           "generated_at": "", "cut_date": "", "code_version": "", "corrects": None},
               "synthetic": False, "curator": "team"}  # fmt: skip
    series = {"files_per_edition": {"tables": "{port}.csv"}, "license": {"name": "CC-BY-4.0"}, "series": "s"}
    [resource] = dissemination.generate_datapackage(folder, [], [], context, series, [document])["resources"]
    assert resource["name"] == "deck/apresentacao-de-outubro"
    assert resource["mediatype"] == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    assert resource["x-statera"] == {"task": "T_Deck", "inputs": ["gold.records"]}


def test_rule_a_dissemination_task_reads_only_gold_and_reference_tables(minimal_project):
    clean_project(minimal_project)
    write(
        minimal_project,
        {
            f"{CODE}/lib/steps.py": STEPS.replace('inputs = ["gold.records"]', 'inputs = ["silver.base"]'),
            f"{CODE}/tasks.py": TASKS + "\nfrom .lib.steps import Report\n",
            f"{SAMPLE}/contracts/silver/base.odcs.yaml": contract("base", "silver.base", "silver"),
        },
    )
    assert any(
        "Report disseminates (GSBPM 7) and reads silver.base (layer silver): a dissemination task reads only "
        "the gold and reference tables" in m
        for m in failures(minimal_project)
    )
    edit(minimal_project, f"{CODE}/lib/steps.py", 'inputs = ["silver.base"]', 'inputs = ["gold.records"]')
    assert not [m for m in failures(minimal_project) if "disseminates" in m]


# --- delivery (0.16.0) ---------------------------------------------------------------------------------------

DELIVERY_STEPS = (task("T_Report", "Report", gsbpm="7.2"), task("T_Deliver", "Deliver", gsbpm="7.3"))
DELIVERY_FLOWS = ["{from: Start, to: T_Report}", "{from: T_Report, to: T_Deliver}", "{from: T_Deliver, to: End}"]
TEAM = {"id": "team", "files": "records.csv", "target": "share", "path": "{yyyy}/{yyyy}{mm}", "release": "immediate"}


def with_deliveries(
    project, deliveries: list[dict] | None = None, target: str = 'channel = "folder"\naccess = "internal"'
):
    """A `share` target in statera.toml and the sample product's deliveries."""
    import yaml

    from statera import project as statera_project

    with (project.root / "statera.toml").open("a", encoding="utf-8") as f:
        f.write(f"\n[delivery.targets.share]\n{target}\n")
    descriptor = project.root / SAMPLE / "product.odps.yaml"
    data = yaml.safe_load(descriptor.read_text())
    data["customProperties"].append({"property": "deliveries", "value": [TEAM] if deliveries is None else deliveries})
    descriptor.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
    statera_project._load.cache_clear()


def test_deliver_copies_the_editions_files_where_the_deliveries_say(warehouse):
    with_deliveries(warehouse)
    ed = packaged(warehouse, *DELIVERY_STEPS, flows=DELIVERY_FLOWS)
    assert ed.status == "done", ed.failures
    unit = warehouse.product("sample")
    arrived = unit.data_root / "delivered" / "share" / "2026" / "202601" / "records.csv"  # the default root
    assert arrived.read_text() == "id\n2\n"
    [record] = ed.deliveries
    assert {k: record[k] for k in ("delivery", "target", "channel", "release", "file", "path", "status")} == {
        "delivery": "team", "target": "share", "channel": "folder", "release": "immediate",
        "file": "report/records.csv", "path": "2026/202601/records.csv", "status": "delivered",
    }  # fmt: skip
    assert record["destination"] == arrived.resolve().as_uri() and record["sha256"] == ed.files[0]["sha256"]
    events = read_jsonl(unit.runs_folder / "events.jsonl")
    done = next(ev for ev in events if ev["job"]["name"] == "sample.T_Deliver" and ev["eventType"] == "COMPLETE")
    assert done["outputs"] == [{"namespace": "delivery://share", "name": "2026/202601/records.csv"}]
    saved = json.loads(Edition.state_file(unit, "2026-01").read_text())
    assert [r["status"] for r in saved["deliveries"]] == ["delivered"]  # survives a resume


def test_a_delivered_file_is_replaced_only_as_a_correction(warehouse):
    with_deliveries(warehouse)
    assert packaged(warehouse, *DELIVERY_STEPS, flows=DELIVERY_FLOWS).status == "done"
    again = execution.run("sample", "2026-01")
    assert again.status == "done" and [r["status"] for r in again.deliveries] == ["unchanged"]
    edit(warehouse, f"{CODE}/lib/steps.py", 'where="value > 10"', 'where="value > 0"')
    changed = execution.run("sample", "2026-01")
    assert changed.status == "blocked"
    assert any("already holds another file: replacing a delivered file is a correction" in f for f in changed.failures)
    corrected = execution.run("sample", "2026-01", force=True)
    assert corrected.status == "done" and [r["status"] for r in corrected.deliveries] == ["replaced"]


def test_a_file_of_a_restricted_table_is_not_delivered_to_an_open_target(warehouse):
    with_deliveries(warehouse, target='channel = "folder"\naccess = "open"')
    restricted = contract("gold-records", "gold.records", "gold").replace(
        "  - {property: layer, value: gold}\n",
        "  - {property: layer, value: gold}\n"
        "  - {property: classification, value: {sharing: restricted, nature: aggregated, secrecy: none}}\n",
    )
    write(warehouse, {f"{SAMPLE}/contracts/gold/records.odcs.yaml": restricted})
    ed = packaged(warehouse, *DELIVERY_STEPS, flows=DELIVERY_FLOWS)
    assert ed.status == "blocked"
    assert any("reads gold.records, not shared broadly: it does not go to an open target" in f for f in ed.failures)
    assert not (warehouse.product("sample").data_root / "delivered").exists()


def test_a_delivery_that_matches_no_file_fails(warehouse):
    with_deliveries(warehouse, [{**TEAM, "files": "slides-{yyyy}{mm}.pptx"}])
    ed = packaged(warehouse, *DELIVERY_STEPS, flows=DELIVERY_FLOWS)
    assert any("team: no file of the edition matches 'slides-202601.pptx'" in f for f in ed.failures)


def test_a_channel_of_the_repository_delivers(warehouse):
    write(warehouse, {"channels/memory.py": """
        SENT = []


        def send(target, source, destination, sha256, force, project):
            SENT.append((target["name"], destination, source.read_text()))
            return {"url": f"memory://{target['bucket']}/{destination}", "status": "delivered"}
    """})  # fmt: skip
    with (warehouse.root / "statera.toml").open("a", encoding="utf-8") as f:
        f.write('\n[delivery.channels]\nmemory = "channels/memory.py:send"\n')
    with_deliveries(warehouse, target='channel = "memory"\naccess = "internal"\nbucket = "b1"')
    ed = packaged(warehouse, *DELIVERY_STEPS, flows=DELIVERY_FLOWS)
    assert ed.status == "done", ed.failures
    assert [r["destination"] for r in ed.deliveries] == ["memory://b1/2026/202601/records.csv"]


def test_rule_deliveries_are_declared_where_they_go(minimal_project):
    from statera.disseminate import delivery

    write(minimal_project, {f"{CODE}/tasks.py": TASKS + "\nfrom .lib.steps import Report\n", f"{CODE}/lib/steps.py": STEPS,
                            PROCESS_FILE: process(*DELIVERY_STEPS, flows=DELIVERY_FLOWS)})  # fmt: skip
    with_deliveries(
        minimal_project,
        [TEAM, {**TEAM, "target": "nowhere", "release": "on-release-date", "distribution": "absent", "path": "{dd}"}],
        target='channel = "folder"\naccess = "public"\npassword = "s3cret"',
    )
    from statera.project import current

    project = current()
    assert sorted(delivery.target_problems(project)) == [
        "target share: access must be one of open, registration, agreement, internal",
        "target share: password must come from the environment (env:VARIABLE), never statera.toml",
    ]
    assert delivery.problems(project.product("sample")) == [
        "sample: repeated delivery ids: team",
        "sample: delivery team goes to target 'nowhere', not in [delivery.targets]",
        "sample: delivery team: release must be one of immediate",
        "sample: delivery team feeds distribution 'absent', not declared",
        "sample: delivery team: unknown token(s) in path: dd",
    ]
    assert any(f.group == "delivery" and not f.ok for f in validation.check_delivery(project))


# --- less to write (0.17.0) -----------------------------------------------------------------------------------


def test_a_cataloged_product_needs_only_its_descriptor(minimal_project):
    """No owners.yaml (the shared owners answer), no classification.yaml (nothing here to approve), no urn."""
    from statera import conformance, contracts, governance

    write(
        minimal_project,
        {
            "governance/shared-owners.yaml": """
                scope: shared
                curator: team-x
                technical_owner: team-x
                required_reviewers: [team-x]
                data_protection_officer: team-x
                paths:
                  - {pattern: "*", roles: [team-x]}
            """,
            "products/observed/product.odps.yaml": """
                apiVersion: v1.0.0
                kind: DataProduct
                id: observed
                name: Observed product
                status: active
                customProperties:
                  - property: distributions
                    value:
                      - {id: flows, title: Flows, format: csv, url: "https://example.org/flows", updated: monthly,
                         ports: [flows]}
                outputPorts:
                  - {name: flows, contractId: observed-flows}
            """,
            "products/observed/contracts/files/observed__flows.odcs.yaml": """
                apiVersion: v3.1.0
                kind: DataContract
                id: observed-flows
                name: Flows
                version: 1.0.0
                status: active
                servers:
                  - {server: portal, type: custom, location: "https://example.org/flows"}
                schema:
                  - name: observed__flows
                    physicalName: files.observed__flows
                    properties:
                      - {name: id, logicalType: integer, classification: broad}
                customProperties:
                  - {property: layer, value: gold}
                  - {property: externalProduction, value: Made by another organization.}
                  - property: classification
                    value: {sharing: broad, nature: aggregated, secrecy: none, legalBasis: Published by its producer.}
            """,
        },
    )
    from statera import project as statera_project

    statera_project._load.cache_clear()
    project = statera_project.current()
    unit = project.product("observed")
    context = {"contracts": contracts.all_(project)}
    assert conformance.REQUIREMENTS[1](unit, context) == []
    assert governance.unit_owner(unit)["id"] == "team-x"
    _, contract = context["contracts"]["observed-flows"]
    assert contracts.urn(unit, contract) == "org.example.observed.gold.flows"  # `observed__` is not repeated
    assert not list(validation._validator("odcs").iter_errors(contract))
    wrong = [f.message for f in validation.check_profile(project) if not f.ok and "observed" in f.message]
    assert wrong == []
    edit(project, "products/observed/contracts/files/observed__flows.odcs.yaml",
         "  - {property: layer, value: gold}\n", "  - {property: layer, value: gold}\n  - {property: urn, value: x.y}\n")  # fmt: skip
    wrong = [f.message for f in validation.check_profile(project) if not f.ok and "observed" in f.message]
    assert len(wrong) == 1 and "urn 'x.y' should be 'org.example.observed.gold.flows'" in wrong[0]


# --- the code package (0.18.0) -------------------------------------------------------------------------------


def test_the_products_python_is_in_the_code_package_not_in_the_content(minimal_project):
    """`[project] code` names the repository's package; a product's classes are in its subpackage, imported by
    its real name, so the repository's own tests and the process share the same modules."""
    import importlib

    from statera.extend import registry

    clean_project(minimal_project)
    unit = minimal_project.product("sample")
    assert minimal_project.code == (minimal_project.root / "../src/example_org").resolve()
    assert registry.code_folder(unit) == minimal_project.code / "sample"
    assert registry.package_name(unit) == "example_org.sample"
    found = registry.product_classes(unit)
    assert found.problems == [] and found.classes["Copy"].__module__ == "example_org.sample.tasks"
    assert minimal_project.rel(found.files["Copy"]) == "../src/example_org/sample/tasks.py"
    # a test of the repository imports the module the usual way and gets the very same class
    assert importlib.import_module("example_org.sample.tasks").Copy is found.classes["Copy"]
    assert registry.product_classes(unit).classes["Copy"] is found.classes["Copy"]  # and nothing is read again
    assert not failures(minimal_project)


def test_python_left_in_the_product_folder_is_refused_with_where_it_goes(minimal_project):
    clean_project(minimal_project)
    write(minimal_project, {f"{SAMPLE}/tasks.py": TASKS, f"{SAMPLE}/checks/checks.py": CHECKS})
    wrong = [m for m in failures(minimal_project) if "is not content" in m]
    assert wrong == [
        "products/sample/tasks.py: the Python of a product is not content, since 0.18: move it to "
        "../src/example_org/sample/tasks.py",
        "products/sample/checks/checks.py: the Python of a product is not content, since 0.18: move it to "
        "../src/example_org/sample/checks.py",
    ]


def test_a_function_of_the_repository_is_named_by_its_module_in_the_code_package(minimal_project):
    write(
        minimal_project, {"../src/example_org/listers/drive.py": "def listing(distribution, project):\n    return []\n"}
    )
    assert minimal_project.hook("example_org.listers.drive:listing")({}, minimal_project) == []
    assert minimal_project.hook_file("example_org.listers.drive:listing") == minimal_project.code / "listers/drive.py"
    assert minimal_project.hook_file("example_org.listers.gone:listing") is None
    assert minimal_project.hook_file("another_package.module:function") is None  # not of the code package


def test_a_task_sees_the_products_folder_in_the_content(warehouse):
    """The code is outside the content; `ctx.content` is where it finds the product's configuration."""
    from statera.extend import TaskContext

    ed = packaged(
        warehouse,
        task("T_Report", "Report", gsbpm="7.2"),
        flows=["{from: Start, to: T_Report}", "{from: T_Report, to: End}"],
    )
    assert TaskContext(ed, None).content == warehouse.product("sample").folder


def test_the_code_package_answers_to_the_shared_technical_owner(minimal_project):
    from statera import governance
    from statera import project as statera_project

    (minimal_project.governance / "shared-owners.yaml").write_text(
        "scope: shared\ncurator: team-x\ntechnical_owner: team-x\nrequired_reviewers: [team-x]\n"
        'data_protection_officer: team-x\npaths:\n  - {pattern: "*", roles: [team-x]}\n',
        encoding="utf-8",
    )
    # here the content is the root of the repository, and "../src" is outside it: nothing to say
    assert "example_org" not in governance.generate_codeowners(minimal_project)
    toml = minimal_project.root / "statera.toml"
    toml.write_text(toml.read_text().replace('"../src/example_org"', '"src/example_org"'), encoding="utf-8")
    statera_project._load.cache_clear()
    team = governance.roles(statera_project.current())["team-x"]["git_team"]
    lines = governance.generate_codeowners(statera_project.current()).split("\n")
    assert f"{'/src/example_org/':<60} {team}" in lines
