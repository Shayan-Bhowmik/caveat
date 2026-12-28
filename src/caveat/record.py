"""Records runs of a working agent."""

import copy
import importlib
import json
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

from caveat.model import ModelError, Reply
from caveat.redact import Redactor, load_key
from caveat.runs import End, ModelStep, Run, Start, Step, ToolStep, move, save_run
from caveat.settings import Settings, SettingsError, load_cases

ToolCaller = Callable[[str, Any], Any]  # Takes a tool's name and its arguments.
Seeds = Sequence[int] | dict[str, list[int]]  # The same for every case, or a list for each.


class LeftRecording(BaseException):
    """Stops a replay. Not an Exception, so an agent that catches every error can't hide it."""


class Session:
    """One agent run. Give the agent this model and these tools instead of its own."""

    def __init__(self, model: Any, seed: int, kinds: dict[str, str], allow_changes: bool = False):
        self.model = RecordedModel(model, self)
        self.seed = seed
        self.steps: list[Step] = []
        self.problem: Exception | None = None
        self.left: str | None = None
        self.kinds = kinds
        self._allow_changes = allow_changes
        self._final_state: Callable[[], Any] | None = None

    def tools(self, real: ToolCaller | None = None, *, fake: ToolCaller | None = None) -> "Tools":
        """real and fake are functions that take a tool's name and its arguments."""
        return Tools(self, real, fake)

    def final_state_from(self, function: Callable[[], Any]) -> None:
        """Say how to read what the agent did. It is read at the end, even after a crash."""
        self._final_state = function

    def read_final_state(self, crash: str | None = None) -> Any:
        if self._final_state is None:
            before = f". It crashed before that: {crash}" if crash else ""
            raise SettingsError(
                f"The agent's run function must call session.final_state_from(...){before}"
            )
        return copy_json(self._final_state(), "The final state")

    def check_answers(self, messages: list[dict[str, Any]]) -> None:
        """A replay looks here for tool answers that didn't come from session.tools()."""

    def leave(self, reason: str) -> NoReturn:
        self.left = self.left or reason
        raise LeftRecording(self.left)

    def stop_if_left(self) -> None:
        if self.left:
            raise LeftRecording(self.left)

    def check_offered(self, tools: Iterable[dict[str, Any]]) -> None:
        missing = {tool["function"]["name"] for tool in tools} - self.kinds.keys()
        if missing:
            raise SettingsError(
                f"Add these tools to [tools] in caveat.toml: {', '.join(sorted(missing))}. "
                'Each is "reads", "changes" or "fake"'
            )

    def choose(
        self, name: str, real: ToolCaller | None, fake: ToolCaller | None
    ) -> tuple[ToolCaller, str]:
        """Which function answers this call, and whether it is the real tool or the fake."""
        kind = self.kinds.get(name)
        if kind == "changes" and not self._allow_changes:
            raise SettingsError(changes_message([name]))
        if kind in ("reads", "changes"):
            if real is None:
                raise SettingsError(f'{name} is "{kind}", but session.tools() got no real tools')
            return real, "real"
        # A tool marked fake, or a name the model made up. The real tools never see either.
        if fake is None:
            problem = 'is marked "fake"' if kind else "is not in [tools] in caveat.toml"
            raise SettingsError(f"{name} {problem}, but session.tools() got no fake")
        return fake, "fake"

    @contextmanager
    def recording(self, step: Step) -> Iterator[None]:
        """Adds this step, with its time and any error."""
        self.steps.append(step)
        started = time.perf_counter()
        try:
            yield
        except Exception as error:
            step.error = f"{type(error).__name__}: {error}"
            if step.type == "tool":
                step.error_type = f"{type(error).__module__}.{type(error).__qualname__}"
                try:
                    step.error_args = copy_json(list(error.args), "The error")
                except SettingsError:
                    pass  # A replay then stops here, because it can't raise the same error.
            raise
        finally:
            step.seconds = round(time.perf_counter() - started, 3)

    @contextmanager
    def watching(self) -> Iterator[None]:
        """Remembers problems that aren't the agent's behaviour, even if the agent hides them."""
        try:
            yield
        except (ModelError, SettingsError) as error:
            self.problem = self.problem or error
            raise


class RecordedModel:
    def __init__(self, model: Any, session: Session):
        self._model = model
        self._session = session

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]] = (),
        **settings: Any,
    ) -> Reply:
        with self._session.watching():
            self._session.stop_if_left()
            self._session.check_offered(tools)
            step = ModelStep(
                messages=copy_json(list(messages), "The conversation"),
                tools=copy_json(list(tools), "The list of tools"),
                settings=copy_json(settings, "The model settings"),
            )
            self._session.check_answers(step.messages)
            with self._session.recording(step):
                reply = self._model.chat(messages, tools, **settings)
            step.reply = copy_json(reply.message, "The model's reply")
            step.finish_reason = reply.finish_reason
            step.prompt_tokens, step.output_tokens = reply.prompt_tokens, reply.output_tokens
            return reply


