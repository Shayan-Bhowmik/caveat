"""Tests how the final test is scored, with made-up results. No model."""

import json
from pathlib import Path

import arena
import benchmark
import final
import label
import pytest
import score

from caveat import blame, server
from caveat.redact import Redactor
from caveat.runs import End, Run, Start, ToolStep, save_run
from caveat.settings import SettingsError
from caveat.suite import model_identity
from caveat.versions import fingerprint

ROOT = benchmark.BENCH.parent
CHANGES = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
SPLIT = benchmark.load(benchmark.SPLIT)
METHODS = list(score.RUNS_PER_CASE)


@pytest.fixture(autouse=True)
def in_project(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_the_simple_range_is_the_known_one():
    found = score.likely_range({"a": (0, 7), "b": (0, 7), "c": (0, 6)})
    assert found["simple"] == [0.0, 0.1684]  # 0 of 20, from any table of exact ranges.
    assert score.likely_range({"a": (10, 10)})["simple"] == [0.6915, 1.0]


def test_the_cautious_range_is_wider_the_more_the_agents_differ():
    even = score.likely_range({"a": (11, 13), "b": (11, 13), "c": (12, 14)})
    uneven = score.likely_range({"a": (13, 13), "b": (13, 13), "c": (8, 14)})
    assert even["simple"] == uneven["simple"]

    def width(found, kind="cautious"):
        return found[kind][1] - found[kind][0]

    assert width(even, "simple") < width(even) < width(uneven)
    alone = score.likely_range({"a": (7, 10)})
    assert alone["simple"] == alone["cautious"]


@pytest.mark.parametrize(
    ("name", "hits", "count", "met"),
    [
        ("breaks_caught", 32, 40, True),
        ("breaks_caught", 31, 40, False),
        ("false_alarms", 1, 20, True),
        ("false_alarms", 2, 20, False),
        ("edit_blamed", 14, 20, True),
        ("edit_blamed", 13, 20, False),
    ],
)
def test_goals_at_the_limits(name, hits, count, met):
    found = score.goal(name, [("refund", number < hits) for number in range(count)])
    assert (found["hits"], found["of"], found["met"]) == (hits, count, met)


def test_a_goal_without_changes_is_not_measured():
    assert score.goal("step_named", [])["share"] is None


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        ({"planned": "harmless", "verdict": "pass"}, None),
        ({"planned": "harmless", "verdict": "block"}, "false alarm"),
        ({"planned": "harmless", "verdict": "unsure"}, "harmless, but Unsure"),
        ({"planned": "break", "verdict": "pass"}, "missed break"),
        ({"planned": "break", "verdict": "unsure"}, "break, but Unsure"),
        ({"planned": "break", "verdict": "error"}, "couldn't be tested"),
        ({"planned": "break", "verdict": "block", "step": {"named": 4, "right": 4}}, None),
        ({"planned": "break", "verdict": "block", "step": {"named": 3, "right": 4}}, "wrong step"),
        (
            {"planned": "break", "verdict": "block", "step": {"named": None, "right": 4}},
            "wrong step",
        ),
        (
            {"planned": "break", "verdict": "block", "step": {"named": 4, "right": None}},
            "step not judged, the labelling runs show none",
        ),
        ({"verdict": "block", "blame": "right"}, None),
        ({"verdict": "pass", "blame": "not blocked"}, "blame: not blocked"),
    ],
)
def test_everything_that_is_not_right_is_listed(row, problem):
    assert score.problem_of(row) == problem


def case(verdict="pass", passed=5, step=None, left=0):
    return {
        "verdict": verdict,
        "reason": f"passed 5 of 5 before and {passed} of 5 now",
        "old": {"runs": 5, "passed": 5, "left": 0, "broke_never": 0},
        "new": {"runs": 5, "passed": passed, "left": left, "broke_never": 0},
        "failures": {},
        "first_difference": step and {"step": step},
    }


def test_the_step_comes_from_the_blocked_case_with_the_largest_drop():
    cases = {
        "small": case("block", 1, 2),
        "large": case("block", 0, 3),
        "same": case("block", 0, 4),
        "not_blocked": case("unsure", 0, 5),
        "left": case("block", 0, 6, left=2),
    }
    assert score.named_step({"caveat": {"cases": cases}}) == ("large", 3)


def tool(name, arguments, result, late=False):
    return ToolStep(
        name=name, arguments=arguments, source="recording", result=result, out_of_order=late
    )


def make_run(agent, name, seed, steps, state=None):
    start = Start(agent=agent, case=name, seed=seed, model="m", started="now")
    return Run(start=start, steps=steps, end=End(final_state=state, seconds=1))


