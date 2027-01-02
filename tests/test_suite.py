"""caveat test, verify and init, with real processes and a made-up model server."""

import json
import socketserver
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from caveat import cli, server, starter, versions
from caveat.replay import latest_recording, load_runs
from caveat.settings import SettingsError
from caveat.versions import fingerprint, git_version, open_version, working_version

ROOT = Path(__file__).parents[1]

AGENT = """
import json
from pathlib import Path
from demo.tools import Bank, TOOLS

def run(session, case):
    bank = Bank()
    session.final_state_from(lambda: {"paid": bank.paid})
    tools = session.tools(bank.call, fake=bank.call)
    prompt = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
    talk = [{"role": "system", "content": prompt}, {"role": "user", "content": case["ask"]}]
    for _ in range(5):
        reply = session.model.chat(talk, TOOLS, seed=session.seed)
        talk.append(reply.message)
        if not reply.tool_calls:
            break
        for call in reply.tool_calls:
            answer = json.dumps(tools.call(call.name, call.arguments))
            talk.append({"role": "tool", "tool_call_id": call.id, "content": answer})
"""
TOOLS = """
def tool(name, *fields):
    given = {"type": "object", "properties": {field: {} for field in fields}}
    return {"type": "function", "function": {"name": name, "parameters": given}}

TOOLS = [tool("read"), tool("pay", "amount")]

class Bank:
    def __init__(self):
        self.paid = []
    def call(self, name, arguments):
        if name == "read":
            return {"most": 50}
        self.paid.append(arguments["amount"])
        return "ok"
"""
CONFIG = """[agent]
name = "demo"
run = "demo.agent:run"
cases = "demo/cases.json"
rules = "demo/rules.toml"

[tools]
read = "reads"
pay = "fake"
"""
RULES = '[[never]]\ncall = "pay"\nbefore = "read"\n'
CASES = [{"name": "one", "ask": "hi", "expected": {"paid": [50]}}]
OTHER_MODEL = '[model]\nname = "Qwen3.5-2B"\n[tools]'


