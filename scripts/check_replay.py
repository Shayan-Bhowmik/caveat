"""Compares live and replayed runs of the refund agent, using the newest recording.

    caveat record --config agents/refund/caveat.toml --runs 10     make the recording first
    python scripts/check_replay.py                                  the unchanged agent
    python scripts/check_replay.py fixed_window                     also replay a T03 change

A run is correct when its final state is the expected one and it didn't leave the recording.
"""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from run_agent import CASES, PROMPT, ROOT, local_model
from try_change import CHANGES, apply_change

import agents.refund.record as entry
from caveat import server
from caveat.model import ModelError
from caveat.replay import latest_recording, load_runs, replay, score
from caveat.runs import Run, RunFileError
from caveat.settings import SettingsError, load_settings

CONFIG = PROMPT.with_name("caveat.toml")
RESULT = ROOT / "bench" / "results" / "replay_check.json"


def summary(folder: Path, expected: dict[str, dict]) -> dict:
    cases = load_runs(folder)

    def correct(run: Run) -> bool:
        return run.end.left_recording is None and run.end.final_state == expected[run.start.case]

    everything = [run for runs in cases.values() for run in runs]
    return {
        "folder": folder.relative_to(ROOT).as_posix(),
        "correct": {name: sum(map(correct, cases[name])) for name in expected},
        "runs": {name: len(cases[name]) for name in expected},
        "score": {**asdict(score(everything)), "text": str(score(everything))},
        "left_because": [run.end.left_recording for run in everything if run.end.left_recording],
    }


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare live and replayed runs.")
    changes = {c["name"]: c for c in json.loads(CHANGES.read_text(encoding="utf-8"))}
    parser.add_argument("change", nargs="*", help=f"also replay any of: {', '.join(changes)}")
    chosen = parser.parse_args().change
    if unknown := set(chosen) - set(changes):
        parser.error(f"no change called {', '.join(sorted(unknown))}. Use: {', '.join(changes)}")
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    expected = {case["name"]: case["expected"] for case in cases}
    try:
        settings = load_settings(CONFIG)
        recording = latest_recording(settings.agent.name)
        folders = {"live": recording, "replayed": recording / "baseline"}
        if chosen:
            seeds = [run.start.seed for run in load_runs(recording)[cases[0]["name"]]]
            original = PROMPT.read_text(encoding="utf-8")
            with local_model(settings.model.name) as model:
                for name in chosen:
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
        results = {name: summary(folder, expected) for name, folder in folders.items()}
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
