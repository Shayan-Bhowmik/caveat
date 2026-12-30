"""Turns the final test into the published score. Needs no model.

    python bench/score.py            writes bench/results/score.json and bench/RESULTS.md
    python bench/score.py --rehearse the same for the rehearsal. It is only shown, and doesn't count

1. Every verdict and every blame is made again from the saved runs and compared with final.json.
   This happens on a copy, so the saved runs are never touched
2. The step that Caveat named is compared with the labelling runs, which Caveat never saw
3. Every miss and false alarm is listed. bench/explanations.json says in words why it happened

All of this was written before the final test ran. docs/DECISIONS.md has the reasons.
"""

import argparse
import json
import shutil
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager, nullcontext, redirect_stdout
from functools import partial
from io import StringIO
from pathlib import Path
from typing import Any
from unittest import mock

import arena
import benchmark
import final
import label
import methods
from label import save
from scipy.stats import beta, t

from caveat import blame, server
from caveat.checks import Checker
from caveat.cli import PROBLEMS
from caveat.compare import first_difference
from caveat.doctor import project_root
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.runs import Run
from caveat.settings import SettingsError, load_cases
from caveat.suite import model_identity
from caveat.versions import fingerprint

RESULT = benchmark.BENCH / "results" / "score.json"
TABLES = benchmark.BENCH / "RESULTS.md"
EXPLANATIONS = benchmark.BENCH / "explanations.json"
COPY = Path("runs") / "bench" / "score"
TARGETS = {
    "breaks_caught": ("Breaks caught", "at least", 0.80),
    "false_alarms": ("False alarms on harmless changes", "at most", 0.05),
    "step_named": ("Correct step named", "at least", 0.75),
    "edit_blamed": ("Correct edit blamed", "at least", 0.70),
}
TITLES = {
    "caveat": "Caveat",
    "final_answer": "Final answer only",
    "one_against_one": "One run against one",
    "evalview": "EvalView, strict comparison only",
    "text_similarity": "Text similarity",
}
RUNS_PER_CASE = {
    "final_answer": 1,
    "one_against_one": 1,
    "evalview": 1,
    "text_similarity": methods.SIMILAR_RUNS,
}


sys.path.insert(0, str(benchmark.BENCH.parent))  # For the agents' own tools.


class _NoModel:
    """Stands in for the model server. Everything has to come from the saved runs."""

    def __getattr__(self, name: str) -> Any:
        raise SettingsError("A saved run is missing")


@contextmanager
def only_saved_runs() -> Iterator[None]:
    with (
        mock.patch.object(server, "borrowed", lambda *_: nullcontext(_NoModel())),
        # Blame may not ask for new runs. If it ran out of its budget then, it does so again.
        mock.patch.object(blame, "blame", partial(blame.blame, budget=0)),
        redirect_stdout(StringIO()),
    ):
        yield


def essence(test: dict[str, Any]) -> dict[str, Any]:
    """What has to be the same when a test is made again. Times and costs may differ."""
    found = {"cases": test["caveat"]["cases"], "others": test["others"]}
    if test.get("blame"):
        answer = test["blame"]["answer"] or {}
        found["blame"] = {name: answer.get(name) for name in ("case", "ending", "guilty")}
        found["evidence"] = [each["counts"] for each in answer.get("evidence", [])]
        found["right"] = test["blame"]["right"]
        found["one_by_one"] = test["blame"].get("one_by_one")
    return json.loads(json.dumps({"verdict": test["verdict"], **found}))


def recount(result: dict, items: list[dict], place: Path, root: Path) -> list[str]:
    """Judges all saved runs again. Returns what comes out differently."""
    agents = sorted({item["agent"] for item in items})
    parts = [[item for item in items if item["agent"] == agent] for agent in agents]
    # Agents share no files, so each gets its own process.
    with ProcessPoolExecutor(len(agents)) as pool:
        found = pool.map(partial(recount_agent, result, place=place, root=root), parts)
        return [each for part in found for each in part]


