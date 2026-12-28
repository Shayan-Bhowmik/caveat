"""Makes four sample reports from real runs of the refund agent: Pass, Block, Unsure, Couldn't tell.

    python scripts/sample_reports.py

They go to runs/samples. It needs the finished runs of practice.py and blame_check.py. Only
"couldn't tell" needs new runs, about 5 minutes. That one gets a budget of 5 runs on purpose, so
that the search has to give up. The same command carries on after an interruption.
"""

import json
import shutil
import sys
from pathlib import Path

from blame_check import make_version, six_lines
from practice import CHANGES, CONFIG

from caveat import blame, report, server
from caveat.cli import PROBLEMS
from caveat.doctor import project_root
from caveat.replay import latest_recording
from caveat.settings import SettingsError
from caveat.suite import Side, compare, find_old, open_recording
from caveat.versions import working_version

OUT = Path("runs") / "samples"
SAVED = {
    "pass": "practice_reworded_date_rule_*",
    "block": "blame_fixed_window",
    "unsure": "practice_ignore_owner_*",
}
UNCLEAR = "no_time_limit"
SMALL_BUDGET = 5


def unclear_test(folder: Path) -> Path:
    place, root = folder / f"sample_{UNCLEAR}", project_root()
    if (place / "blame.json").is_file():
        return place
    changes = {each["name"]: each for each in json.loads(CHANGES.read_text(encoding="utf-8"))}
    original, recording = working_version(CONFIG), open_recording(folder)
    with server.borrowed(root, original.settings.model.name):
        version = make_version(original, six_lines(UNCLEAR, changes), place)
        old, new = find_old(folder, recording, root, None), Side(version, place / "runs")
        test = compare(folder, recording, old, new, root, "the original agent")
        if test["verdict"] != "block":
            raise SettingsError(f"{UNCLEAR} got the verdict {test['verdict']}, not block")
        blame.blame(folder, old, new, test, root, SMALL_BUDGET)
    return place


def main() -> int:
    try:
        folder = latest_recording("refund")
        for name, pattern in SAVED.items():
            place = next(iter(sorted(folder.glob(pattern))), None)
            if place is None:
                raise SettingsError(f"There is no {pattern} in {folder}")
            result = json.loads((place / "result.json").read_text(encoding="utf-8"))
            if "old_runs" not in result:  # Saved before T11. These tests all used the baseline.
                copy = OUT / name / "test"
                shutil.copytree(place, copy, dirs_exist_ok=True)
                text = json.dumps(result | {"old_runs": "baseline"}, indent=1, ensure_ascii=False)
                (copy / "result.json").write_text(text, encoding="utf-8", newline="\n")
                place = copy
            (OUT / name).mkdir(parents=True, exist_ok=True)
            print(report.save(report.build(folder, place), OUT / name))
        found = report.build(folder, unclear_test(folder))
        (OUT / "couldnt_tell").mkdir(parents=True, exist_ok=True)
        print(report.save(found, OUT / "couldnt_tell"))
        if found.blame is None or found.blame.ending != "unknown":
            raise SettingsError("The search found the cause, so this is no sample of couldn't tell")
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
