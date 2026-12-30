"""Collects the real data that the Product page shows. The website invents nothing.

    python scripts/site_data.py    writes web/data/product.json

One change of the final test is shown from start to end: six edits, one of them guilty. Its verdict
and its blame come from bench/results/final.json, and its steps and messages from the saved runs.
"""

import json
from pathlib import Path
from typing import Any

from caveat.replay import load_runs
from caveat.runs import Run
from caveat.verdict import chance_of_drop

ROOT = Path(__file__).resolve().parent.parent
RESULT = ROOT / "web" / "data" / "product.json"
CHANGE = "multi_refund_half_when_late"
RUNS = ROOT / "runs" / "bench" / "final" / "refund"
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


def edits() -> list[dict[str, Any]]:
    """Every edit. A changed part that is too short to understand is shown as its whole line."""
    found = []
    for edit in load("bench/results/final.json")["tests"][CHANGE]["blame"]["answer"]["edits"]:
        lines = []
        for folder, part in (("version", "before"), (f"test_{CHANGE}/version", "after")):
            text = (RUNS / folder / edit["file"]).read_text(encoding="utf-8")
            line = text.splitlines()[edit["line"] - 1].strip()
            if edit[part] not in line:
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


def main() -> None:
    found = published()
    found |= {"edits": edits(), "runs": saved_runs(found["case"], found["new"]["runs"])}
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(found, indent=1, ensure_ascii=False) + "\n"
    RESULT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Saved to {RESULT}")


if __name__ == "__main__":
    main()
