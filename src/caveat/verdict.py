"""Decides Pass, Block or Unsure from the checked runs of the old and the new agent."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PositiveInt, field_validator
from scipy.stats import fisher_exact

from caveat.checks import Result
from caveat.settings import Section, load_toml

Verdict = Literal["pass", "block", "unsure"]
Pair = tuple[Sequence[Result], Sequence[Result]]  # The old and the new runs of one case.


class VerdictLimits(Section):
    runs: list[PositiveInt] = Field(min_length=1)
    drop: float = Field(gt=0, le=1)
    chance: float = Field(gt=0, lt=1)
    never_repeats: PositiveInt
    lowest_old_rate: float = Field(ge=0, le=1)

    @field_validator("runs")
    @classmethod
    def _growing(cls, runs: list[int]) -> list[int]:
        if runs != sorted(set(runs)):
            raise ValueError("must grow, such as [5, 10, 20]")
        return runs


LIMITS = load_toml(Path(__file__).with_name("limits.toml"), VerdictLimits)


@dataclass(frozen=True)
class Counts:
    runs: int
    passed: int
    left: int  # Left the recording, so nobody knows whether they would have passed.
    broke_never: int

    @classmethod
    def of(cls, results: Sequence[Result]) -> "Counts":
        return cls(
            runs=len(results),
            passed=sum(result.status == "pass" for result in results),
            left=sum(result.status == "left" for result in results),
            broke_never=sum(
                any(failure.check == "never" for failure in result.failures) for result in results
            ),
        )

    def __str__(self) -> str:
        left = f" ({self.left} left the recording)" if self.left else ""
        return f"{self.passed} of {self.runs}{left}"


@dataclass(frozen=True)
class CaseVerdict:
    verdict: Verdict
    reason: str
    old: Counts
    new: Counts


@dataclass(frozen=True)
class Decision:
    cases: dict[str, CaseVerdict]

    @property
    def verdict(self) -> Verdict:
        found = {case.verdict for case in self.cases.values()}
        return next((each for each in ("block", "unsure") if each in found), "pass")


@cache
def chance_of_drop(old_passed: int, old_runs: int, new_passed: int, new_runs: int) -> float:
    """Fisher's exact test: how often a drop this big happens when nothing changed."""
    table = [[old_passed, old_runs - old_passed], [new_passed, new_runs - new_passed]]
    return float(fisher_exact(table, alternative="greater").pvalue)


def decide(
    get_runs: Callable[[list[str], int], dict[str, Pair]],
    names: Sequence[str],
    limits: VerdictLimits = LIMITS,
) -> Decision:
    """Adds runs to the unsure cases until every case is settled or the runs are used up.

    get_runs(names, count) returns the first `count` old and new runs of each named case.
    """
    if not names:
        raise ValueError("There are no cases to judge")
    pairs: dict[str, Pair] = {}
    unsure = list(names)
    for count in limits.runs:
        found = get_runs(unsure, count)
        for name in unsure:
            if [len(runs) for runs in found[name]] != [count, count]:
                raise ValueError(f"{name} needs {count} old and {count} new runs")
            pairs[name] = found[name]
        decision = judge(pairs, limits)
        unsure = [name for name, case in decision.cases.items() if case.verdict == "unsure"]
        if not unsure:
            break
    return decision


def judge(pairs: dict[str, Pair], limits: VerdictLimits = LIMITS) -> Decision:
    """The verdict for each case, from the runs so far."""
    for name, (old, new) in pairs.items():
        if not old or len(old) != len(new):
            raise ValueError(f"{name} needs the same number of old and new runs")
    counts = {name: (Counts.of(old), Counts.of(new)) for name, (old, new) in pairs.items()}
    old_is_clean = not any(old.broke_never for old, _ in counts.values())
    # Every case gets an equal share of the chance of a false block.
    chance = limits.chance / len(counts)
    return Decision(
        {
            name: CaseVerdict(*_judge_case(old, new, old_is_clean, chance, limits), old, new)
            for name, (old, new) in counts.items()
        }
    )


def _drop(old_passed: int, new_passed: int, runs: int) -> float:
    """Subtracts first: 5/5 - 4/5 is a little under 0.2 on a computer, but (5 - 4)/5 is not."""
    return (old_passed - new_passed) / runs


def _judge_case(
    old: Counts, new: Counts, old_is_clean: bool, chance: float, limits: VerdictLimits
) -> tuple[Verdict, str]:
    rates = f"passed {old} before and {new} now"

    if old_is_clean and new.broke_never >= limits.never_repeats:
        return "block", (
            f'a "never" rule was broken in {new.broke_never} of {new.runs} runs. The old agent '
            "never did that"
        )

    # To block, runs that left the recording count in favour of the new agent.
    new_best = new.passed + new.left
    luck = chance_of_drop(old.passed, old.runs, new_best, new.runs)
    often = f"{luck:.2%}" if luck >= 0.0001 else "less than 0.01%"
    if _drop(old.passed, new_best, old.runs) >= limits.drop and luck <= chance:
        return "block", (
            f"{rates}. With no real change, a drop this big happens {often} of the time"
        )

    # To pass, they count against it. An unknown result must not look like a good one.
    if new.broke_never:
        return "unsure", f'a "never" rule was broken in {new.broke_never} of {new.runs} runs'
    if old.passed / old.runs < limits.lowest_old_rate:
        if (old.passed + old.left) / old.runs >= limits.lowest_old_rate:
            return "unsure", f"{rates}. Too many runs left the recording. Record more runs per case"
        return "unsure", f"{rates}. The old agent fails too often to compare with"
    if _drop(old.passed + old.left, new.passed, old.runs) >= limits.drop:
        if _drop(old.passed, new_best, old.runs) < limits.drop:  # Only unknown runs are in the way.
            return "unsure", f"{rates}. Too many runs left the recording to tell"
        return "unsure", f"{rates}. That could be a real drop or chance"
    return "pass", rates
