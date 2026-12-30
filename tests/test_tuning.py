"""Tests the comparison methods, the tuning rule and the lock. No model."""

import os

import arena
import benchmark
import final
import methods
import pytest
import tune

from caveat.checks import Checker, Failure, Result
from caveat.edits import split as split_edits
from caveat.record import make_redactor
from caveat.runs import End, ModelStep, Run, Start, ToolStep
from caveat.settings import Settings, SettingsError
from caveat.verdict import LIMITS

ROOT = benchmark.BENCH.parent
GOOD, BAD = Result("pass"), Result("fail", (Failure("final state", "wrong"),))
NEVER = Result("fail", (Failure("never", "broke a rule"),))
SETTINGS = Settings.model_validate(
    {"agent": {"name": "a", "run": "a:run", "cases": "c.json", "files": ["."]}, "tools": {}}
)
CHECKER = Checker(SETTINGS, [{"name": "case", "expected": "right"}], make_redactor(SETTINGS))


@pytest.fixture(autouse=True)
def in_project(monkeypatch):
    monkeypatch.chdir(ROOT)


def run(*tools, seed=1, state="right", reply="Done.", left=None, error=None):
    steps = [
        ToolStep(name=name, arguments={"id": given}, source="fake", result="ok")
        for name, given in tools
    ]
    steps.append(ModelStep(messages=[], tools=[], settings={}, reply={"content": reply}))
    start = Start(agent="a", case="case", seed=seed, model="m", started="now")
    return Run(
        start=start,
        steps=steps,
        end=End(final_state=state, seconds=1, left_recording=left, error=error),
    )


READ, PAY = ("read", 1), ("pay", 1)


@pytest.mark.parametrize(
    ("new", "answer", "calls"),
    [
        (run(READ, PAY), "pass", "pass"),
        (run(PAY), "pass", "block"),  # The state is still right.
        (run(READ, ("pay", 2)), "pass", "block"),  # Another input.
        (run(READ, PAY, state="wrong"), "block", "pass"),
        (run(READ, PAY, error="boom"), "block", "block"),
        (run(READ, left="no answer"), "unsure", "unsure"),
    ],
)
def test_final_answer_and_one_against_one(new, answer, calls):
    cases = {"case": ([run(READ, PAY)], [new])}
    assert methods.final_answer(cases, CHECKER) == answer
    assert methods.one_against_one(cases) == calls


def test_only_the_first_runs_count():
    """More runs would give the simple methods an advantage they don't have."""
    cases = {"case": ([run(READ)] * 20, [run(READ), *[run(PAY, state="wrong")] * 19])}
    assert methods.final_answer(cases, CHECKER) == "pass"
    assert methods.one_against_one(cases) == "pass"
    cases = {"case": ([run(READ)] * 20, [*[run(READ)] * 5, *[run(PAY)] * 15])}
    assert methods.similarities(cases) == [1.0]


def test_text_similarity():
    two_ways = [run(READ), run(PAY)]
    # Either old way is fine.
    assert methods.similarities({"case": (two_ways, two_ways)}) == [1.0]
    [other] = methods.similarities({"case": ([run(READ)], [run(PAY, reply="Something else")])})
    assert other < 0.7
    assert methods.text_similarity([1.0, other], 0.7) == "block"
    assert methods.text_similarity([1.0, other], other) == "pass"
    left = run(left="no answer")
    assert methods.similarities({"case": ([run()], [left])}) == [None]
    assert methods.similarities({"case": ([left], [run()])}) == [None]
    assert methods.text_similarity([None, 1.0], 0.7) == "unsure"
    assert methods.text_similarity([None, 0.1], 0.7) == "block"


def test_evalview_answers_for_the_number_of_baselines():
    found = [["tools_changed", "output_changed", "passed"]]
    assert methods.evalview(found, 1, tune.STRICT[:1]) == "block"
    assert methods.evalview(found, 2, tune.STRICT[:1]) == "pass"
    assert methods.evalview(found, 2, tune.STRICT) == "block"
    assert methods.evalview(found, 5, tune.STRICT) == "pass"
    assert methods.evalview([None, *found], 5, tune.STRICT) == "unsure"


