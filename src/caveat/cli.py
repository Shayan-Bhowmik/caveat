"""The caveat command."""

import sys
import traceback
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from caveat import blame as blaming
from caveat import doctor as pc
from caveat import github, server, starter
from caveat import report as reporting
from caveat import share as sharing
from caveat.lock import AGAIN, changes_since, lock_file, read_lock, write_lock
from caveat.model import Model, ModelError
from caveat.record import changes_message, load_agent, make_redactor
from caveat.record import record as record_runs
from caveat.replay import latest_recording, load_runs, score
from caveat.runs import Run, RunFileError
from caveat.settings import SettingsError
from caveat.suite import (
    check_copy_works,
    compare,
    describe_recording,
    find_old,
    model_identity,
    new_side,
    open_recording,
    report_lines,
    tested_side,
)
from caveat.versions import check_imports, working_version
from caveat.worker import run_version

EXIT = {"pass": 0, "block": 1, "unsure": 2}  # 3 is an error.
# A mistyped option normally exits with 2, which would look like Unsure. This is UsageError.
typer.BadParameter.__base__.exit_code = 3
PROBLEMS = (
    SettingsError,
    server.ServerError,
    ModelError,
    RunFileError,
    sharing.ShareError,
    OSError,
)
Config = Annotated[Path, typer.Option(help="The settings file.")]

app = typer.Typer(help="Find the edit that broke your AI agent.", no_args_is_help=True)
model_app = typer.Typer(help="Control the local model server.", no_args_is_help=True)
app.add_typer(model_app, name="model")


def _print_version(wanted: bool) -> None:
    if wanted:
        typer.echo(f"caveat {version('caveat')}")
        raise typer.Exit()


