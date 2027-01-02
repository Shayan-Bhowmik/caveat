"""Collects the real data that the website shows. The website invents nothing.

    python scripts/site_data.py    writes the files in web/data

product.json     one change of the final test from start to end: six edits, one of them guilty
playground.json  the whole search for the guilty edit in three changes, with every run
benchmark.json   all changes of the final test, from bench/results/score.json
how.json         the verdict that Caveat's own code gives for every possible result
agent.json       the file and the settings that connect the sample agent to Caveat
sample.json      the report of the same change as product.json, for the page /r/sample
first_run.json   what the commands of the Get started page printed, from scripts/first_run.py

Verdicts and blame come from bench/results/. Steps and messages come from the saved runs, which are
only on the PC where the test ran.

It also copies the report viewer, because Vercel only sees the web folder.
"""

import json
import re
from pathlib import Path
from typing import Any

from scipy.stats import hypergeom

from caveat.checks import Checker, Result
from caveat.edits import split
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.report import build
from caveat.runs import Run
from caveat.settings import load_cases
from caveat.share import clean
from caveat.verdict import LIMITS, chance_of_drop, judge
from caveat.versions import open_version

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "data"
RESULT = DATA / "product.json"
CHANGE = "multi_refund_half_when_late"
FINAL = ROOT / "runs" / "bench" / "final"
RUNS = FINAL / "refund"
# One change for each sample agent, and each time another kind of guilty edit.
VIEWER = {
    ROOT / "viewer" / name: ROOT / "web/public/viewer" / name
    for name in ("report.js", "report.css")
}
PLAYED = ("multi_files_five_steps", "multi_calendar_longer_day", "multi_refund_refund_cap")
CASES = 5  # Every sample agent is tested on five cases, which share the chance of a false block.
AGENT = Path("agents") / "refund"


def load(file: str) -> Any:
    return json.loads((ROOT / file).read_text(encoding="utf-8"))


def published() -> dict[str, Any]:
    """What comes from files in the repo, so that anyone can check it."""
    test = load("bench/results/final.json")["tests"][CHANGE]
    answer = test["blame"]["answer"]
    case = test["caveat"]["cases"][answer["case"]]
    task = next(c for c in load("agents/refund/cases.json") if c["name"] == answer["case"])
    [guilty] = answer["guilty"]
    old, new = (case[side] for side in ("old", "new"))
    lock = load("bench/settings.lock.json")
    models = {Path(name).name: mark for name, mark in lock["programs"].items()}
    speed = load("bench/results/speed_Qwen3.5-4B.json")
    marks = {name: lock["files"][(AGENT / name).as_posix()] for name in ("prompt.txt", "agent.py")}
    marks |= {"cases.json": lock["files"][(AGENT / "cases.json").as_posix()]}
    return {
        "change": CHANGE,
        "tested": test["caveat"]["tested"][:10],
        "case": answer["case"],
        "why": task["why"],
        "request": task["request"].split(" writes: ")[1],
        "price": task["order"]["price"],
        "cases": {name: each["verdict"] for name, each in test["caveat"]["cases"].items()},
        "old": {"passed": old["passed"], "runs": old["runs"]},
        "new": {"passed": new["passed"], "runs": new["runs"]},
        "chance": chance_of_drop(old["passed"], old["runs"], new["passed"], new["runs"]),
        "difference": case["first_difference"],
        "guilty": guilty,
        "mixes": [
            {
                "edits": each["edits"],
                "passed": each["counts"]["passed"],
                "runs": each["counts"]["runs"],
            }
            for each in answer["evidence"]
            if 0 < len(each["edits"]) < len(answer["edits"])
        ],
        "marks": {**marks, "model": models[speed["model"]]},
        "model_memory_mb": speed["memory_mb"]["model_peak"],
    }


def edits(change: str = CHANGE) -> list[dict[str, Any]]:
    """Every edit. A changed part that is too short to understand is shown as its whole line.

    `before` is empty where a line was added.
    """
    answer = load("bench/results/final.json")["tests"][change]["blame"]["answer"]
    place = FINAL / answer["agent"]
    found = []
    for edit in answer["edits"]:
        lines = []
        for folder, part in (("version", "before"), (f"test_{change}/version", "after")):
            if edit[part] is None:
                lines.append("")
                continue
            text = (place / folder / edit["file"]).read_text(encoding="utf-8")
            line = text.splitlines()[edit["line"] - 1].strip()
            if edit[part].split("\n")[0].strip() not in line:
                raise SystemExit(f"{edit['file']} line {edit['line']} is not what was tested")
            whole = len(edit[part]) < 12
            lines.append(line.split("  #")[0] if whole else edit[part].strip('"'))
        file = Path(edit["file"]).name
        found.append({"file": file, "line": edit["line"], "before": lines[0], "after": lines[1]})
    return found


