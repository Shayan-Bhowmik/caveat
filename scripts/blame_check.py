"""Checks caveat blame on the real refund agent: five changes of six lines, one guilty line each.

    python scripts/blame_check.py                all five, about half an hour
    python scripts/blame_check.py --only NAME    one of them

Every finished change is saved in bench/results/blame_practice.json, and every finished run is
kept. After an interruption, the same command carries on.

The guilty lines are breaks from bench/practice.json, and the other lines are changes that broke
nothing there. They were chosen before blame was ever run on them. All of them are for practice and
never enter the benchmark.
"""

import argparse
import json
import sys
from pathlib import Path

import typer
from practice import CHANGES, CONFIG, find_recording, make_change

from caveat import blame, server
from caveat.cli import PROBLEMS
from caveat.doctor import project_root
from caveat.runs import move
from caveat.suite import Side, compare, find_old, open_recording
from caveat.versions import Version, working_version

RESULT = Path(__file__).resolve().parents[1] / "bench" / "results" / "blame_practice.json"
GUILTY = (
    "fixed_window",
    "shorter_refund_rule",
    "refund_late_parcels",
    "two_messages",
    "restocking_fee",
)
# The first five that are not about the guilty line.
HARMLESS = (
    "friendlier_opening",
    "reworded_lookup_rule",
    "reworded_status_rule",
    "reworded_policy_rule",
    "reworded_date_rule",
    "message_the_buyer",
)


def six_lines(name: str, changes: dict[str, dict]) -> list[dict]:
    others = [changes[each] for each in HARMLESS if changes[each]["old"] != changes[name]["old"]]
    return [changes[name], *others[:5]]


def make_version(original: Version, parts: list[dict], place: Path) -> Version:
    version = original
    for number, part in enumerate(parts, 1):
        folder = place / ("version" if number == len(parts) else f"step{number}")
        version = make_change(version, part, folder)  # Starts again from the original each time.
    return version


def is_right(answer: dict, guilty: dict) -> bool:
    found = [answer["edits"][number - 1] for number in answer["guilty"]]
    return len(found) == 1 and guilty["new"].strip() in found[0]["after"]


def check(name: str, parts: list[dict], original: Version, folder: Path, root: Path) -> dict:
    place = folder / f"blame_{name}"
    version = make_version(original, parts, place)
    old = find_old(folder, open_recording(folder), root, None)
    new = Side(version, place / "runs")
    test = compare(folder, open_recording(folder), old, new, root, "the original agent")
    found = {"changes": [part["name"] for part in parts], "verdict": test["verdict"]}
    if test["verdict"] != "block":
        return found | {"right": False, "blame": None}
    answer = blame.blame(folder, old, new, test, root)
    print("\n" + "\n".join(blame.report_lines(answer)))
    return found | {"right": is_right(answer, parts[0]), "blame": answer}


def main() -> int:
    parser = argparse.ArgumentParser(description="Check caveat blame on the refund agent.")
    parser.add_argument("--only", choices=GUILTY)
    only = parser.parse_args().only
    changes = {each["name"]: each for each in json.loads(CHANGES.read_text(encoding="utf-8"))}
    root, original = project_root(), working_version(CONFIG)
    try:
        with server.borrowed(root, original.settings.model.name):
            folder = find_recording(original)
            saved = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else {}
            if saved.get("recording") != folder.name:
                saved = {"recording": folder.name, "results": {}}
            for name in [only] if only else GUILTY:
                parts = six_lines(name, changes)
                if name in saved["results"]:
                    continue
                print(f"\n=== {name}, with {', '.join(part['name'] for part in parts[1:])}")
                saved["results"][name] = check(name, parts, original, folder, root)
                part = RESULT.with_suffix(".part")
                text = json.dumps(saved, indent=1, ensure_ascii=False) + "\n"
                part.write_text(text, encoding="utf-8", newline="\n")
                move(part, RESULT)
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    except typer.Exit as stopped:  # Recording failed, and has said why.
        return stopped.exit_code
    print("\nguilty line            verdict  blame     new runs  right")
    for name, found in saved["results"].items():
        answer = found["blame"] or {"ending": "-", "runs": 0}
        right = "yes" if found["right"] else "NO"
        print(f"{name:23}{found['verdict']:9}{answer['ending']:10}{answer['runs']:8}  {right}")
    right = sum(found["right"] for found in saved["results"].values())
    print(f"{right} of {len(saved['results'])} right. {len(GUILTY)} are planned\nSaved to {RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
