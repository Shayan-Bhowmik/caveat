"""Finds the edit that caused a Block, with real runs. The search itself is in caveat.search."""

import json
import tempfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from caveat import mix as mixing
from caveat import server
from caveat.checks import Checker, Result
from caveat.edits import Change, Edit, split
from caveat.lock import Cause, Place
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.runs import move
from caveat.search import CantRun, GetRuns, Mix, OutOfBudget, find_guilty
from caveat.settings import Settings, SettingsError, load_cases
from caveat.suite import (
    Side,
    add_runs,
    judging_settings,
    keep_server,
    missing_seeds,
    model_identity,
)
from caveat.verdict import decide
from caveat.versions import WORK, open_version

BUDGET = 150  # New runs. About 7 minutes on the PC where this was made.
MEASURED = 16  # The most edits in the simulation (scripts/simulate_blame.py).


@dataclass
class _Mixes:
    """Builds and runs mixes of edits, and keeps their runs for the next time."""

    folder: Path  # The recording.
    old: Side
    new: Side
    root: Path  # Where the models are.
    settings: Settings  # These judge every mix.
    change: Change
    groups: list[list[Edit]]  # What the search calls edit 0, 1 and so on.
    budget: int
    used: int = 0
    sides: dict[Mix, Side] = field(default_factory=dict)
    problems: dict[Mix, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.checker = Checker(
            self.settings, load_cases(self.settings.agent.cases), make_redactor(self.settings)
        )
        self.sides = {frozenset(): self.old, self.all: self.new}

    @property
    def all(self) -> Mix:
        return frozenset(range(len(self.groups)))

    def side(self, mix: Mix) -> Side:
        if mix not in self.sides:
            try:
                self.sides[mix] = self._build(mix)
            except mixing.CantRun as problem:
                self.problems[mix] = str(problem)
                raise CantRun(str(problem)) from problem
        return self.sides[mix]

    def _build(self, mix: Mix) -> Side:
        chosen = [edit for number in sorted(mix) for edit in self.groups[number]]
        config = self.change.old.config
        with tempfile.TemporaryDirectory(dir=Path.cwd() / WORK) as place:
            made = mixing.mix(
                self.change, _with_tests(self.change, chosen), Path(place) / "version", Path.cwd()
            )
            model = model_identity(self.root, made.settings.model.name)
            kept = self.folder / f"mix_{made.id(model)}"
            if not (kept / "version").exists():
                kept.mkdir(exist_ok=True)
                move(made.folder, kept / "version")
        return Side(open_version(kept / "version", config), kept / "runs")

    def runs_of(self, case: str) -> GetRuns:
        """How the search gets the runs of one case."""

        def get(mix: Mix, count: int) -> Sequence[Result]:
            if mix in self.problems:
                raise CantRun(self.problems[mix])
            side = self.side(mix)
            if seeds := missing_seeds(side, [case], count):
                self._add(mix, side, seeds)
            return self._check(mix, case, count)

        return get

    def _add(self, mix: Mix, side: Side, seeds: dict[str, list[int]]) -> None:
        needed = sum(len(each) for each in seeds.values())
        if self.used + needed > self.budget:
            raise OutOfBudget
        self.used += needed
        print(
            f"\nTesting {self.name(mix)}: {needed} runs of {', '.join(seeds)} "
            f"({self.used} of at most {self.budget})",
            flush=True,
        )
        with server.borrowed(self.root, side.version.settings.model.name) as state:
            try:
                add_runs(self.folder, self.settings, side, seeds, state)
            except SettingsError as error:
                # Both ends ran before. So this mix is the problem, unless the model has stopped.
                if mix in (frozenset(), self.all) or not server.is_ready(state.url):
                    raise
                self.problems[mix] = str(error)
                raise CantRun(str(error)) from error

    def _check(self, mix: Mix, case: str, count: int) -> list[Result]:
        runs = _first(self.sides[mix], case, count)
        results = [self.checker.check(run) for run in runs]
        if mix in (frozenset(), self.all) or self._crashes_anyway(case):
            return results
        # Only the mix crashes, so half of a change is missing. That isn't the break.
        if all(run.end.error for run in runs):
            self.problems[mix] = f"It crashes while running: {runs[0].end.error}"
            raise CantRun(self.problems[mix])
        return [
            Result("left") if run.end.error else result
            for run, result in zip(runs, results, strict=True)
        ]

    def _crashes_anyway(self, case: str) -> bool:
        return any(
            run.end.error
            for side in (self.old, self.new)
            for run in load_runs(side.runs).get(case, [])
        )

    def name(self, mix: Mix) -> str:
        if not mix:
            return "the old agent"
        if mix == self.all:
            return "all edits"
        rest = self.all - mix
        if len(rest) == 1 and len(mix) > 1:
            return f"all edits except {_numbers(self.numbers(rest))}"
        return f"only {_numbers(self.numbers(mix))}"

    def numbers(self, mix: Sequence[int] | Mix) -> list[int]:
        """The numbers that the user sees, counted from 1."""
        shown = [edit for edit in self.change.edits if edit.kind != "test"]
        return sorted(shown.index(edit) + 1 for number in mix for edit in self.groups[number])


def _first(side: Side, case: str, count: int) -> list:
    return [run for run in load_runs(side.runs).get(case, []) if run.start.seed <= count]


def _with_tests(change: Change, chosen: Sequence[Edit]) -> list[Edit]:
    """The new cases and rules judge every mix, so they are always there."""
    return [edit for edit in change.edits if edit.kind == "test" or edit in chosen]


def blame(
    folder: Path, old: Side, new: Side, result: dict[str, Any], root: Path, budget: int = BUDGET
) -> dict[str, Any]:
    """Finds the edit behind this blocked test. Returns the answer and saves it as blame.json."""
    blocked = [name for name, case in result["cases"].items() if case["verdict"] == "block"]
    case = max(blocked, key=lambda name: _drop(result["cases"][name]))
    change = split(old.version, new.version)
    edits = [edit for edit in change.edits if edit.kind != "test"]
    if not edits:
        raise SettingsError(
            "Only the cases or rules changed, not the agent. So no edit can have broken it"
        )
    print(f"\n{len(edits)} edits, looking at the case {case}:")
    print("\n".join(f"  {number}. {_describe(edit)}" for number, edit in enumerate(edits, 1)))
    (Path.cwd() / WORK).mkdir(exist_ok=True)
    mixes = _Mixes(
        folder, old, new, root, judging_settings(new), change, _groups(change, edits), budget
    )
    with keep_server(root, (old.version, new.version)):
        found = find_guilty(len(mixes.groups), mixes.runs_of(case))
        others = [name for name in blocked if name != case]
        after = {}
        if found.ending != "unknown" and others:
            after = _without(mixes, mixes.all - set(found.edits), others)
    answer = {
        "agent": result["agent"],
        "case": case,
        "ending": found.ending,
        "reason": found.reason,
        "edits": [asdict(edit) | {"place": str(edit)} for edit in edits],
        "guilty": [] if found.ending == "unknown" else mixes.numbers(found.edits),
        "suspects": mixes.numbers(found.edits) if found.ending == "unknown" else [],
        "need_each_other": [mixes.numbers([n]) for n, g in enumerate(mixes.groups) if len(g) > 1],
        "evidence": [
            {
                "mix": mixes.name(mix),
                "edits": mixes.numbers(mix),
                "counts": asdict(counts) if counts else None,
                "text": str(counts) if counts else f"can't run: {mixes.problems.get(mix, '')}",
            }
            for mix, counts in found.evidence.items()
        ],
        "other_cases": after,
        "runs": mixes.used,
        "budget": budget,
    }
    text = json.dumps(answer, indent=1, ensure_ascii=False) + "\n"
    (new.runs.parent / "blame.json").write_text(text, encoding="utf-8", newline="\n")
    return answer


def _drop(case: dict[str, Any]) -> float:
    old, new = case["old"], case["new"]
    return (old["passed"] - new["passed"] - new["left"]) / old["runs"]


def _without(mixes: _Mixes, rest: Mix, cases: list[str]) -> dict[str, str]:
    """The verdicts of the other blocked cases without the guilty edits."""
    try:
        decision = decide(
            lambda names, count: {
                name: (mixes.runs_of(name)(frozenset(), count), mixes.runs_of(name)(rest, count))
                for name in names
            },
            cases,
        )
    except (CantRun, OutOfBudget):
        return dict.fromkeys(cases, "not checked")
    return {name: case.verdict for name, case in decision.cases.items()}


def _groups(change: Change, edits: list[Edit]) -> list[list[Edit]]:
    """Joins edits that can't run without each other, such as a new function and its use."""
    if len(edits) < 2 or all(edit.kind == "prompt" for edit in edits):
        return [[edit] for edit in edits]

    def problem_with(chosen: list[Edit]) -> bool:
        with tempfile.TemporaryDirectory(dir=Path.cwd() / WORK) as place:
            try:
                mixing.mix(change, _with_tests(change, chosen), Path(place) / "version", Path.cwd())
            except mixing.CantRun:
                return True
        return False

    def dependent(some: list[Edit]) -> bool:
        rest = [edit for edit in edits if edit not in some]
        return problem_with(some) or problem_with(rest)

    return _join(edits, dependent)


def _join(edits: list[Edit], dependent: Callable[[list[Edit]], bool]) -> list[list[Edit]]:
    with ThreadPoolExecutor(4) as pool:  # Each check starts a process for about a second.
        answers = list(pool.map(dependent, [[edit] for edit in edits]))
        waiting = [edit for edit, needs in zip(edits, answers, strict=True) if needs]
        joined: list[list[Edit]] = []
        while waiting:
            first, *others = waiting
            pairs = [[first, other] for other in others]
            fits = [not needs for needs in pool.map(dependent, pairs)]
            if True not in fits:  # It needs more than one. Then all that is left stays together.
                joined.append(waiting)
                break
            joined.append(pairs[fits.index(True)])
            waiting = [edit for edit in waiting if edit not in joined[-1]]
    alone = [[edit] for edit, needs in zip(edits, answers, strict=True) if not needs]
    return sorted(alone + joined, key=lambda group: edits.index(group[0]))


def _numbers(numbers: list[int]) -> str:
    text = ", ".join(str(number) for number in numbers)
    return f"edit {text}" if len(numbers) == 1 else f"edits {text}"


def _describe(edit: Edit | dict[str, Any]) -> str:
    edit = edit if isinstance(edit, dict) else asdict(edit) | {"place": str(edit)}
    text = edit["after"] if edit["after"] is not None else f"removed: {edit['before']}"
    line = " ".join((text or "").split())
    return f"{edit['place']}: {line[:90]}{'...' if len(line) > 90 else ''}"


def title(answer: dict[str, Any]) -> str:
    if answer["guilty"] in answer["need_each_other"]:
        return "this change broke the agent. Its edits can't run without each other"
    return {
        "one": "this edit broke the agent",
        "together": "these two edits broke the agent together",
        "each": "each of these two edits breaks the agent",
        "unknown": "couldn't tell which edit broke the agent",
    }[answer["ending"]]


def cause(answer: dict[str, Any]) -> Cause:
    """For caveat.lock."""
    edits = [answer["edits"][number - 1] for number in answer["guilty"]]
    return Cause(
        title=title(answer),
        places=[
            Place(
                file=edit["file"],
                line=edit["line"] if edit["lines"] else None,
                lines=edit["after"].count("\n") + 1 if edit["after"] is not None else 0,
            )
            for edit in edits
        ],
    )


def report_lines(answer: dict[str, Any]) -> list[str]:
    unknown = answer["ending"] == "unknown"
    lines = ["COULDN'T TELL which edit broke the agent" if unknown else f"CAUSE: {title(answer)}"]
    for number in answer["guilty"]:
        edit = answer["edits"][number - 1]
        lines.append(f"\n{edit['place']} (edit {number})")
        for sign, text in (("-", edit["before"]), ("+", edit["after"])):
            lines += [f"  {sign} {line}" for line in (text or "").split("\n") if line]
    lines.append(f"\n{answer['reason']}.")
    if answer["suspects"]:
        lines.append(f"Still under suspicion: {_numbers(answer['suspects'])}")
        lines += [
            f"  {number}. {_describe(answer['edits'][number - 1])}" for number in answer["suspects"]
        ]
    lines.append(f"\nCorrect runs of {answer['case']}:")
    lines += [f"  {each['mix']}: {each['text']}" for each in answer["evidence"]]
    words = {"pass": "work again", "block": "still broken, so another edit matters there"}
    for name, verdict in answer["other_cases"].items():
        lines.append(f"  {name}, without the cause: {words.get(verdict, verdict)}")
    lines.append(f"\nNew runs: {answer['runs']} of at most {answer['budget']}")
    if len(answer["edits"]) > MEASURED:
        lines.append(f"Note: the search was only measured with up to {MEASURED} edits")
    return lines