def steps(run: Run) -> list[dict[str, Any]]:
    """Each tool call, with the time that the model needed to decide on it."""
    found, seconds = [], 0.0
    for step in run.steps:
        seconds += step.seconds
        if step.type == "tool":
            found.append(
                {"tool": step.name, "arguments": step.arguments, "seconds": round(seconds, 2)}
            )
            seconds = 0.0
    return found


def saved_runs(case: str, count: int) -> dict[str, Any]:
    sides = {}
    for side, folder in (("old", "baseline"), ("new", f"test_{CHANGE}/runs")):
        runs = sorted(load_runs(RUNS / folder)[case], key=lambda run: run.start.seed)[:count]
        sides[side] = [{"seed": run.start.seed, "steps": steps(run)} for run in runs]
    return sides


def played(change: str) -> dict[str, Any]:
    """What the final test says about the search for the guilty edit."""
    test = load("bench/results/final.json")["tests"][change]
    answer = test["blame"]["answer"]
    task = next(
        c for c in load(f"agents/{answer['agent']}/cases.json") if c["name"] == answer["case"]
    )
    [guilty] = answer["guilty"]
    return {
        "name": change,
        "agent": answer["agent"],
        "case": answer["case"],
        "why": task["why"],
        "request": task["request"],
        "guilty": guilty,
        "new_runs": answer["runs"],
        "mixes": [
            {"name": each["mix"], "edits": each["edits"], "passed": each["counts"]["passed"]}
            for each in answer["evidence"]
        ],
    }


def played_runs(change: str) -> list[list[dict[str, Any]]]:
    """Every run of every mix in that search, judged again by Caveat's own checks."""
    answer = load("bench/results/final.json")["tests"][change]["blame"]["answer"]
    place = FINAL / answer["agent"]
    config = Path("agents") / answer["agent"] / "caveat.toml"
    old = open_version(place / "version", config)
    new = open_version(place / f"test_{change}" / "version", config)
    whole = split(old, new)
    shown = [edit for edit in whole.edits if edit.kind != "test"]
    settings = new.settings
    checker = Checker(
        settings, load_cases(new.folder / settings.agent.cases), make_redactor(settings)
    )
    folders = {
        "the old agent": place / "baseline",
        "all edits": place / f"test_{change}" / "runs",
    }
    made = [folder for folder in sorted(place.glob("mix_*")) if (folder / "version").exists()]
    found = []
    for mix in answer["evidence"]:
        folder = folders.get(mix["mix"])
        if not folder:
            chosen = [shown[number - 1] for number in mix["edits"]]
            wanted = {name: whole.content(name, chosen) for name in old.files | new.files}
            [folder] = [each / "runs" for each in made if _holds(each / "version", wanted)]
        runs = sorted(load_runs(folder)[answer["case"]], key=lambda run: run.start.seed)
        counts = mix["counts"]
        judged = [_played_run(run, checker.check(run)) for run in runs[: counts["runs"]]]
        if (len(judged), sum(run["ok"] for run in judged)) != (counts["runs"], counts["passed"]):
            raise SystemExit(f"{change}, {mix['mix']}: the saved runs don't fit the result")
        found.append(judged)
    return found


def _holds(folder: Path, wanted: dict[str, bytes | None]) -> bool:
    files = {name: folder / name for name in wanted}
    return all(
        (file.read_bytes() if file.exists() else None) == wanted[name]
        for name, file in files.items()
    )


def _played_run(run: Run, result: Result) -> dict[str, Any]:
    return {
        "seed": run.start.seed,
        "ok": result.status == "pass",
        "problems": [failure.reason for failure in result.failures],
        "steps": [
            {
                "tool": step.name,
                "arguments": step.arguments,
                "result": step.result,
                "from": step.source,
            }
            for step in run.steps
            if step.type == "tool"
        ],
    }


