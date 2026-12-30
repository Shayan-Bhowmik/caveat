"""Builds an agent with only some of the edits, in its own folder, and checks that it can run.

    python -m caveat.mix CONFIG ROOT ANSWER     loads the agent in this folder. Used by `check`

Half of a code change often can't run: a function is used, but the edit that adds it is missing.
Such a mix says nothing about which edit broke the agent, so it must be skipped, not tested.
"""

import builtins
import dis
import subprocess
import sys
import tempfile
from collections.abc import Collection, Iterator
from pathlib import Path
from types import CodeType

from caveat import guard
from caveat.edits import Change, Edit, syntax_problem
from caveat.record import load_agent
from caveat.settings import SettingsError
from caveat.versions import WORK, Version, check_imports, open_version


class CantRun(Exception):
    """This mix of edits can't run. The message says why."""


def mix(change: Change, chosen: Collection[Edit], folder: Path, root: Path) -> Version:
    """The old agent with only these edits, in a new folder. Raises CantRun if it can't run."""
    if unknown := [edit for edit in chosen if edit not in change.edits]:
        raise ValueError(f"Not an edit of this change: {unknown[0]}")
    folder.mkdir(parents=True)  # Fails if it exists, so nothing is ever overwritten.
    for name in change.old.files.keys() | change.new.files.keys():
        data = change.content(name, chosen)
        if data is not None:
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
    if 0 < len(chosen) < len(change.edits):
        check(change, chosen, folder, root)
    return open_version(folder, change.old.config)


def check(change: Change, chosen: Collection[Edit], folder: Path, root: Path) -> None:
    config = change.old.config
    for name in sorted({edit.file for edit in chosen if edit.lines}):
        is_config = name == config.as_posix()
        # A file that neither version could read, such as JSON with comments, isn't the mix's fault.
        texts = [(v.folder / name).read_text(encoding="utf-8") for v in (change.old, change.new)]
        if any(syntax_problem(name, text, is_config) for text in texts):
            continue
        text = (folder / name).read_text(encoding="utf-8")
        if problem := syntax_problem(name, text, is_config):
            raise CantRun(f"{name} can't be read: {problem}")
    work = root / WORK
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as place:
        answer = Path(place) / "problem.txt"
        # In its own process, because every mix has modules with the same names.
        command = [sys.executable, "-B", "-m", "caveat.mix", str(config), str(root), str(answer)]
        code = subprocess.run(command, cwd=folder, capture_output=True).returncode
        if answer.exists():
            raise CantRun(answer.read_text(encoding="utf-8"))
        if code != 0:
            raise CantRun(f"Loading the agent stopped with code {code}")


def missing_names(version: Version) -> Iterator[str]:
    """Names that the loaded code of this agent uses, but that exist nowhere."""
    files = {(version.folder / name).resolve(): name for name in version.files}
    for module in list(sys.modules.values()):
        file = getattr(module, "__file__", None)
        name = files.get(Path(file).resolve()) if isinstance(file, str) else None
        if name is None or not name.endswith(".py"):
            continue
        source = (version.folder / name).read_bytes()
        steps = list(_instructions(compile(source, name, "exec", dont_inherit=True)))
        # `global x` in a function can create a name later.
        known = {step.argval for step in steps if step.opname == "STORE_GLOBAL"}
        known |= vars(module).keys() | vars(builtins).keys()
        used = {step.argval for step in steps if step.opname == "LOAD_GLOBAL"}
        yield from (f"{name} uses {missing}, which doesn't exist" for missing in used - known)


def _instructions(code: CodeType) -> Iterator[dis.Instruction]:
    yield from dis.get_instructions(code)
    for inner in code.co_consts:
        if isinstance(inner, CodeType):
            yield from _instructions(inner)


def main() -> int:
    config, root, answer = (Path(argument) for argument in sys.argv[1:])
    tempfile.tempdir = str(answer.parent)
    guard.start(None, [Path.cwd(), answer.parent])  # Loading a mix must not do anything real.
    try:
        version = open_version(Path.cwd(), config)
        check_imports(root, version, load_agent(version.settings))
        problem = "; ".join(sorted(missing_names(version)))
    except SettingsError as error:
        problem = str(error)
    except Exception as error:  # Any error in the agent's own code.
        problem = f"loading the agent failed: {type(error).__name__}: {error}"
    problem = guard.refused[0] if guard.refused else problem  # The agent may hide it.
    if problem:
        answer.write_text(problem, encoding="utf-8")
    return 3 if problem else 0


if __name__ == "__main__":
    sys.exit(main())