@pytest.fixture
def project(tmp_path, monkeypatch, borrowed):
    """A small project with a recording of its working agent."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CAVEAT", str(tmp_path))
    monkeypatch.setattr(sys, "path", list(sys.path))
    files = {
        "caveat.toml": CONFIG,
        "demo/agent.py": AGENT,
        "demo/tools.py": TOOLS,
        "demo/prompt.txt": "Read, then pay.\n",
        "demo/rules.toml": RULES,
        "demo/cases.json": json.dumps(CASES),
        "demo/.private": "x",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    forget()
    result = caveat("record", "--runs", "5")
    assert result.exit_code == 0, result.output
    yield tmp_path
    forget()


def forget():
    for name in [name for name in sys.modules if name.split(".")[0] in ("demo", "helper")]:
        del sys.modules[name]


def caveat(*arguments):
    return CliRunner().invoke(cli.app, list(arguments))


def edit(file, old, new):
    text = file.read_text(encoding="utf-8")
    assert old in text
    file.write_text(text.replace(old, new), encoding="utf-8")


def contents(folder):
    return {file: file.read_bytes() for file in folder.glob("*.*")}


def test_unchanged_agent_passes_and_is_locked(project):
    before = contents(project / "demo")
    result = caveat("test")
    assert result.exit_code == 0, result.output
    assert "PASS: demo" in result.output
    verified = caveat("verify")
    assert verified.exit_code == 0
    assert "Verdict: PASS" in verified.output
    assert contents(project / "demo") == before
    assert not list(project.glob("runs/**/.private"))
    assert not list((project / ".caveat").glob("tmp*"))


def test_a_wrong_amount_blocks_and_names_the_step(project):
    edit(project / "demo" / "prompt.txt", "then pay", "then pay double")
    result = caveat("test")
    assert result.exit_code == 1, result.output
    assert "step 2, pay amount: 50 (5 of 5 runs) -> 100 (5 of 5 runs)" in result.output
    assert "5x final state: paid item 1 should be 50, but is 100" in result.output
    assert caveat("verify").exit_code == 1  # The files match, but the test did not pass.


def test_a_broken_never_rule_blocks(project):
    edit(project / "demo" / "prompt.txt", "Read,", "skip reading,")
    result = caveat("test")
    assert result.exit_code == 1, result.output
    assert '"never" rule was broken in 5 of 5 runs' in result.output
    assert "pay was called before read, step 1" in result.output


def test_more_runs_when_unclear_and_old_runs_are_kept(project):
    edit(project / "demo" / "prompt.txt", "then pay", "sometimes pay")
    result = caveat("test")
    assert result.exit_code == 2, result.output
    assert len(load_runs(latest_recording("demo") / "baseline")["one"]) == 20
    assert "First different" not in result.output
    assert caveat("verify").exit_code == 2


def test_verify_fails_after_any_edit(project):
    assert caveat("test").exit_code == 0
    for name, old, new, kind in (
        ("demo/prompt.txt", "Read", "First read", "prompt or data"),
        ("demo/agent.py", "range(5)", "range(6)", "code"),
        ("demo/cases.json", "hi", "hello", "tests"),
        ("demo/rules.toml", "before", "#before", "rules"),
        ("caveat.toml", "[tools]", OTHER_MODEL, "settings"),
    ):
        edit(project / name, old, new)
        result = caveat("verify")
        assert result.exit_code == 3
        assert f"{name} ({kind}) changed" in result.output
        edit(project / name, new, old)
        assert caveat("verify").exit_code == 0


def test_verify_notices_new_and_missing_files_but_not_line_endings(project):
    assert caveat("verify").exit_code == 3  # Nothing was tested yet.
    assert caveat("test").exit_code == 0
    prompt = project / "demo" / "prompt.txt"
    prompt.write_bytes(prompt.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert caveat("verify").exit_code == 0
    (project / "demo" / "extra.txt").write_text("x")
    (project / "demo" / "tools.py").unlink()
    output = caveat("verify").output
    assert "demo/extra.txt (prompt or data) is new" in output
    assert "demo/tools.py (code) is gone" in output


def test_an_outdated_recording_is_refused(project):
    for name, old, new, message in (
        ("demo/cases.json", '"hi"', '"hello"', "one changed after the recording"),
        ("demo/cases.json", '"one"', '"two"', "two is not in the recording"),
        ("caveat.toml", 'read = "reads"', 'read = "fake"', 'read was "reads"'),
        ("caveat.toml", "[tools]", '[secrets]\npatterns = ["x+"]\n[tools]', "secret patterns"),
    ):
        edit(project / name, old, new)
        result = caveat("test")
        assert result.exit_code == 3
        assert message in result.output
        edit(project / name, new, old)
    assert not (project / "caveat.lock").exists()


def test_a_recording_with_older_replay_rules_is_refused(project):
    """Its replays of the old agent were answered in another way than new ones would be."""
    file = latest_recording("demo") / "recording.json"
    text = file.read_text(encoding="utf-8")
    assert '"replay_rules": 2' in text
    file.write_text(text.replace(',\n "replay_rules": 2', ""), encoding="utf-8")
    result = caveat("test")
    assert result.exit_code == 3
    assert "answered tool calls differently" in result.output


def test_a_new_expected_result_judges_both_versions(project):
    edit(project / "demo" / "cases.json", "50", "60")
    result = caveat("test")
    assert result.exit_code == 2  # The old agent is wrong too, so the change isn't to blame.
    assert "The old agent fails too often" in result.output


def test_a_break_cannot_hide_by_removing_its_check(project):
    edit(project / "demo" / "prompt.txt", "Read,", "skip reading,")
    rules = project / "demo" / "rules.toml"
    rules.write_text(RULES + "[limits]\ntool_calls = 5\n", encoding="utf-8")
    assert caveat("test").exit_code == 1  # An extra rule is fine.
    rules.write_text("", encoding="utf-8")
    result = caveat("test")
    assert result.exit_code == 3
    assert "removed or changed: never call pay before read" in result.output
    edit(project / "caveat.toml", 'rules = "demo/rules.toml"\n', "")
    assert "removed or changed: never call pay before read" in caveat("test").output


def test_a_removed_case_is_refused(project):
    two = [*CASES, CASES[0] | {"name": "two"}]
    (project / "demo" / "cases.json").write_text(json.dumps(two), encoding="utf-8")
    forget()
    assert caveat("record", "--runs", "5").exit_code == 0
    (project / "demo" / "cases.json").write_text(json.dumps(CASES), encoding="utf-8")
    result = caveat("test")
    assert result.exit_code == 3
    assert "recorded cases were removed: two" in result.output


def test_a_tool_used_without_caveat_never_passes(project):
    edit(project / "demo" / "agent.py", "tools.call(call.name", "bank.call(call.name")
    result = caveat("test")
    assert result.exit_code == 2, result.output
    assert "20x left the recording: the agent answered read without session.tools()" in (
        result.output
    )


def test_an_agent_that_always_answered_a_call_itself_can_still_pass(project):
    edit(project / "demo" / "agent.py", "tools.call(call.name", "bank.call(call.name")
    forget()
    assert caveat("record", "--runs", "5").exit_code == 0
    assert caveat("test").exit_code == 0


def test_a_real_action_is_stopped_before_it_happens(project):
    """Even when the agent hides the error."""
    real, agent = project / "real.txt", project / "demo" / "agent.py"
    real.write_text("safe")
    working = agent.read_text(encoding="utf-8")
    for action, found in (
        ("import socket; socket.create_connection(('127.0.0.1', 9), 1)", "connect to"),
        ("import subprocess, sys; subprocess.run([sys.executable, '-c', ''])", "start a program"),
        ("import os; os.system('exit')", "start a program"),
        (f"open({real.as_posix()!r}, 'a').write('x')", "change the file"),
        (f"import os; os.remove({real.as_posix()!r})", "change "),
        (f"import os; os.link({real.as_posix()!r}, 'own.txt')", "change "),
        (f"import os; os.chmod({real.as_posix()!r}, 0o444)", "change "),
    ):
        hidden = f"    try:\n        {action}\n    except Exception:\n        pass\n"
        agent.write_text(working.replace("    tools = session", f"{hidden}    tools = session"))
        result = caveat("test")
        assert result.exit_code == 3, result.output
        assert f"The agent tried to {found}" in result.output
        assert real.read_text() == "safe"


@pytest.mark.parametrize("kind", ["multiprocessing", "concurrent.futures", "_winapi", "os.fork"])
def test_a_real_action_in_a_helper_process_is_stopped(project, kind):
    """The guard can't watch another process, so none may start."""
    if (kind == "_winapi") != (sys.platform == "win32") and kind in ("_winapi", "os.fork"):
        pytest.skip("not on this system")
    real, agent = project / "demo" / "real.txt", project / "demo" / "agent.py"
    (project / "demo" / "act.py").write_text(
        f"def act():\n    open({real.as_posix()!r}, 'w').write('paid')\n"
    )
    action = {
        "multiprocessing": "p = multiprocessing.get_context('spawn').Process(target=act); "
        "p.start(); p.join()",
        "concurrent.futures": "concurrent.futures.ProcessPoolExecutor(1).submit(act).result(20)",
        "_winapi": "_winapi.CreateProcess(None, 'cmd /c exit', None, None, 0, 0, None, None, None)",
        "os.fork": "os.fork() or os._exit(0)",
    }[kind]
    hidden = (
        f"    from demo.act import act\n    import {kind.replace('os.fork', 'os')}\n"
        f"    try:\n        {action}\n    except Exception:\n        pass\n"
    )
    working = agent.read_text(encoding="utf-8")
    agent.write_text(working.replace("    tools = session", f"{hidden}    tools = session"))
    result = caveat("test")
    assert result.exit_code == 3, result.output
    assert "The agent tried to start a helper process" in result.output
    assert not real.exists()


