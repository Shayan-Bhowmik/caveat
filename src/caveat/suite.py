"""The full test: runs the old and the new agent against one recording and gives a verdict.

What a recording folder holds:
    recording.json   what was recorded: files, cases, tools and model
    *.jsonl          the live runs
    version/         a copy of the agent's files
    baseline/        replays of that copy
    old_<id>/        the same for an older version from Git: version/ and runs/
    test_<time>/     one test: version/, runs/ and result.json. Later also blame.json and report.*
    mix_<id>/        the agent with only some of the edits: version/ and runs/
"""

import hashlib
import json
import tempfile
from collections import Counter
from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from caveat import server
from caveat.checks import Checker, Rules, missing_rules
from caveat.compare import first_difference
from caveat.record import make_redactor
from caveat.replay import RULES, canonical, load_runs, score
from caveat.runs import Run, move
from caveat.settings import Settings, SettingsError, load_cases, load_toml
from caveat.verdict import CaseVerdict, Pair, decide
from caveat.versions import WORK, Version, git_version, open_version
from caveat.worker import run_version

AGAIN = "Run 'caveat record' again with the working agent"


class Recording(BaseModel):
    """recording.json"""

    config: Path
    files: dict[str, str]
    model: dict[str, Any]
    cases: dict[str, str]
    tools: dict[str, str]
    patterns: list[str]
    replay_rules: int = 1  # Files from before this was saved don't have it.
    server: str | None = None  # The version of the model server. None if it wasn't saved.


@dataclass(frozen=True)
class Side:
    version: Version
    runs: Path


def model_identity(root: Path, name: str) -> dict[str, Any]:
    file = server.find_model(root, name)
    return {
        "name": name,
        "file": file.name if file else None,
        "size": file.stat().st_size if file else None,
    }


def _case_marks(cases: list[dict[str, Any]]) -> dict[str, str]:
    """`expected` is left out. It only matters when a run is checked, and both sides share it."""
    marks = {}
    for case in cases:
        given = canonical({name: value for name, value in case.items() if name != "expected"})
        marks[case["name"]] = hashlib.sha256(given.encode()).hexdigest()
    return marks


def describe_recording(
    folder: Path, version: Version, root: Path, build: str | None = None
) -> None:
    """Adds recording.json, which marks the recording as finished."""
    settings = version.settings
    recording = Recording(
        config=version.config,
        files=version.files,
        model=model_identity(root, settings.model.name),
        cases=_case_marks(load_cases(version.folder / settings.agent.cases)),
        tools=settings.tools,
        patterns=settings.secrets.patterns,
        replay_rules=RULES,
        server=build,
    )
    text = recording.model_dump_json(indent=1) + "\n"
    (folder / "recording.json").write_text(text, encoding="utf-8", newline="\n")


def check_copy_works(live: dict[str, list[Run]], replayed: dict[str, list[Run]]) -> None:
    """Tests use the copy. If only the copy crashes, every later verdict would be wrong."""
    for name, runs in replayed.items():
        if all(run.end.error for run in runs) and not any(run.end.error for run in live[name]):
            raise SettingsError(
                "The agent works in your project, but crashes in Caveat's copy of it: "
                f"{runs[0].end.error}. The copy has only the files in agent.files, without names "
                "that start with a dot. Add missing files to agent.files, and give the agent "
                "private values as environment variables. Then record again"
            )


