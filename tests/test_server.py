import json
import os
import socket
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from caveat import server
from caveat.cli import app
from caveat.model import Model

FAKE = str(Path(__file__).with_name("fake_llama_server.py"))
PYTHON = getattr(sys, "_base_executable", sys.executable)  # Not the .venv launcher on Windows.


@pytest.fixture
def port():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


@pytest.fixture
def root(tmp_path, monkeypatch):
    def fake_command(root, model, port, runs_at_once):
        return [PYTHON, FAKE, str(port)]

    monkeypatch.setattr(server, "server_command", fake_command)
    yield tmp_path
    server.stop(tmp_path)


def test_starts_answers_and_stops(root, port):
    state = server.start(root, port=port)
    assert server.running(root) == state
    assert Model(state.url).chat([{"role": "user", "content": "hi"}], seed=1).text == "hello"
    assert server.stop(root) == state
    assert not server.is_ready(state.url)
    assert server.running(root) is None
    assert server.stop(root) is None


def test_stops_while_the_starter_still_holds_the_process(root, port, monkeypatch):
    """On Linux the ended server then stays listed as a zombie. That still counts as stopped."""
    held, popen = [], server.subprocess.Popen

    def holding_popen(*args, **kwargs):
        held.append(popen(*args, **kwargs))
        return held[-1]

    monkeypatch.setattr(server.subprocess, "Popen", holding_popen)
    state = server.start(root, port=port)
    assert server.stop(root) == state
    assert server.running(root) is None


def test_starting_twice_keeps_the_same_server(root, port):
    first = server.start(root, port=port)
    assert server.start(root, port=port) == first
    with pytest.raises(server.ServerError, match="caveat model stop"):
        server.start(root, server.MODELS[1], port=port)
    assert server.running(root) == first


def test_failed_start_shows_the_log_and_leaves_nothing(root, port, monkeypatch):
    monkeypatch.setattr(server, "server_command", lambda *_: [PYTHON, FAKE])
    with pytest.raises(server.ServerError, match="out of graphics memory"):
        server.start(root, port=port)
    assert server.running(root) is None


def test_slow_start_is_stopped(root, port, monkeypatch):
    monkeypatch.setattr(server, "is_ready", lambda url: False)
    monkeypatch.setattr(server, "START_SECONDS", 1)
    with pytest.raises(server.ServerError, match="not ready after 1 seconds"):
        server.start(root, port=port)
    assert server.running(root) is None
    assert not server._port_in_use(port)


def test_refuses_a_port_someone_else_uses(root):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        with pytest.raises(server.ServerError, match="Another program"):
            server.start(root, port=other.getsockname()[1])


def test_never_stops_a_program_that_is_not_ours(root):
    """The saved process number now belongs to another program: this test itself."""
    state = server.Running(os.getpid(), "llama-server.exe", "m", 1, 1)
    file = server._state_file(root)
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps(state._asdict()), encoding="utf-8")
    assert server.stop(root) is None
    assert not file.exists()


def test_real_command_has_the_fixed_settings(tmp_path):
    with pytest.raises(server.ServerError, match="get_llama.sh"):
        server.server_command(tmp_path, "Qwen3.5-4B", 1, 3)
    program = tmp_path / ".tools" / "llama" / "llama-server.exe"
    program.parent.mkdir(parents=True)
    program.touch()
    with pytest.raises(server.ServerError, match="get_model.sh"):
        server.server_command(tmp_path, "Qwen3.5-4B", 1, 3)
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "Qwen3.5-4B-Q4_K_M.gguf").touch()
    command = server.server_command(tmp_path, "Qwen3.5-4B", 1, 3)
    options = dict(zip(command, command[1:], strict=False))
    assert options["--host"] == "127.0.0.1"
    assert options["--reasoning"] == "off"
    assert options["--ctx-size"] == str(3 * server.CONTEXT_PER_RUN)
    assert "--jinja" in command


def test_commands(root, port, monkeypatch):
    monkeypatch.setenv("CAVEAT", str(root))
    monkeypatch.setattr(server.start, "__defaults__", (*server.start.__defaults__[:2], port))
    run = CliRunner().invoke
    assert "Not running" in run(app, ["model", "status"]).output
    started = run(app, ["model", "start"])
    assert started.exit_code == 0, started.output
    assert "Running: Qwen3.5-4B" in run(app, ["model", "status"]).output
    refused = run(app, ["model", "start", "--small"])
    assert refused.exit_code == 3
    assert "caveat model stop" in refused.output
    assert "Stopped Qwen3.5-4B" in run(app, ["model", "stop"]).output
    assert "was not running" in run(app, ["model", "stop"]).output
