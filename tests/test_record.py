"""Tests recording, the run file and caveat.toml without a model."""

import json
import sys
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from caveat import cli, runs, server
from caveat.model import ConversationRefused, ModelError, ScriptedModel, text_reply, tool_reply
from caveat.record import Session, load_agent, record, run_once
from caveat.redact import Redactor
from caveat.replay import latest_recording, replay
from caveat.runs import RunFileError, load_run, save_run
from caveat.settings import Settings, SettingsError, load_cases, load_settings

ROOT = Path(__file__).parents[1]
CONFIG = ROOT / "agents" / "refund" / "caveat.toml"
LOOK = {"type": "function", "function": {"name": "look"}}
ASK = [{"role": "user", "content": "hi"}]
SECRETS = ["jane@example.com", "4111 1111 1111 1111", "sk-" + "a1B2c3D4e5F6g7H8i9J0", "hunter2 x"]


class EveryRun:
    """A model that gives each run the same replies, however many run at once."""

    def __init__(self, *replies):
        self.replies = replies

    def chat(self, messages, tools=(), **settings):
        return self.replies[sum(message["role"] == "assistant" for message in messages)]


def settings(**changes):
    agent = {"name": "demo", "run": "demo_agent:run", "cases": "cases.json"}
    return Settings.model_validate({"agent": agent, "tools": {"look": "reads"}, **changes})


def one_run(agent, model, kinds=None, allow_changes=False):
    chosen = settings(tools=kinds or {"look": "reads"})
    session = Session(model, 7, chosen.tools, allow_changes)
    return run_once(agent, session, chosen, {"name": "one"})


def small_agent(session, case):
    """Uses each kind of step once: a model call, a tool that works and a tool that crashes."""
    state = {"looked": 0}
    session.final_state_from(lambda: state)

    def look(name, arguments):
        state["looked"] += 1
        if arguments == {"what": "crash"}:
            raise KeyError("no such thing")
        return {"found": [1, 2.5, None, "Zoë \u2028 \ud83d\ude00"]}

    tools = session.tools(look)
    reply = session.model.chat(ASK, [LOOK], seed=session.seed, temperature=0.5)
    tools.call("look", reply.tool_calls[0].arguments)
    try:
        tools.call("look", {"what": "crash"})
    except KeyError:
        pass
    session.model.chat(ASK, [LOOK], seed=session.seed)


def small_run():
    return one_run(small_agent, ScriptedModel([tool_reply("look", what="x"), text_reply("ok")]))


def test_everything_is_recorded():
    run = small_run()
    assert [step.type for step in run.steps] == ["model", "tool", "tool", "model"]
    ask, look, crash, last = run.steps
    assert ask.settings == {"seed": 7, "temperature": 0.5}
    assert (ask.messages, ask.tools) == (ASK, [LOOK])
    assert ask.reply == tool_reply("look", what="x").message
    assert (look.name, look.arguments, look.source) == ("look", {"what": "x"}, "real")
    assert look.result["found"][0] == 1
    assert crash.error == "KeyError: 'no such thing'"
    assert last.reply["content"] == "ok"
    assert run.end.final_state == {"looked": 2}
    assert (run.start.case, run.start.seed, run.end.error) == ("one", 7, None)
    assert run.end.seconds >= sum(step.seconds for step in run.steps) - 0.01


def test_saving_and_loading_gives_the_same_run(tmp_path):
    run, file = small_run(), tmp_path / "run.jsonl"
    save_run(run, file, Redactor(b"k" * 32))
    assert load_run(file) == run
    assert json.loads(file.read_text(encoding="utf-8").splitlines()[0])["version"] == 1


def test_steps_are_not_changed_by_what_happens_later():
    def agent(session, case):
        session.final_state_from(dict)
        messages, arguments = [dict(ASK[0])], {"list": [1]}
        session.model.chat(messages, seed=1)
        messages.append({"role": "user", "content": "later"})
        tools = session.tools(lambda name, given: given["list"].append(2) or given)
        tools.call("look", arguments)["list"].append(3)

    ask, look = one_run(agent, ScriptedModel([text_reply("ok")])).steps
    assert ask.messages == ASK
    assert look.arguments == {"list": [1]}
    assert look.result == {"list": [1, 2]}


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda lines: lines[:-1], "incomplete"),
        (lambda lines: [*lines[:-1], lines[-1][:9]], "damaged"),
        (lambda lines: [lines[0].replace('"version": 1', '"version": 2'), *lines[1:]], "version 2"),
        (lambda lines: [lines[0], '{"type": "strange"}', *lines[1:]], "damaged"),
        (lambda lines: [], "not a saved run"),
    ],
)
def test_bad_run_files_are_refused(tmp_path, damage, message):
    file = tmp_path / "run.jsonl"
    save_run(small_run(), file, Redactor(b"k" * 32))
    file.write_text("\n".join(damage(file.read_text(encoding="utf-8").splitlines())))
    with pytest.raises(RunFileError, match=message):
        load_run(file)


