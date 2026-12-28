"""Compares live and replayed runs of the refund agent, and says why runs failed.

    caveat record --config agents/refund/caveat.toml --runs 10     make the recording first
    python scripts/check_replay.py                                  the unchanged agent
    python scripts/check_replay.py fixed_window                     also replay a T03 change

Uses the newest recording. A change that was already replayed against it is not run again.
A run is correct when it passes every check in agents/refund/rules.toml.
"""

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from run_agent import CASES, PROMPT, ROOT, local_model
from try_change import CHANGES, apply_change

import agents.refund.record as entry
from caveat import server
from caveat.checks import Checker
from caveat.compare import first_difference
from caveat.model import ModelError
from caveat.record import make_redactor
from caveat.replay import latest_recording, load_runs, replay, score
from caveat.runs import RunFileError
from caveat.settings import SettingsError, load_settings

CONFIG = PROMPT.with_name("caveat.toml")
RESULT = ROOT / "bench" / "results" / "replay_check.json"


def summary(folder: Path, baseline: Path, checker: Checker) -> dict:
    old, new = load_runs(baseline), load_runs(folder)
    everything = [run for runs in new.values() for run in runs]
    result = {
        "folder": folder.relative_to(ROOT).as_posix(),
        "correct": {},
        "runs": {name: len(runs) for name, runs in new.items()},
        "score": {**asdict(score(everything)), "text": str(score(everything))},
        "left_because": [run.end.left_recording for run in everything if run.end.left_recording],
        "failed": {},
    }
    for name, runs in new.items():
        checked = [(run, checker.check(run)) for run in runs]
        result["correct"][name] = sum(check.status == "pass" for _, check in checked)
        failed = [(run, check) for run, check in checked if check.status == "fail"]
        if failed:
            reasons = Counter(str(failure) for _, check in failed for failure in check.failures)
            difference = first_difference(old[name], [run for run, _ in failed])
            result["failed"][name] = {
                "runs": len(failed),
                "reasons": dict(reasons.most_common()),
                "first_difference": str(difference) if difference else None,
            }
    return result


def show(results: dict[str, dict]) -> None:
    print("case".ljust(18) + "".join(name.ljust(22) for name in results))
    first = next(iter(results.values()))
    for case in first["correct"]:
        cells = [f"{r['correct'][case]} of {r['runs'][case]}" for r in results.values()]
        print(case.ljust(18) + "".join(cell.ljust(22) for cell in cells))
    totals = [
        f"{sum(r['correct'].values())} of {sum(r['runs'].values())}" for r in results.values()
    ]
    print("all cases".ljust(18) + "".join(total.ljust(22) for total in totals))
    for name, result in results.items():
        if name != "live":
            print(f"\n{name}: {result['score']['text']}")
            for reason in result["left_because"]:
                print(f"  left: {reason}")
        for case, failed in result["failed"].items():
            print(f"  {case}: {failed['runs']} of {result['runs'][case]} runs failed")
            for reason, count in failed["reasons"].items():
                print(f"    {count}x {reason}")
            print(f"    first difference: {failed['first_difference'] or 'not clear'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare live and replayed runs.")
    changes = {c["name"]: c for c in json.loads(CHANGES.read_text(encoding="utf-8"))}
    parser.add_argument("change", nargs="*", help=f"also replay any of: {', '.join(changes)}")
    chosen = parser.parse_args().change
    if unknown := set(chosen) - set(changes):
        parser.error(f"no change called {', '.join(sorted(unknown))}. Use: {', '.join(changes)}")
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    try:
        settings = load_settings(CONFIG)
        checker = Checker(settings, cases, make_redactor(settings))
        recording = latest_recording(settings.agent.name)
        folders = {"live": recording, "replayed": recording / "baseline"}
        for name in chosen:
            if done := sorted(recording.glob(f"{name}_????-??-??_??-??-??")):
                folders[name] = done[-1]
        if waiting := [name for name in chosen if name not in folders]:
            seeds = [run.start.seed for run in load_runs(recording)[cases[0]["name"]]]
            original = PROMPT.read_text(encoding="utf-8")
            with local_model(settings.model.name) as model:
                for name in waiting:
                    print(f"Replaying {name} ...", flush=True)
                    stamp = f"{name}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
                    folder = recording / stamp
                    entry.PROMPT = ROOT / ".cache" / "tmp" / f"{stamp}.txt"
                    entry.PROMPT.write_text(apply_change(original, changes[name]), encoding="utf-8")
                    try:
                        replay(settings, model, recording, folder, seeds, server.RUNS_AT_ONCE)
                    finally:
                        entry.PROMPT.unlink()
                        entry.PROMPT = PROMPT
                    folders[name] = folder
        baseline = folders["replayed"]
        results = {
            name: summary(folders[name], baseline, checker)
            for name in ["live", "replayed", *chosen]
        }
    except (SettingsError, server.ServerError, ModelError, RunFileError) as error:
        print(f"Error: {error}")
        return 3
    show(results)
    text = json.dumps({"model": settings.model.name, "results": results}, indent=2) + "\n"
    RESULT.write_text(text, encoding="utf-8", newline="\n")
    print(f"\nSaved to {RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
