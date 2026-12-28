"""Replays an agent against a recording. The model runs for real, but no real tool is ever called.

A tool call is answered in one of three ways:
1. The same tool with the same inputs was recorded: the recorded answer
2. The tool has a fake: the fake's answer. For a tool that only reads, this is used only when
   the call was not recorded
3. Neither: the run stops and is marked "left the recording"
"""

import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from caveat.record import Seeds, Session, ToolCaller, copy_json, make_redactor, run_all
from caveat.redact import Redactor
from caveat.runs import Run, Step, ToolStep, load_run
from caveat.settings import Settings, SettingsError

RULES = 2  # Higher whenever a call would be answered in another way. Old recordings are refused.


def plain(value: Any) -> Any:
    """The same JSON data with whole numbers written in one way: 60, not 60.0."""
    if isinstance(value, dict):
        return {name: plain(inner) for name, inner in value.items()}
    if isinstance(value, list):
        return [plain(inner) for inner in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def canonical(value: Any) -> str:
    """The same text for inputs that mean the same: 60 and 60.0, or fields in another order."""
    return json.dumps(plain(value), sort_keys=True)


class Recorded(NamedTuple):
    step: ToolStep
    before: tuple[str, ...]  # The calls that may have changed something before this one.


class Tape:
    """The recorded answers for one case, and how far this run has used them."""

    def __init__(self, runs: Iterable[Run], seed: int, kinds: dict[str, str]):
        self._kinds = kinds
        self._used: Counter = Counter()
        self._before: list[str] = []
        self._runs: list[dict[str, list[Recorded]]] = []
        for run in sorted(runs, key=lambda run: run.start.seed != seed):  # Same seed first.
            answers, before = defaultdict(list), []
            for step in run.steps:
                if step.type == "tool":
                    call = canonical([step.name, step.arguments])
                    answers[call].append(Recorded(step, tuple(before)))
                    self._note(before, step.name, call)
            self._runs.append(answers)

    def _note(self, before: list[str], name: str, call: str) -> None:
        if self._kinds.get(name) != "reads":
            before.append(call)

    def find(self, name: str, arguments: Any) -> tuple[ToolStep | None, bool]:
        """The recorded answer, and whether other actions came before it than in this run."""
        call, before = canonical([name, arguments]), tuple(self._before)
        repeat, any_repeat = self._used[call, before], self._used[call]
        self._used.update([(call, before), call])
        self._note(self._before, name, call)
        same = [[r for r in run.get(call, []) if r.before == before] for run in self._runs]
        found = self._pick(name, same, repeat)
        if found:
            return found, False
        return self._pick(name, [run.get(call, []) for run in self._runs], any_repeat), True

    def _pick(self, name: str, runs: list[list[Recorded]], repeat: int) -> ToolStep | None:
        for answers in runs:
            if repeat < len(answers):
                return answers[repeat].step
            if answers and self._kinds.get(name) == "reads":
                return answers[-1].step  # Looking again. An action must be recorded each time.
        return None


def answered_alone(
    messages: list[dict[str, Any]], steps: Iterable[Step], kinds: dict[str, str]
) -> set[str]:
    """Tools with more answers in the conversation than calls that Caveat saw."""
    asked, answers = {}, Counter()
    for message in messages:
        if message.get("tool_calls"):
            calls = ((call.get("id"), call["function"]) for call in message["tool_calls"])
            asked = {key: call["name"] for key, call in calls if _is_readable(call["arguments"])}
        elif message.get("role") == "tool":
            answers[asked.pop(message.get("tool_call_id"), None)] += 1
    seen = Counter(step.name for step in steps if step.type == "tool")
    return {name for name, count in answers.items() if name in kinds and count > seen[name]}


def _is_readable(arguments: str) -> bool:
    """An agent may answer an unreadable call itself, without using the tool."""
    try:
        json.loads(arguments)
    except ValueError:
        return False
    return True


class ReplaySession(Session):
    def __init__(
        self, model: Any, seed: int, kinds: dict[str, str], runs: Iterable[Run], redactor: Redactor
    ):
        super().__init__(model, seed, kinds)
        runs = list(runs)
        self.tape = Tape(runs, seed, kinds)
        self._redactor = redactor
        # The working agent may answer some calls itself, for example to refuse them.
        self._normal = {
            name
            for run in runs
            for index, step in enumerate(run.steps)
            if step.type == "model"
            for name in answered_alone(step.messages, run.steps[:index], kinds)
        }

    def check_answers(self, messages: list[dict[str, Any]]) -> None:
        alone = answered_alone(messages, self.steps, self.kinds) - self._normal
        if alone:
            self.leave(
                f"the agent answered {', '.join(sorted(alone))} without session.tools(), so nobody "
                "knows what it did"
            )

    def tools(
        self, real: ToolCaller | None = None, *, fake: ToolCaller | None = None
    ) -> "ReplayTools":
        """The real tools are dropped here, so nothing in a replay can call them."""
        return ReplayTools(self, fake)

    def clean(self, value: Any) -> Any:
        """As it would look in a recording. The conversation shows which values are secrets."""
        last = [step.model_dump() for step in self.steps if step.type == "model"][-1:]
        return self._redactor.clean([last, value])[1]


class ReplayTools:
    def __init__(self, session: ReplaySession, fake: ToolCaller | None):
        self._session = session
        self._fake = fake

    def call(self, name: str, arguments: Any) -> Any:
        session = self._session
        with session.watching():
            session.stop_if_left()
            given = copy_json(arguments, f"The input of {name}")
            recorded, out_of_order = session.tape.find(name, session.clean(given))
            step = ToolStep(name=name, arguments=given, source="recording")
            kind = session.kinds.get(name)
            if kind in ("reads", "changes"):
                if recorded is None and kind == "reads" and self._fake is not None:
                    return self._look_up(step, arguments)
                if recorded is None:
                    session.leave(_why_left(name, given, kind))
                step.out_of_order = out_of_order
                return self._play(step, recorded)
            if self._fake is None:
                if kind == "fake":
                    raise SettingsError(f'{name} is marked "fake", but there is no fake')
                session.leave(_why_left(name, given, kind))
            return self._run_fake(step, recorded, arguments)

    def _play(self, step: ToolStep, recorded: ToolStep) -> Any:
        if recorded.error is None:
            self._session.steps.append(step)
            step.result = recorded.result
            return copy_json(recorded.result, "The recorded answer")
        error = _rebuild_error(recorded)
        if error is None:
            self._session.leave(
                f"{step.name} crashed in the recording, and that error can't be raised again: "
                f"{recorded.error}"
            )
        with self._session.recording(step):
            raise error

    def _look_up(self, step: ToolStep, arguments: Any) -> Any:
        """The fake answers a lookup that the recording doesn't have."""
        step.source = "fake"
        try:
            result = self._fake(step.name, arguments)
        except Exception as error:  # Many fakes only know the tools that change something.
            self._session.leave(
                f"{step.name}({json.dumps(step.arguments)}) is not in the recording, and the fake "
                f"could not answer it: {type(error).__name__}: {error}"
            )
        step.result = copy_json(result, f"The answer of {step.name}")
        self._session.steps.append(step)
        return result

    def _run_fake(self, step: ToolStep, recorded: ToolStep | None, arguments: Any) -> Any:
        """Always runs the fake, because it keeps track of what the agent did."""
        step.source = "fake"
        with self._session.recording(step):
            result = self._fake(step.name, arguments)
        step.result = copy_json(result, f"The answer of {step.name}")
        if recorded is None or recorded.error is not None:
            return result
        if canonical(self._session.clean(step.result)) != canonical(recorded.result):
            return result  # The situation is different now, and only the fake knows that.
        step.source, step.result = "recording", recorded.result
        return copy_json(recorded.result, "The recorded answer")


def _why_left(name: str, arguments: Any, kind: str | None) -> str:
    call = f"{name}({json.dumps(arguments)})"
    if kind == "changes":
        return (
            f"{call} changes something for real, so it was not called. It is not in the recording"
        )
    return f"{call} is not in the recording, and {name} has no fake"


def _rebuild_error(step: ToolStep) -> Exception | None:
    """The recorded error, so the agent's own error handling works. None if it isn't exact."""
    module, _, name = (step.error_type or "").rpartition(".")
    # Only classes that the agent has already loaded. A run file must not be able to load code.
    kind = getattr(sys.modules.get(module), name, None)
    if not (isinstance(kind, type) and issubclass(kind, Exception)) or step.error_args is None:
        return None
    try:
        error = kind(*step.error_args)
        return error if f"{name}: {error}" == step.error else None
    except Exception:
        return None


def latest_recording(agent: str) -> Path:
    parent = Path.cwd() / "runs" / agent
    folders = sorted(parent.glob("????-??-??_??-??-??")) if parent.is_dir() else []
    if not folders:
        raise SettingsError(f"There is no recording of {agent} yet. Run 'caveat record' first")
    return folders[-1]


def load_runs(folder: Path) -> dict[str, list[Run]]:
    """The runs of each case, in the order of their seeds."""
    cases = defaultdict(list)
    for file in folder.glob("*.jsonl"):
        run = load_run(file)
        cases[run.start.case].append(run)
    return {case: sorted(runs, key=lambda run: run.start.seed) for case, runs in cases.items()}


def replay(
    settings: Settings,
    model: Any,
    recording: Path,
    folder: Path,
    seeds: Seeds,
    at_once: int,
    show: Callable[[Run], None] = lambda run: None,
    redactor: Redactor | None = None,
) -> Path:
    """Runs the agent as it is now against a recording, and saves the runs in this folder."""
    recorded, redactor = load_runs(recording), redactor or make_redactor(settings)

    def session(case: dict, seed: int) -> Session:
        if case["name"] not in recorded:
            raise SettingsError(f"{case['name']} is not in the recording. Run 'caveat record'")
        return ReplaySession(model, seed, settings.tools, recorded[case["name"]], redactor)

    return run_all(settings, session, seeds, at_once, folder, redactor, show)


@dataclass(frozen=True)
class ReplayScore:
    runs: int
    left: int  # Runs that left the recording.
    recorded: int  # Answers from the recording.
    faked: int
    out_of_order: int  # Recorded answers that came after other actions than in this run.

    def __str__(self) -> str:
        answers = self.recorded + self.faked
        share = f"{self.recorded / answers:.0%}" if answers else "none"
        # Rounding must not hide a fake answer.
        share = "over 99%" if share == "100%" and self.faked else share
        text = (
            f"{share} of {answers} answers came from the recording and {self.faked} from fakes. "
            f"{self.left} of {self.runs} runs left the recording"
        )
        if self.out_of_order:
            text += f". {self.out_of_order} recorded answers were used out of order"
        return text


def score(runs: Iterable[Run]) -> ReplayScore:
    runs = list(runs)
    steps = [step for run in runs for step in run.steps if step.type == "tool"]
    return ReplayScore(
        runs=len(runs),
        left=sum(run.end.left_recording is not None for run in runs),
        recorded=sum(step.source == "recording" for step in steps),
        faked=sum(step.source == "fake" for step in steps),
        out_of_order=sum(step.out_of_order for step in steps),
    )
