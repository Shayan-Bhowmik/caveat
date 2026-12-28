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
from typing import Any

from caveat.model import ModelError, Reply
from caveat.redact import Redactor, load_key
from caveat.runs import End, ModelStep, Run, Start, Step, ToolStep, save_run
from caveat.settings import Settings, SettingsError, load_cases

ToolCaller = Callable[[str, Any], Any]  # Takes a tool's name and its arguments.


class Session:
    """One agent run. Give the agent this model and these tools instead of its own."""

    def __init__(self, model: Any, seed: int, kinds: dict[str, str], allow_changes: bool = False):
        self.model = RecordedModel(model, self)
        self.seed = seed
        self.steps: list[Step] = []
        self.problem: Exception | None = None
        self._kinds = kinds
        self._allow_changes = allow_changes
        self._final_state: Callable[[], Any] | None = None

    def tools(self, real: ToolCaller | None = None, *, fake: ToolCaller | None = None) -> "Tools":
        """real and fake are functions that take a tool's name and its arguments."""
        return Tools(self, real, fake)

    def final_state_from(self, function: Callable[[], Any]) -> None:
        """Say how to read what the agent did. It is read at the end, even after a crash."""
        self._final_state = function

    def read_final_state(self) -> Any:
        if self._final_state is None:
            raise SettingsError("The agent's run function must call session.final_state_from(...)")
        return _copy(self._final_state(), "The final state")

    def check_offered(self, tools: Iterable[dict[str, Any]]) -> None:
        missing = {tool["function"]["name"] for tool in tools} - self._kinds.keys()
        if missing:
            raise SettingsError(
                f"Add these tools to [tools] in caveat.toml: {', '.join(sorted(missing))}. "
                'Each is "reads", "changes" or "fake"'
            )

    def choose(
        self, name: str, real: ToolCaller | None, fake: ToolCaller | None
    ) -> tuple[ToolCaller, str]:
        """Which function answers this call, and whether it is the real tool or the fake."""
        kind = self._kinds.get(name)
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
            self._session.check_offered(tools)
            step = ModelStep(
                messages=_copy(list(messages), "The conversation"),
                tools=_copy(list(tools), "The list of tools"),
                settings=_copy(settings, "The model settings"),
            )
            with self._session.recording(step):
                reply = self._model.chat(messages, tools, **settings)
            step.reply = _copy(reply.message, "The model's reply")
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
            copied = _copy(arguments, f"The input of {name}")
            step = ToolStep(name=name, arguments=copied, source=source)
            with self._session.recording(step):
                result = function(name, arguments)
            step.result = _copy(result, f"The answer of {name}")
            return result


def _copy(value: Any, what: str) -> Any:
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


def run_once(
    agent: Callable, model: Any, settings: Settings, case: dict, seed: int, allow_changes: bool
) -> Run:
    session = Session(model, seed, settings.tools, allow_changes)
    start = Start(
        agent=settings.agent.name,
        case=case["name"],
        seed=seed,
        model=settings.model.name,
        started=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    started, crash = time.perf_counter(), None
    try:
        agent(session, copy.deepcopy(case))
    except Exception as error:
        crash = f"{type(error).__name__}: {error}"
    seconds = round(time.perf_counter() - started, 3)
    if session.problem:
        raise session.problem  # The model or the settings failed, so this is not a real run.
    end = End(final_state=session.read_final_state(), error=crash, seconds=seconds)
    return Run(start=start, steps=session.steps, end=end)


def record(
    settings: Settings,
    model: Any,
    runs: int,
    at_once: int,
    allow_changes: bool = False,
    show: Callable[[Run], None] = lambda run: None,
) -> Path:
    """Runs every case with seeds 1 to runs. Returns the folder with the recording."""
    agent, cases = load_agent(settings), load_cases(settings.agent.cases)
    redactor = Redactor(load_key(Path.cwd()), settings.secrets.patterns)
    if any(redactor.clean(case["name"]) != case["name"] for case in cases):
        raise SettingsError("A case name looks like a secret, and file names show it. Change it")
    folder = Path.cwd() / "runs" / settings.agent.name / f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
    unfinished = folder.with_name(folder.name + ".part")
    unfinished.mkdir(parents=True)

    def job(case: dict, seed: int) -> Run:
        run = run_once(agent, model, settings, case, seed, allow_changes)
        return save_run(run, unfinished / f"{case['name']}-{seed}.jsonl", redactor)

    with ThreadPoolExecutor(at_once) as pool:
        jobs = [pool.submit(job, case, seed) for case in cases for seed in range(1, runs + 1)]
        try:
            for done in as_completed(jobs):
                show(done.result())
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    unfinished.rename(folder)  # Only a complete recording gets its final name.
    return folder