def open_recording(folder: Path) -> Recording:
    file = folder / "recording.json"
    try:
        recording = Recording.model_validate_json(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SettingsError(
            f"{folder} was not finished, or is from an older Caveat. {AGAIN}"
        ) from error
    except ValidationError as error:
        raise SettingsError(f"{file} is damaged. {AGAIN}") from error
    if recording.replay_rules != RULES:
        raise SettingsError(
            f"{folder} was replayed by another Caveat, which answered tool calls differently. "
            f"{AGAIN}"
        )
    return recording


def _check_still_fits(recording: Recording, settings: Settings, cases: list[dict]) -> None:
    """The recorded answers must belong to these cases and tools."""
    for name, mark in _case_marks(cases).items():
        if recording.cases.get(name) != mark:
            what = "changed after" if name in recording.cases else "is not in"
            raise SettingsError(f"The case {name} {what} the recording. {AGAIN}")
    for name, kind in recording.tools.items():
        if settings.tools.get(name, kind) != kind:
            raise SettingsError(
                f'{name} was "{kind}" in the recording and is "{settings.tools[name]}" now. {AGAIN}'
            )
    if recording.patterns != settings.secrets.patterns:
        raise SettingsError(f"The secret patterns changed after the recording. {AGAIN}")


def _check_nothing_removed(
    folder: Path, recording: Recording, settings: Settings, cases: list[dict]
) -> None:
    """A change must not pass because the check that would catch it is gone."""
    on_purpose = "Put them back. If you did this on purpose, record the working agent again"
    if gone := recording.cases.keys() - {case["name"] for case in cases}:
        raise SettingsError(
            f"These recorded cases were removed: {', '.join(sorted(gone))}. {on_purpose}"
        )
    file = open_version(folder / "version", recording.config).settings.agent.rules
    old = load_toml(folder / "version" / file, Rules) if file else Rules()
    new = load_toml(settings.agent.rules, Rules) if settings.agent.rules else Rules()
    if missing := missing_rules(old, new):
        raise SettingsError(
            f"These rules were removed or changed: {'; '.join(missing)}. {on_purpose}"
        )


def find_old(folder: Path, recording: Recording, root: Path, reference: str | None) -> Side:
    """The version to compare with: the recorded one, or one from Git."""
    recorded = Side(open_version(folder / "version", recording.config), folder / "baseline")
    if model_identity(root, recorded.version.settings.model.name) != recording.model:
        raise SettingsError(f"The model file changed after the recording. {AGAIN}")
    if reference is None:
        return recorded
    with tempfile.TemporaryDirectory(dir=Path.cwd() / WORK) as place:
        version = git_version(reference, recording.config, Path(place) / "version")
        if version.files == recording.files:
            return recorded
        kept = folder / f"old_{version.id(model_identity(root, version.settings.model.name))}"
        if not (kept / "version").exists():
            kept.mkdir(exist_ok=True)
            move(version.folder, kept / "version")
    return Side(open_version(kept / "version", recording.config), kept / "runs")


def missing_seeds(side: Side, names: list[str], most: int) -> dict[str, list[int]]:
    """The runs that this side still needs, up to this many for each case."""
    have = load_runs(side.runs)
    done = {name: {run.start.seed for run in have.get(name, [])} for name in names}
    wanted = {name: [s for s in range(1, most + 1) if s not in done[name]] for name in names}
    return {name: seeds for name, seeds in wanted.items() if seeds}


def add_runs(
    folder: Path, settings: Settings, side: Side, seeds: dict[str, list[int]], state: server.Running
) -> None:
    """Replays one side against the recording. `settings` are the ones that judge both sides."""
    recorded = open_recording(folder).server
    if recorded and (now := server.build(state.url)) != recorded:
        raise SettingsError(
            f"The model server is {now} now, but the recording was made with {recorded}. That "
            f"alone can change the agent's replies. {AGAIN}"
        )
    run_version(
        side.version,
        side.runs,
        cases=settings.agent.cases,
        patterns=settings.secrets.patterns,
        recording=folder.resolve(),
        seeds=seeds,
        url=state.url,
        at_once=state.runs_at_once,
    )


def judging_settings(new: Side) -> Settings:
    """The rules and expected results of the new version judge both agents."""
    settings = new.version.settings.model_copy(deep=True)
    settings.agent.cases = (new.version.folder / settings.agent.cases).resolve()
    if settings.agent.rules:
        settings.agent.rules = (new.version.folder / settings.agent.rules).resolve()
    return settings


def keep_server(root: Path, versions: Iterable[Version]) -> AbstractContextManager:
    """With one model, the server stays on the whole time. With two, they take turns."""
    models = {version.settings.model.name for version in versions}
    return server.borrowed(root, models.pop()) if len(models) == 1 else nullcontext()


def compare(
    folder: Path, recording: Recording, old: Side, new: Side, root: Path, against: str
) -> dict[str, Any]:
    """Runs both agents as often as needed. Returns the result and saves it as result.json."""
    settings = judging_settings(new)
    cases = load_cases(settings.agent.cases)
    for side in (old, new):
        _check_still_fits(recording, side.version.settings, cases)
    _check_nothing_removed(folder, recording, settings, cases)
    checker = Checker(settings, cases, make_redactor(settings))
    runs: dict[Path, dict[str, list[Run]]] = {}

    def add_missing_runs(side: Side, names: list[str], most: int) -> None:
        if seeds := missing_seeds(side, names, most):
            with server.borrowed(root, side.version.settings.model.name) as state:
                print(f"{'Old' if side is old else 'New'} agent, up to {most} runs per case:")
                add_runs(folder, settings, side, seeds, state)

    def get_runs(names: list[str], most: int) -> dict[str, Pair]:
        for side in (old, new):
            add_missing_runs(side, names, most)
            loaded = load_runs(side.runs)
            for name in names:
                first = [run for run in loaded[name] if run.start.seed <= most]
                runs.setdefault(side.runs, {})[name] = first
        return {
            name: tuple(
                [checker.check(run) for run in runs[side.runs][name]] for side in (old, new)
            )
            for name in names
        }

    with keep_server(root, (old.version, new.version)):
        decision = decide(get_runs, [case["name"] for case in cases])

    old_runs, new_runs = runs[old.runs], runs[new.runs]
    result = {
        "agent": settings.agent.name,
        "verdict": decision.verdict,
        "tested": datetime.now().astimezone().isoformat(timespec="seconds"),
        "against": against,
        "recording": folder.name,
        "old_runs": old.runs.relative_to(folder).as_posix(),
        "models": [side.version.settings.model.name for side in (old, new)],
        "cases": {
            name: _explain(case, checker, old_runs[name], new_runs[name])
            for name, case in decision.cases.items()
        },
        "replay": {
            side: str(score(run for case in found.values() for run in case))
            for side, found in (("old", old_runs), ("new", new_runs))
        },
        "note": _untested_code(old.version, new.version),
    }
    # The old agent can be another one than the last time.
    (new.runs.parent / "blame.json").unlink(missing_ok=True)
    text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    (new.runs.parent / "result.json").write_text(text, encoding="utf-8", newline="\n")
    return result


def _explain(case: CaseVerdict, checker: Checker, old: list[Run], new: list[Run]) -> dict:
    checked = [(run, checker.check(run)) for run in new]
    failed = [run for run, result in checked if result.status == "fail"]
    reasons = Counter(str(failure) for _, result in checked for failure in result.failures)
    left = Counter(run.end.left_recording for run in new if run.end.left_recording)
    # Only for a Block. When one or two runs fail, another step can be normal variation.
    difference = first_difference(old, failed) if case.verdict == "block" else None
    return {
        "verdict": case.verdict,
        "reason": case.reason,
        "old": asdict(case.old),
        "new": asdict(case.new),
        "failures": dict(reasons.most_common()),
        "left_because": dict(left.most_common()),
        "first_difference": asdict(difference) | {"text": str(difference)} if difference else None,
    }


def _untested_code(old: Version, new: Version) -> str | None:
    """Recorded answers hide a change inside a tool, so the user has to know."""
    changed = [
        name
        for name in sorted(old.files.keys() | new.files.keys())
        if name.endswith(".py") and old.files.get(name) != new.files.get(name)
    ]
    recorded = [name for name, kind in new.settings.tools.items() if kind != "fake"]
    if not changed or not recorded:
        return None
    return (
        f"{', '.join(changed)} changed. The answers of {', '.join(recorded)} come from the "
        "recording when it has them, so a change inside those tools may not be tested. If you "
        "made one, record again"
    )


def new_side(folder: Path, version: Version) -> Side:
    """A copy of the changed agent, so edits during the test don't matter."""
    name = f"test_{datetime.now():%Y-%m-%d_%H-%M-%S}"
    # Two tests can start in the same second. Their runs must never mix.
    names = (name if number == 1 else f"{name}_{number}" for number in count(1))
    place = next(folder / name for name in names if not (folder / name).exists())
    return Side(version.copy_to(place / "version"), place / "runs")


def tested_side(folder: Path, version: Version) -> Side | None:
    """The last finished test of exactly these files. Its runs can be used again."""
    for place in sorted(folder.glob("test_*"), reverse=True):
        if (place / "result.json").is_file():
            copy = open_version(place / "version", version.config)
            if copy.files == version.files:
                return Side(copy, place / "runs")
    return None


def report_lines(result: dict[str, Any], most: int = 3) -> list[str]:
    lines = [f"{result['verdict'].upper()}: {result['agent']}, compared with {result['against']}"]
    if result["models"][0] != result["models"][1]:
        lines.append(f"Model: {result['models'][0]} -> {result['models'][1]}")
    for name, case in result["cases"].items():
        lines.append(f"\n{case['verdict'].upper():<7} {name}: {case['reason']}")
        if case["first_difference"]:
            lines.append(f"        First different: {case['first_difference']['text']}")
        failures = list(case["failures"].items())
        lines += [f"        {count}x {reason}" for reason, count in failures[:most]]
        if len(failures) > most:
            lines.append(f"        and {len(failures) - most} more reasons")
        if case["verdict"] == "unsure":
            left = list(case["left_because"].items())[:most]
            lines += [f"        {count}x left the recording: {reason}" for reason, count in left]
    lines += ["", f"Replay, old agent: {result['replay']['old']}"]
    lines.append(f"Replay, new agent: {result['replay']['new']}")
    if result["note"]:
        lines.append(f"\nNote: {result['note']}")
    return lines
