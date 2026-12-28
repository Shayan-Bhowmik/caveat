"""Reads caveat.toml."""

import json
import re
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from caveat.server import MODELS

# reads:   only looks things up
# changes: does something in the real world, such as sending an email
# fake:    has a stand-in, which is always used instead of the real tool
ToolKind = Literal["reads", "changes", "fake"]


class SettingsError(Exception):
    """The message says what happened and what to do next."""


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")  # A misspelled setting must not be ignored.


class Agent(Section):
    name: str = Field(pattern=r"^[\w-]+$")  # Also a folder name.
    run: str = Field(pattern=r"^[\w.]+:\w+$")
    cases: Path
    rules: Path | None = None
    files: list[Path] = []  # What makes up the agent. Default: the folder of caveat.toml.


class ModelChoice(Section):
    name: Literal[MODELS]


class Secrets(Section):
    patterns: list[str] = []

    @field_validator("patterns")
    @classmethod
    def _usable(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            try:
                matches_nothing = re.compile(pattern).search("")
            except re.error as error:
                raise ValueError(f"{pattern!r} is not a valid pattern: {error}") from error
            if matches_nothing:
                raise ValueError(f"{pattern!r} also matches empty text")
        return patterns


class Settings(Section):
    agent: Agent
    model: ModelChoice = ModelChoice(name=MODELS[0])
    tools: dict[str, ToolKind]
    secrets: Secrets = Secrets()


def load_settings(file: Path) -> Settings:
    return load_toml(file, Settings)


def load_toml[T: BaseModel](file: Path, kind: type[T]) -> T:
    try:
        return kind.model_validate(tomllib.loads(file.read_text(encoding="utf-8")))
    except FileNotFoundError as error:
        raise SettingsError(f"{file} is missing. Create it, or correct its name") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise SettingsError(f"{file} can't be read: {error}") from error
    except ValidationError as error:
        problems = [
            f"  {'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
            for problem in error.errors()
        ]
        raise SettingsError(f"{file} has a problem:\n" + "\n".join(problems)) from error


def load_cases(file: Path) -> list[dict[str, Any]]:
    try:
        cases = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SettingsError(f"The cases file {file} is missing. Check agent.cases") from error
    except ValueError as error:
        raise SettingsError(f"The cases file {file} is not valid JSON: {error}") from error
    if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):
        raise SettingsError(f"{file} must be a list with at least one case")
    names = [case.get("name") for case in cases]
    # Names become file names, so they must be safe and different, even where case is ignored.
    if not all(isinstance(name, str) and re.fullmatch(r"[\w-]+", name) for name in names):
        raise SettingsError(f"Every case in {file} needs a name of letters, digits, _ or -")
    if len({name.lower() for name in names}) < len(names):
        raise SettingsError(f"Two cases in {file} have the same name")
    return cases
