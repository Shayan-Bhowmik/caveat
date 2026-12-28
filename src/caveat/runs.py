"""The run format: one JSON Lines file for each agent run.

First line: which run this is, with the format version. Then one line for each model call and tool
call, in order. Last line: how the run ended. A file without that last line is incomplete.
"""

import json
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from caveat.redact import Redactor

VERSION = 1


class RunFileError(Exception):
    """The message says what happened and what to do next."""


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelStep(_Line):
    type: Literal["model"] = "model"
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]]
    settings: dict[str, Any]  # Seed, temperature and so on.
    reply: dict[str, Any] | None = None  # As received. None if there was an error.
    finish_reason: str | None = None
    prompt_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None
    seconds: float = 0.0


class ToolStep(_Line):
    type: Literal["tool"] = "tool"
    name: str
    arguments: Any  # None if the model did not write valid JSON.
    source: Literal["real", "fake", "recording"]
    result: Any = None
    error: str | None = None  # The tool crashed. A tool that answers "not found" has a result.
    error_type: str | None = None  # With error_args, enough to raise the same error in a replay.
    error_args: list[Any] | None = None
    out_of_order: bool = False  # Replay: recorded after other actions than in this run.
    seconds: float = 0.0


Step = Annotated[ModelStep | ToolStep, Field(discriminator="type")]


class Start(_Line):
    type: Literal["run"] = "run"
    version: Literal[VERSION] = VERSION
    agent: str
    case: str
    seed: int
    model: str
    started: str


class End(_Line):
    type: Literal["end"] = "end"
    final_state: Any = None
    error: str | None = None  # The agent itself crashed.
    left_recording: str | None = None  # Replay: why the run was stopped.
    seconds: float


class Run(_Line):
    start: Start
    steps: list[Step]
    end: End

    @property
    def tokens(self) -> int:
        return sum(s.prompt_tokens + s.output_tokens for s in self.steps if s.type == "model")


def move(source: Path, target: Path) -> None:
    """Renames. Windows can refuse for a moment while antivirus looks at new files."""
    for wait in (0.1, 0.3, 1, 3, None):
        try:
            source.replace(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def save_run(run: Run, file: Path, redactor: Redactor) -> Run:
    """Removes secrets, saves the run, and returns it as saved. Nothing is saved without this."""
    saved = Run.model_validate(redactor.clean(run.model_dump()))
    lines = [saved.start, *saved.steps, saved.end]
    text = "".join(json.dumps(line.model_dump()) + "\n" for line in lines)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    return saved


def load_run(file: Path) -> Run:
    try:
        lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    except ValueError as error:
        raise RunFileError(f"{file} is damaged ({error}). Record again") from error
    if not lines or not all(isinstance(line, dict) for line in lines):
        raise RunFileError(f"{file} is not a saved run")
    if lines[0].get("version") != VERSION:
        raise RunFileError(
            f"{file} has format version {lines[0].get('version')}, but this Caveat reads version "
            f"{VERSION}. Record again"
        )
    if lines[-1].get("type") != "end":
        raise RunFileError(f"{file} is incomplete. Record again")
    try:
        return Run.model_validate({"start": lines[0], "steps": lines[1:-1], "end": lines[-1]})
    except ValidationError as error:
        raise RunFileError(f"{file} is damaged: {error}") from error
