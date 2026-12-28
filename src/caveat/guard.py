"""Stops an agent from reaching the outside world during a test, even without session.tools().

It refuses the network, other programs, and changes to files outside the test's own folders. Python
reports these actions before they happen. This catches mistakes. It can't hold back code that is
written to get around it, or a library that does these things without Python.
"""

import os
import socket
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from caveat.settings import SettingsError

NETWORK = {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg"}
PROGRAMS = (
    "subprocess.Popen",
    "os.system",
    "os.startfile",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
)
FILES = {"os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.truncate", "sqlite3.connect"}
WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

refused: list[str] = []  # Kept, because the agent may hide the error.


def start(url: str, folders: Sequence[Path]) -> None:
    """For the rest of this process, allows only the model server and changes in these folders."""
    model = (urlsplit(url).hostname, urlsplit(url).port)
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
        if event == "open":
            path, mode, flags = details
            writes = flags & WRITES or any(letter in (mode or "") for letter in "wax+")
            return f"change the file {path}" if writes and not inside(path) else None
        if event in FILES:
            paths = details[:2] if event == "os.rename" else details[:1]
            outside = [path for path in paths if path != ":memory:" and not inside(path)]
            return f"change {outside[0]}" if outside else None
        return None

    def watch(event: str, details: tuple) -> None:
        if found := problem(event, details):
            message = (
                f"The agent tried to {found}. That could be real, so the test was stopped. Send "
                "this action through session.tools(), so that the recording or a fake can answer it"
            )
            refused.append(message)
            raise SettingsError(message)

    sys.addaudithook(watch)


def _is_socketpair() -> bool:
    """On Windows, asyncio starts by connecting to itself. That reaches nobody."""
    code = sys._getframe(3).f_code
    return code.co_filename == socket.__file__ and "socketpair" in code.co_name
