"""Tests the blame search on made-up changes whose guilty edits are known. Needs no model.

    python scripts/simulate_blame.py                about a minute, saves the result
    python scripts/simulate_blame.py --changes 100  a quick look, saves nothing

The result goes to bench/results/blame_simulation.json. Every made-up change goes through
caveat.search.find_guilty, the same code that searches for real. Only changes that caveat test
blocks are counted, because blame starts from a Block.
"""

import argparse
import json
import math
import os
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from caveat import search
from caveat.blame import BUDGET
from caveat.checks import Failure, Result
from caveat.verdict import LIMITS, decide

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "bench" / "results" / "blame_simulation.json"
CHANGES = 2000

PASS, LEFT = Result("pass"), Result("left")
WRONG = Result("fail", (Failure("final state", "wrong"),))


@dataclass(frozen=True)
class Scenario:
    kind: str  # one, together, each, or none: nothing changed, and the Block was false.
    edits: int
    works: float  # The pass rate of the working agent.
    broken: float  # And of the broken one.
    left: float = 0.0  # Runs that leave the recording, whatever the edits.
    cant_run: float = 0.0  # Mixes that can't run.
    budget: int = BUDGET


def one_change(scenario: Scenario, rng: random.Random) -> tuple[str, int] | None:
    """How the search ended, and its runs. None if caveat test wouldn't have blocked."""
    guilty = set(rng.sample(range(scenario.edits), 1 if scenario.kind == "one" else 2))
    everything = frozenset(range(scenario.edits))
    kept: dict[frozenset, list[Result]] = {}
    cant: dict[frozenset, bool] = {}
    used, budget = 0, math.inf  # The test itself isn't limited.

    def is_broken(mix: frozenset) -> bool:
        if scenario.kind == "none":
            return False
        return bool(guilty & mix) if scenario.kind == "each" else guilty <= mix

    def get(mix: frozenset, count: int) -> list[Result]:
        nonlocal used
        if mix and mix != everything:
            if cant.setdefault(mix, rng.random() < scenario.cant_run):
                raise search.CantRun("made up")
        runs = kept.setdefault(mix, [])
        missing = max(0, count - len(runs))
        if used + missing > budget:
            raise search.OutOfBudget
        used += missing
        rate = scenario.broken if is_broken(mix) else scenario.works
        for _ in range(missing):
            known = PASS if rng.random() < rate else WRONG
            runs.append(LEFT if rng.random() < scenario.left else known)
        return runs[:count]

    test = decide(lambda _, count: {"": (get(frozenset(), count), get(everything, count))}, [""])
    if test.verdict != "block":
        return None
    used, budget = 0, scenario.budget
    found = search.find_guilty(scenario.edits, get)
    if found.ending == "unknown":
        return "unknown", used
    right = found.ending == scenario.kind and set(found.edits) == guilty
    return "right" if right else "wrong", used


def simulate(scenario: Scenario, changes: int) -> dict:
    rng = random.Random(repr(scenario))
    endings, runs, tries = Counter(), [], 0
    while sum(endings.values()) < changes and tries < changes * 60:
        tries += 1
        if found := one_change(scenario, rng):
            endings[found[0]] += 1
            runs.append(found[1])
    total = sum(endings.values())
    rates = {ending: endings[ending] / total for ending in ("right", "wrong", "unknown")}
    runs.sort()
    spent = {"runs": sum(runs) / total, "runs_90": runs[int(total * 0.9)]}
    return {**asdict(scenario), "changes": total, **rates, **spent}


def scenarios() -> list[Scenario]:
    found = [
        Scenario("one", 8, works, round(works - drop, 2), left)
        for works, left in ((1.0, 0.0), (0.95, 0.05), (0.9, 0.0), (0.9, 0.1))
        for drop in (0.9, 0.7, 0.5, 0.3)
    ]
    found += [Scenario("one", edits, 0.95, 0.15, 0.05) for edits in (2, 4, 6, 16)]
    found += [Scenario(kind, 8, 0.95, 0.15, 0.05) for kind in ("together", "each")]
    found.append(Scenario("one", 8, 0.95, 0.15, 0.05, cant_run=0.2))
    found.append(Scenario("one", 8, 0.95, 0.15, 0.05, budget=30))
    found.append(Scenario("none", 8, 0.8, 0.8))
    return found


def show(rows: list[dict]) -> None:
    print("guilty    edits  works  broken  left  can't run  budget   right  wrong  unknown   runs")
    for row in rows:
        print(
            f"{row['kind']:9}{row['edits']:6}{row['works']:7.0%}{row['broken']:8.0%}"
            f"{row['left']:6.0%}{row['cant_run']:11.0%}{row['budget']:8}{row['right']:8.1%}"
            f"{row['wrong']:7.1%}{row['unknown']:9.1%}{row['runs']:7.0f}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Tests the blame search on made-up changes.")
    parser.add_argument("--changes", type=int, default=CHANGES)
    changes = parser.parse_args().changes
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        waiting = [pool.submit(simulate, scenario, changes) for scenario in scenarios()]
        rows = [job.result() for job in waiting]
    show(rows)
    if changes == CHANGES:
        settings = {"first": search.FIRST, "steps": search.STEPS, "sure": search.SURE}
        saved = {"limits": LIMITS.model_dump(), "search": settings, "scenarios": rows}
        SAVED.write_text(json.dumps(saved, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"Saved to {SAVED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