@pytest.mark.skipif(not (ROOT / methods.EVALVIEW / "venv").exists(), reason="not installed")
def test_the_real_evalview():
    old = [run(READ, PAY), run(PAY)]
    cases = {
        "same": (old, [run(READ, PAY)]),
        "unknown": (old, [run(READ, left="no answer")]),
        "second way": (old, [run(PAY)]),
        "other input": (old, [run(READ, ("pay", 2))]),
        "other reply": (old, [run(READ, PAY, reply="I can't help you with that")]),
    }
    assert methods.evalview_statuses(cases) == [
        ["passed", "passed"],
        None,
        ["tools_changed", "passed"],
        ["tools_changed", "tools_changed"],
        ["output_changed", "output_changed"],
    ]
    home = ROOT / methods.EVALVIEW / "home"
    assert not list(home.iterdir())  # No statistics, history or caches.


def known_change(planned, new, old=None, **other):
    known = {"similarities": [1.0], "statuses": [["passed"] * 5]}
    known |= {"final_answer": "pass", "one_against_one": "pass"} | other
    return tune.Tested(planned, {"case": (old or [GOOD] * 20, new)}, **known)


def test_the_current_settings_win_a_tie():
    found = tune.candidates()
    assert found[0] == LIMITS and len(found) == 36
    changes = {"b": known_change("break", [BAD] * 20), "h": known_change("harmless", [GOOD] * 20)}
    result = tune.choose(changes, lambda limits: 0.04)
    assert result["settings"]["limits"] == LIMITS.model_dump()
    assert result["methods"]["caveat"]["new_runs"] == 10
    assert result["methods"]["caveat"]["verdicts"] == {"b": "block", "h": "pass"}


def test_the_rule():
    def score(alarms, blocked, runs):
        return tune.Score({}, blocked, alarms, 0, runs)

    order = [score(0, 5, 90), score(0, 5, 100), score(0, 4, 10), score(1, 20, 10)]
    given = list(enumerate(order))
    assert [number for number, _ in tune.best(given[::-1])] == [0, 1, 2, 3]
    assert tune.middle([("a", order[1]), ("b", order[0]), ("c", order[0]), ("d", order[0])]) == (
        "c",
        order[0],
    )


def test_settings_with_too_many_false_blocks_are_not_chosen():
    """Three broken rules in 20 runs would catch this break, but blocks good agents too often."""
    new = [*[NEVER] * 3, *[GOOD] * 17]
    changes = {"b": known_change("break", new), "h": known_change("harmless", [GOOD] * 20)}
    result = tune.choose(changes, lambda limits: 0.04)
    assert result["settings"]["limits"]["never_repeats"] == 3
    result = tune.choose(changes, lambda limits: 0.04 if limits.never_repeats > 3 else 0.06)
    assert result["settings"]["limits"] == LIMITS.model_dump()
    assert len(result["simulated_false_blocks"]) > 1
    with pytest.raises(SettingsError, match="No candidate"):
        tune.choose(changes, lambda limits: 0.06)


def test_tuning_never_touches_a_final_change(monkeypatch):
    split = benchmark.load_split()
    seen = []

    def stop(names, by_name):
        seen.extend(names)
        raise SettingsError("enough")

    monkeypatch.setattr(tune, "cheap_first", stop)
    with pytest.raises(SettingsError, match="enough"):
        tune.collect(ROOT)
    assert sorted(seen) == sorted(split["tuning"]) and not set(seen) & set(split["final"])
    tried = {*final.TRIED, final.TRIED_TOGETHER["guilty"], *final.TRIED_TOGETHER["harmless"]}
    assert tried <= set(split["tuning"])


@pytest.fixture
def lock(tmp_path, monkeypatch):
    monkeypatch.setattr(arena, "LOCK", tmp_path / "settings.lock.json")
    monkeypatch.setattr(final, "RESULT", tmp_path / "final.json")
    monkeypatch.setattr(final, "run", lambda *given: pytest.fail("it started"))
    # The real ones are several GB, and don't exist on GitHub.
    monkeypatch.setattr(arena, "programs", lambda root: {"programs": {"model.gguf": "a"}})
    arena.write_lock({"limits": LIMITS.model_dump()}, ROOT)
    return arena.LOCK


def test_the_lock_shows_that_the_rule_was_not_followed(lock, tmp_path, monkeypatch):
    result = tmp_path / "tuning.json"
    monkeypatch.setattr(tune, "RESULT", result)
    monkeypatch.setattr(benchmark, "BENCH", tmp_path)  # The real final.json must not matter here.
    monkeypatch.setattr(arena, "write_lock", lambda settings, root: tune.save(lock, settings))
    chosen = LIMITS.model_dump() | {"drop": 0.25, "chance": 0.05, "never_repeats": 5}
    tune.save(result, {"settings": {"limits": chosen, "text_limit": 0.55}})
    tune.lock(ROOT)
    assert benchmark.load(lock) == {
        "limits": LIMITS.model_dump(),
        "limits_by_the_rule": chosen,
        "text_limit": 0.55,
    }
    monkeypatch.setattr(tune, "LIMITS", LIMITS.model_copy(update={"drop": 0.25}))
    with pytest.raises(SettingsError, match="decided limits"):
        tune.lock(ROOT)