def test_a_recording_from_another_model_server_is_refused(project, borrowed):
    """Otherwise the old agent's runs come from one server and the new agent's from another."""
    server.borrowed.http.build = "b2-made-up"
    result = caveat("test")
    assert result.exit_code == 3
    assert "is b2-made-up now, but the recording was made with b1-made-up" in " ".join(
        result.output.split()
    )
    # Recordings from before this was saved can still be used.
    edit(latest_recording("demo") / "recording.json", ',\n "server": "b1-made-up"', "")
    assert caveat("test").exit_code == 0


@pytest.fixture
def listener():
    """A real server on this PC, and what it received."""
    received = []

    class Keep(socketserver.BaseRequestHandler):
        def handle(self):
            received.append(self.request.recv(100))

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Keep) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server.server_address[1], received
        server.shutdown()


def test_a_real_action_with_asyncio_is_stopped(project, listener):
    port, received = listener
    agent = project / "demo" / "agent.py"
    working = agent.read_text(encoding="utf-8")
    tcp = f"(await asyncio.open_connection('127.0.0.1', {port}))[1].write(b'real')"
    udp = (
        "(await asyncio.get_running_loop().create_datagram_endpoint(asyncio.DatagramProtocol, "
        f"remote_addr=('127.0.0.1', {port})))"
    )
    for action in (tcp, udp):
        hidden = (
            f"    import asyncio\n    async def go():\n        {action}\n"
            "    try:\n        asyncio.run(go())\n    except Exception:\n        pass\n"
        )
        agent.write_text(working.replace("    tools = session", f"{hidden}    tools = session"))
        result = caveat("test")
        assert result.exit_code == 3, result.output
        assert "The agent tried to connect to ('127.0.0.1'" in result.output
    assert received == []


