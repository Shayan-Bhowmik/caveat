"""Runs one version of an agent in its own process, started by caveat.suite.

Two versions have modules with the same names, so they can't be loaded into one process.
The process starts inside the version's folder, so the agent finds its own files there.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel

from caveat import guard
from caveat.model import Model, ModelError
from caveat.record import Session, load_agent, run_all
from caveat.redact import Redactor, load_key
from caveat.replay import replay
from caveat.runs import Run, RunFileError, move
from caveat.settings import SettingsError
from caveat.versions import WORK, Version, check_imports, open_version


class Job(BaseModel):
    root: Path  # The project, where the key for secrets is.
    config: Path
    cases: Path  # Both versions get the same cases.
    patterns: list[str]
    recording: Path | None  # None runs the agent live.
    folder: Path  # Where the runs go.
    seeds: dict[str, list[int]]  # For each case.
    url: str
    at_once: int


def run_version(version: Version, runs: Path, **job) -> None:
    """Runs the agent in a new process, then adds the finished runs to this folder."""
    root = Path.cwd()
    work = root / WORK
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as name:
        batch = Path(name) / "runs"
        file = Path(name) / "job.json"
        whole = Job(root=root, config=version.config, folder=batch, **job)
        file.write_text(whole.model_dump_json(), encoding="utf-8")
        # -B: no __pycache__ folders in the copies.
        command = [sys.executable, "-B", "-m", "caveat.worker", str(file)]
        code = subprocess.run(command, cwd=version.folder).returncode
        problem = file.with_suffix(".error")
        if problem.exists():
            raise SettingsError(problem.read_text(encoding="utf-8"))
        if code != 0:
            raise SettingsError(f"The process that ran the agent stopped with code {code}")
        runs.mkdir(parents=True, exist_ok=True)
        for run in batch.iterdir():
            move(run, runs / run.name)


def _show(run: Run) -> None:
    if guard.refused:
        raise SettingsError(guard.refused[0])
    ending = (
        " CRASHED" if run.end.error else " left the recording" if run.end.left_recording else ""
    )
    print(f"  {run.start.case}, seed {run.start.seed}: {run.end.seconds:.1f} s{ending}", flush=True)


def _run(job: Job) -> None:
    version = open_version(Path.cwd(), job.config)
    settings = version.settings.model_copy(deep=True)
    settings.agent.cases, settings.secrets.patterns = job.cases, job.patterns
    redactor = Redactor(load_key(job.root), job.patterns)
    model = Model(job.url)

    if job.recording is not None:
        # The agent's temporary files go where this job's files are, and are deleted with them.
        tempfile.tempdir = str(job.folder.parent)
        # Before the agent is loaded, because its files can already do something then.
        guard.start(job.url, [Path.cwd(), job.folder.parent])
    agent = load_agent(settings)
    check_imports(job.root, version, agent)
    if job.recording is None:
        run_all(
            settings,
            lambda case, seed: Session(model, seed, settings.tools),
            job.seeds,
            job.at_once,
            job.folder,
            redactor,
            _show,
        )
    else:
        replay(settings, model, job.recording, job.folder, job.seeds, job.at_once, _show, redactor)
    check_imports(job.root, version)  # Again, for code that was loaded while running.


def main() -> int:
    file = Path(sys.argv[1])
    try:
        _run(Job.model_validate_json(file.read_text(encoding="utf-8")))
    except (SettingsError, ModelError, RunFileError, OSError) as error:
        # What the guard refused is the cause, whatever the agent made of it.
        problem = guard.refused[0] if guard.refused else str(error)
        file.with_suffix(".error").write_text(problem, encoding="utf-8")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
