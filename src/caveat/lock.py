"""caveat.lock: which files were tested, and the verdict. Commit it next to caveat.toml."""

import json
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from caveat.settings import SettingsError
from caveat.verdict import Verdict
from caveat.versions import LOCK, Version

AGAIN = "Run 'caveat test' again"


class Place(BaseModel):
    """Where a guilty edit is. Never its text, because this file is committed."""

    file: str
    line: int | None  # None for a whole file.
    lines: int  # How many lines it has now. 0 if they were removed.


class Cause(BaseModel):
    title: str
    places: list[Place]  # Empty if Caveat couldn't tell.


class Lock(BaseModel):
    caveat: str  # The Caveat version that ran the test.
    agent: str
    verdict: Verdict
    tested: str
    model: dict[str, Any]
    files: dict[str, str]
    cause: Cause | None = None  # Only after `caveat blame`.


def lock_file(version: Version, root: Path) -> Path:
    return root / version.config.with_name(LOCK)


def write_lock(
    file: Path,
    tested: Version,
    model: dict[str, Any],
    result: dict[str, Any],
    cause: Cause | None = None,
) -> None:
    lock = Lock(
        caveat=package_version("caveat"),
        agent=result["agent"],
        verdict=result["verdict"],
        tested=result["tested"],
        model=model,
        files=tested.files,
        cause=cause,
    )
    text = json.dumps(lock.model_dump(), indent=1) + "\n"
    file.write_text(text, encoding="utf-8", newline="\n")


def read_lock(file: Path) -> Lock:
    try:
        return Lock.model_validate_json(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SettingsError(f"There is no {LOCK} yet. Run 'caveat test' first") from error
    except (ValidationError, UnicodeDecodeError) as error:
        raise SettingsError(f"{file} is damaged. {AGAIN}") from error


def changes_since(lock: Lock, now: Version, model: dict[str, Any]) -> list[str]:
    """What is different from the tested version, in words. Empty if nothing is."""
    found = []
    for name in sorted(lock.files.keys() | now.files.keys()):
        if lock.files.get(name) == now.files.get(name):
            continue
        change = "changed"
        if name not in now.files:
            change = "is gone"
        elif name not in lock.files:
            change = "is new"
        found.append(f"{name} ({_kind(name, now)}) {change}")
    # GitHub has no model file, so there only the name can be compared.
    keys = ("name", "file", "size") if model["file"] else ("name",)
    if any(lock.model.get(key) != model[key] for key in keys):
        found.append(f"the model changed: {lock.model} -> {model}")
    return found


def _kind(name: str, version: Version) -> str:
    agent = version.settings.agent
    if name == version.config.as_posix():
        return "settings"
    if Path(name) == agent.cases:
        return "tests"
    if agent.rules and Path(name) == agent.rules:
        return "rules"
    return "code" if name.endswith(".py") else "prompt or data"
