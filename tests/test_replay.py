"""Tests replay without a model. Real tools are functions that fail the test when called."""

import json

import pytest

from caveat.model import ScriptedModel, text_reply
from caveat.record import Session, run_once
from caveat.redact import Redactor
from caveat.replay import (
    ReplaySession,
    canonical,
    latest_recording,
    load_runs,
    replay,
    score,
)
from caveat.runs import load_run, save_run
from caveat.settings import Settings, SettingsError

KINDS = {"look": "reads", "pay": "fake", "send": "changes"}
SETTINGS = Settings.model_validate(
    {"agent": {"name": "demo", "run": "demo:run", "cases": "cases.json"}, "tools": KINDS}
)
REDACTOR = Redactor(b"k" * 32)
ASK = [{"role": "user", "content": "hi"}]


class TooBusy(Exception):
    """An agent's own kind of error."""

    def __init__(self, wait):
        super().__init__(wait)
        self.wait = wait


def never(name, arguments):
    raise AssertionError(f"The real {name} was called")


def through_disk(run, tmp_path):
    """As replay sees it: cleaned, saved and loaded."""
    file = tmp_path / f"{run.start.case}-{run.start.seed}.jsonl"
    save_run(run, file, REDACTOR)
    return load_run(file)


@pytest.fixture
def recorded(tmp_path):
    """recorded(seed, [("look", inputs, answer), ...]) makes a saved run with these calls."""

    def make(seed, calls):
        answers = [answer for _, _, answer in calls]

        def tool(name, arguments):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        def agent(session, case):
            session.final_state_from(dict)
            tools = session.tools(tool, fake=tool)
            for name, arguments, _ in calls:
                try:
                    tools.call(name, arguments)
                except Exception:
                    pass

        session = Session(None, seed, KINDS, allow_changes=True)
        return through_disk(run_once(agent, session, SETTINGS, {"name": "one"}), tmp_path)

    return make


def replayed(runs, agent, fake=None, seed=1, model=None):
    """Runs agent(call) against these recorded runs. Real tools must never be called."""

    def whole(session, case):
        session.final_state_from(dict)
        tools = session.tools(never, fake=fake)
        agent(tools.call)

    session = ReplaySession(model, seed, KINDS, runs, REDACTOR)
    return run_once(whole, session, SETTINGS, {"name": "one"})


def answers(runs, *calls, fake=None, seed=1):
    got = []
    run = replayed(runs, lambda call: got.extend(call(*one) for one in calls), fake, seed)
    return got, run


def test_same_call_gets_the_recorded_answer(recorded):
    got, run = answers([recorded(1, [("look", {"id": "A"}, {"price": 5})])], ("look", {"id": "A"}))
    assert got == [{"price": 5}]
    assert run.steps[0].source == "recording"
    assert run.end.left_recording is None


def test_field_order_and_number_format_do_not_matter(recorded):
    run = recorded(1, [("look", {"a": 60, "b": {"x": 1.5, "y": 2.0}}, "yes")])
    got, _ = answers([run], ("look", {"b": {"y": 2, "x": 1.5}, "a": 60.0}))
    assert got == ["yes"]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ({"id": "A"}, {"id": "a"}),
        ({"id": "1"}, {"id": 1}),
        ({"on": True}, {"on": 1}),
        ({"on": None}, {}),
        ({}, None),
        ({"list": [1, 2]}, {"list": [2, 1]}),
        ({"n": 60}, {"n": 60.5}),
    ],
)
def test_inputs_that_could_mean_something_else_are_different(one, other):
    assert canonical(one) != canonical(other)


def test_different_inputs_leave_the_recording(recorded):
    got, run = answers(
        [recorded(1, [("look", {"id": "A"}, 1)])], ("look", {"id": "B"}), ("look", {"id": "A"})
    )
    assert got == []
    assert (
        run.end.left_recording == 'look({"id": "B"}) is not in the recording, and look has no fake'
    )
    assert run.steps == []


def test_new_tool_leaves_the_recording(recorded):
    _, run = answers([recorded(1, [("look", {}, 1)])], ("brand_new", {}))
    assert "brand_new" in run.end.left_recording


def test_the_fake_answers_a_lookup_only_when_it_was_not_recorded(recorded):
    run = recorded(1, [("look", {"id": "A"}, "recorded")])
    asked = []

    def fake(name, arguments):
        asked.append(arguments)
        return "made up"

    got, played = answers([run], ("look", {"id": "A"}), ("look", {"id": "B"}), fake=fake)
    assert got == ["recorded", "made up"]
    assert asked == [{"id": "B"}]
    assert [step.source for step in played.steps] == ["recording", "fake"]
    assert (score([played]).recorded, score([played]).faked) == (1, 1)


