"""Stops an agent from reaching the outside world during a test, even without session.tools().

It refuses the network, other programs and processes, and changes to files outside the test's own
folders. Python reports these actions before they happen. This catches mistakes. It can't hold back
code that is written to get around it, or a library that does these things without Python.
"""

import os
import socket
import sys
from collections.abc import Callable, Sequence
from functools import wraps
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from caveat.settings import SettingsError

NETWORK = {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg"}
HELPER = "caveat.helper_process"
PROCESSES = {HELPER, "_winapi.CreateProcess", "os.fork", "os.forkpty"}
PROGRAMS = (
    "subprocess.Popen",
    "os.system",
    "os.startfile",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
)
TWO_PATHS = {"os.rename", "os.link", "os.symlink"}
FILES = {"os.remove", "os.mkdir", "os.rmdir", "os.truncate", "os.chmod", "sqlite3.connect"}
FILES |= TWO_PATHS
WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

refused: list[str] = []  # Kept, because the agent may hide the error.


def start(url: str | None, folders: Sequence[Path]) -> None:
    """For the rest of this process, allows only the model server and changes in these folders."""
    model = (urlsplit(url).hostname, urlsplit(url).port) if url else None
    own = [os.path.normcase(os.path.abspath(folder)) for folder in folders]

    def inside(path: Any) -> bool:
        if isinstance(path, int) or path == os.devnull:
            return True
        full = os.path.normcase(os.path.abspath(os.fsdecode(path)))
        return any(full == folder or full.startswith(folder + os.sep) for folder in own)

    def problem(event: str, details: tuple) -> str | None:
        if event in NETWORK:
            address = details[:2] if event == "socket.getaddrinfo" else details[1]
            if isinstance(address, tuple) and address[:2] == model:
                return None
            return None if _is_socketpair() else f"connect to {address}"
        if event.startswith(PROGRAMS):
            return f"start a program: {details[0]}"
        if event in PROCESSES:
            return "start a helper process, where Caveat can't see what it does"
        if event == "open":
            path, mode, flags = details
            writes = flags & WRITES or any(letter in (mode or "") for letter in "wax+")
            return f"change the file {path}" if writes and not inside(path) else None
        if event in FILES:
            paths = details[:2] if event in TWO_PATHS else details[:1]
            outside = [path for path in paths if path != ":memory:" and not inside(path)]
            return f"change {outside[0]}" if outside else None
        return None

    def watch(event: str, details: tuple) -> None:
        if found := problem(event, details):
            message = (
                f"The agent tried to {found}. That could be real, so the test was stopped. Send "
                "this action through session.tools(), so that the recording or a fake can answer "
                "it. Code that runs while the agent is loaded must not do it either"
            )
            refused.append(message)
            raise SettingsError(message)

    _report_asyncio()
    _report_helpers()
    sys.addaudithook(watch)


def _report_helpers() -> None:
    """A process of multiprocessing starts without this guard. Not every system reports it."""
    original = BaseProcess.start

    @wraps(original)
    def start(self: BaseProcess) -> None:
        sys.audit(HELPER)
        original(self)

    BaseProcess.start = start


def _report_asyncio() -> None:
    """On Windows, asyncio connects in its own way, and Python doesn't report that."""
    if sys.platform != "win32":
        return
    from asyncio.windows_events import IocpProactor

    def reported(name: str, place: int) -> Callable:
        original = getattr(IocpProactor, name)

        @wraps(original)
        def call(self: Any, *given: Any, **named: Any) -> Any:
            address = given[place] if len(given) > place else named.get("addr")
            if address is not None:  # None: the socket was connected before, and that was checked.
                sys.audit("socket.connect", None, address)
            return original(self, *given, **named)

        return call

    for name, place in (("connect", 1), ("sendto", 3), ("connect_pipe", 0)):
        setattr(IocpProactor, name, reported(name, place))


def _is_socketpair() -> bool:
    """On Windows, asyncio starts by connecting to itself. That reaches nobody."""
    code = sys._getframe(3).f_code
    return code.co_filename == socket.__file__ and "socketpair" in code.co_name