def recount_agent(result: dict, items: list[dict], place: Path, root: Path) -> list[str]:
    different = []
    with only_saved_runs():
        bench = arena.prepare(items[0]["agent"], place, root)
        for item in items:
            name, test = item["name"], result["tests"][item["name"]]
            if test["verdict"] == "error":
                continue
            try:
                new = arena.changed_side(bench, name, item["edits"])
                again = final.test(bench, new, item, result["settings"], root)
            except SettingsError as error:
                different.append(f"{name}: {error}")
                continue
            was, now = essence(test), essence(again)
            if parts := [part for part in was if was[part] != now.get(part)]:
                different.append(f"{name}: {', '.join(parts)}")
    return different


class LabelRuns:
    """The live runs behind the labels."""

    def __init__(self, place: Path, root: Path):
        self.root = root
        # Only its copies of the agents go to `place`. The runs stay where they are.
        self.lab = label.Lab(root, place, label.SEEDS)

    def step(self, item: dict[str, Any], case: str) -> int | None:
        """The first step where the wrong runs of the changed agent differ from the original."""
        original = self.lab.originals[item["agent"]]
        settings = original.settings
        cases = load_cases(original.folder / settings.agent.cases)
        checker = Checker(settings, cases, make_redactor(settings))
        old = self._runs(item["agent"], original, case)
        new = self._runs(item["agent"], self.lab.build(item["agent"], item["edits"]), case)
        wrong = [run for run in new if not self.lab._count(checker, [run])]
        difference = first_difference(old, wrong) if wrong else None
        return difference and difference.step

    def _runs(self, agent: str, version: Any, case: str) -> list[Run]:
        identity = version.id(model_identity(self.root, version.settings.model.name))
        found = load_runs(label.RUNS / agent / f"live_{identity}").get(case, [])
        found = [run for run in found if run.start.seed in label.SEEDS]
        if len(found) != len(label.SEEDS):
            raise SettingsError(
                f"The labelling runs of the {agent} agent are not in {label.RUNS} any more. The "
                "steps can't be judged without them"
            )
        return found


def named_step(test: dict[str, Any]) -> tuple[str, int | None]:
    """The blocked case with the largest drop, as blame picks it, and the step named for it."""
    cases = test["caveat"]["cases"]
    blocked = [name for name, case in cases.items() if case["verdict"] == "block"]
    case = max(blocked, key=lambda name: blame._drop(cases[name]))
    difference = cases[case]["first_difference"]
    return case, difference and difference["step"]


def outdated(runs: dict[str, list[Run]], cases: list[dict[str, Any]], agent: str) -> dict[str, int]:
    """Recorded answers that no longer fit what the agent had done before in that run.

    Each run is done again on the original agent's own tools, and their answers are compared.
    """
    given = {case["name"]: case for case in cases}
    counts = [
        _outdated_answers(run, _tools(agent, given[name]))
        for name, some in runs.items()
        for run in some
    ]
    return {"answers": sum(counts), "runs": sum(count > 0 for count in counts)}


def _tools(agent: str, case: dict[str, Any]) -> Any:
    from agents.calendar.tools import Calendar
    from agents.files.tools import Disk
    from agents.refund.tools import Shop

    case = json.loads(json.dumps(case))  # A tool may change what it is given.
    if agent == "refund":
        return Shop([case["order"]])
    return Calendar(case["events"]) if agent == "calendar" else Disk(case["files"])


def _outdated_answers(run: Run, world: Any) -> int:
    count = 0
    for step in run.steps:
        if step.type == "tool":
            answer = world.call(step.name, step.arguments)
            count += step.out_of_order and step.error is None and step.result != answer
    return count


def outdated_in(place: Path, item: dict[str, Any], test: dict[str, Any]) -> dict[str, int]:
    """Only the runs that the verdict used."""
    folder = place / item["agent"]
    recording = arena.open_recording(folder)
    version = arena.find_old(folder, recording, project_root(), None).version
    found = load_runs(folder / f"test_{item['name']}" / "runs")
    used = {
        name: [run for run in found[name] if run.start.seed <= case["new"]["runs"]]
        for name, case in test["caveat"]["cases"].items()
    }
    cases = load_cases(version.folder / version.settings.agent.cases)
    return outdated(used, cases, item["agent"])