def test_a_fake_that_cannot_answer_a_lookup_leaves_the_recording(recorded):
    """It must not look like a crash of the agent, which would count as a failed run."""

    def fake(name, arguments):
        raise KeyError(name)

    got, played = answers([recorded(1, [])], ("look", {"id": "B"}), fake=fake)
    assert (got, played.steps, played.end.error) == ([], [], None)
    assert "the fake could not answer it: KeyError" in played.end.left_recording


def test_a_made_up_tool_name_goes_to_the_fake(recorded):
    got, run = answers(
        [recorded(1, [])], ("brand_new", {}), fake=lambda name, given: "no such tool"
    )
    assert got == ["no such tool"]
    assert run.steps[0].source == "fake"


def test_repeated_calls_answer_in_the_recorded_order(recorded):
    run = recorded(1, [("look", {}, "first"), ("look", {}, "second")])
    got, _ = answers([run], ("look", {}), ("look", {}), ("look", {}))
    assert got == ["first", "second", "second"]


def test_wrong_order_uses_the_answer_from_the_same_situation(recorded):
    run = recorded(1, [("look", {}, "before"), ("pay", {"n": 5}, "ok"), ("look", {}, "after")])
    got, played = answers([run], ("pay", {"n": 5}), ("look", {}), fake=lambda *_: "ok")
    assert got == ["ok", "after"]
    assert score([played]).out_of_order == 0


def test_an_answer_from_another_situation_is_flagged(recorded):
    run = recorded(1, [("look", {}, "before"), ("pay", {"n": 5}, "ok")])
    got, played = answers([run], ("pay", {"n": 9}), ("look", {}), fake=lambda *_: "ok")
    assert got == ["ok", "before"]
    assert [step.out_of_order for step in played.steps] == [False, True]
    assert "out of order" in str(score([played]))


def test_recorded_error_is_raised_again(recorded):
    run = recorded(1, [("look", {"id": 1}, KeyError("gone")), ("look", {"id": 2}, TooBusy(30))])
    seen = []

    def agent(call):
        try:
            call("look", {"id": 1})
        except KeyError as error:
            seen.append(error.args)
        try:
            call("look", {"id": 2})
        except TooBusy as error:
            seen.append(error.wait)

    played = replayed([run], agent)
    assert seen == [("gone",), 30]
    assert played.steps[0].error == "KeyError: 'gone'"


def test_an_error_that_cannot_be_raised_exactly_stops_the_run(recorded):
    run = recorded(1, [("look", {}, KeyError("gone"))])
    run.steps[0].error_type = "module_that_was_never_loaded.Error"
    _, played = answers([run], ("look", {}))
    assert "can't be raised again" in played.end.left_recording


def test_a_tool_that_changes_something_is_never_really_called(recorded):
    """replayed() gives every session a real tool that fails the test."""
    run = recorded(1, [("send", {"to": "x"}, "sent")])
    got, _ = answers([run], ("send", {"to": "x"}))
    assert got == ["sent"]
    got, played = answers([run], ("send", {"to": "x"}), ("send", {"to": "x"}))
    assert got == ["sent"]  # Only once, as in the recording.
    assert "changes something for real" in played.end.left_recording
    _, played = answers([run], ("send", {"to": "y"}), fake=never)
    assert "changes something for real" in played.end.left_recording


def test_the_agent_cannot_hide_that_it_left(recorded):
    def agent(call):
        for _ in range(3):
            try:
                call("look", {"id": "unknown"})
            except Exception:
                pass
        raise AssertionError("must not get here")

    run = replayed([recorded(1, [])], agent)
    assert run.end.left_recording
    assert run.end.error is None

    def stubborn(call):
        for _ in range(3):
            try:
                call("look", {"id": "unknown"})
            except BaseException:
                pass

    assert replayed([recorded(1, [])], stubborn).end.left_recording


def test_the_same_seed_is_used_first_and_other_runs_fill_gaps(recorded):
    runs = [
        recorded(1, [("look", {}, "one"), ("look", {"rare": 1}, "rare")]),
        recorded(2, [("look", {}, "two")]),
    ]
    got, _ = answers(runs, ("look", {}), ("look", {"rare": 1}), seed=2)
    assert got == ["two", "rare"]


def test_the_fake_always_runs_and_wins_when_the_situation_changed(recorded):
    run = recorded(1, [("pay", {"n": 5}, {"paid": 5, "left": 95})])
    paid = []

    def fake(name, arguments):
        paid.append(arguments["n"])
        return {"paid": arguments["n"], "left": 100 - sum(paid)}

    got, played = answers([run], ("pay", {"n": 5}), fake=fake)
    assert (got, paid, played.steps[0].source) == ([{"paid": 5, "left": 95}], [5], "recording")
    paid.clear()
    got, played = answers([run], ("pay", {"n": 20}), ("pay", {"n": 5}), fake=fake)
    assert got == [{"paid": 20, "left": 80}, {"paid": 5, "left": 75}]
    assert (paid, [step.source for step in played.steps]) == ([20, 5], ["fake", "fake"])


