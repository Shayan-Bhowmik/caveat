"""Finds the step where two groups of runs start to differ."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from caveat.replay import canonical
from caveat.runs import Run, ToolStep

END = "no more tools"
MUCH = 0.5  # The share of runs that must change what they do. Agents always vary a little.


@dataclass(frozen=True)
class Difference:
    step: int  # Counted in tool calls, from 1.
    what: str  # "tool", or the tool and its input, such as "issue_refund amount".
    before: str
    before_runs: tuple[int, int]  # How many of the runs do this, and how many were looked at.
    after: str
    after_runs: tuple[int, int]

    def __str__(self) -> str:
        old, new = ("{} of {} runs".format(*runs) for runs in (self.before_runs, self.after_runs))
        return f"step {self.step}, {self.what}: {self.before} ({old}) -> {self.after} ({new})"


def first_difference(old: Sequence[Run], new: Sequence[Run]) -> Difference | None:
    """The first step where one action became much more or much less common.

    First the tool is compared, then each of its inputs. An input counts only if most old runs use
    the same value. Free text, such as a message, is different in every run, so it is left out.
    """
    longest = max((len(_calls(run)) for run in [*old, *new]), default=0)
    for index in range(longest):
        before, after = _calls_at(index, old), _calls_at(index, new)
        if not before or not after:
            return None
        names = [name for name, _ in before], [name for name, _ in after]
        if _changed(*names):
            return _difference(index, "tool", *names)
        name = Counter(names[0]).most_common(1)[0][0]
        inputs = [[given for tool, given in side if tool == name] for side in (before, after)]
        for field in dict.fromkeys(field for side in inputs for given in side for field in given):
            values = [[given.get(field, "missing") for given in side] for side in inputs]
            stable = Counter(values[0]).most_common(1)[0][1] * 2 > len(values[0])
            if stable and values[1] and _changed(*values):
                return _difference(index, f"{name} {field}", *values)
    return None


def _changed(before: list[str], after: list[str]) -> bool:
    old, new = Counter(before), Counter(after)
    shares = ((old[value] / len(before), new[value] / len(after)) for value in old | new)
    return any(abs(new_share - old_share) >= MUCH for old_share, new_share in shares)


def _difference(index: int, what: str, before: list[str], after: list[str]) -> Difference:
    (was, was_runs), (now, now_runs) = (Counter(x).most_common(1)[0] for x in (before, after))
    return Difference(index + 1, what, was, (was_runs, len(before)), now, (now_runs, len(after)))


def _calls(run: Run) -> list[ToolStep]:
    return [step for step in run.steps if step.type == "tool"]


def _calls_at(index: int, runs: Sequence[Run]) -> list[tuple[str, dict[str, str]]]:
    """The tool and inputs that each run used at this place."""
    found = []
    for run in runs:
        calls = _calls(run)
        if index < len(calls):
            found.append((calls[index].name, _inputs(calls[index].arguments)))
        elif not run.end.left_recording:  # What a stopped run would have done is unknown.
            found.append((END, {}))
    return found


def _inputs(arguments: Any) -> dict[str, str]:
    fields = arguments if isinstance(arguments, dict) else {"inputs": arguments}
    return {name: canonical(value) for name, value in fields.items()}