def likely_range(groups: dict[str, tuple[int, int]]) -> dict[str, list[float]]:
    """95% ranges for a share. `groups` has the hits and the number of changes of each agent.

    simple: the exact range (Clopper-Pearson), as if every change were tested on its own.
    cautious: all tests of one agent share its old runs, so they count as less evidence. This is
    the Korn-Graubard range, which is made for such groups. With three agents it is wide.
    """
    hits, count = (sum(each) for each in zip(*groups.values(), strict=True))
    share = hits / count
    size = float(count)
    if len(groups) > 1:
        between = sum((h - share * n) ** 2 for h, n in groups.values()) / count**2
        between *= len(groups) / (len(groups) - 1)
        alone = share * (1 - share) / count
        size /= max(1.0, between / alone) if alone else 1.0
        size *= (t.ppf(0.975, count - 1) / t.ppf(0.975, len(groups) - 1)) ** 2
    return {"simple": _exact(hits, count), "cautious": _exact(share * size, size)}


def _exact(hits: float, count: float) -> list[float]:
    low = beta.ppf(0.025, hits, count - hits + 1) if hits > 0 else 0.0
    high = beta.ppf(0.975, hits + 1, count - hits) if hits < count else 1.0
    return [round(float(low), 4), round(float(high), 4)]


def goal(name: str, found: list[tuple[str, bool]]) -> dict[str, Any]:
    """`found` has the agent of each change that counts, and whether it is a hit."""
    title, kind, target = TARGETS[name]
    row = {"goal": title, "target": f"{kind} {target:.0%}", "hits": 0, "of": len(found)}
    if not found:
        return row | {"share": None, "met": None, "range": None}
    agents = {agent for agent, _ in found}
    groups = {
        agent: (sum(hit for a, hit in found if a == agent), sum(a == agent for a, _ in found))
        for agent in sorted(agents)
    }
    hits = sum(hit for _, hit in found)
    share = hits / len(found)
    return row | {
        "hits": hits,
        "share": round(share, 4),
        "met": share >= target if kind == "at least" else share <= target,
        "range": likely_range(groups),
        "by_agent": groups,
    }


def look(
    item: dict, test: dict, change: dict | None, place: Path, labels: LabelRuns
) -> dict[str, Any]:
    """One line of the result: what was tested, and what came out."""
    row = {"name": item["name"], "agent": item["agent"], "verdict": test["verdict"]}
    row |= {"planned": change["planned"], "group": change["group"]} if change else {}
    row["others"] = test.get("others") or dict.fromkeys(RUNS_PER_CASE, "error")
    if test["verdict"] == "error":
        row |= {"problem": test["problem"], "new_runs": 0}
        return row if change else row | {"blame": "error"}
    cases = test["caveat"]["cases"]
    row["cases"] = {
        name: {"verdict": case["verdict"], "reason": case["reason"], "failures": case["failures"]}
        for name, case in cases.items()
        if case["verdict"] != "pass"
    }
    row["new_runs"] = sum(case["new"]["runs"] for case in cases.values())
    row["outdated"] = outdated_in(place, item, test)
    if change is None:
        row["blame"], row["blame_runs"] = blamed(test["blame"])
        row["one_by_one"] = bool(test["blame"].get("one_by_one", {}).get("right"))
    elif change["planned"] == "break" and test["verdict"] == "block":
        case, named = named_step(test)
        row["step"] = {"case": case, "named": named, "right": labels.step(item, case)}
    return row


def blamed(found: dict[str, Any]) -> tuple[str, int]:
    if not found["answer"]:
        return "not blocked", 0
    if found["right"]:
        outcome = "right"
    else:
        outcome = "another answer" if found["answer"]["guilty"] else "couldn't tell"
    return outcome, found["answer"]["runs"]