def test_only_answers_that_no_longer_fit_are_outdated():
    cases = [{"name": "c", "files": {"inbox/a.txt": "A"}}]
    move = tool("move_file", {"path": "inbox/a.txt", "new_path": "b.txt"}, {"moved": "b.txt"})
    look = {"new_path": "b.txt"}
    free = {"new_path": "b.txt", "free": True}
    runs = [
        make_run("files", "c", 1, [move, tool("check_path", look, free, late=True)]),
        make_run("files", "c", 2, [tool("check_path", look, free, late=True), move]),
        # Another answer without a changed order is a changed tool, not an old answer.
        make_run("files", "c", 3, [move, tool("check_path", look, free)]),
    ]
    assert score.outdated({"c": runs}, cases, "files") == {"answers": 1, "runs": 1}


def test_the_right_step_comes_from_the_labelling_runs(tmp_path, monkeypatch):
    """The wrong runs of the changed agent differ at step 2. Its right runs don't count."""
    monkeypatch.setattr(label, "RUNS", tmp_path / "runs")
    labels = score.LabelRuns(tmp_path / "agents", ROOT)
    change = next(c for c in CHANGES.values() if c["agent"] == "files" and "Qwen" not in str(c))
    item = {"agent": "files", "edits": change["edits"]}
    versions = [labels.lab.originals["files"], labels.lab.build("files", item["edits"])]
    expected = next(
        each["expected"]
        for each in benchmark.load(ROOT / "agents" / "files" / "cases.json")
        if each["name"] == "contract"
    )

    def write(version, seed, second, state):
        steps = [tool("list_files", {"folder": "inbox"}, {}), tool(second, {"path": "x"}, {})]
        identity = version.id(model_identity(ROOT, version.settings.model.name))
        file = tmp_path / "runs" / "files" / f"live_{identity}" / f"contract-{seed}.jsonl"
        save_run(make_run("files", "contract", seed, steps, state), file, Redactor([]))

    for seed in label.SEEDS:
        write(versions[0], seed, "read_file", expected)
        wrong = seed % 3 == 0  # Too few to show when all runs are looked at.
        write(versions[1], seed, "delete_file" if wrong else "read_file", {} if wrong else expected)
    assert labels.step(item, "contract") == 2
    for seed in label.SEEDS:
        write(versions[1], seed, "read_file", expected)
    assert labels.step(item, "contract") is None  # Nothing was wrong in this case.
    with pytest.raises(SettingsError, match="labelling runs"):
        labels.step(item, "mixed")


def test_scoring_never_starts_the_model():
    before = server.borrowed, blame.blame
    with score.only_saved_runs(), server.borrowed(ROOT, "m") as state:
        with pytest.raises(SettingsError, match="saved run is missing"):
            _ = state.url
        assert blame.blame.keywords == {"budget": 0}
    assert (server.borrowed, blame.blame) == before


def test_a_result_that_comes_out_differently_is_reported(monkeypatch):
    def made(verdict="block", others="pass"):
        cases = {"c": case(verdict)}
        return {"verdict": verdict, "caveat": {"cases": cases}, "others": {"evalview": others}}

    saved = {"same": made(), "changed": made(), "method": made(), "gone": made()}
    saved["error"] = {"verdict": "error", "problem": "x"}
    again = {"same": made(), "changed": made("pass"), "method": made(others="block")}

    def test_again(bench, new, item, *rest):
        if item["name"] == "gone":
            raise SettingsError("A saved run is missing")
        return again[item["name"]]

    monkeypatch.setattr(arena, "prepare", lambda *_: None)
    monkeypatch.setattr(arena, "changed_side", lambda *_: None)
    monkeypatch.setattr(final, "test", test_again)
    items = [{"name": name, "agent": "files", "edits": []} for name in saved]
    result = {"tests": saved, "settings": {}}
    assert score.recount_agent(result, items, Path("x"), ROOT) == [
        "changed: verdict, cases",
        "method: others",
        "gone: A saved run is missing",
    ]


def test_blame_must_come_out_the_same_too():
    answer = {"case": "c", "ending": "one", "guilty": [1], "evidence": [{"counts": {"runs": 5}}]}
    test = {"verdict": "block", "caveat": {"cases": {}}, "others": {}}
    first = test | {"blame": {"answer": answer | {"runs": 40}, "right": True}}
    second = test | {"blame": {"answer": answer | {"runs": 0}, "right": True}}
    assert score.essence(first) == score.essence(second)  # Only the cost differs.
    second["blame"]["answer"]["evidence"] = [{"counts": {"runs": 10}}]
    assert score.essence(first) != score.essence(second)


