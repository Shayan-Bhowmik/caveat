"""Finds the guilty edit by halving. Needs only a way to get checked runs, so it can be simulated.

Edits are numbers here. A mix is a set of them: the empty one is the old agent, all is the new one.

1. The break must still be clear with at least FIRST runs on both sides
2. Halving: does half of the edits break the agent? If neither half does, the halves need each other
3. Two confirmations, with the same limits as every verdict: only this edit breaks the agent, and
   all edits without this one don't
Anything else ends with "unknown". A guess is never presented as the cause.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from caveat.checks import Result
from caveat.verdict import LIMITS, Counts, judge

Mix = frozenset[int]
GetRuns = Callable[[Mix, int], Sequence[Result]]  # The first runs of this mix.
# one: a single edit. together: two that break it only together. each: two that both break it.
Ending = Literal["one", "together", "each", "unknown"]

FIRST = 10  # Runs of the old and the new agent before the search starts.
STEPS = (5, 10, 15, 20)  # Runs of a mix. More only while it isn't clear which agent it is like.
SURE = math.log(50)  # A mix must fit one of the two agents 50 times better than the other.


class CantRun(Exception):
    """This mix of edits can't run. The message says why."""


class OutOfBudget(Exception):
    pass


class CouldntTell(Exception):
    pass


@dataclass(frozen=True)
class Blame:
    ending: Ending
    edits: tuple[int, ...]  # The guilty ones. For "unknown": the ones still under suspicion.
    reason: str
    evidence: dict[Mix, Counts | None]  # Every mix that was tried. None if it couldn't run.


@dataclass
class _Search:
    all: Mix
    get: GetRuns
    evidence: dict[Mix, Counts | None] = field(default_factory=dict)
    suspects: tuple[int, ...] = ()
    old_rate: float = 1.0
    new_rate: float = 0.0

    def runs(self, mix: Mix, count: int) -> Sequence[Result]:
        try:
            results = self.get(mix, count)
        except CantRun:
            self.evidence[mix] = None
            raise
        known = self.evidence.get(mix)
        if known is None or known.runs <= len(results):
            self.evidence[mix] = Counts.of(results)
        return results

    def is_worse(self, better: Mix, worse: Mix, first: int = 0) -> int:
        """Whether a verdict would be Block, if `better` were the old agent. 0, or the runs it took.

        Unlike a test, this doesn't stop at a Pass. Five good runs can't rule out a partial break.
        """
        for count in LIMITS.runs:
            if count >= first:
                pair = self.runs(better, count), self.runs(worse, count)
                if judge({"": pair}).verdict == "block":
                    return count
        return 0

    def breaks(self, mix: Mix) -> bool:
        return bool(self.is_worse(frozenset(), mix))

    def fixes(self, removed: Mix) -> bool:
        """Without these edits the agent is clearly better, and not clearly worse than the old."""
        rest = self.all - removed
        count = self.is_worse(rest, self.all)
        if not count:
            return False
        pair = self.runs(frozenset(), count), self.runs(rest, count)
        return judge({"": pair}).verdict != "block"

    def start(self) -> None:
        count = self.is_worse(frozenset(), self.all, FIRST)
        if not count:
            raise CouldntTell("With more runs, the break is no longer clear. It may be chance")
        self.old_rate = _rate(self.runs(frozenset(), count))
        self.new_rate = _rate(self.runs(self.all, count))

    def is_broken(self, mix: Mix) -> bool | None:
        """Whether a mix behaves like the new agent, not like the old. None if that isn't clear."""
        if mix == self.all:
            return True
        for count in STEPS:
            try:
                results = self.runs(mix, count)
            except CantRun:
                return None
            passed = sum(result.status == "pass" for result in results)
            failed = sum(result.status == "fail" for result in results)
            if not passed + failed:
                return None
            weight = passed * math.log(self.new_rate / self.old_rate)
            weight += failed * math.log((1 - self.new_rate) / (1 - self.old_rate))
            if abs(weight) >= SURE:
                return weight > 0
        return None

    def find(self, edits: tuple[int, ...], context: Mix = frozenset()) -> tuple[int, ...]:
        """The fewest of these edits that break the agent, when `context` is there too."""
        self.suspects = edits
        if len(edits) == 1:
            return edits
        first, second = edits[: len(edits) // 2], edits[len(edits) // 2 :]
        answers = []
        for half in (first, second):
            answers.append(self.is_broken(context.union(half)))
            if answers[-1]:
                return self.find(half, context)
        if None in answers:  # A half couldn't be judged. Smaller mixes often can.
            for edit in edits:
                if self.is_broken(context | {edit}):
                    return (edit,)
            raise CouldntTell("Too many mixes of these edits can't run, or gave no clear result")
        needed = self.find(first, context.union(second))
        needed += self.find(second, context.union(needed))
        self.suspects = needed
        return needed

    def solve(self) -> tuple[Ending, tuple[int, ...], str]:
        self.start()
        found = self.find(tuple(sorted(self.all)))
        self.suspects = found
        if len(found) == 1:
            return self._one(found)
        if len(found) == 2:
            return self._together(found)
        raise CouldntTell(f"No edit and no pair breaks the agent. It seems to need {len(found)}")

    def _one(self, found: tuple[int, ...]) -> tuple[Ending, tuple[int, ...], str]:
        guilty = frozenset(found)
        if guilty == self.all:
            return "one", found, "It is the only edit"
        if not self.breaks(guilty):
            raise CouldntTell("This edit is the most likely one, but alone it didn't clearly break")
        if self.fixes(guilty):
            return "one", found, "Alone it breaks the agent, and without it the agent works"
        rest = self.all - guilty
        if self.is_broken(rest):  # Then another edit breaks it too.
            other = self.find(tuple(sorted(rest)))
            self.suspects = both = tuple(sorted(found + other))
            if len(other) == 1 and self.breaks(frozenset(other)) and self.fixes(frozenset(both)):
                return "each", both, "Each of the two breaks the agent alone"
        raise CouldntTell("Without this edit, the agent still doesn't clearly work")

    def _together(self, found: tuple[int, ...]) -> tuple[Ending, tuple[int, ...], str]:
        if not self.breaks(frozenset(found)):
            raise CouldntTell("These two are the most likely, but alone they didn't clearly break")
        for edit in found:
            if self.is_broken(frozenset([edit])) is not False or not self.fixes(frozenset([edit])):
                raise CouldntTell("These two break the agent, but maybe not only together")
        return "together", found, "Only the two together break the agent. Without either, it works"


def find_guilty(edits: int, get: GetRuns) -> Blame:
    """The edit that broke the agent, or two, or an honest "unknown"."""
    if edits < 1:
        raise ValueError("There are no edits to blame")
    search = _Search(frozenset(range(edits)), get, suspects=tuple(range(edits)))
    try:
        ending, found, reason = search.solve()
    except CouldntTell as unknown:
        ending, found, reason = "unknown", search.suspects, str(unknown)
    except CantRun as problem:
        ending, found, reason = "unknown", search.suspects, f"A mix can't be checked: {problem}"
    except OutOfBudget:
        ending, found, reason = "unknown", search.suspects, "The budget for runs is used up"
    return Blame(ending, found, reason, search.evidence)


def _rate(results: Sequence[Result]) -> float:
    """The share of known runs that passed. Never exactly 0 or 1: 10 runs can't show that."""
    passed = sum(result.status == "pass" for result in results)
    failed = sum(result.status == "fail" for result in results)
    return (passed + 0.5) / (passed + failed + 1)
