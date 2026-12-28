"""Runs the original refund prompt and hand-made changes to it, and shows them side by side.

    python scripts/try_change.py                   every change in agents/refund/changes.json
    python scripts/try_change.py skip_policy       one change
    python scripts/try_change.py --fresh           don't reuse saved runs

Every prompt runs each case 10 times with the same seeds and settings. Each finished prompt is
saved, so after an interruption the same command carries on.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from run_agent import CASES, PROMPT, ROOT, TEMPERATURE, local_model, run_case

from caveat import server
from caveat.model import Model, ModelError

CHANGES = PROMPT.with_name("changes.json")
RESULT = ROOT / "bench" / "results" / "by_hand.json"
SEEDS = range(1, 11)

# How many agent runs the whole benchmark needs, with 5 cases per change.
# Labels: 110 changes x 30 runs. Tests: 90 changes x 5 to 20 runs.
# Blame: 20 changes x about 5 tests each x 5 to 20 runs.
CASES_PER_CHANGE = 5
BENCHMARK_RUNS = {
    "labels only": 110 * 30 * CASES_PER_CHANGE,
    "everything, fewest runs": (110 * 30 + 90 * 5 + 20 * 5 * 5) * CASES_PER_CHANGE,
    "everything, most runs": (110 * 30 + 90 * 20 + 20 * 5 * 20) * CASES_PER_CHANGE,
}


def apply_change(prompt: str, change: dict) -> str:
    if prompt.count(change["old"]) != 1:
        raise ValueError(f"The old text of {change['name']} must be in prompt.txt exactly once")
    return prompt.replace(change["old"], change["new"])


def fingerprint(prompt: str, model_name: str) -> str:
    """Changes when anything that could affect the runs changes, so old runs aren't reused."""
    parts = [prompt, model_name, str(TEMPERATURE), str(server.RUNS_AT_ONCE), str(list(SEEDS))]
    parts += [
        PROMPT.with_name(name).read_text(encoding="utf-8")
        for name in ("agent.py", "tools.py", CASES.name)
    ]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def run_prompt(model: Model, cases: list[dict], prompt: str) -> dict:
    started, results = time.perf_counter(), {}
    with ThreadPoolExecutor(server.RUNS_AT_ONCE) as pool:
        for case in cases:
            jobs = [pool.submit(run_case, model, case, seed, prompt) for seed in SEEDS]
            results[case["name"]] = [job.result() for job in jobs]
            print(f"  {case['name']}: {passes(results[case['name']])} of {len(SEEDS)}", flush=True)
    return {"wall_seconds": round(time.perf_counter() - started, 1), "cases": results}


def passes(runs: list[dict]) -> int:
    return sum(run["passed"] for run in runs)


def usual_action(runs: list[dict], step: int) -> tuple[str, int] | None:
    """What more than half of the runs do at this step, and how many of them do it."""
    # The model writes the same amount as 120 or 120.0.
    lists = [[re.sub(r"\b(\d+)\.0\b", r"\1", a) for a in run["actions"]] for run in runs]
    done = Counter(steps[step] if step < len(steps) else "(already ended)" for steps in lists)
    action, count = done.most_common(1)[0]
    return (action, count) if count * 2 > len(runs) else None


def first_difference(old: list[dict], new: list[dict]) -> str:
    """The first step where most old runs do one thing and most new runs do another."""
    for step in range(max(len(run["actions"]) for run in old + new)):
        before, after = usual_action(old, step), usual_action(new, step)
        if before and after and before[0] != after[0]:
            return (
                f"step {step + 1}: {before[0]} ({before[1]} of {len(old)}) "
                f"-> {after[0]} ({after[1]} of {len(new)})"
            )
    return "none"


def table(old: dict, new: dict) -> str:
    lines = [f"{'case':<18}{'original':<12}{'changed':<12}first step that usually differs"]
    for name, before in old.items():
        after = new[name]
        scores = [f"{passes(runs)} of {len(runs)}" for runs in (before, after)]
        lines.append(f"{name:<18}{scores[0]:<12}{scores[1]:<12}{first_difference(before, after)}")
    totals = [
        f"{sum(passes(runs) for runs in side.values())} of {sum(map(len, side.values()))}"
        for side in (old, new)
    ]
    lines.append(f"{'all cases':<18}{totals[0]:<12}{totals[1]}")
    return "\n".join(lines)


def time_estimate(prompts: list[dict]) -> dict:
    runs = [run for saved in prompts for case in saved["cases"].values() for run in case]
    each = sum(saved["wall_seconds"] for saved in prompts) / len(runs)
    return {
        "agent_runs": len(runs),
        "seconds_per_run_three_at_once": round(each, 2),
        "average_seconds_from_start_to_end": round(sum(r["seconds"] for r in runs) / len(runs), 2),
        "benchmark": {
            name: {"runs": count, "hours": round(count * each / 3600, 1)}
            for name, count in BENCHMARK_RUNS.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare the refund prompt with changed ones.")
    changes = {c["name"]: c for c in json.loads(CHANGES.read_text(encoding="utf-8"))}
    parser.add_argument("change", nargs="*", help=f"any of: {', '.join(changes)}. Default: all")
    parser.add_argument("--fresh", action="store_true", help="run again, even if runs are saved")
    options = parser.parse_args()
    if unknown := set(options.change) - set(changes):
        parser.error(f"no change called {', '.join(sorted(unknown))}. Use: {', '.join(changes)}")
    chosen = options.change or list(changes)

    model_name = server.MODELS[0]
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    original = PROMPT.read_text(encoding="utf-8")
    prompts = {"original": original}
    prompts |= {name: apply_change(original, changes[name]) for name in chosen}
    saved = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {"prompts": {}}
    marks = {name: fingerprint(prompt, model_name) for name, prompt in prompts.items()}
    waiting = [
        name
        for name, mark in marks.items()
        if options.fresh or saved["prompts"].get(name, {}).get("fingerprint") != mark
    ]
    try:
        if waiting:
            with local_model(model_name) as model:
                for name in waiting:
                    print(f"{name}: {len(cases)} cases, {len(SEEDS)} runs each", flush=True)
                    result = run_prompt(model, cases, prompts[name])
                    saved["prompts"][name] = {
                        "fingerprint": marks[name],
                        "measured": datetime.now().astimezone().isoformat(timespec="seconds"),
                        "model": server.find_model(ROOT, model_name).name,
                        "change": changes.get(name),
                        **result,
                    }
                    save(saved)
    except (server.ServerError, ModelError) as error:
        print(f"Error: {error}")
        return 3

    saved["time"] = time_estimate([saved["prompts"][name] for name in prompts])
    save(saved)
    for name in chosen:
        change = changes[name]
        print(f"\n{name} (planned: {change['planned']})\n  - {change['old']}\n  + {change['new']}")
        print(table(saved["prompts"]["original"]["cases"], saved["prompts"][name]["cases"]))
    print("\nTime:", json.dumps(saved["time"], indent=2))
    print(f"Saved to {RESULT}")
    return 0


def save(result: dict) -> None:
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    part = RESULT.with_suffix(".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(RESULT)  # An interruption while writing can't damage the saved runs.


if __name__ == "__main__":
    sys.exit(main())
