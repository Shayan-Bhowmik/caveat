"""The final test: Caveat and the other methods on changes that were kept for it.

    python bench/final.py            once, with the locked settings. Takes a night
    python bench/final.py --resume   carries on after an interruption
    python bench/final.py --rehearse a short try on tuning changes. Its result doesn't count

It refuses to start if the settings, the code, the labels or the agents changed after the lock.

1. The 60 final changes: one verdict from Caveat and from each other method, on the same runs
2. The 20 changes with six edits: a verdict, then blame. The simple way to blame adds the edits one
   after another, with one run each, and blames the first one that makes the run fail

The 60 changes were never used for tuning. Neither were the 20 guilty edits, but some of the
harmless edits next to them were (bench/split.json shows which). The simple way to blame only runs
after Caveat has blocked, and looks at the case that Caveat picked.
"""

import argparse
import shutil
import sys
from itertools import groupby
from pathlib import Path
from typing import Any

import arena
import benchmark
import methods
from arena import Bench
from label import save

from caveat import blame, mix, server
from caveat.checks import Checker
from caveat.cli import PROBLEMS
from caveat.doctor import project_root
from caveat.edits import split as split_edits
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.settings import SettingsError, load_cases
from caveat.suite import Side, add_runs, compare, judging_settings, missing_seeds
from caveat.versions import fingerprint

RESULT = benchmark.BENCH / "results" / "final.json"
PLACE = Path("runs") / "bench" / "final"
REHEARSAL = Path("runs") / "bench" / "rehearsal"
# Tuning changes: a break, a harmless one, one with another model, and five edits together.
TRIED = ["refund_goodwill_week", "refund_reworded_rule_1", "refund_cheaper_model"]
TRIED_TOGETHER = {
    "name": "rehearsal_multi",
    "guilty": "refund_goodwill_week",
    "harmless": ["refund_reworded_rule_1", "refund_date_tool_text", "refund_reworded_rule_2"],
}


def other_methods(old: Side, new: Side, settings: dict[str, Any]) -> dict[str, str]:
    runs, checker = arena.runs_and_checker(old, new)
    return {
        "final_answer": methods.final_answer(runs, checker),
        "one_against_one": methods.one_against_one(runs),
        "text_similarity": methods.text_similarity(
            methods.similarities(runs), settings["text_limit"]
        ),
        "evalview": methods.evalview(methods.evalview_statuses(runs), **settings["evalview"]),
    }


def blame_one_by_one(bench: Bench, new: Side, case: str, root: Path) -> dict[str, Any]:
    """Adds one edit after another and runs the case once. The first failure is the cause."""
    change = split_edits(bench.old.version, new.version)
    settings = judging_settings(new)
    checker = Checker(settings, load_cases(settings.agent.cases), make_redactor(settings))
    for count in range(1, len(change.edits) + 1):
        place = new.runs.parent / f"first_{count}"
        shutil.rmtree(place / "version", ignore_errors=True)  # Only ever made here.
        try:
            version = mix.mix(change, change.edits[:count], place / "version", root)
        except mix.CantRun:
            continue
        side = Side(version, place / "runs")
        if seeds := missing_seeds(side, [case], 1):
            with server.borrowed(root, version.settings.model.name) as state:
                add_runs(bench.folder, settings, side, seeds, state)
        run = load_runs(side.runs)[case][0]
        if checker.check(run).status == "fail":
            return {"edit": key(vars(change.edits[count - 1])), "runs": count}
    return {"edit": None, "runs": len(change.edits)}


def key(edit: dict[str, Any]) -> list[str | None]:
    return [edit["file"], edit["before"], edit["after"]]


def find_cause(bench: Bench, new: Side, test: dict, guilty: list, root: Path) -> dict[str, Any]:
    answer = blame.blame(bench.folder, bench.old, new, test, root)
    print("\n" + "\n".join(blame.report_lines(answer)), flush=True)
    found = [key(answer["edits"][number - 1]) for number in answer["guilty"]]
    simple = blame_one_by_one(bench, new, answer["case"], root)
    return {
        "guilty": guilty,
        "right": found == [guilty],
        "answer": answer,
        "one_by_one": simple | {"right": simple["edit"] == guilty},
    }