def benchmark() -> dict[str, Any]:
    """The published score, with what was changed and what the labelling runs showed."""
    score, labels = load("bench/results/score.json"), load("bench/labels.json")
    changes = {each["name"]: each for each in load("bench/changes.json")}
    words = load("bench/explanations.json")
    tests, several = [], []
    for test in score["tests"]:
        row = {name: test[name] for name in ("name", "agent", "verdict", "others")}
        row["explanation"] = words.get(test["name"])
        if "planned" not in test:
            several.append(row | {"blame": test["blame"]})
            continue
        change = changes[test["name"]]
        before = labels["original"][test["agent"]]
        after = labels["labels"][test["name"]]["correct"]
        worst = max(before, key=lambda case: before[case] - after[case])
        row |= {"planned": test["planned"], "group": test["group"], "why": change["why"]}
        row |= {"files": sorted({edit["file"] for edit in change["edits"]})}
        row["label"] = {"before": before[worst], "after": after[worst], "of": len(labels["seeds"])}
        cases = test.get("cases", {}).values()
        reasons = [each["reason"] for each in cases if each["verdict"] == test["verdict"]]
        tests.append(row | {"reason": next(iter(reasons), None)})
    goals = {
        name: {key: goal[key] for key in ("goal", "target", "hits", "of", "met", "range")}
        for name, goal in score["goals"].items()
    }
    lock = load("bench/split.json")
    return {
        "goals": goals,
        "methods": score["methods"],
        "blame": score["blame"],
        "steps_left_out": len(score["steps_left_out"]),
        "notes": score["notes"],
        "tuning": len(lock["tuning"]),
        "tests": tests,
        "several": several,
    }


def how() -> dict[str, Any]:
    """Every result of one case where the old agent always passed, judged by Caveat itself."""
    tables = {}
    for runs in LIMITS.runs:
        perfect = [Result("pass")] * runs
        rows = []
        for passed in range(runs + 1):
            new = [Result("pass")] * passed + [Result("fail")] * (runs - passed)
            others = {f"other {number}": (perfect, perfect) for number in range(CASES - 1)}
            verdict = judge({"case": (perfect, new), **others}).cases["case"].verdict
            # If the change did nothing, all these passes are dealt out by luck alone.
            luck = hypergeom(2 * runs, runs + passed, runs)
            rows.append(
                {
                    "passed": passed,
                    "verdict": verdict,
                    "chance": round(chance_of_drop(runs, runs, passed, runs), 6),
                    "luck": [round(float(luck.pmf(count)), 5) for count in range(runs + 1)],
                }
            )
        tables[str(runs)] = rows
    limit = LIMITS.chance / CASES
    return {"cases": CASES, "drop": LIMITS.drop, "chance": round(limit, 6), "tables": tables}


def agent() -> dict[str, str]:
    """The real files that connect the sample agent, without the comments of the settings."""
    settings = (ROOT / AGENT / "caveat.toml").read_text(encoding="utf-8")
    lines = [re.sub(r"\s+#.*$", "", line) for line in settings.splitlines() if line[:1] != "#"]
    shown = "\n".join(lines).split("[secrets]")[0].strip()
    return {
        "record.py": (ROOT / AGENT / "record.py").read_text(encoding="utf-8").strip(),
        "caveat.toml": shown,
    }


def first_run() -> dict[str, Any]:
    return load("bench/results/first_run.json")


def sample() -> dict[str, Any]:
    place = RUNS / f"test_{CHANGE}"
    redactor = make_redactor(open_version(place / "version", AGENT / "caveat.toml").settings)
    return clean(build(RUNS, place), redactor).model_dump(mode="json")


def product() -> dict[str, Any]:
    found = published()
    return found | {"edits": edits(), "runs": saved_runs(found["case"], found["new"]["runs"])}


def playground() -> list[dict[str, Any]]:
    found = []
    for change in PLAYED:
        search = played(change)
        for mix, runs in zip(search["mixes"], played_runs(change), strict=True):
            mix["runs"] = runs
        found.append(search | {"edits": edits(change)})
    return found


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for make in (product, playground, benchmark, how, agent, first_run, sample):
        file = DATA / f"{make.__name__}.json"
        text = json.dumps(make(), indent=1, ensure_ascii=False) + "\n"
        file.write_text(text, encoding="utf-8", newline="\n")
        print(f"Saved to {file}")
    for source, copy in VIEWER.items():
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(source.read_bytes())
        print(f"Saved to {copy}")


if __name__ == "__main__":
    main()
