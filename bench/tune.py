"""Chooses the settings on the 30 tuning changes, by a rule that was fixed before any run.

    python bench/tune.py          about 2.5 hours. The same command carries on after a stop
    python bench/tune.py --lock   locks the chosen settings for the final test

1. Each original agent is recorded. Then the old and the new agent of each tuning change are
   replayed 20 times per case.
2. Every candidate and every other method is judged on these same runs. The rule, in this order:
   fewest false alarms, most breaks blocked, fewest new runs, closest to the current settings.
   Caveat's settings must also stay at or under 5% false blocks in the simulation.

The final changes are never run or read here.
"""

import argparse
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import groupby, product
from pathlib import Path
from typing import Any

import arena
import benchmark
import methods
from label import cheap_first, save

sys.path.insert(0, str(benchmark.BENCH.parent / "scripts"))
from simulate import false_blocks  # noqa: E402

from caveat import server  # noqa: E402
from caveat.checks import Result  # noqa: E402
from caveat.cli import PROBLEMS  # noqa: E402
from caveat.doctor import project_root  # noqa: E402
from caveat.settings import SettingsError  # noqa: E402
from caveat.verdict import LIMITS, VerdictLimits, decide  # noqa: E402

PLACE = Path("runs") / "bench" / "tuning"
RESULT = benchmark.BENCH / "results" / "tuning.json"
RUNS = LIMITS.runs[-1]
MOST_FALSE_BLOCKS = 0.05

# Decided by Shayan after the tuning and before the final test, against the rule. The rule's choice
# passes more real drops in the simulation. docs/DECISIONS.md, 30 Dec 2026.
KEPT = {"drop": 0.20, "chance": 0.025, "never_repeats": 4}

DROPS = [0.15, 0.20, 0.25, 0.30]
CHANCES = [0.0125, 0.025, 0.05]
NEVER = [3, 4, 5]
TEXT_LIMITS = [round(0.50 + 0.05 * step, 2) for step in range(10)]  # 0.50 to 0.95
STRICT = ["tools_changed", "output_changed"]  # EvalView's --strict.
EVALVIEW = [(count, fail) for count in (1, 3, 5) for fail in (STRICT[:1], STRICT)]


@dataclass(frozen=True)
class Tested:
    """What the methods know about one change."""

    planned: str  # "break" or "harmless". The label is the same, or it would not be in the split.
    checked: dict[str, tuple[list[Result], list[Result]]]
    similarities: list[float | None]
    statuses: list[list[str] | None]
    final_answer: str
    one_against_one: str


@dataclass(frozen=True)
class Score:
    verdicts: dict[str, str]
    blocked: int
    false_alarms: int
    unsure: int
    new_runs: int

    @classmethod
    def of(cls, found: dict[str, tuple[str, int]], planned: dict[str, str]) -> "Score":
        blocked = Counter(planned[name] for name, (verdict, _) in found.items() if verdict == BLOCK)
        return cls(
            {name: verdict for name, (verdict, _) in found.items()},
            blocked["break"],
            blocked["harmless"],
            sum(verdict == "unsure" for verdict, _ in found.values()),
            sum(runs for _, runs in found.values()),
        )

    @property
    def rank(self) -> tuple[int, int, int]:
        """The rule. The lowest is the best."""
        return self.false_alarms, -self.blocked, self.new_runs


BLOCK = "block"


def candidates() -> list[VerdictLimits]:
    """The current settings come first, and the ones that differ most come last.

    Of equally different ones, the stricter come first: a larger drop, a smaller chance.
    """

    def distance(limits: VerdictLimits) -> tuple:
        steps = sum(
            abs(values.index(getattr(limits, name)) - values.index(getattr(LIMITS, name)))
            for name, values in (("drop", DROPS), ("chance", CHANCES), ("never_repeats", NEVER))
        )
        return steps, -limits.drop, limits.chance, -limits.never_repeats

    found = [
        LIMITS.model_copy(update={"drop": drop, "chance": chance, "never_repeats": never})
        for drop, chance, never in product(DROPS, CHANCES, NEVER)
    ]
    return sorted(found, key=distance)