def work_list(names: list[str], together: list[dict], by_name: dict) -> list[dict[str, Any]]:
    single = [{"name": name, "parts": [name], "guilty": None} for name in names]
    several = [
        {
            "name": each["name"],
            "parts": [each["guilty"], *each["harmless"]],
            "guilty": each["guilty"],
        }
        for each in together
    ]
    for item in single + several:
        item["agent"] = by_name[item["parts"][0]]["agent"]
        item["edits"] = [edit for part in item["parts"] for edit in by_name[part]["edits"]]
    return single + several


def run(items: list[dict], place: Path, settings: dict, result: dict, file: Path, root: Path):
    """Tests every item that has no result yet, and saves after each one."""
    by_agent = {item["agent"] for item in items}
    benches = {}
    with server.borrowed(root, server.MODELS[0]):
        for agent in sorted(by_agent):
            benches[agent] = arena.prepare(agent, place, root)
        # Another model needs the card for itself, so the old agent has to be finished before.
        most = settings["limits"]["runs"][-1]
        for agent in sorted({item["agent"] for item in items if _model(item) != server.MODELS[0]}):
            arena.fill(benches[agent], benches[agent].old, most, root)
    items = sorted(items, key=lambda item: _model(item) != server.MODELS[0])
    for model, group in groupby(items, key=_model):
        with server.borrowed(root, model):
            for item in group:
                name = item["name"]
                if name in result["tests"]:
                    continue
                print(f"\n=== {len(result['tests']) + 1} of {len(items)}: {name}", flush=True)
                bench = benches[item["agent"]]
                new = arena.changed_side(bench, name, item["edits"])
                try:
                    found = arena.attempt(
                        lambda b=bench, n=new, i=item: test(b, n, i, settings, root), root
                    )
                except arena.CantRun as error:
                    found = {"verdict": "error", "problem": str(error)}
                print(f"{name}: {found['verdict'].upper()}", flush=True)
                result["tests"][name] = found
                save(file, result)


def _model(item: dict[str, Any]) -> str:
    """The model that this change switches to, or the usual one."""
    small = any(server.MODELS[1] in edit["new"] for edit in item["edits"])
    return server.MODELS[1 if small else 0]


def test(bench: Bench, new: Side, item: dict, settings: dict, root: Path) -> dict[str, Any]:
    found = compare(bench.folder, bench.recording, bench.old, new, root, "the original agent")
    answer = {"verdict": found["verdict"], "caveat": found}
    answer["others"] = other_methods(bench.old, new, settings)
    if item["guilty"]:
        by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
        alone = arena.changed_side(bench, f"alone_{item['name']}", by_name[item["guilty"]]["edits"])
        [(file, before, after)] = benchmark.edits_between(bench.old.version, alone.version)
        guilty = [file, before, after]
        answer["blame"] = {"guilty": guilty, "right": False, "answer": None}
        if found["verdict"] == "block":
            answer["blame"] = find_cause(bench, new, found, guilty, root)
    return answer


def start(file: Path, lock: dict[str, Any], resume: bool) -> dict[str, Any]:
    """The final test runs once. An interrupted one goes on only with the same lock."""
    mark = fingerprint(arena.LOCK)
    if not file.exists():
        return {"finished": False, "lock": mark, "settings": lock["settings"], "tests": {}}
    result = benchmark.load(file)
    if result["finished"]:
        raise SettingsError(f"The final test has been run already. The result is in {file}")
    if not resume:
        raise SettingsError("The final test has started already. Add --resume to carry on")
    if result["lock"] != mark:
        raise SettingsError("The settings were locked again after the final test started")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the final test once.")
    parser.add_argument("--resume", action="store_true", help="carry on where it stopped")
    parser.add_argument("--rehearse", action="store_true", help="a short try on tuning changes")
    options = parser.parse_args()
    try:
        root = project_root()
        lock, split = arena.open_lock(root), benchmark.load_split()
        arena.check_no_server(root)
        by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
        if options.rehearse:
            place, file = REHEARSAL, REHEARSAL / "final.json"
            file.unlink(missing_ok=True)
            items = work_list(TRIED, [TRIED_TOGETHER], by_name)
        else:
            place, file = PLACE, RESULT
            items = work_list(split["final"], split["multi"], by_name)
        result = start(file, lock, options.resume)
        place.mkdir(parents=True, exist_ok=True)
        save(file, result)
        run(items, place, lock["settings"], result, file, root)
        result["finished"] = True
        save(file, result)
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    except KeyboardInterrupt:
        print("\nStopped. Finished changes are saved. Carry on with --resume")
        return 3
    print(f"\nFinished {len(result['tests'])} changes. Saved to {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
