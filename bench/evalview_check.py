"""Asks EvalView how new runs differ from old ones. Runs in EvalView's own .venv, not in Caveat's.

Reads a JSON list from standard input: {"old": [run, ...], "new": run} for each case. Writes a list
with EvalView's status for each case, first with one old run as baseline, then with two, and so on.
"""

import json
import sys

from evalview.core.diff import DiffEngine
from evalview.core.golden import GoldenMetadata, GoldenTrace
from evalview.core.types import ExecutionMetrics, ExecutionTrace, StepMetrics, StepTrace

NOW = "2026-01-01T00:00:00"  # EvalView needs times, but doesn't compare them.


def trace(run: dict) -> ExecutionTrace:
    steps = [
        StepTrace(
            step_id=str(number),
            step_name=call["name"],
            tool_name=call["name"],
            parameters=call["inputs"],
            output=call["output"],
            success=call["error"] is None,
            error=call["error"],
            metrics=StepMetrics(),
        )
        for number, call in enumerate(run["calls"])
    ]
    return ExecutionTrace(
        session_id="run",
        start_time=NOW,
        end_time=NOW,
        steps=steps,
        final_output=run["reply"],
        metrics=ExecutionMetrics(total_cost=0, total_latency=0),
    )


def baseline(run: dict) -> GoldenTrace:
    return GoldenTrace(
        metadata=GoldenMetadata(test_name="case", blessed_at=NOW, score=0),
        trace=trace(run),
        tool_sequence=[call["name"] for call in run["calls"]],
    )


def main() -> None:
    engine, answers = DiffEngine(), []
    for case in json.load(sys.stdin):
        old, new = [baseline(run) for run in case["old"]], trace(case["new"])
        found = [engine.compare_multi_reference(old[: n + 1], new) for n in range(len(old))]
        answers.append([diff.overall_severity.value for diff in found])
    json.dump(answers, sys.stdout)


if __name__ == "__main__":
    main()