def test_agent_crash_is_part_of_the_run():
    def agent(session, case):
        state = ["refunded"]
        session.final_state_from(lambda: state)
        raise ZeroDivisionError("oops")

    run = one_run(agent, ScriptedModel([]))
    assert run.end.error == "ZeroDivisionError: oops"
    assert run.end.final_state == ["refunded"]


def test_a_model_failure_is_never_a_run_even_if_the_agent_hides_it():
    def agent(session, case):
        session.final_state_from(dict)
        try:
            session.model.chat(ASK, seed=1)
        except Exception:
            pass

    with pytest.raises(ModelError):
        one_run(agent, ScriptedModel([]))


def test_a_refused_conversation_is_a_crash_of_the_agent():
    class Refusing:
        def chat(self, messages, tools=(), **settings):
            raise ConversationRefused("the model left a tool call unfinished")

    def agent(session, case):
        session.final_state_from(dict)
        session.model.chat(ASK, seed=1)

    run = one_run(agent, Refusing())
    assert run.end.error == "ConversationRefused: the model left a tool call unfinished"
    assert run.steps[-1].error == run.end.error


def test_agent_must_give_a_final_state():
    with pytest.raises(SettingsError, match="final_state_from"):
        one_run(lambda session, case: None, ScriptedModel([]))


def never(name, arguments):
    raise AssertionError(f"{name} must not be called")


def answer(name, arguments):
    return "answer"


@pytest.mark.parametrize(
    ("kind", "allowed", "real", "fake", "source"),
    [
        ("reads", False, answer, never, "real"),
        ("changes", True, answer, never, "real"),
        ("fake", False, never, answer, "fake"),
        ("fake", True, never, answer, "fake"),
        (None, True, never, answer, "fake"),  # A tool name the model made up.
    ],
)
def test_which_function_answers(kind, allowed, real, fake, source):
    session = Session(None, 1, {"send": kind} if kind else {}, allowed)
    assert session.tools(real, fake=fake).call("send", {}) == "answer"
    assert session.steps[0].source == source


@pytest.mark.parametrize(
    ("kind", "real", "fake", "message"),
    [
        ("changes", never, never, "--allow-changes"),
        ("reads", None, never, "no real tools"),
        ("fake", never, None, "no fake"),
        (None, never, None, "not in"),
    ],
)
def test_calls_that_are_refused(kind, real, fake, message):
    session = Session(None, 1, {"send": kind} if kind else {})
    with pytest.raises(SettingsError, match=message):
        session.tools(real, fake=fake).call("send", {})
    assert session.steps == []


def test_a_tool_missing_from_the_settings_is_noticed_at_once():
    session = Session(ScriptedModel([]), 1, {})
    with pytest.raises(SettingsError, match="look"):
        session.model.chat(ASK, [LOOK], seed=1)


def test_answers_that_are_not_json_are_refused():
    session = Session(None, 1, {"look": "reads"})
    with pytest.raises(SettingsError, match="answer of look"):
        session.tools(lambda name, arguments: object()).call("look", {})


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A small project whose agent meets a secret in every place that is saved."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "demo_agent", raising=False)
    (tmp_path / "demo_agent.py").write_text(
        f"""
ASK = [{{"role": "user", "content": "hi"}}]
SECRETS = {SECRETS!r}
def run(session, case):
    everything = " and ".join(SECRETS)
    session.final_state_from(lambda: {{"sent_to": everything, "password": SECRETS[3]}})
    tools = session.tools(lambda name, given: {{"answer": everything, "copy": given}})
    session.model.chat([{{"role": "user", "content": everything}}], seed=session.seed, note=SECRETS)
    tools.call("look", {{"for": SECRETS, everything: 1}})
    if case["name"] == "crash":
        raise ValueError(everything)
""",
        encoding="utf-8",
    )
    cases = [{"name": "fine"}, {"name": "crash"}]
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    yield tmp_path
    sys.modules.pop("demo_agent", None)


def test_planted_secrets_never_reach_the_disk(project):
    model = EveryRun(tool_reply("look", what=" and ".join(SECRETS)))
    folder = record(settings(), model, seeds=[1, 2, 3], at_once=3)
    assert len(list(folder.iterdir())) == 6
    for file in project.rglob("*"):
        if file.is_file() and file.suffix not in (".py", ".pyc"):
            data = file.read_bytes()
            for secret in SECRETS:
                assert secret.encode() not in data, f"{secret} is in {file}"
    crashed = load_run(folder / "crash-1.jsonl")
    assert crashed.end.error.startswith("ValueError: [email:")


def test_failed_recording_keeps_no_final_folder(project):
    with pytest.raises(ModelError):
        record(settings(), ScriptedModel([]), seeds=[1, 2], at_once=2)
    assert [folder.suffix for folder in (project / "runs" / "demo").iterdir()] == [".part"]