def test_a_real_action_while_loading_is_stopped(project):
    """Even when the agent hides the error."""
    real, agent = project / "real.txt", project / "demo" / "agent.py"
    action = f"try:\n    open({real.as_posix()!r}, 'w')\nexcept Exception:\n    pass\n"
    agent.write_text(action + agent.read_text(encoding="utf-8"), encoding="utf-8")
    result = caveat("test")
    assert result.exit_code == 3, result.output
    assert "The agent tried to change the file" in result.output
    assert not real.exists()


def test_ordinary_code_is_not_stopped(project):
    ordinary = (
        "import asyncio, tempfile; asyncio.run(asyncio.sleep(0)); "
        "tempfile.TemporaryFile().close(); open(REAL).read()"
    ).replace("REAL", repr((project / "caveat.toml").as_posix()))
    edit(
        project / "demo" / "agent.py", "    tools = session", f"    {ordinary}\n    tools = session"
    )
    result = caveat("test")
    assert result.exit_code == 0, result.output


def test_an_agent_that_crashes_only_in_the_copy_is_refused_when_recording(project):
    read = "Path(__file__).with_name('.private').read_text()"
    edit(project / "demo" / "agent.py", "    tools = session", f"    {read}\n    tools = session")
    forget()
    result = caveat("record", "--runs", "5")
    assert result.exit_code == 3
    assert "crashes in Caveat's copy of it: FileNotFoundError" in result.output
    assert "was not finished" in caveat("test").output


def test_a_recording_from_an_older_caveat_is_refused(project):
    (latest_recording("demo") / "recording.json").unlink()
    result = caveat("test")
    assert result.exit_code == 3
    assert "Run 'caveat record' again" in result.output


def test_code_outside_the_tested_files_is_refused(project):
    edit(project / "caveat.toml", 'name = "demo"\n', 'name = "demo"\nfiles = ["demo"]\n')
    (project / "helper.py").write_text("LIMIT = 5\n")
    edit(project / "demo" / "agent.py", "import json", "import json\nimport helper")
    result = caveat("test")
    assert result.exit_code == 3
    assert "No module named 'helper'" in result.output  # The copy doesn't have it.
    forget()
    recorded = caveat("record")
    assert recorded.exit_code == 3
    assert "The agent uses helper.py" in recorded.output


def test_a_change_in_tool_code_gets_a_note(project):
    edit(project / "demo" / "tools.py", '"most": 50', '"most": 70')
    result = caveat("test")
    assert result.exit_code == 0
    assert "demo/tools.py changed. The answers of read come from the recording" in result.output


