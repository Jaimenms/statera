"""Fake steps (Task classes), used by the processes of the test project (conftest.py)."""

import json
import os

from statera.extend import Task, TaskResult

CALLS: list[tuple[str, str]] = []


class Record(Task):
    def run(self, ctx) -> TaskResult:
        CALLS.append(("A", ctx.period))
        return TaskResult.ok()


class Decide(Task):
    def run(self, ctx) -> TaskResult:
        return TaskResult.of(os.environ.get("STEP_DECISION", "ok"))


class Announce(Task):
    """The automatic part of the semi-automatic publication task."""

    def run(self, ctx) -> TaskResult:
        CALLS.append(("P", ctx.period))
        return TaskResult.ok()


class FakeExtract(Task):
    def run(self, ctx) -> TaskResult:
        CALLS.append(("E", ctx.cut_date))
        return TaskResult.ok()


class FakeMarkCut(Task):
    """Minimal version of the framework's MarkCut: writes the cut's immutable manifest."""

    def run(self, ctx) -> TaskResult:
        from statera import project
        from statera.collect import cut_file

        destination = cut_file(project.current().product(ctx.product), ctx.cut_date)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({"product": ctx.product, "cutDate": ctx.cut_date, "run": ctx.run_id}))
        return TaskResult.ok()