@app.callback()
def main(
    show_version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    pass


@app.command()
def doctor() -> None:
    """Check that this PC is ready. Exits with 1 if something is missing."""
    results = pc.check_pc(pc.project_root())
    for result in results:
        typer.echo(f"{'ok     ' if result.ok else 'MISSING'}  {result.name}: {result.detail}")
    if not all(result.ok for result in results):
        typer.echo("\nNot ready yet. See the MISSING lines above.")
        raise typer.Exit(1)
    typer.echo("\nReady.")


def _fail(error: Exception) -> NoReturn:
    typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(3)


def _describe(state: server.Running) -> str:
    return f"{state.model} at {state.url}, up to {state.runs_at_once} runs at once"


def _show_run(run: Run) -> None:
    ending = f", CRASHED: {run.end.error}" if run.end.error else ""
    if run.end.left_recording:
        ending = f", LEFT THE RECORDING: {run.end.left_recording}"
    typer.echo(
        f"{run.start.case}, seed {run.start.seed}: {len(run.steps)} steps, {run.tokens} tokens, "
        f"{run.end.seconds:.1f} s{ending}"
    )


@app.command()
def record(
    runs: Annotated[int, typer.Option(min=1, help="Runs for each case.")] = 5,
    config: Config = Path("caveat.toml"),
    allow_changes: Annotated[
        bool, typer.Option("--allow-changes", help='Let tools marked "changes" really run.')
    ] = False,
) -> None:
    """Save runs of the working agent, then replay it to get a fair baseline."""
    root = pc.project_root()
    try:
        agent = working_version(config)
        settings = agent.settings
        real_changes = [name for name, kind in settings.tools.items() if kind == "changes"]
        if real_changes and not allow_changes:
            raise SettingsError(changes_message(real_changes))
        check_imports(Path.cwd(), agent, load_agent(settings))
        with server.borrowed(root, settings.model.name) as state:
            model, seeds, at_once = Model(state.url), range(1, runs + 1), state.runs_at_once
            build = server.build(state.url)
            typer.echo("Recording the agent ...")
            folder = record_runs(settings, model, seeds, at_once, allow_changes, _show_run)
            check_imports(Path.cwd(), agent)
            typer.echo(f"Saved to {folder}\n\nReplaying the same agent ...")
            copy, live = agent.copy_to(folder / "version"), load_runs(folder)
            baseline = folder / "baseline"
            # In the copy, like every later test. Otherwise the two sides could find other files.
            run_version(
                copy,
                baseline,
                cases=(copy.folder / settings.agent.cases).resolve(),
                patterns=settings.secrets.patterns,
                recording=folder.resolve(),
                seeds={name: list(seeds) for name in live},
                url=state.url,
                at_once=at_once,
            )
            replayed = load_runs(baseline)
            check_copy_works(live, replayed)
            describe_recording(folder, agent, root, build)
    except PROBLEMS as error:
        _fail(error)
    result = score(run for runs in replayed.values() for run in runs)
    typer.echo(f"Saved to {baseline}\n\nReplay score: {result}")


@app.command()
def test(
    against: Annotated[
        str | None,
        typer.Option(help="A Git commit, branch or tag to compare with, not the recorded agent."),
    ] = None,
    config: Config = Path("caveat.toml"),
) -> None:
    """Compare the changed agent with the working one. Exits with 0 Pass, 1 Block or 2 Unsure."""
    root = pc.project_root()
    try:
        changed = working_version(config)
        folder = latest_recording(changed.settings.agent.name)
        recording = open_recording(folder)
        old = find_old(folder, recording, root, against)
        new = new_side(folder, changed)
        name = against or f"the recording {folder.name}"
        result = compare(folder, recording, old, new, root, name)
        model = model_identity(root, new.version.settings.model.name)
        write_lock(lock_file(new.version, Path.cwd()), new.version, model, result)
    except PROBLEMS as error:
        _fail(error)
    except KeyboardInterrupt:
        _fail(RuntimeError("Stopped. There is no verdict"))
    typer.echo("\n" + "\n".join(report_lines(result)))
    raise typer.Exit(EXIT[result["verdict"]])


@app.command()
def blame(
    against: Annotated[
        str | None,
        typer.Option(help="The same as for the test, if you used it there."),
    ] = None,
    config: Config = Path("caveat.toml"),
    budget: Annotated[
        int, typer.Option(min=1, help="The most new runs, not counting the test itself.")
    ] = blaming.BUDGET,
) -> None:
    """Find the edit that caused a Block. Exits with 0 if it is found, or 2 if it isn't clear."""
    root = pc.project_root()
    try:
        changed = working_version(config)
        folder = latest_recording(changed.settings.agent.name)
        recording = open_recording(folder)
        old = find_old(folder, recording, root, against)
        new = tested_side(folder, changed) or new_side(folder, changed)
        name = against or f"the recording {folder.name}"
        result = compare(folder, recording, old, new, root, name)
        if result["verdict"] != "block":
            typer.echo(f"\nThe verdict is {result['verdict'].upper()}. Blame needs a BLOCK")
            raise typer.Exit(EXIT[result["verdict"]])
        found = blaming.blame(folder, old, new, result, root, budget)
        model = model_identity(root, new.version.settings.model.name)
        file = lock_file(new.version, Path.cwd())
        write_lock(file, new.version, model, result, blaming.cause(found))
    except PROBLEMS as error:
        _fail(error)
    except KeyboardInterrupt:
        _fail(RuntimeError("Stopped. The finished runs are kept, so the same command carries on"))
    typer.echo("\n" + "\n".join(blaming.report_lines(found)))
    raise typer.Exit(2 if found["ending"] == "unknown" else 0)


@app.command()
def report(config: Config = Path("caveat.toml")) -> None:
    """Make a web page of the last test, and of blame if you ran it. It opens offline."""
    try:
        now = working_version(config)
        folder = latest_recording(now.settings.agent.name)
        place = reporting.last_test(folder)
        page = reporting.save(reporting.build(folder, place, now), place)
    except PROBLEMS as error:
        _fail(error)
    typer.echo(f"Saved to {page.resolve()}\nDouble-click it to open it. The data is in report.json")


@app.command()
def login() -> None:
    """Save an upload token for `caveat share`. Nothing else needs it."""
    typer.echo(f"Create an upload token at {sharing.SITE}/account and paste it here.")
    try:
        # A cancelled question normally exits with 1, which would look like Block.
        file = sharing.save_token(typer.prompt("Token (stays hidden)", hide_input=True).strip())
    except typer.Abort:
        _fail(RuntimeError("Stopped. Nothing was saved"))
    except PROBLEMS as error:
        _fail(error)
    typer.echo(f"Saved to {file}. Git ignores it. Next: caveat share")


@app.command()
def share(config: Config = Path("caveat.toml")) -> None:
    """Upload the report of the last test and print its link. Asks first."""
    try:
        token = sharing.load_token()
        now = working_version(config)
        folder = latest_recording(now.settings.agent.name)
        place = reporting.last_test(folder)
        report = reporting.build(folder, place, now)
        report = sharing.clean(report, make_redactor(now.settings))
        body = sharing.body_of(report)
        page = reporting.save(report, place)  # Exactly what would be uploaded.
        typer.echo("This will be uploaded:")
        for line in sharing.describe(report, len(body)):
            typer.echo(f"  {line}")
        typer.echo(
            f"\nLook at it first: {page.resolve()}\n"
            "Keys, passwords, emails and card numbers were removed again. Names, addresses and "
            "other private text are still in it.\n"
            "Anyone with the link can read it."
        )
        if not typer.confirm("Upload it?"):
            typer.echo("Nothing was uploaded")
            return
        link = sharing.upload(body, token, typer.echo)
    except typer.Abort:
        _fail(RuntimeError("Stopped. Nothing was uploaded"))
    except KeyboardInterrupt:
        _fail(RuntimeError("Stopped. The report may have been uploaded already"))
    except PROBLEMS as error:
        _fail(error)
    typer.echo(f"\n{link}")


@app.command()
def verify(
    config: Config = Path("caveat.toml"),
    on_github: Annotated[
        bool, typer.Option("--github", help="Also write a summary for a pull request.")
    ] = False,
) -> None:
    """Check that caveat.lock belongs to the files as they are now, and that the test passed."""
    try:
        now = working_version(config)
        lock = read_lock(lock_file(now, Path.cwd()))
        model = model_identity(pc.project_root(), now.settings.model.name)
        changes = changes_since(lock, now, model)
    except PROBLEMS as error:
        if on_github:
            github.show_problem(str(error))
        _fail(error)
    if on_github:
        github.show_changes(changes) if changes else github.show_result(lock, now)
    if changes:
        _fail(RuntimeError("Changed after the test:\n  " + "\n  ".join(changes) + f"\n{AGAIN}"))
    typer.echo(f"Tested on {lock.tested} and unchanged since. Verdict: {lock.verdict.upper()}")
    raise typer.Exit(EXIT[lock.verdict])


@app.command()
def init(
    folder: Annotated[Path, typer.Argument(help="Where to create it.")] = Path("."),
) -> None:
    """Create a starter project with a sample refund agent."""
    try:
        files = starter.create(folder)
    except PROBLEMS as error:
        _fail(error)
    typer.echo("Created:\n" + "\n".join(f"  {file.as_posix()}" for file in files))
    typer.echo(
        f"\nNext, in {folder.resolve()}:\n"
        "  caveat doctor    check the model and the graphics card\n"
        "  caveat record    save runs of the working agent\n"
        "  Then change a rule in agents/refund/prompt.txt\n"
        "  caveat test      see whether the change broke the agent"
    )


@model_app.command("start")
def model_start(
    small: Annotated[bool, typer.Option("--small", help="Use Qwen3.5-2B, not 4B.")] = False,
    runs: Annotated[int, typer.Option(min=1, max=8, help="Runs at once.")] = server.RUNS_AT_ONCE,
) -> None:
    """Start the model server and wait until it is ready."""
    typer.echo("Starting. This can take a minute ...")
    try:
        state = server.start(pc.project_root(), server.MODELS[1 if small else 0], runs)
    except server.ServerError as error:
        _fail(error)
    typer.echo(f"Running: {_describe(state)}")


@model_app.command("stop")
def model_stop() -> None:
    """Stop the model server and free the graphics card."""
    try:
        state = server.stop(pc.project_root())
    except server.ServerError as error:
        _fail(error)
    typer.echo(f"Stopped {state.model}" if state else "The model server was not running")


@model_app.command("status")
def model_status() -> None:
    """Show whether the model server is running."""
    try:
        state = server.running(pc.project_root())
    except server.ServerError as error:
        _fail(error)
    if state is None:
        typer.echo("Not running")
    elif server.is_ready(state.url):
        typer.echo(f"Running: {_describe(state)}")
    else:
        typer.echo(f"Started but not answering: {_describe(state)}. Try 'caveat model stop'")


def run() -> None:
    """The `caveat` command. A bug in Caveat must not end with 1, which means Block."""
    try:
        app()
    except Exception:
        traceback.print_exc()
        sys.exit(3)
