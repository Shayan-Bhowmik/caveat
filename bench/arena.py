"""Runs benchmark changes under replay. The tuning and the final test share this."""

import hashlib
import json
import platform
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from importlib.metadata import distributions
from pathlib import Path
from typing import Any

import benchmark
import methods
from label import save

from caveat import server
from caveat.checks import Checker
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.settings import SettingsError, load_cases
from caveat.suite import (
    Recording,
    Side,
    add_runs,
    describe_recording,
    find_old,
    judging_settings,
    missing_seeds,
    open_recording,
)
from caveat.versions import fingerprint
from caveat.worker import run_version

RECORDED = 5  # Runs per case, the default of `caveat record`.
LOCK = benchmark.BENCH / "settings.lock.json"
# Not tune.py: the final test doesn't use it.
SCRIPTS = ("arena", "benchmark", "evalview_check", "final", "label", "methods")


class CantRun(Exception):
    """The model server works, but this change can't be tested."""


@dataclass(frozen=True)
class Bench:
    """One agent with its recording."""

    folder: Path
    recording: Recording
    old: Side


def check_no_server(root: Path) -> None:
    if state := server.running(root):
        raise SettingsError(
            f"A server with {state.model} is running, and this needs to switch between models. "
            "Run 'caveat model stop' first"
        )


def prepare(agent: str, place: Path, root: Path) -> Bench:
    """Records the original agent, like `caveat record`. Only what is missing is run."""
    folder = place / agent
    if not (folder / "recording.json").exists():
        shutil.rmtree(folder / "version", ignore_errors=True)  # Only ever made here.
        version = benchmark.original(agent, folder / "version")
        cases = version.folder / version.settings.agent.cases
        names = [case["name"] for case in load_cases(cases)]
        if seeds := missing_seeds(Side(version, folder), names, RECORDED):
            print(f"\nRecording the {agent} agent ...", flush=True)
            with server.borrowed(root, version.settings.model.name) as state:
                run_version(
                    version,
                    folder,
                    cases=cases.resolve(),
                    patterns=version.settings.secrets.patterns,
                    recording=None,
                    seeds=seeds,
                    url=state.url,
                    at_once=state.runs_at_once,
                )
        describe_recording(folder, version, root)
    recording = open_recording(folder)
    return Bench(folder, recording, find_old(folder, recording, root, None))


def changed_side(bench: Bench, name: str, edits: list[dict[str, str]]) -> Side:
    """The files are made again each time. The runs stay, so an interrupted test carries on."""
    place = bench.folder / f"test_{name}"
    shutil.rmtree(place / "version", ignore_errors=True)  # Only ever made here.
    return Side(benchmark.changed(bench.old.version, edits, place / "version"), place / "runs")


def fill(bench: Bench, side: Side, count: int, root: Path) -> None:
    """Replays this side until every case has this many runs."""
    settings = judging_settings(side)
    names = [case["name"] for case in load_cases(settings.agent.cases)]
    if seeds := missing_seeds(side, names, count):
        with server.borrowed(root, side.version.settings.model.name) as state:
            add_runs(bench.folder, settings, side, seeds, state)


def runs_and_checker(old: Side, new: Side) -> tuple[methods.Cases, Checker]:
    """The old and new runs of each case by seed, and the checker that judges both."""
    settings = judging_settings(new)
    cases = load_cases(settings.agent.cases)
    loaded = [load_runs(side.runs) for side in (old, new)]
    runs = {
        case["name"]: tuple(
            sorted(side[case["name"]], key=lambda run: run.start.seed) for side in loaded
        )
        for case in cases
    }
    return runs, Checker(settings, cases, make_redactor(settings))


def attempt(work: Callable[[], Any], root: Path) -> Any:
    """One change that can't run must not stop the whole night. A stopped server must."""
    for number in (1, 2):
        try:
            return work()
        except SettingsError as error:
            state = server.running(root)
            if state is None or not server.is_ready(state.url):
                raise
            if number == 2:
                raise CantRun(str(error)) from error
            print(f"Trying once more after: {error}", flush=True)


def locked_files(root: Path) -> dict[str, Any]:
    """Everything besides the settings that a result of the final test depends on."""
    package = root / "src" / "caveat"
    files = [*package.rglob("*.py"), *package.rglob("*.toml"), benchmark.SPLIT]
    files += [benchmark.BENCH / f"{name}.py" for name in SCRIPTS]
    found = {file.relative_to(root).as_posix(): fingerprint(file) for file in files}
    return {"files": dict(sorted((benchmark.fingerprints() | found).items())), **programs(root)}


def programs(root: Path) -> dict[str, dict[str, str]]:
    """What runs the test, but isn't in Git: the models, their server and the installed packages."""
    models = [file for name in server.MODELS if (file := server.find_model(root, name))]
    llama = [file for file in (root / ".tools" / "llama").rglob("*") if file.is_file()]
    marks = {file: _whole_file(file, file.stat().st_mtime_ns) for file in [*models, *llama]}
    evalview = (root / methods.EVALVIEW / "venv" / "Lib" / "site-packages").resolve()
    return {
        "programs": {file.relative_to(root).as_posix(): marks[file] for file in sorted(marks)},
        "packages": {"python": platform.python_version()} | _versions(distributions()),
        "evalview": _versions(distributions(path=[str(evalview)])),
    }


@cache
def _whole_file(file: Path, changed: int) -> str:
    """Several GB, so it is read only once unless the file changed."""
    with file.open("rb") as opened:
        return hashlib.file_digest(opened, "sha256").hexdigest()


def _versions(found: Iterable) -> dict[str, str]:
    return dict(sorted((each.metadata["Name"], each.version) for each in found))


def write_lock(settings: dict[str, Any], root: Path) -> None:
    benchmark.load_split()  # Refuses if a label or an agent was edited.
    save(LOCK, {"settings": settings, **locked_files(root)})


def open_lock(root: Path) -> dict[str, Any]:
    """The locked settings, but only if nothing changed since."""
    benchmark.load_split()
    if not LOCK.exists():
        raise SettingsError("The settings are not locked yet. Run python bench/tune.py --lock")
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    now = locked_files(root)
    edited = []
    for part, new in now.items():
        old = lock.get(part, {})
        edited += sorted(n for n in old.keys() | new.keys() if old.get(n) != new.get(n))
    if edited:
        raise SettingsError(
            f"These changed after the settings were locked: {', '.join(edited)}. Put them back. "
            "Before the final test you can also lock again, with python bench/tune.py --lock"
        )
    return lock
