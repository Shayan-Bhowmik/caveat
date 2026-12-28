"""Copies of an agent's files, so two versions can run side by side without touching the project."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import caveat
from caveat.settings import Settings, SettingsError, load_settings

LOCK = "caveat.lock"
WORK = ".caveat"


@dataclass(frozen=True)
class Version:
    """An agent's files in a folder. Paths in the settings and `files` are relative to it."""

    folder: Path
    config: Path
    settings: Settings
    files: dict[str, str]  # Each file with its fingerprint.

    def id(self, model: dict[str, Any]) -> str:
        """The same for the same files and model."""
        text = json.dumps([self.config.as_posix(), self.files, model], sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    def copy_to(self, folder: Path) -> "Version":
        for file in self.files:
            target = folder / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.folder / file, target)
        copy = open_version(folder, self.config)
        if copy.files != self.files:
            raise SettingsError("The agent's files changed while they were being copied. Try again")
        return copy


def open_version(folder: Path, config: Path) -> Version:
    settings = load_settings(folder / config)
    named = [
        config,
        settings.agent.cases,
        *([settings.agent.rules] if settings.agent.rules else []),
    ]
    files = {_inside(folder, folder / file) for file in named}
    for part in settings.agent.files or [config.parent]:
        files.update(_agent_files(folder, folder / part))
    return Version(
        folder, config, settings, {name: fingerprint(folder / name) for name in sorted(files)}
    )


def working_version(config: Path) -> Version:
    """The agent as it is now. Caveat runs from the project's main folder."""
    root = Path.cwd()
    if not config.is_file():
        raise SettingsError(f"{config} is missing. Create it, or name another one with --config")
    return open_version(root, Path(_inside(root, root / config)))


def git_version(reference: str, config: Path, folder: Path) -> Version:
    """The agent as it was in a commit, branch or tag. Only reads from Git."""
    commit = _git("rev-parse", "--verify", "--end-of-options", f"{reference}^{{commit}}")
    # Without these settings, Git on Windows would change the line endings.
    same = ("-c", "core.autocrlf=false", "-c", "core.eol=lf")
    archive = _git(*same, "archive", commit.decode().strip())
    work = Path.cwd() / WORK
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as whole:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(whole, filter="data")
        if not (Path(whole) / config).is_file():
            raise SettingsError(f"{config.as_posix()} does not exist in {reference}")
        return open_version(Path(whole), config).copy_to(folder)


def _git(*arguments: str) -> bytes:
    try:
        result = subprocess.run(["git", *arguments], capture_output=True)
    except FileNotFoundError as error:
        raise SettingsError("Git was not found. Install it, or leave out --against") from error
    if result.returncode != 0:
        raise SettingsError(f"Git said: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def fingerprint(file: Path) -> str:
    """Windows and Linux line endings count as the same, because Git may change them."""
    try:
        data = file.read_bytes()
    except OSError as error:
        raise SettingsError(f"{file} can't be read: {error}") from error
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _inside(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise SettingsError(
            f"{path} is outside the project folder. Run caveat from the project's main folder"
        ) from error


def _agent_files(root: Path, part: Path) -> set[str]:
    if part.is_file():
        return {_inside(root, part)}
    if not part.is_dir():
        raise SettingsError(f"{part} is in agent.files, but it doesn't exist")
    found = set()
    for folder, subfolders, names in os.walk(part):
        here = Path(folder)
        subfolders[:] = [name for name in subfolders if _is_agent_folder(root, here / name)]
        # A name that starts with a dot is often private, such as .env.
        wanted = [name for name in names if not name.startswith(".") and name != LOCK]
        found.update(_inside(root, here / name) for name in wanted)
    return found


def _is_agent_folder(root: Path, folder: Path) -> bool:
    if folder.name.startswith(".") or folder.name in ("__pycache__", "node_modules"):
        return False
    if (folder / "pyvenv.cfg").exists():  # A virtual environment.
        return False
    return folder not in (root / "runs", root / "models")


def check_imports(root: Path, version: Version, function: Any = None) -> None:
    """Stops if the agent uses project code that isn't part of this version.

    Otherwise the old and the new agent would share that code, and a change in it would be missed.
    """
    own = [Path(caveat.__file__).resolve().parent, Path(sys.prefix).resolve()]
    known = {(version.folder / file).resolve() for file in version.files}
    if function is not None:
        module = sys.modules[function.__module__]
        if Path(module.__file__ or "").resolve() not in known:
            raise SettingsError(
                f"The agent was loaded from {module.__file__}, which is not in agent.files. "
                "agent.run must be importable from the project's main folder"
            )
    for loaded, module in list(sys.modules.items()):
        name = getattr(module, "__file__", None)
        # __main__ is the program that started Caveat, not something the agent imported.
        if loaded == "__main__" or not isinstance(name, str):
            continue
        file = Path(name).resolve()
        if file in known or not file.is_relative_to(root.resolve()):
            continue
        if not any(file.is_relative_to(folder) for folder in own):
            raise SettingsError(
                f"The agent uses {file.relative_to(root.resolve()).as_posix()}, which is not part "
                "of the tested files. Add it to files in [agent] in caveat.toml"
            )
