"""Tests Caveat on practice changes to the refund agent: ten that break it and five that don't.

    python scripts/practice.py                  everything. Takes hours, so run it overnight
    python scripts/practice.py --only NAME ...  some of the changes in bench/practice.json

Every finished step is saved in bench/results/practice.json. After an interruption, the same
command carries on. These changes are for practice and never enter the benchmark's final set.

1. Labels. The original and every changed agent run live, 10 times per case, with seeds that no
   test uses. With the same seeds, a test would mostly judge the same runs again. Only the final
   state counts:
   - break: a case the original got right at least 9 times is right at most 5 times
   - harmless: every such case is still right at least 9 times
   - unclear: anything else. Not used
2. Tests. Only when every label is known, Caveat tests the first ten breaks and five harmless ones.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import typer

from caveat import server
from caveat.checks import Checker
from caveat.cli import PROBLEMS, record
from caveat.doctor import project_root
from caveat.record import make_redactor
from caveat.replay import latest_recording, load_runs
from caveat.runs import move
from caveat.settings import SettingsError, load_cases
from caveat.suite import Side, compare, find_old, open_recording
from caveat.verdict import LIMITS
from caveat.versions import Version, open_version, working_version
from caveat.worker import run_version

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path("agents/refund/caveat.toml")
CHANGES = ROOT / "bench" / "practice.json"
RESULT = ROOT / "bench" / "results" / "practice.json"
RECORDED = 10  # Runs per case in the recording. Tests use seeds 1 to 20.
LABEL_SEEDS = list(range(101, 111))
WANTED = {"break": 10, "harmless": 5}
SAME = ("recording", "limits", "label_seeds", "original")  # Otherwise saved results don't count.


def change_folder(recording: Path, change: dict) -> Path:
    """An edited change gets another folder, so its old runs are never used."""
    mark = hashlib.sha256(json.dumps(change, sort_keys=True).encode()).hexdigest()[:8]
    return recording / f"practice_{change['name']}_{mark}"


def make_change(original: Version, change: dict, folder: Path) -> Version:
    """The changed agent, in its own folder."""
    original.copy_to(folder)
    file = folder / CONFIG.with_name(change["file"])
    text = file.read_text(encoding="utf-8")
    if text.count(change["old"]) != 1:
        raise SettingsError(f"The old text of {change['name']} must be there exactly once")
    text = text.replace(change["old"], change["new"])
    file.write_text(text, encoding="utf-8", newline="\n")
    return open_version(folder, CONFIG)


def correct(folder: Path, checker: Checker) -> dict[str, int]:
    """How many label runs of each case end in the expected state. Empty without runs."""
    return {
        case: sum(
            not any(f.check in ("final state", "crash") for f in checker.check(run).failures)
            for run in runs
            if run.start.seed in LABEL_SEEDS
        )
        for case, runs in load_runs(folder).items()
    }


def label(before: dict[str, int], after: dict[str, int]) -> str:
    good = [case for case, count in before.items() if count >= 9]
    if any(after[case] <= 5 for case in good):
        return "break"
    return "harmless" if all(after[case] >= 9 for case in good) else "unclear"


def choose(changes: list[dict], labels: dict[str, dict]) -> list[str]:
    """The first ten breaks and five harmless changes, in the order of the file."""
    return [
        name
        for kind, count in WANTED.items()
        for name in [c["name"] for c in changes if labels[c["name"]]["label"] == kind][:count]
    ]


def outcome(kind: str, verdict: str) -> str:
    if verdict == "unsure":
        return "unsure"
    if kind == "break":
        return "caught" if verdict == "block" else "MISSED"
    return "FALSE ALARM" if verdict == "block" else "right"


def table(labels: dict[str, dict], tests: dict[str, dict]) -> str:
    lines = [f"{'change':<23}{'label':<10}{'verdict':<9}{'result':<13}first different step"]
    for name, test in tests.items():
        kind = labels[name]["label"]
        found = [case["first_difference"] for case in test["cases"].values()]
        steps = [difference["text"] for difference in found if difference]
        result = outcome(kind, test["verdict"])
        lines.append(f"{name:<23}{kind:<10}{test['verdict']:<9}{result:<13}{(steps or ['-'])[0]}")
    for kind, good in (("break", "caught"), ("harmless", "right")):
        found = [
            outcome(kind, t["verdict"]) for n, t in tests.items() if labels[n]["label"] == kind
        ]
        lines.append(f"{kind}: {found.count(good)} of {len(found)} {good}")
    return "\n".join(lines)


def save(result: dict) -> None:
    text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    part = RESULT.with_suffix(".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    move(part, RESULT)


def find_recording(original: Version) -> Path:
    """The newest recording if it fits this agent and has enough runs. Otherwise a new one."""
    try:
        folder = latest_recording(original.settings.agent.name)
        fits = open_recording(folder).files == original.files
        if fits and all(len(runs) >= RECORDED for runs in load_runs(folder).values()):
            return folder
    except SettingsError:
        pass
    print("Recording the original agent first ...", flush=True)
    record(runs=RECORDED, config=CONFIG, allow_changes=False)
    return latest_recording(original.settings.agent.name)


def main() -> int:
    changes = json.loads(CHANGES.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description="Test Caveat on practice changes.")
    parser.add_argument("--only", nargs="+", choices=[c["name"] for c in changes], metavar="NAME")
    only = parser.parse_args().only
    changes = [change for change in changes if not only or change["name"] in only]
    root, original = project_root(), working_version(CONFIG)
    cases = load_cases(original.settings.agent.cases)
    redactor = make_redactor(original.settings)
    checker = Checker(original.settings, cases, redactor)
    try:
        with server.borrowed(root, original.settings.model.name) as state:
            folder = find_recording(original)
            recording = open_recording(folder)

            def run_live(version: Version, place: Path) -> dict[str, int]:
                run_version(
                    version,
                    place,
                    cases=original.settings.agent.cases.resolve(),
                    patterns=original.settings.secrets.patterns,
                    recording=None,
                    seeds={case["name"]: LABEL_SEEDS for case in cases},
                    url=state.url,
                    at_once=state.runs_at_once,
                )
                return correct(place, checker)

            before = correct(folder / "practice_original", checker)
            if not before:
                print("\nRunning the original agent for the labels ...", flush=True)
                before = run_live(
                    open_version(folder / "version", CONFIG), folder / "practice_original"
                )
            result = {"recording": folder.name, "limits": LIMITS.model_dump()}
            result |= {"label_seeds": LABEL_SEEDS, "original": before, "labels": {}, "tests": {}}
            if RESULT.exists():
                saved = json.loads(RESULT.read_text(encoding="utf-8"))
                if all(saved.get(key) == result[key] for key in SAME):
                    result = saved

            made = {}
            for change in changes:
                name = change["name"]
                place = change_folder(folder, change)
                made[name] = make_change(original, change, place / "version")
                known = result["labels"].get(name)
                if known and known["change"] == change:
                    continue
                result["tests"].pop(name, None)  # The change was edited.
                print(f"\nLabelling {name} ...", flush=True)
                after = run_live(made[name], place / "live")
                kind = label(result["original"], after)
                result["labels"][name] = {"label": kind, "correct": after, "change": change}
                print(f"{name} is labelled {kind} (planned: {change['planned']}): {after}")
                save(result)

            chosen = choose(changes, result["labels"])
            for name in chosen:
                if name in result["tests"]:
                    continue
                print(f"\nTesting {name} ...", flush=True)
                old = find_old(folder, recording, root, None)
                new = Side(made[name], made[name].folder.parent / "runs")
                started = datetime.now()
                test = compare(folder, recording, old, new, root, "the original agent")
                test["minutes"] = round((datetime.now() - started).total_seconds() / 60, 1)
                result["tests"][name] = test
                save(result)
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    except typer.Exit as stopped:  # Recording failed, and has said why.
        return stopped.exit_code

    kinds = {name: found["label"] for name, found in result["labels"].items()}
    unused = [f"{name} ({kinds[name]})" for name in made if name not in chosen]
    print("\n" + table(result["labels"], {name: result["tests"][name] for name in chosen}))
    print(f"Not used: {', '.join(unused) or 'none'}")
    if not only:
        found = {kind: sum(kinds[name] == kind for name in chosen) for kind in WANTED}
        if found != WANTED:
            print(f"Only {found} could be used, not {WANTED}. More changes are needed")
    print(f"Saved to {RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