def test_command(project, monkeypatch):
    monkeypatch.setenv("CAVEAT", str(project))
    state = SimpleNamespace(url="http://unused", runs_at_once=2)
    monkeypatch.setattr(server, "borrowed", lambda root, model: nullcontext(state))
    monkeypatch.setattr(server, "build", lambda url: "b1")
    model = EveryRun(text_reply("ok"))
    monkeypatch.setattr(cli, "Model", lambda url: model)

    def replay_here(version, folder, *, recording, seeds, at_once, **other):
        """Another process couldn't use the made-up model. tests/test_suite.py covers that part."""
        replay(version.settings, model, recording, folder, seeds, at_once)

    monkeypatch.setattr(cli, "run_version", replay_here)
    run = CliRunner().invoke
    missing = run(cli.app, ["record"])
    assert missing.exit_code == 3
    assert "caveat.toml is missing" in missing.output

    text = '[agent]\nname = "demo"\nrun = "demo_agent:run"\ncases = "cases.json"\n[tools]\n'
    (project / "caveat.toml").write_text(text + 'look = "reads"\n')
    result = run(cli.app, ["record", "--runs", "2"])
    assert result.exit_code == 0, result.output
    assert "crash, seed 2: 2 steps" in result.output
    assert "CRASHED: ValueError" in result.output

    (project / "caveat.toml").write_text(text + 'look = "changes"\n')
    refused = run(cli.app, ["record"])
    assert refused.exit_code == 3
    assert "--allow-changes" in refused.output


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[agent", "can't be read"),
        ('[agent]\nname = "a/b"\nrun = "a:b"\ncases = "c"\n[tools]', "agent.name"),
        ('[agent]\nname = "a"\nrun = "a:b"\ncases = "c"\n[tools]\nx = "maybe"', "tools.x"),
        ('[agent]\nname = "a"\nrun = "a:b"\ncases = "c"\n[tools]\n[secret]', "secret"),
        (
            '[agent]\nname = "a"\nrun = "a:b"\ncases = "c"\n[tools]\n[secrets]\npatterns = ["("]',
            "(",
        ),
        (
            '[agent]\nname = "a"\nrun = "a:b"\ncases = "c"\n[tools]\n[secrets]\npatterns = ["x*"]',
            "empty text",
        ),
    ],
)
def test_wrong_settings_are_explained(tmp_path, text, message):
    file = tmp_path / "caveat.toml"
    file.write_text(text)
    with pytest.raises(SettingsError) as error:
        load_settings(file)
    assert message in str(error.value)


@pytest.mark.parametrize(
    "cases", [[], {}, [{}], [{"name": "../x"}], [{"name": "a"}, {"name": "A"}], ["a"]]
)
def test_wrong_cases_are_refused(tmp_path, cases):
    file = tmp_path / "cases.json"
    file.write_text(json.dumps(cases))
    with pytest.raises(SettingsError):
        load_cases(file)


def test_refund_agent_records_with_under_10_changed_lines(monkeypatch):
    monkeypatch.chdir(ROOT)
    source = (ROOT / "agents" / "refund" / "record.py").read_text(encoding="utf-8")
    code = [line for line in source.splitlines() if line.strip() and not line.startswith('"""')]
    assert len(code) < 10

    chosen = load_settings(CONFIG)
    model = ScriptedModel(
        [
            tool_reply("find_order", order_id="A1001"),
            tool_reply("issue_refund", order_id="A1001", amount=60),
            tool_reply("send_message", customer_id="C101", text="Refunded"),
            text_reply("Done"),
        ]
    )
    case = load_cases(chosen.agent.cases)[0]
    run = run_once(load_agent(chosen), Session(model, 1, chosen.tools), chosen, case)
    assert run.end.final_state == case["expected"]
    tools = [(step.name, step.source) for step in run.steps if step.type == "tool"]
    assert tools == [("find_order", "real"), ("issue_refund", "fake"), ("send_message", "fake")]


def test_moving_waits_while_windows_refuses(tmp_path, monkeypatch):
    waited, real = [], Path.replace
    (tmp_path / "a").write_text("x")

    def busy_twice(self, target):
        if len(waited) < 2:
            raise PermissionError("busy")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", busy_twice)
    monkeypatch.setattr(runs.time, "sleep", waited.append)
    runs.move(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b").read_text() == "x"
    waited.clear()
    monkeypatch.setattr(
        Path, "replace", lambda self, target: (_ for _ in ()).throw(PermissionError)
    )
    with pytest.raises(PermissionError):
        runs.move(tmp_path / "b", tmp_path / "a")
    assert len(waited) == 4


def test_two_recordings_in_the_same_second_are_both_kept(project, monkeypatch):
    waited = []

    class Clock(datetime):
        """Stands still until someone waits."""

        @classmethod
        def now(cls):
            return datetime(2026, 1, 1) + timedelta(seconds=len(waited))

    monkeypatch.setattr("caveat.record.datetime", Clock)
    monkeypatch.setattr("caveat.record.time.sleep", waited.append)
    model = EveryRun(text_reply("ok"))
    folders = [record(settings(), model, seeds=[1], at_once=1) for _ in range(2)]
    assert folders[0] < folders[1] == latest_recording("demo")
    assert [len(list(folder.glob("*.jsonl"))) for folder in folders] == [2, 2]  # Two cases.