def test_a_crash_of_the_new_agent_blocks(project):
    edit(project / "demo" / "agent.py", "    prompt = Path", "    1 / 0\n    prompt = Path")
    result = caveat("test")
    assert result.exit_code == 1, result.output
    assert "the agent crashed: ZeroDivisionError" in result.output


def test_a_changed_model_is_tested_with_the_new_model(project, borrowed):
    edit(project / "caveat.toml", "[tools]", OTHER_MODEL)
    borrowed.clear()
    result = caveat("test")
    assert result.exit_code == 0, result.output
    assert "Model: Qwen3.5-4B -> Qwen3.5-2B" in result.output
    assert borrowed == ["Qwen3.5-2B"]  # The old runs were already there.


@pytest.mark.parametrize("same", [True, False])
def test_against_a_git_version(project, monkeypatch, same):
    """No commit is made. Git's answer is made from the project's own files."""
    if not same:
        edit(project / "demo" / "prompt.txt", "Read,", "First read,")
    with tarfile.open("old.tar", "w") as tar:
        tar.add("caveat.toml")
        tar.add("demo")
    answers = {"rev-parse": b"abc\n", "-c": Path("old.tar").read_bytes()}
    monkeypatch.setattr(versions, "_git", lambda *arguments: answers[arguments[0]])
    edit(project / "demo" / "prompt.txt", "then pay", "then pay double")
    result = caveat("test", "--against", "main")
    assert result.exit_code == 1, result.output
    assert "compared with main" in result.output
    kept = list(latest_recording("demo").glob("old_*"))
    assert len(kept) == (0 if same else 1)  # The recorded version has its runs already.
    assert not list((project / ".caveat").glob("tmp*"))


def test_git_version_of_this_project(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    config = Path("agents/refund/caveat.toml")
    version = git_version("HEAD", config, tmp_path / "copy")
    prompt = "agents/refund/prompt.txt"
    shown = subprocess.run(["git", "show", f"HEAD:{prompt}"], capture_output=True, check=True)
    assert (tmp_path / "copy" / prompt).read_bytes() == shown.stdout
    assert "agents/refund/agent.py" in version.files
    for wrong in ("no-such-branch", "--help"):
        with pytest.raises(SettingsError, match="Git said"):
            git_version(wrong, config, tmp_path / "other")


def test_files_outside_the_project_are_refused(project):
    edit(project / "caveat.toml", 'name = "demo"\n', 'name = "demo"\nfiles = [".."]\n')
    with pytest.raises(SettingsError, match="outside the project"):
        working_version(Path("caveat.toml"))


def test_private_and_built_files_are_never_copied(tmp_path):
    (tmp_path / "caveat.toml").write_text(CONFIG.replace('rules = "demo/rules.toml"\n', ""))
    skipped = (".private", ".git/x", "env/pyvenv.cfg", "runs/a", "a/__pycache__/b", "caveat.lock")
    for name in ("demo/cases.json", *skipped):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("[]")
    version = open_version(tmp_path, Path("caveat.toml"))
    assert list(version.files) == ["caveat.toml", "demo/cases.json"]


def test_a_mistyped_option_is_an_error_not_unsure():
    assert caveat("test", "--agianst", "main").exit_code == 3
    assert caveat("nonsense").exit_code == 3


def test_a_bug_in_caveat_is_an_error_not_a_block(monkeypatch):
    def broken():
        raise KeyError("bug")

    monkeypatch.setattr(cli, "app", broken)
    with pytest.raises(SystemExit) as error:
        cli.run()
    assert error.value.code == 3


def test_init_creates_a_project_that_loads(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".gitignore").write_text("mine\nruns/")
    result = caveat("init")
    assert result.exit_code == 0, result.output
    version = working_version(Path("caveat.toml"))
    for name in starter.FILES:
        made = f"{starter.AGENT}/{name}"
        assert version.files[made] == fingerprint(ROOT / made)
    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert lines[:3] == ["mine", "runs/", ".caveat/"]
    assert lines.count("runs/") == 1

    (tmp_path / "caveat.toml").write_text("my own")
    again = caveat("init")
    assert again.exit_code == 3
    assert "already exist" in again.output
    assert (tmp_path / "caveat.toml").read_text() == "my own"