def test_a_tool_marked_fake_without_a_fake_is_a_settings_problem(recorded):
    with pytest.raises(SettingsError, match="there is no fake"):
        answers([recorded(1, [("pay", {}, "ok")])], ("pay", {}))


def test_calls_with_secrets_match_the_cleaned_recording(recorded):
    run = recorded(
        1, [("look", {"mail": "a@example.com"}, "A"), ("look", {"password": "x y"}, "P")]
    )
    assert "a@example.com" not in str(run)
    got, _ = answers([run], ("look", {"mail": "a@example.com"}), ("look", {"password": "x y"}))
    assert got == ["A", "P"]
    _, other = answers([run], ("look", {"mail": "b@example.com"}))
    assert other.end.left_recording


def test_a_password_from_the_conversation_is_recognised(tmp_path):
    """Its name is only in the conversation, not in the tool's inputs."""
    messages = [{"role": "user", "content": "password: Hunter2x"}]

    def agent(session, case):
        session.final_state_from(dict)
        tools = session.tools(lambda name, given: "welcome")
        session.model.chat(messages, seed=1)
        assert tools.call("look", {"text": "Hunter2x"}) == "welcome"

    live = Session(ScriptedModel([text_reply("ok")]), 1, KINDS)
    run = through_disk(run_once(agent, live, SETTINGS, {"name": "one"}), tmp_path)
    assert "Hunter2x" not in str(run)
    again = ReplaySession(ScriptedModel([text_reply("ok")]), 1, KINDS, [run], REDACTOR)
    assert run_once(agent, again, SETTINGS, {"name": "one"}).end.left_recording is None


def test_changing_an_answer_does_not_change_the_recording(recorded):
    run = recorded(1, [("look", {}, {"list": [1]})])
    got = []

    def agent(call):
        call("look", {})["list"].append(2)
        got.append(call("look", {}))

    played = replayed([run], agent)
    assert got == [{"list": [1]}]
    assert played.steps[0].result == {"list": [1]}


def test_every_answer_is_recorded_or_from_the_fake(recorded):
    """Many mixed calls: each answer must be one that the recording or the fake really gave."""
    calls = [("look", {"id": n % 3}, f"recorded {n}") for n in range(6)]
    calls += [("send", {"id": n}, f"recorded {n + 6}") for n in range(3)]
    run = recorded(1, calls)
    known = {answer for _, _, answer in calls}
    for name in ("look", "send", "pay", "made_up"):
        for number in range(5):
            got, played = answers([run], (name, {"id": number}), fake=lambda *_: "from the fake")
            if played.end.left_recording:
                assert got == []
            elif played.steps[0].source == "recording":
                assert got[0] in known
            else:
                assert got == ["from the fake"]
                assert name in ("look", "pay", "made_up")


def test_score(recorded):
    run = recorded(1, [("look", {}, 1)])
    good = replayed([run], lambda call: [call("look", {}), call("pay", {})], lambda *_: "ok")
    left = replayed([run], lambda call: call("look", {"other": 1}))
    result = score([good, left])
    assert (result.runs, result.left, result.recorded, result.faked) == (2, 1, 1, 1)
    assert str(result) == (
        "50% of 2 answers came from the recording and 1 from fakes. 1 of 2 runs left the recording"
    )
    assert str(score([])).startswith("none of 0 answers")


def test_replay_saves_the_runs(tmp_path, monkeypatch, recorded):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "replay_demo.py").write_text(
        "def run(session, case):\n"
        "    session.final_state_from(dict)\n"
        "    session.tools(None).call('look', {})\n"
    )
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([{"name": "one"}]))
    chosen = SETTINGS.model_copy(deep=True)
    chosen.agent.run = "replay_demo:run"
    with pytest.raises(SettingsError, match="caveat record"):
        latest_recording("demo")
    recording = tmp_path / "runs" / "demo" / "2026-01-02_00-00-00"
    for name in ("2026-01-01_00-00-00", "2026-01-03_00-00-00.part", "2026-01-02_00-00-00"):
        (recording.parent / name).mkdir(parents=True)
    assert latest_recording("demo") == recording
    save_run(recorded(1, [("look", {}, 1)]), recording / "one-1.jsonl", REDACTOR)

    folder = replay(chosen, None, recording, recording / "baseline", [1, 2], 2)
    runs = load_runs(folder)["one"]
    assert [(run.start.seed, run.steps[0].source) for run in runs] == [
        (1, "recording"),
        (2, "recording"),
    ]
    assert len(load_runs(recording)["one"]) == 1  # The baseline isn't mistaken for a recording.
    cases.write_text(json.dumps([{"name": "new_case"}]))
    with pytest.raises(SettingsError, match="new_case is not in the recording"):
        replay(chosen, None, recording, recording / "again", [1], 1)