class Tools:
    def __init__(self, session: Session, real: ToolCaller | None, fake: ToolCaller | None):
        self._session = session
        self._real = real
        self._fake = fake

    def call(self, name: str, arguments: Any) -> Any:
        with self._session.watching():
            function, source = self._session.choose(name, self._real, self._fake)
            copied = copy_json(arguments, f"The input of {name}")
            step = ToolStep(name=name, arguments=copied, source=source)
            with self._session.recording(step):
                result = function(name, arguments)
            step.result = copy_json(result, f"The answer of {name}")
            return result


def copy_json(value: Any, what: str) -> Any:
    """The value as it is now, in the form it will be saved. The agent may change it later."""
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError, RecursionError) as error:
        raise SettingsError(f"{what} can't be saved as JSON: {error}") from error


def changes_message(names: Iterable[str]) -> str:
    return (
        f"These tools change something for real: {', '.join(names)}. Give them a fake, or use "
        "--allow-changes if they may really run while recording"
    )


def load_agent(settings: Settings) -> Callable[[Session, dict[str, Any]], None]:
    module_name, function_name = settings.agent.run.split(":")
    if str(Path.cwd()) not in sys.path:
        sys.path.insert(0, str(Path.cwd()))
    try:
        return getattr(importlib.import_module(module_name), function_name)
    except (ImportError, AttributeError) as error:
        raise SettingsError(
            f"agent.run is {settings.agent.run}, but that can't be loaded: {error}. "
            "Run caveat from the folder that contains the agent"
        ) from error


def make_redactor(settings: Settings) -> Redactor:
    return Redactor(load_key(Path.cwd()), settings.secrets.patterns)


def run_once(agent: Callable, session: Session, settings: Settings, case: dict) -> Run:
    start = Start(
        agent=settings.agent.name,
        case=case["name"],
        seed=session.seed,
        model=settings.model.name,
        started=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    started, crash = time.perf_counter(), None
    try:
        agent(session, copy.deepcopy(case))
    except LeftRecording:
        pass  # The session knows why.
    except Exception as error:
        crash = f"{type(error).__name__}: {error}"
    seconds = round(time.perf_counter() - started, 3)
    if session.problem:
        raise session.problem  # The model or the settings failed, so this is not a real run.
    end = End(
        final_state=session.read_final_state(crash),
        error=crash,
        left_recording=session.left,
        seconds=seconds,
    )
    return Run(start=start, steps=session.steps, end=end)


def run_all(
    settings: Settings,
    make_session: Callable[[dict, int], Session],
    seeds: Seeds,
    at_once: int,
    folder: Path,
    redactor: Redactor,
    show: Callable[[Run], None],
) -> Path:
    """Runs the cases with these seeds and saves the runs in this folder."""
    agent, cases = load_agent(settings), load_cases(settings.agent.cases)
    if any(redactor.clean(case["name"]) != case["name"] for case in cases):
        raise SettingsError("A case name looks like a secret, and file names show it. Change it")
    unfinished = folder.with_name(folder.name + ".part")
    unfinished.mkdir(parents=True)

    def job(case: dict, seed: int) -> Run:
        run = run_once(agent, make_session(case, seed), settings, case)
        return save_run(run, unfinished / f"{case['name']}-{seed}.jsonl", redactor)

    with ThreadPoolExecutor(at_once) as pool:
        jobs = [
            pool.submit(job, case, seed)
            for case in cases
            for seed in (seeds.get(case["name"], []) if isinstance(seeds, dict) else seeds)
        ]
        try:
            for done in as_completed(jobs):
                show(done.result())
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    move(unfinished, folder)  # Only a complete set of runs gets its final name.
    return folder


def record(
    settings: Settings,
    model: Any,
    seeds: Sequence[int],
    at_once: int,
    allow_changes: bool = False,
    show: Callable[[Run], None] = lambda run: None,
) -> Path:
    """Records the working agent. Returns the folder with the recording."""

    def session(case: dict, seed: int) -> Session:
        return Session(model, seed, settings.tools, allow_changes)

    def new_folder() -> Path:
        return Path.cwd() / "runs" / settings.agent.name / f"{datetime.now():%Y-%m-%d_%H-%M-%S}"

    # The names must sort by time, so a second recording in the same second waits for the next one.
    while (folder := new_folder()).exists():
        time.sleep(0.1)
    return run_all(settings, session, seeds, at_once, folder, make_redactor(settings), show)