def judge(tested: Tested, limits: VerdictLimits) -> tuple[str, int]:
    """Caveat's verdict with these limits, and how many new runs it would have needed."""

    def get_runs(names: Sequence[str], count: int) -> dict:
        return {name: tuple(side[:count] for side in tested.checked[name]) for name in names}

    decision = decide(get_runs, list(tested.checked), limits)
    return decision.verdict, sum(case.new.runs for case in decision.cases.values())


def score(tested: dict[str, Tested], method: Callable[[Tested], tuple[str, int]]) -> Score:
    return Score.of(
        {name: method(each) for name, each in tested.items()},
        {name: each.planned for name, each in tested.items()},
    )


def best(found: list[tuple[Any, Score]]) -> list[tuple[Any, Score]]:
    """Sorted by the rule. Ties stay in the given order."""
    return sorted(found, key=lambda each: each[1].rank)


def middle(found: list[tuple[Any, Score]]) -> tuple[Any, Score]:
    """Of equally good text limits, the middle one. It is the furthest from a worse one."""
    first = best(found)[0][1].rank
    same = [each for each in found if each[1].rank == first]
    return same[len(same) // 2]


def collect(root: Path) -> dict[str, Tested]:
    split = benchmark.load_split()
    by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
    # The model server stays on for all changes with the same model, so sort by it.
    names = cheap_first(sorted(split["tuning"]), by_name)
    agents = benchmark.load(benchmark.CASES)
    arena.check_no_server(root)
    with server.borrowed(root, server.MODELS[0]):
        benches = {agent: arena.prepare(agent, PLACE, root) for agent in agents}
        for agent, bench in benches.items():
            print(f"\nThe original {agent} agent ...", flush=True)
            arena.fill(bench, bench.old, RUNS, root)
    sides = {}
    for name in names:
        change = by_name[name]
        sides[name] = arena.changed_side(benches[change["agent"]], name, change["edits"])
    number = 0
    for model, group in groupby(names, key=lambda n: sides[n].version.settings.model.name):
        with server.borrowed(root, model):
            for name in group:
                number += 1
                print(f"\n{number} of {len(names)}: {name} ...", flush=True)
                bench, side = benches[by_name[name]["agent"]], sides[name]
                arena.attempt(lambda b=bench, s=side: arena.fill(b, s, RUNS, root), root)
    return {
        name: look(by_name[name]["planned"], benches[by_name[name]["agent"]].old, sides[name])
        for name in sorted(names)
    }


def look(planned: str, old: Any, new: Any) -> Tested:
    runs, checker = arena.runs_and_checker(old, new)
    return Tested(
        planned,
        {
            name: tuple([checker.check(run) for run in side] for side in sides)
            for name, sides in runs.items()
        },
        methods.similarities(runs),
        methods.evalview_statuses(runs),
        methods.final_answer(runs, checker),
        methods.one_against_one(runs),
    )


def choose(tested: dict[str, Tested], rate: Callable[[VerdictLimits], float]) -> dict[str, Any]:
    """Judges every candidate, and picks one for each method by the rule."""
    caveat = best([(each, score(tested, lambda t, e=each: judge(t, e))) for each in candidates()])
    simulated = {}
    for limits, _ in caveat:
        simulated[_name(limits)] = rate(limits)
        if simulated[_name(limits)] <= MOST_FALSE_BLOCKS:
            chosen = limits
            break
    else:
        raise SettingsError("No candidate stays under 5% false blocks in the simulation")
    cases = len(next(iter(tested.values())).checked)
    texts = [
        (
            each,
            score(
                tested,
                lambda t, e=each: (
                    methods.text_similarity(t.similarities, e),
                    cases * methods.SIMILAR_RUNS,
                ),
            ),
        )
        for each in TEXT_LIMITS
    ]
    views = [
        (each, score(tested, lambda t, e=each: (methods.evalview(t.statuses, *e), cases)))
        for each in EVALVIEW
    ]
    text, view = middle(texts), best(views)[0]
    own = next(found for limits, found in caveat if limits == chosen)
    return {
        "settings": {
            "limits": chosen.model_dump(),
            "text_limit": text[0],
            "evalview": {"variants": view[0][0], "fail_on": view[0][1]},
        },
        "methods": {
            "caveat": vars(own),
            "final_answer": vars(score(tested, lambda t: (t.final_answer, cases))),
            "one_against_one": vars(score(tested, lambda t: (t.one_against_one, cases))),
            "text_similarity": vars(text[1]),
            "evalview": vars(view[1]),
        },
        "simulated_false_blocks": simulated,
        "candidates": {
            "caveat": [_row(_name(limits), found) for limits, found in caveat],
            "text_similarity": [_row(each, found) for each, found in texts],
            "evalview": [
                _row(f"{n} baselines, {' or '.join(fail)}", found) for (n, fail), found in views
            ],
        },
    }


def _name(limits: VerdictLimits) -> str:
    return f"drop {limits.drop}, chance {limits.chance}, never {limits.never_repeats}"


def _row(name: Any, found: Score) -> dict[str, Any]:
    return {"setting": name} | {
        key: value for key, value in vars(found).items() if key != "verdicts"
    }


def table(result: dict[str, Any]) -> str:
    planned = Counter(result["planned"].values())
    lines = [f"{'method':<20}{'breaks blocked':<18}{'false alarms':<16}{'unsure':<9}new runs"]
    for name, found in result["methods"].items():
        blocked = f"{found['blocked']} of {planned['break']}"
        alarms = f"{found['false_alarms']} of {planned['harmless']}"
        lines.append(f"{name:<20}{blocked:<18}{alarms:<16}{found['unsure']:<9}{found['new_runs']}")
    return "\n".join(lines)


def lock(root: Path) -> None:
    if not RESULT.exists():
        raise SettingsError("Nothing is tuned yet. Run python bench/tune.py first")
    settings = benchmark.load(RESULT)["settings"]
    chosen = settings["limits"]
    kept = chosen | KEPT
    if LIMITS.model_dump() != kept:
        raise SettingsError(
            f"src/caveat/limits.toml doesn't have the decided limits: {kept}. Put them there, and "
            "run python scripts/simulate.py"
        )
    # The lock shows the departure from the rule, and final.py copies it into the published result.
    settings |= {"limits": kept, "limits_by_the_rule": chosen}
    if (benchmark.BENCH / "results" / "final.json").exists():
        raise SettingsError("The final test has started, so the settings can't be locked again")
    arena.write_lock(settings, root)
    print(f"Saved to {arena.LOCK}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tune the settings on the 30 tuning changes.")
    parser.add_argument("--lock", action="store_true", help="lock the chosen settings")
    try:
        root = project_root()
        if parser.parse_args().lock:
            lock(root)
            return 0
        tested = collect(root)
        print("\nJudging all candidates. This takes a few minutes ...", flush=True)
        planned = {name: each.planned for name, each in tested.items()}
        result = {"runs_per_case": RUNS, "planned": planned} | choose(tested, false_blocks)
        save(RESULT, result)
    except (*PROBLEMS, arena.CantRun) as error:
        print(f"Error: {error}")
        return 3
    except KeyboardInterrupt:
        print("\nStopped. Finished runs are kept, so the same command carries on")
        return 3
    print(f"\n{table(result)}\n\nChosen: {result['settings']}")
    if result["settings"]["limits"] | KEPT != result["settings"]["limits"]:
        print("Caveat's limits stay as they are, against the rule. See docs/DECISIONS.md")
    print(f"Saved to {RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
