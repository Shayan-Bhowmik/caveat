"""Checks one run against its expected final state and the rules file.

Steps are counted in tool calls: step 1 is the first tool the agent used.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import PositiveFloat, PositiveInt, field_validator, model_validator

from caveat.redact import LABEL, Redactor
from caveat.replay import canonical, plain
from caveat.runs import Run, ToolStep
from caveat.settings import Section, Settings, SettingsError, load_toml


def _valid_pattern(pattern: str | None) -> str | None:
    try:
        re.compile(pattern or "")
    except re.error as error:
        raise ValueError(f"{pattern!r} is not a valid pattern: {error}") from error
    return pattern


class Must(Section):
    call: str


class Never(Section):
    call: str
    before: str | None = None  # Never call it before this other tool has worked.
    more_than: PositiveInt | None = None  # Never let it work more often than this.

    @model_validator(mode="after")
    def _one_kind(self) -> "Never":
        if self.before and self.more_than:
            raise ValueError("use before or more_than, not both. Write two rules")
        return self


class InputRule(Section):
    min: float | None = None
    max: float | None = None
    pattern: str | None = None  # The whole text must match.
    one_of: list[Any] | None = None

    _pattern = field_validator("pattern")(_valid_pattern)

    @model_validator(mode="after")
    def _not_empty(self) -> "InputRule":
        if not self.model_fields_set:
            raise ValueError("needs min, max, pattern or one_of")
        return self


class Output(Section):
    pattern: str | None = None  # The whole final reply must match.
    json_fields: list[str] | None = None  # The final reply must be JSON with these fields.

    _pattern = field_validator("pattern")(_valid_pattern)


class Limits(Section):
    tool_calls: PositiveInt | None = None
    tokens: PositiveInt | None = None
    seconds: PositiveFloat | None = None


class Rules(Section):
    must: list[Must] = []
    never: list[Never] = []
    inputs: dict[str, dict[str, InputRule]] = {}
    output: Output = Output()
    limits: Limits = Limits()

    def tools(self) -> set[str]:
        names = {rule.call for rule in [*self.must, *self.never]} | self.inputs.keys()
        return names | {rule.before for rule in self.never if rule.before}


def missing_rules(old: Rules, new: Rules) -> list[str]:
    """The old rules that are gone or different. Extra rules are fine."""
    kept = set(_in_words(new))
    return [rule for rule in _in_words(old) if rule not in kept]


def _in_words(rules: Rules) -> Iterator[str]:
    yield from (f"must call {rule.call}" for rule in rules.must)
    for rule in rules.never:
        ending = f" before {rule.before}" if rule.before else ""
        ending += f" more than {_times(rule.more_than)}" if rule.more_than else ""
        yield f"never call {rule.call}{ending}"
    parts = {"output": rules.output, "limits": rules.limits}
    for tool, fields in rules.inputs.items():
        parts |= {f"{tool} {field}": rule for field, rule in fields.items()}
    for name, part in parts.items():
        for key, value in part.model_dump(exclude_none=True).items():
            yield f"{name}: {key} = {value}"


@dataclass(frozen=True)
class Failure:
    check: str
    reason: str
    step: int | None = None

    def __str__(self) -> str:
        return f"{self.reason}, step {self.step}" if self.step else self.reason


@dataclass(frozen=True)
class Result:
    """left: the run left the recording before it did anything wrong, so it proves nothing."""

    status: Literal["pass", "fail", "left"]
    failures: tuple[Failure, ...] = ()


class Checker:
    def __init__(self, settings: Settings, cases: list[dict[str, Any]], redactor: Redactor):
        file = settings.agent.rules
        self.rules = load_toml(file, Rules) if file else Rules()
        unknown = self.rules.tools() - settings.tools.keys()
        if unknown:  # A rule about a misspelled tool would never apply, and nobody would notice.
            raise SettingsError(
                f"{file} has a rule about {', '.join(sorted(unknown))}, which is not in [tools] in "
                "caveat.toml"
            )
        without = [case["name"] for case in cases if "expected" not in case]
        if without:
            raise SettingsError(f"These cases have no expected final state: {', '.join(without)}")
        # Saved runs hold labels, not secrets, so the expected state needs the same labels.
        self._expected = {case["name"]: redactor.clean(case)["expected"] for case in cases}

    def check(self, run: Run) -> Result:
        calls = [step for step in run.steps if step.type == "tool"]
        if run.end.left_recording:
            # The run is not finished. Only what it already did can be judged.
            failures = (*self._never(calls), *self._inputs(run, calls))
            return Result("fail" if failures else "left", failures)
        failures = (
            *self._crash(run),
            *self._final_state(run),
            *self._must(calls),
            *self._never(calls),
            *self._inputs(run, calls),
            *self._output(run),
            *self._limits(run, calls),
        )
        return Result("fail" if failures else "pass", failures)

    def _crash(self, run: Run) -> Iterator[Failure]:
        if run.end.error:
            yield Failure("crash", f"the agent crashed: {run.end.error}")

    def _final_state(self, run: Run) -> Iterator[Failure]:
        if run.start.case not in self._expected:
            raise SettingsError(f"{run.start.case} is in the runs, but not in the cases file")
        for reason in _differences(self._expected[run.start.case], run.end.final_state, ""):
            yield Failure("final state", f"final state: {reason}")

    def _must(self, calls: list[ToolStep]) -> Iterator[Failure]:
        for rule in self.rules.must:
            tries = [step for step in calls if step.name == rule.call]
            if not any(map(_worked, tries)):
                problem = "was called but never worked" if tries else "was never called"
                yield Failure("must", f"{rule.call} {problem}")

    def _never(self, calls: list[ToolStep]) -> Iterator[Failure]:
        for rule in self.rules.never:
            worked = 0
            for number, step in enumerate(calls, 1):
                if step.name == rule.before and _worked(step):
                    break
                if step.name != rule.call:
                    continue
                worked += _worked(step)
                if rule.more_than is None:
                    ending = f" before {rule.before}" if rule.before else ""
                elif worked > rule.more_than:
                    ending = f" more than {_times(rule.more_than)}"
                else:
                    continue
                yield Failure("never", f"{rule.call} was called{ending}", number)
                break

    def _inputs(self, run: Run, calls: list[ToolStep]) -> Iterator[Failure]:
        self._check_field_names(run)
        for number, step in enumerate(calls, 1):
            given = step.arguments if isinstance(step.arguments, dict) else {}
            for field, rule in self.rules.inputs.get(step.name, {}).items():
                problem = _input_problem(given[field], rule) if field in given else None
                if problem:
                    where = f"{step.name} {field}"
                    _refuse_hidden(given[field], f"The rule about {where}")
                    reason = f"{where} is {_short(given[field])}, {problem}"
                    yield Failure("inputs", reason, number)

    def _check_field_names(self, run: Run) -> None:
        for model_call in run.steps:
            if model_call.type != "model":
                continue
            for tool in model_call.tools:
                known = tool["function"].get("parameters", {}).get("properties")
                rules = self.rules.inputs.get(tool["function"]["name"], {})
                if known is not None and rules.keys() - known.keys():
                    raise SettingsError(
                        f"The rules mention {', '.join(sorted(rules.keys() - known.keys()))}, but "
                        f"{tool['function']['name']} only has: {', '.join(known)}"
                    )

    def _output(self, run: Run) -> Iterator[Failure]:
        rule = self.rules.output
        if rule.pattern is None and rule.json_fields is None:
            return
        last = next((step for step in reversed(run.steps) if step.type == "model"), None)
        if last is None or last.reply is None or last.reply.get("tool_calls"):
            yield Failure("output", "the agent stopped without a final reply")
            return
        text = (last.reply.get("content") or "").strip()
        problem = None
        if rule.pattern is not None and not re.fullmatch(rule.pattern, text):
            problem = f"which doesn't match {rule.pattern}"
        elif rule.json_fields is not None:
            problem = _json_problem(text, rule.json_fields)
        if problem:
            _refuse_hidden(text, "The rule about the final reply")
            yield Failure("output", f"the final reply is {_short(text)}, {problem}")

    def _limits(self, run: Run, calls: list[ToolStep]) -> Iterator[Failure]:
        limits = self.rules.limits
        for used, limit, unit in (
            (run.end.seconds, limits.seconds, "seconds"),
            (run.tokens, limits.tokens, "tokens"),
            (len(calls), limits.tool_calls, "tool calls"),
        ):
            if limit is not None and used > limit:
                yield Failure("limits", f"used {used:g} {unit}, above the limit of {limit:g}")


def _worked(step: ToolStep) -> bool:
    """A tool can fail by crashing, or by answering with an "error" field."""
    answered_error = isinstance(step.result, dict) and bool(step.result.get("error"))
    return step.error is None and not answered_error


def _differences(expected: Any, actual: Any, where: str) -> Iterator[str]:
    """Every place where two JSON values differ, in words."""
    if canonical(expected) == canonical(actual):
        return
    if isinstance(expected, dict) and isinstance(actual, dict):
        for name in [*expected, *(name for name in actual if name not in expected)]:
            place = f"{where}, {name}" if where else name
            if name not in actual:
                yield f"{place} is missing"
            elif name not in expected:
                yield f"{place} was not expected, but is {_short(actual[name])}"
            else:
                yield from _differences(expected[name], actual[name], place)
    elif isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        for number, pair in enumerate(zip(expected, actual, strict=True), 1):
            yield from _differences(*pair, f"{where} item {number}".strip())
    else:
        yield f"{where or 'it'} should be {_short(expected)}, but is {_short(actual)}"


def _input_problem(value: Any, rule: InputRule) -> str | None:
    if rule.min is not None or rule.max is not None:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return "which is not a number"
        if rule.min is not None and not value >= rule.min:
            return f"below the limit of {rule.min:g}"
        if rule.max is not None and not value <= rule.max:
            return f"above the limit of {rule.max:g}"
    if rule.pattern is not None:
        if not isinstance(value, str):
            return "which is not text"
        if not re.fullmatch(rule.pattern, value):
            return f"which doesn't match {rule.pattern}"
    if rule.one_of is not None and canonical(value) not in map(canonical, rule.one_of):
        return f"which is not one of {_short(rule.one_of)}"
    return None


def _json_problem(text: str, fields: list[str]) -> str | None:
    try:
        reply = json.loads(text)
    except ValueError:
        return "which is not JSON"
    if not isinstance(reply, dict):
        return "which is not a JSON object"
    missing = [field for field in fields if field not in reply]
    return f"without {', '.join(missing)}" if missing else None


def _refuse_hidden(value: Any, rule: str) -> None:
    """A removed secret can't be judged, so blaming the agent for it would be wrong."""
    if LABEL.search(json.dumps(value)):
        raise SettingsError(
            f"{rule} looks at a value that was removed as a secret. Change the rule"
        )


def _short(value: Any) -> str:
    text = json.dumps(plain(value), ensure_ascii=False)
    return text if len(text) <= 120 else f"{text[:117]}..."


def _times(count: int) -> str:
    return "once" if count == 1 else f"{count} times"