def tally(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    """Counts every verdict of one method. Unsure and error are never added to another one."""
    verdict = {
        row["name"]: row["verdict"] if method == "caveat" else row["others"][method] for row in rows
    }
    found: dict[str, Any] = {
        planned: {
            each: sum(verdict[row["name"]] == each for row in rows if row["planned"] == planned)
            for each in ("block", "unsure", "pass", "error")
        }
        for planned in ("break", "harmless")
    }
    cases = len(benchmark.load(benchmark.CASES)["refund"])
    tested = sum(each != "error" for each in verdict.values())
    found["new_runs"] = (
        sum(row["new_runs"] for row in rows)
        if method == "caveat"
        else tested * cases * RUNS_PER_CASE[method]
    )
    return found


def goals(rows: list[dict], several: list[dict]) -> dict[str, Any]:
    def verdicts(planned: str) -> list[tuple[str, bool]]:
        return [(r["agent"], r["verdict"] == "block") for r in rows if r["planned"] == planned]

    steps = [row for row in rows if row.get("step") and row["step"]["right"] is not None]
    return {
        "breaks_caught": goal("breaks_caught", verdicts("break")),
        "false_alarms": goal("false_alarms", verdicts("harmless")),
        "step_named": goal(
            "step_named", [(r["agent"], r["step"]["named"] == r["step"]["right"]) for r in steps]
        ),
        "edit_blamed": goal(
            "edit_blamed", [(row["agent"], row["blame"] == "right") for row in several]
        ),
    }


def problem_of(row: dict[str, Any]) -> str | None:
    """Why this change is on the public list. None if Caveat got everything right."""
    verdict = row["verdict"]
    if verdict == "error":
        return "couldn't be tested"
    if "planned" not in row:
        return None if row["blame"] == "right" else f"blame: {row['blame']}"
    if row["planned"] == "harmless":
        return {"block": "false alarm", "unsure": "harmless, but Unsure"}.get(verdict)
    if verdict != "block":
        return "missed break" if verdict == "pass" else "break, but Unsure"
    step = row["step"]
    if step["right"] is None:
        return "step not judged, the labelling runs show none"
    return None if step["named"] == step["right"] else "wrong step"


def notes(rows: list[dict], split: dict, labels: dict, settings: dict, changes: dict) -> list[str]:
    """What has to stand next to the score. Numbers are counted here."""
    lost = [_worst(labels, row, changes) for row in rows if row["planned"] == "break"]
    ruined = sum(after == 0 for _, after in lost)
    tuned = [n for each in split["multi"] for n in each["harmless"] if n in split["tuning"]]
    parts = sum(len(each["harmless"]) for each in split["multi"])
    shared = sum(each["guilty"] in split["final"] for each in split["multi"])
    old = [row["outdated"] for row in rows if "outdated" in row]
    old_runs, answers = (sum(each[name] for each in old) for name in ("runs", "answers"))
    kept, rule = settings["limits"], settings["limits_by_the_rule"]
    words = "a drop of {drop:.0%}, a chance of {chance:.1%} and {never_repeats} broken rules"
    return [
        f"Only breaks of 30 points or more are in the benchmark, and most are large: {ruined} of "
        f"the {len(lost)} ruin a case completely. So this says little about small breaks.",
        "The agents and the changes come from the same people as Caveat. Other agents can give "
        "other results.",
        "All tests of one agent share its recording and its old runs, and there are only three "
        "agents. The cautious range allows for that. The simple one doesn't.",
        "The rule for choosing settings was not followed for Caveat's own limits. It chose "
        f"{words.format(**rule)}. Kept were {words.format(**kept)}, because the rule's choice "
        "lets more real drops pass in the simulation. This was decided before the final test.",
        "The step is judged by separate runs, but Caveat's own comparison code finds it in both. "
        "So this shows that the answer is stable, not that a person would agree.",
        f"The guilty edits of {shared} of the {len(split['multi'])} changes with several edits "
        "are also among the breaks above. The two scores are not independent.",
        f"{len(tuned)} of the {parts} harmless edits in the changes with several edits were also "
        "used for tuning the verdicts. The limits of the blame search were chosen with a "
        "simulation only.",
        "The simple way to blame starts only after Caveat has blocked, on the case that Caveat "
        "picked. So it is no separate competitor.",
        "EvalView was only used for its strict comparison, on saved runs. This is no test of the "
        "whole product.",
        f"A lookup that was recorded always gets the recorded answer. In {old_runs} "
        f"runs, {answers} such answers were out of date, because the agent "
        "had changed something before.",
    ]


def _worst(labels: dict, row: dict, changes: dict) -> tuple[int, int]:
    """Correct labelling runs before and after, in the case that lost the most."""
    before = labels["original"][changes[row["name"]]["agent"]]
    after = labels["labels"][row["name"]]["correct"]
    return max(((before[c], after[c]) for c in before), key=lambda pair: pair[0] - pair[1])


def listed(
    rows: list[dict], split: dict, labels: dict, changes: dict, words: dict
) -> list[dict[str, Any]]:
    """Every miss, false alarm, Unsure and wrong blame, with the facts and an explanation."""
    guilty = {each["name"]: each["guilty"] for each in split["multi"]}
    found = []
    for row in rows:
        if not (problem := problem_of(row)):
            continue
        single = guilty.get(row["name"], row["name"])
        entry = {"name": row["name"], "problem": problem, "verdict": row["verdict"]}
        entry["change"] = changes[single]["why"]
        if "planned" in row:
            before, after = _worst(labels, row, changes)
            entry["label"] = f"worst case right in {before} of 30 runs before, {after} after"
        entry |= {k: row[k] for k in ("cases", "step", "outdated") if row.get(k)}
        entry |= {"reason": row["problem"]} if "problem" in row else {}
        entry["explanation"] = words.get(row["name"], "not explained yet")
        found.append(entry)
    return found


def score(result: dict, items: list[dict], place: Path, split: dict, root: Path) -> dict[str, Any]:
    changes = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
    labels = benchmark.load(benchmark.LABELS)
    words = benchmark.load(EXPLANATIONS) if EXPLANATIONS.exists() else {}
    runs = LabelRuns(COPY / "labels", root)
    rows = [
        look(item, result["tests"][item["name"]], changes.get(item["name"]), place, runs)
        for item in items
    ]
    single = [row for row in rows if "planned" in row]
    several = [row for row in rows if "planned" not in row]
    return {
        "goals": goals(single, several),
        "methods": {method: tally(single, method) for method in TITLES},
        "groups": {
            group: dict(Counter(row["verdict"] for row in single if row["group"] == group))
            for group in benchmark.WANTED
        },
        "blame": {
            "changes": len(several),
            "outcomes": dict(Counter(row["blame"] for row in several)),
            "new_runs": sum(row.get("blame_runs", 0) for row in several),
            "one_by_one_right": sum(row.get("one_by_one", False) for row in several),
        },
        "steps_left_out": [
            row["name"] for row in single if row.get("step") and row["step"]["right"] is None
        ],
        "notes": notes(single, split, labels, result["settings"], changes),
        "listed": listed(rows, split, labels, changes, words),
        "tests": rows,
    }


def _percent(share: float) -> str:
    return f"{share:.0%}"


def _between(limits: list[float]) -> str:
    return f"{_percent(limits[0])} to {_percent(limits[1])}"


def as_text(found: dict[str, Any]) -> str:
    lines = [
        "# Results of the final test",
        "",
        "Made from the saved runs by `python bench/score.py`. Don't edit this file.",
        "",
        "| Goal | Result | Target | Met | Likely range, cautious | Likely range, simple |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in found["goals"].values():
        if row["share"] is None:
            lines.append(f"| {row['goal']} | not measured yet | {row['target']} | | | |")
            continue
        ranges = [_between(row["range"][kind]) for kind in ("cautious", "simple")]
        lines.append(
            f"| {row['goal']} | {row['hits']} of {row['of']} ({_percent(row['share'])}) | "
            f"{row['target']} | {'Yes' if row['met'] else 'No'} | {' | '.join(ranges)} |"
        )
    lines += [
        "",
        "The ranges are 95% ranges. The simple one treats every change as a separate test. The "
        "cautious one allows for only three agents, whose tests share their old runs.",
        "",
        "## All methods on the same runs",
        "",
        "| Method | Breaks: Block | Unsure | Pass | Error | Harmless: Block | Unsure | Pass | "
        "Error | New runs |",
        "| --- |" + " --- |" * 9,
    ]
    for method, counts in found["methods"].items():
        numbers = [
            str(counts[planned][each])
            for planned in ("break", "harmless")
            for each in ("block", "unsure", "pass", "error")
        ]
        lines.append(f"| {TITLES[method]} | {' | '.join(numbers)} | {counts['new_runs']:,} |")
    lines += ["", "## Caveat by kind of change", ""]
    lines += ["| Kind | Block | Unsure | Pass | Error |", "| --- | --- | --- | --- | --- |"]
    names = {
        "prompt": "Prompt breaks",
        "tool": "Tool breaks",
        "tool_inside": "Breaks inside a tool that only reads",
        "code": "Model and code breaks",
        "harmless": "Harmless changes",
    }
    for group, counts in found["groups"].items():
        numbers = [str(counts.get(each, 0)) for each in ("block", "unsure", "pass", "error")]
        lines.append(f"| {names[group]} | {' | '.join(numbers)} |")
    part = found["blame"]
    outcomes = ", ".join(f"{name}: {count}" for name, count in part["outcomes"].items())
    lines += [
        "",
        "## Blame",
        "",
        f"{part['changes']} changes with several edits. {outcomes}. New runs: "
        f"{part['new_runs']:,}. The simple way, adding one edit after another, found "
        f"{part['one_by_one_right']}.",
        "",
        "## Read this with the score",
        "",
        *(f"- {note}" for note in found["notes"]),
    ]
    if left := found["steps_left_out"]:
        lines.append(
            "- Left out of the step score, because the labelling runs show no such step: "
            + ", ".join(f"`{name}`" for name in left)
        )
    if found["different"]:
        lines += ["- **Not the same when counted again:**"]
        lines += [f"  - {each}" for each in found["different"]]
    lines += ["", "## Every miss, false alarm, Unsure and wrong answer", ""]
    for entry in found["listed"]:
        lines.append(f"**`{entry['name']}`: {entry['problem']}.** {entry['change']}")
        lines.append("")
        if "label" in entry:
            lines.append(f"- Label: {entry['label']}")
        if "reason" in entry:
            lines.append(f"- Error: {entry['reason']}")
        for name, case in entry.get("cases", {}).items():
            lines.append(f"- Test: {name} {case['verdict']}, {case['reason']}")
        if "step" in entry:
            step = entry["step"]
            lines.append(
                f"- Step in {step['case']}: Caveat named {step['named'] or 'none'}, the labelling "
                f"runs show {step['right'] or 'none'}"
            )
        if entry.get("outdated", {}).get("answers"):
            old = entry["outdated"]
            lines.append(f"- Outdated answers: {old['answers']} in {old['runs']} runs")
        lines += [f"- Why: {entry['explanation']}", ""]
    if not found["listed"]:
        lines.append("None.")
    return "\n".join(lines).rstrip() + "\n"


def open_result(file: Path) -> dict[str, Any]:
    if not file.exists():
        raise SettingsError("There is no result yet. Run python bench/final.py first")
    result = benchmark.load(file)
    if not result["finished"]:
        raise SettingsError("The final test is not finished. Run python bench/final.py --resume")
    if result["lock"] != fingerprint(arena.LOCK):
        raise SettingsError("This result was made with other locked settings")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the final test from its saved runs.")
    parser.add_argument("--rehearse", action="store_true", help="only show the rehearsal")
    options = parser.parse_args()
    try:
        root, split = project_root(), benchmark.load_split()
        by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
        if options.rehearse:
            place, file = final.REHEARSAL, final.REHEARSAL / "final.json"
            split = split | {"multi": [final.TRIED_TOGETHER]}
            items = final.work_list(final.TRIED, split["multi"], by_name)
        else:
            place, file = final.PLACE, final.RESULT
            items = final.work_list(split["final"], split["multi"], by_name)
        result = open_result(file)
        if not place.exists():
            raise SettingsError(f"The saved runs are not in {place}, so nothing can be counted")
        shutil.rmtree(COPY, ignore_errors=True)  # Only ever made here.
        shutil.copytree(place, COPY / "runs")
        print("Judging the saved runs again. This takes a few minutes ...", flush=True)
        different = recount(result, items, COPY / "runs", root)
        found = {"different": different} | score(result, items, COPY / "runs", split, root)
        text = as_text(found)
        if not options.rehearse:
            save(RESULT, found)
            TABLES.write_text(text, encoding="utf-8", newline="\n")
        shutil.rmtree(COPY, ignore_errors=True)
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    if options.rehearse:
        text = text.replace("# Results of the final test", "# REHEARSAL, this doesn't count", 1)
    print(text)
    if different:
        print(f"{len(different)} tests came out differently when counted again. See above")
    if missing := [e["name"] for e in found["listed"] if e["explanation"] == "not explained yet"]:
        print(f"Without an explanation in {EXPLANATIONS.name}: {', '.join(missing)}")
    if not options.rehearse:
        print(f"Saved to {RESULT} and {TABLES}")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
