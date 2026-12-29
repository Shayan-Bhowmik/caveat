"""The simpler methods and EvalView, which Caveat is compared with.

Each method gets the same replayed runs as Caveat and answers block, pass or unsure for each case.
A run that left the recording was stopped, so nobody knows what it would have done. A method that
needs such a run says unsure.
"""

import json
import os
import subprocess
from collections.abc import Iterable
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean
from typing import Any

from caveat.checks import Checker
from caveat.replay import canonical
from caveat.runs import Run
from caveat.settings import SettingsError

SIMILAR_RUNS = 5  # Old and new runs per case for text similarity.
VARIANTS = 5  # The most baselines that EvalView keeps for a case.
EVALVIEW = Path(".tools") / "evalview"
Cases = dict[str, tuple[list[Run], list[Run]]]  # The old and new runs of each case, by seed.


def overall(verdicts: Iterable[str]) -> str:
    """Like Caveat: one blocked case blocks the change."""
    found = set(verdicts)
    return next((each for each in ("block", "unsure") if each in found), "pass")


def final_answer(cases: Cases, checker: Checker) -> str:
    """One new run per case. Is the final state right?"""

    def one(new: Run) -> str:
        if new.end.left_recording:
            return "unsure"
        failed = {failure.check for failure in checker.check(new).failures}
        return "block" if failed & {"final state", "crash"} else "pass"

    return overall(one(new[0]) for _, new in cases.values())


def one_against_one(cases: Cases) -> str:
    """One old and one new run per case. Are the tool calls the same?"""

    def one(old: Run, new: Run) -> str:
        if old.end.left_recording or new.end.left_recording:
            return "unsure"
        return "pass" if _calls(old) == _calls(new) else "block"

    return overall(one(old[0], new[0]) for old, new in cases.values())


def similarities(cases: Cases) -> list[float | None]:
    """How alike the old and new texts of each case are, from 0 to 1. None if that is unknown.

    Each new run is compared with the old run that is most like it, because an agent may have more
    than one good way.
    """
    found = []
    for sides in cases.values():
        old, new = (
            [_text(run) for run in runs[:SIMILAR_RUNS] if not run.end.left_recording]
            for runs in sides
        )
        best = [max(SequenceMatcher(None, was, now).ratio() for was in old) for now in new if old]
        found.append(mean(best) if best else None)
    return found


def text_similarity(found: list[float | None], limit: float) -> str:
    return overall(
        "unsure" if each is None else "block" if each < limit else "pass" for each in found
    )


def evalview_statuses(cases: Cases) -> list[list[str] | None]:
    """EvalView's answer for each case, with one baseline, two and so on. None if it is unknown."""
    python = (EVALVIEW / "venv" / "Scripts" / "python.exe").resolve()
    if not python.exists():
        raise SettingsError("EvalView is missing. Run: bash scripts/get_evalview.sh")
    given = []
    for old, new in cases.values():
        good = [_for_evalview(run) for run in old[:VARIANTS] if not run.end.left_recording]
        known = good and not new[0].end.left_recording
        given.append({"old": good, "new": _for_evalview(new[0])} if known else None)
    home = str((EVALVIEW / "home").resolve())
    # Without these, it would write to the user's home folder, send statistics and read .env files.
    private = {"USERPROFILE": home, "HOME": home, "EVALVIEW_TELEMETRY_DISABLED": "1"}
    private |= {"PYTHON_DOTENV_DISABLED": "1", "PYTHONUTF8": "1"}
    done = subprocess.run(
        [python, "-I", "-X", "utf8", Path(__file__).with_name("evalview_check.py").resolve()],
        input=json.dumps([case for case in given if case]),
        capture_output=True,
        encoding="utf-8",
        cwd=home,
        env=os.environ | private,
    )
    if done.returncode:
        raise SettingsError(f"EvalView failed: {done.stderr[-1000:]}")
    answers = iter(json.loads(done.stdout))
    return [next(answers) if case else None for case in given]


def evalview(statuses: list[list[str] | None], variants: int, fail_on: list[str]) -> str:
    """EvalView's strict check, with this many baselines and these statuses as a failure."""

    def one(found: list[str] | None) -> str:
        if found is None:
            return "unsure"
        return "block" if found[:variants][-1] in fail_on else "pass"

    return overall(map(one, statuses))


def _calls(run: Run) -> list[tuple[str, str]]:
    calls = [(s.name, canonical(s.arguments)) for s in run.steps if s.type == "tool"]
    return [*calls, ("crash", "")] if run.end.error else calls


def _reply(run: Run) -> str:
    replies = [s.reply for s in run.steps if s.type == "model" and s.reply]
    return (replies[-1].get("content") or "") if replies else ""


def _text(run: Run) -> str:
    """All that the agent did and said."""
    return "\n".join([*(f"{name} {given}" for name, given in _calls(run)), _reply(run)])


def _for_evalview(run: Run) -> dict[str, Any]:
    calls = [
        {
            "name": step.name,
            "inputs": step.arguments
            if isinstance(step.arguments, dict)
            else {"inputs": step.arguments},
            "output": step.result,
            "error": step.error,
        }
        for step in run.steps
        if step.type == "tool"
    ]
    return {"calls": calls, "reply": _reply(run)}
