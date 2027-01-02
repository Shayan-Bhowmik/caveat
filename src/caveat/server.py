"""Starts and stops the local llama.cpp server."""

import csv
import json
import os
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

import httpx

MODELS = ("Qwen3.5-4B", "Qwen3.5-2B")
HOST = "127.0.0.1"
PORT = 8712
CONTEXT_PER_RUN = 8192  # Tokens. Fixed, so every run is compared under the same limit.
RUNS_AT_ONCE = 3
START_SECONDS = 180
STOP_SECONDS = 20


class ServerError(Exception):
    """The message says what happened and what to do next."""


class Running(NamedTuple):
    pid: int
    program: str
    model: str
    port: int
    runs_at_once: int

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"


def find_model(root: Path, name: str) -> Path | None:
    return next(iter(sorted((root / "models").glob(f"*{name}*.gguf"))), None)


def find_server(root: Path) -> Path | None:
    files = (root / ".tools" / "llama").rglob("llama-server*")
    return next((path for path in files if path.stem == "llama-server"), None)


def log_file(root: Path) -> Path:
    return root / ".cache" / "model-server.log"


def _state_file(root: Path) -> Path:
    return root / ".cache" / "model-server.json"


def server_command(root: Path, model: str, port: int, runs_at_once: int) -> list[str]:
    program, model_file = find_server(root), find_model(root, model)
    if program is None:
        raise ServerError("The model server is missing. Run: bash scripts/get_llama.sh")
    if model_file is None:
        raise ServerError(f"{model} is missing. Run: bash scripts/get_model.sh")
    options = {
        "--model": model_file,
        "--alias": model,
        "--host": HOST,
        "--port": port,
        "--parallel": runs_at_once,
        "--ctx-size": CONTEXT_PER_RUN * runs_at_once,  # The server divides this between runs.
        "--gpu-layers": "all",
        "--fit": "off",  # Fail if the card is too full. Don't quietly change the settings.
        "--reasoning": "off",
        "--cache-ram": 0,  # The default can take 8 GB of this PC's 16 GB memory.
    }
    flags = ["--jinja", "--no-kv-unified", "--offline", "--no-ui"]  # --jinja turns on tool calls.
    return [str(program), *(str(part) for pair in options.items() for part in pair), *flags]


def running(root: Path) -> Running | None:
    """The server this project started, if it is still there."""
    try:
        state = Running(**json.loads(_state_file(root).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (ValueError, TypeError) as error:
        raise ServerError(
            f"{_state_file(root)} is damaged. End llama-server in Task Manager if it is running, "
            "then delete that file"
        ) from error
    # Windows reuses process numbers, so check that this one is still our program.
    if _program_name(state.pid) != state.program:
        _state_file(root).unlink(missing_ok=True)
        return None
    return state


def is_ready(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=2, trust_env=False).status_code == 200
    except httpx.TransportError:
        return False


def start(
    root: Path, model: str = MODELS[0], runs_at_once: int = RUNS_AT_ONCE, port: int = PORT
) -> Running:
    current = running(root)
    if current:
        if (current.model, current.runs_at_once, current.port) == (model, runs_at_once, port):
            if is_ready(current.url):
                return current
        raise ServerError(
            f"A server is already running with {current.model} and {current.runs_at_once} runs at "
            "once. Run 'caveat model stop' first"
        )
    if _port_in_use(port):
        raise ServerError(f"Another program is using port {port}. Close it and try again")
    command = server_command(root, model, port, runs_at_once)

    _state_file(root).parent.mkdir(parents=True, exist_ok=True)
    detached = {"start_new_session": True}
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        detached = {"creationflags": flags}
    with log_file(root).open("wb") as log:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **detached
        )
    try:
        state = Running(process.pid, Path(command[0]).name, model, port, runs_at_once)
        _state_file(root).write_text(json.dumps(state._asdict()), encoding="utf-8")
        _wait_until_ready(process, state, root)
    except BaseException:  # Ctrl+C too: never leave a half-started server on the graphics card.
        process.kill()
        process.wait()
        _state_file(root).unlink(missing_ok=True)
        raise
    return state


def _wait_until_ready(process: subprocess.Popen, state: Running, root: Path) -> None:
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            problem = "The model server stopped while starting"
            break
        if is_ready(state.url):
            return
        time.sleep(0.5)
    else:
        problem = f"The model server was not ready after {START_SECONDS} seconds"
    lines = log_file(root).read_text(encoding="utf-8", errors="replace").splitlines()
    raise ServerError(
        f"{problem}. If it ran out of graphics memory, close other apps and try again.\n"
        f"Full log: {log_file(root)}\nLast lines:\n" + "\n".join(lines[-10:])
    )


def stop(root: Path) -> Running | None:
    """Stops our server and waits until it has gone. Returns None if it wasn't running."""
    state = running(root)
    if state is None:
        return None
    os.kill(state.pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_SECONDS
    while _program_name(state.pid) == state.program:
        if time.monotonic() > deadline:
            raise ServerError(
                f"The model server (process {state.pid}) did not stop. End it in Task Manager"
            )
        time.sleep(0.2)
    _state_file(root).unlink(missing_ok=True)
    return state


@contextmanager
def borrowed(root: Path, model: str) -> Iterator[Running]:
    """Uses the model server if it is running. Otherwise starts one and stops it afterwards."""
    was_running = running(root)
    try:
        yield start(root, model)
    finally:
        if not was_running:
            stop(root)


def build(url: str) -> str:
    """The version of the running server. Another one can give other replies to the same seed."""
    try:
        answer = httpx.get(f"{url}/props", timeout=10, trust_env=False)
        return str(answer.raise_for_status().json()["build_info"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise ServerError(
            "The model server doesn't say which version it is. Run 'caveat model stop', then try "
            "again"
        ) from error


def _port_in_use(port: int) -> bool:
    with socket.socket() as test:
        test.settimeout(1)
        return test.connect_ex((HOST, port)) == 0


def _program_name(pid: int) -> str | None:
    if os.name == "nt":
        command = ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]
        output = subprocess.run(command, capture_output=True, text=True, check=True).stdout
        rows = [row for row in csv.reader(output.splitlines()) if len(row) > 1]
        return rows[0][0] if rows else None
    command = ["ps", "-p", str(pid), "-o", "stat=", "-o", "comm="]
    status, _, name = subprocess.run(command, capture_output=True, text=True).stdout.partition(" ")
    # Z is a zombie: it has ended, but stays listed until the program that started it collects it.
    return None if status.startswith("Z") else name.strip() or None
