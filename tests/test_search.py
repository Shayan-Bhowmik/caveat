"""The search for the guilty edit, with agents whose behaviour is known."""

import pytest
import simulate_blame

from caveat.checks import Failure, Result
from caveat.search import CantRun, OutOfBudget, find_guilty

GOOD, LEFT = Result("pass"), Result("left")
BAD = Result("fail", (Failure("final state", "wrong"),))
EIGHT = frozenset(range(8))


class Agent:
    """`runs(mix)` gives the results that repeat for this mix."""

    def __init__(self, runs, budget=1000):
        self.runs, self.budget, self.made = runs, budget, {}

    def __call__(self, mix, count):
        pattern = self.runs(mix)
        self.made[mix] = max(count, self.made.get(mix, 0))
        if sum(self.made.values()) > self.budget:
            raise OutOfBudget
        return [pattern[n % len(pattern)] for n in range(count)]


def broken_if(test):
    return lambda mix: [BAD] if test(mix) else [GOOD]


@pytest.mark.parametrize("guilty", range(8))
def test_one_guilty_edit(guilty):
    agent = Agent(broken_if(lambda mix: guilty in mix))
    found = find_guilty(8, agent)
    assert (found.ending, found.edits) == ("one", (guilty,))
    assert found.evidence[frozenset([guilty])].passed == 0  # Both confirmations were made.
    assert found.evidence[EIGHT - {guilty}].passed == 5
    assert sum(agent.made.values()) <= 60


@pytest.mark.parametrize("pair", [(0, 1), (0, 7), (2, 5), (3, 4), (6, 7)])
def test_pairs(pair):
    found = find_guilty(8, Agent(broken_if(lambda mix: set(pair) <= mix)))
    assert (found.ending, found.edits) == ("together", pair)
    found = find_guilty(8, Agent(broken_if(lambda mix: set(pair) & mix)))
    assert (found.ending, found.edits) == ("each", pair)


def test_three_edits_are_not_reported_as_a_cause():
    for test in (lambda mix: {1, 4, 6} <= mix, lambda mix: {1, 4, 6} & mix):
        assert find_guilty(8, Agent(broken_if(test))).ending == "unknown"


def test_no_guilty_edit():
    """The test was blocked by bad luck. With more runs, the new agent is as good as the old."""

    def lucky(mix):
        return [BAD] * 4 + [GOOD] * 16 if mix == EIGHT else [GOOD]

    found = find_guilty(8, Agent(lucky))
    assert found.ending == "unknown"
    assert "no longer clear" in found.reason
    assert found.edits == tuple(range(8))


def test_a_break_that_no_mix_shows_is_unknown():
    found = find_guilty(8, Agent(broken_if(lambda mix: mix == EIGHT)))
    assert found.ending == "unknown"
    assert "seems to need 8" in found.reason


def test_the_budget_runs_out():
    for budget in range(1, 60):
        agent = Agent(broken_if(lambda mix: 6 in mix), budget)
        found = find_guilty(8, agent)
        if found.ending == "unknown":
            assert "budget" in found.reason
            assert 6 in found.edits  # Never cleared by mistake.
        else:
            assert (found.ending, found.edits) == ("one", (6,))
    assert find_guilty(8, Agent(broken_if(lambda mix: 6 in mix), 32)).edits == (4, 5, 6, 7)


def test_mixes_that_cant_run_are_stepped_around():
    def picky(mix):
        if len(mix) in (2, 4):
            raise CantRun("half a change")
        return [BAD] if 5 in mix else [GOOD]

    found = find_guilty(8, Agent(picky))
    assert (found.ending, found.edits) == ("one", (5,))
    assert found.evidence[frozenset({0, 1, 2, 3})] is None

    def hopeless(mix):
        if mix and mix != EIGHT:
            raise CantRun("half a change")
        return [BAD] if mix else [GOOD]

    assert find_guilty(8, Agent(hopeless)).ending == "unknown"


def test_both_confirmations_are_needed():
    def also_without(mix):  # 3 breaks it, but so does having all the others.
        return [BAD] if 3 in mix or len(mix) == 7 else [GOOD]

    assert find_guilty(8, Agent(also_without)).ending == "unknown"

    def only_a_little(mix):  # With 3 alone the break is too small to be sure.
        return [BAD] if 3 in mix and len(mix) > 1 else [GOOD, GOOD, GOOD, BAD]

    assert find_guilty(8, Agent(only_a_little)).ending == "unknown"


def test_runs_that_left_the_recording_prove_nothing():
    def leaves(mix):
        return [LEFT] if 0 < len(mix) < 8 else [BAD] if mix else [GOOD]

    assert find_guilty(8, Agent(leaves)).ending == "unknown"


def test_a_single_edit_needs_no_search():
    found = find_guilty(1, Agent(broken_if(lambda mix: mix)))
    assert (found.ending, found.edits) == ("one", (0,))
    with pytest.raises(ValueError):
        find_guilty(0, Agent(broken_if(lambda mix: mix)))


def test_with_noise_it_finds_at_least_85_percent():
    """Correct runs fall from 95% to 15%, and 5% of the runs leave the recording."""
    row = simulate_blame.simulate(simulate_blame.Scenario("one", 8, 0.95, 0.15, 0.05), 300)
    assert row["right"] >= 0.85
    assert row["wrong"] <= 0.02