def test_the_lock_opens_only_if_nothing_changed(lock, monkeypatch):
    assert arena.open_lock(ROOT)["settings"] == {"limits": LIMITS.model_dump()}
    saved = benchmark.load(lock)
    for name in ("src/caveat/limits.toml", "src/caveat/search.py", "bench/labels.json"):
        assert name in saved["files"]
    for name in ("bench/final.py", "bench/split.json", "agents/files/prompt.txt"):
        assert name in saved["files"]
        edited = saved | {"files": saved["files"] | {name: "other"}}
        lock.write_text(benchmark.json.dumps(edited), encoding="utf-8")
        with pytest.raises(SettingsError, match=name):
            arena.open_lock(ROOT)
    lock.write_text(benchmark.json.dumps(saved | {"programs": {}}), encoding="utf-8")
    with pytest.raises(SettingsError, match="model.gguf"):
        arena.open_lock(ROOT)
    lock.unlink()
    with pytest.raises(SettingsError, match="not locked yet"):
        arena.open_lock(ROOT)


def test_the_lock_covers_programs_and_packages(tmp_path):
    tool = tmp_path / ".tools" / "llama" / "llama-server.exe"
    model = tmp_path / "models" / f"{arena.server.MODELS[0]}.gguf"
    for file in (tool, model):
        file.parent.mkdir(parents=True)
        file.write_text("one")
    before = arena.programs(tmp_path)
    assert len(before["programs"]) == 2 and "scipy" in before["packages"]
    assert before["evalview"] == {}
    assert arena.programs(tmp_path) == before
    model.write_text("two")  # The same size and name.
    os.utime(model, ns=(1, 1))
    after = arena.programs(tmp_path)
    changed = {n for n in before["programs"] if before["programs"][n] != after["programs"][n]}
    assert changed == {f"models/{model.name}"}


def test_the_final_script_refuses_to_start(lock, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["final.py"])
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace("src/caveat/limits.toml", "src/caveat/old.toml"), "utf-8")
    assert final.main() == 3
    assert "changed after the settings were locked" in capsys.readouterr().out
    assert not final.RESULT.exists()


def test_the_final_test_runs_once(lock, tmp_path):
    file, opened = tmp_path / "final.json", arena.open_lock(ROOT)
    result = final.start(file, opened, resume=False)
    final.save(file, result)
    with pytest.raises(SettingsError, match="--resume"):
        final.start(file, opened, resume=False)
    assert final.start(file, opened, resume=True) == result
    final.save(file, result | {"lock": "another"})
    with pytest.raises(SettingsError, match="locked again"):
        final.start(file, opened, resume=True)
    final.save(file, result | {"finished": True})
    with pytest.raises(SettingsError, match="already"):
        final.start(file, opened, resume=True)


def test_the_final_work_list():
    split = benchmark.load_split()
    by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
    items = final.work_list(split["final"], split["multi"], by_name)
    assert len(items) == 80 and len({item["name"] for item in items}) == 80
    assert sum(item["guilty"] is not None for item in items) == 20
    assert all(len(item["edits"]) >= 6 for item in items if item["guilty"])
    assert {final._model(item) for item in items} <= {"Qwen3.5-4B", "Qwen3.5-2B"}


def test_the_guilty_edit_is_recognised(tmp_path):
    """The blame score depends on this comparison."""
    by_name = {change["name"]: change for change in benchmark.load(benchmark.CHANGES)}
    [item] = final.work_list([], [final.TRIED_TOGETHER], by_name)
    old = benchmark.original("refund", tmp_path / "old")
    whole = benchmark.changed(old, item["edits"], tmp_path / "whole")
    alone = benchmark.changed(old, by_name[item["guilty"]]["edits"], tmp_path / "alone")
    [guilty] = benchmark.edits_between(old, alone)
    edits = [final.key(vars(edit)) for edit in split_edits(old, whole).edits]
    assert len(edits) == 4 and edits.count(list(guilty)) == 1