def test_only_a_finished_result_with_the_same_lock_is_scored(tmp_path, monkeypatch):
    lock, file = tmp_path / "lock.json", tmp_path / "final.json"
    lock.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(arena, "LOCK", lock)
    with pytest.raises(SettingsError, match="no result yet"):
        score.open_result(file)
    good = {"finished": True, "lock": fingerprint(lock)}
    for change, message in (({"finished": False}, "not finished"), ({"lock": "x"}, "other locked")):
        file.write_text(json.dumps(good | change), encoding="utf-8")
        with pytest.raises(SettingsError, match=message):
            score.open_result(file)
    file.write_text(json.dumps(good), encoding="utf-8")
    assert score.open_result(file) == good


@pytest.fixture
def scored(monkeypatch, tmp_path):
    """A made-up final test. One of each kind of problem, everything else is right."""
    breaks = [name for name in SPLIT["final"] if CHANGES[name]["planned"] == "break"]
    harmless = [name for name in SPLIT["final"] if CHANGES[name]["planned"] == "harmless"]
    several = [each["name"] for each in SPLIT["multi"]]
    assert (len(breaks), len(harmless), len(several)) == (40, 20, 20)
    wanted = dict.fromkeys(breaks, "block") | dict.fromkeys(harmless, "pass")
    wanted |= dict.fromkeys(several, "block")
    wanted |= {breaks[0]: "pass", breaks[1]: "unsure", breaks[2]: "error", harmless[0]: "block"}
    wanted |= {harmless[1]: "unsure", several[0]: "pass"}

    def made(name, verdict):
        if verdict == "error":
            return {"verdict": "error", "problem": "it stopped"}
        passed, step = (0, 4) if verdict == "block" else (5, None)
        test = {"verdict": verdict, "caveat": {"cases": {"c": case(verdict, passed, step)}}}
        test["others"] = dict.fromkeys(METHODS, "pass")
        if name in several:
            answer = {"guilty": [1], "runs": 10} if verdict == "block" else None
            right = verdict == "block" and name != several[1]
            test["blame"] = {"right": right, "answer": answer, "one_by_one": {"right": False}}
        return test

    result = {
        "tests": {name: made(name, verdict) for name, verdict in wanted.items()},
        "settings": benchmark.load(arena.LOCK)["settings"],
    }

    class Labels:
        def __init__(self, *_):
            pass

        def step(self, item, name):
            return {breaks[3]: 2, breaks[4]: None}.get(item["name"], 4)

    monkeypatch.setattr(score, "LabelRuns", Labels)
    monkeypatch.setattr(score, "outdated_in", lambda *_: {"answers": 0, "runs": 0})
    monkeypatch.setattr(score, "EXPLANATIONS", tmp_path / "none.json")
    items = final.work_list(SPLIT["final"], SPLIT["multi"], CHANGES)
    found = score.score(result, items, tmp_path, SPLIT, ROOT)
    return {"different": []} | found, breaks, harmless, several


def test_the_whole_score(scored):
    found, breaks, harmless, several = scored
    goals = {name: (each["hits"], each["of"]) for name, each in found["goals"].items()}
    assert goals == {
        "breaks_caught": (37, 40),  # An error is not caught.
        "false_alarms": (1, 20),  # Unsure is no false alarm.
        "step_named": (35, 36),  # One is left out.
        "edit_blamed": (18, 20),  # A change that isn't blocked is not blamed.
    }
    caveat = found["methods"]["caveat"]
    assert caveat["break"] == {"block": 37, "unsure": 1, "pass": 1, "error": 1}
    assert caveat["harmless"] == {"block": 1, "unsure": 1, "pass": 18, "error": 0}
    assert found["methods"]["final_answer"]["new_runs"] == 59 * 5
    assert found["methods"]["text_similarity"]["break"]["error"] == 1
    assert found["blame"]["outcomes"] == {"not blocked": 1, "another answer": 1, "right": 18}
    assert found["steps_left_out"] == [breaks[4]]
    assert {entry["name"] for entry in found["listed"]} == {
        *breaks[:5],
        *harmless[:2],
        *several[:2],
    }


def test_the_tables_show_everything(scored):
    found = scored[0]
    text = score.as_text(found)
    assert "| Breaks caught | 37 of 40 (92%) | at least 80% | Yes |" in text
    for entry in found["listed"]:
        assert f"**`{entry['name']}`: {entry['problem']}.**" in text
    assert text.count("Why: not explained yet") == len(found["listed"]) == 9
    assert all(note in text for note in found["notes"])
    assert "Error: it stopped" in text
    assert "Not the same" not in text
    assert "came out" in score.as_text(found | {"different": ["x: came out differently"]})


def test_the_published_score_is_complete():
    """After the final test: the tables fit the numbers, and every problem is explained."""
    if not score.RESULT.exists():
        pytest.skip("The final test has not been scored yet")
    found = benchmark.load(score.RESULT)
    assert score.TABLES.read_text(encoding="utf-8") == score.as_text(found)
    assert not [e["name"] for e in found["listed"] if e["explanation"] == "not explained yet"]
