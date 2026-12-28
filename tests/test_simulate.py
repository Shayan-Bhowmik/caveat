"""A small, fixed part of the simulation, so a change to the limits can't go unnoticed."""

import json

import simulate

from caveat.verdict import LIMITS


def test_the_worst_unstable_agent_stays_under_five_percent():
    agent = simulate.Agent(0.5, never=0.12)
    result = simulate.simulate(simulate.Scenario(1, agent, agent, agent), 2000)
    assert 0.02 < result["block"] <= 0.05


def test_a_complete_break_is_always_caught():
    scenario = simulate.Scenario(8, simulate.Agent(1), simulate.Agent(0), simulate.Agent(1))
    result = simulate.simulate(scenario, 100)
    assert result["block"] == 1
    assert result["new_runs_per_case"] <= 10


def test_saved_results_belong_to_the_current_limits():
    saved = json.loads(simulate.SAVED.read_text(encoding="utf-8"))
    assert saved["limits"] == LIMITS.model_dump(), "Run python scripts/simulate.py again"
    assert saved["worst"] <= 0.05
