"""Tests the verdicts on made-up agents whose true pass rates are known. Needs no model.

    python scripts/simulate.py                about a minute, saves bench/results/simulation.json
    python scripts/simulate.py --suites 200   a quick look, saves nothing

Every made-up test suite goes through caveat.verdict.decide, the same code that judges real runs.
"""

import argparse
import json
import os
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path

from caveat.checks import Failure, Result
from caveat.verdict import LIMITS, VerdictLimits, decide

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "bench" / "results" / "simulation.json"
SUITES = 4000

PASS, LEFT = Result("pass"), Result("left")
WRONG = Result("fail", (Failure("final state", "wrong"),))
NEVER = Result("fail", (Failure("never", "broke a rule"),))
KINDS = [PASS, NEVER, LEFT, WRONG]


@dataclass(frozen=True)
class Agent:
    """How often a run passes, breaks a "never" rule or leaves the recording. The rest is wrong."""

    passes: float
    never: float = 0.0
    left: float = 0.0

    def runs(self, rng: random.Random, count: int) -> list[Result]:
        wrong = max(0.0, 1 - self.passes - self.never - self.left)
        return rng.choices(KINDS, [self.passes, self.never, self.left, wrong], k=count)


@dataclass(frozen=True)
class Scenario:
    """A test suite. In the first case the agent goes from `old` to `new`. The rest are steady."""

    cases: int
    old: Agent
    new: Agent
    rest: Agent


def simulate(scenario: Scenario, suites: int, limits: VerdictLimits = LIMITS) -> dict:
    rng = random.Random(repr(scenario))  # The same scenario always gives the same result.
    verdicts, used = Counter(), 0
    names = [str(number) for number in range(scenario.cases)]
    for _ in range(suites):
        most = limits.runs[-1]
        pairs = {name: [scenario.rest.runs(rng, most) for _ in range(2)] for name in names}
        pairs["0"] = [scenario.old.runs(rng, most), scenario.new.runs(rng, most)]
        decision = decide(
            lambda wanted, count, pairs=pairs: {
                name: (pairs[name][0][:count], pairs[name][1][:count]) for name in wanted
            },
            names,
            limits,
        )
        verdicts[decision.verdict] += 1
        used += decision.cases["0"].new.runs
    rates = {verdict: verdicts[verdict] / suites for verdict in ("block", "unsure", "pass")}
    return {**asdict(scenario), **rates, "new_runs_per_case": used / suites}


def unchanged() -> list[Scenario]:
    """Nothing changed, so every Block is false. Weak agents are included on purpose."""
    found = []
    for cases, passes, never, left in product(
        (1, 8, 20), (0.5, 0.7, 0.9, 1.0), (0.0, 0.05, 0.12, 0.2), (0.0, 0.1)
    ):
        if passes + never + left > 1.0001:
            continue
        agent = Agent(passes, never, left)
        found.append(Scenario(cases, agent, agent, agent))
        if cases > 1 and never:  # Only one case breaks the rule, so the old agent looks clean.
            found.append(Scenario(cases, agent, agent, Agent(passes, 0.0, left)))
    return found


def drops() -> list[Scenario]:
    """One case really gets worse, by failing or by breaking a "never" rule."""
    found = []
    for never, cases, old, drop in product(
        (False, True), (1, 8), (1.0, 0.9), (0.1, 0.2, 0.3, 0.5, 0.8)
    ):
        new = Agent(round(old - drop, 2), drop if never else 0.0)
        found.append(Scenario(cases, Agent(old), new, Agent(1.0)))
    return found


def false_blocks(limits: VerdictLimits, suites: int = SUITES) -> float:
    """The highest rate of false blocks for a whole test suite, when nothing changed."""
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        jobs = [pool.submit(simulate, scenario, suites, limits) for scenario in unchanged()]
        return max(job.result()["block"] for job in jobs)


def describe(agent: dict) -> str:
    return f"{agent['passes']:.0%} pass, {agent['never']:.0%} never, {agent['left']:.0%} left"


def show(results: dict) -> None:
    print("Nothing changed: the five highest rates of false blocks for a whole test suite")
    for row in sorted(results["unchanged"], key=lambda row: -row["block"])[:5]:
        print(f"  {row['block']:6.2%}  {row['cases']:2} cases, {describe(row['old'])}")
    print("\nOne case gets worse                           Block  Unsure   Pass   Runs")
    for row in results["drops"]:
        drop = row["old"]["passes"] - row["new"]["passes"]
        kind = "breaks a rule" if row["new"]["never"] else "fails"
        what = f"{row['cases']} cases, {row['old']['passes']:.0%} old, {drop:.0%} more {kind}"
        rates = "".join(f"{row[verdict]:8.1%}" for verdict in ("block", "unsure", "pass"))
        print(f"  {what:42}{rates}{row['new_runs_per_case']:7.1f}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tests the verdicts on made-up agents.")
    parser.add_argument("--suites", type=int, default=SUITES)
    suites = parser.parse_args().suites
    groups = {"unchanged": unchanged(), "drops": drops()}
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        waiting = {
            name: [pool.submit(simulate, scenario, suites) for scenario in scenarios]
            for name, scenarios in groups.items()
        }
        results = {name: [job.result() for job in jobs] for name, jobs in waiting.items()}
    show(results)
    worst = max(row["block"] for row in results["unchanged"])
    print(f"\nWorst rate of false blocks: {worst:.2%}. The most allowed is 5%")
    if suites == SUITES:
        saved = {"limits": LIMITS.model_dump(), "suites": suites, "worst": worst, **results}
        SAVED.write_text(json.dumps(saved, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"Saved to {SAVED}")
    return 0 if worst <= 0.05 else 1


if __name__ == "__main__":
    raise SystemExit(main())
