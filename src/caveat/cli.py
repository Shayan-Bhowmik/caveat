"""The caveat command."""

from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from caveat import doctor as pc
from caveat import server
from caveat.model import Model, ModelError
from caveat.record import changes_message
from caveat.record import record as record_runs
from caveat.replay import load_runs, replay, score
from caveat.runs import Run, RunFileError
from caveat.settings import SettingsError, load_settings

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
    config: Annotated[Path, typer.Option(help="The settings file.")] = Path("caveat.toml"),
    allow_changes: Annotated[
        bool, typer.Option("--allow-changes", help='Let tools marked "changes" really run.')
    ] = False,
) -> None:
    """Save runs of the working agent, then replay it to get a fair baseline."""
    root = pc.project_root()
    try:
        settings = load_settings(config)
        real_changes = [name for name, kind in settings.tools.items() if kind == "changes"]
        if real_changes and not allow_changes:
            raise SettingsError(changes_message(real_changes))
        with server.borrowed(root, settings.model.name) as state:
            model, seeds, at_once = Model(state.url), range(1, runs + 1), state.runs_at_once
            typer.echo("Recording the agent ...")
            folder = record_runs(settings, model, seeds, at_once, allow_changes, _show_run)
            typer.echo(f"Saved to {folder}\n\nReplaying the same agent ...")
            baseline = folder / "baseline"
            replay(settings, model, folder, baseline, seeds, at_once, _show_run)
            replayed = [run for case in load_runs(baseline).values() for run in case]
    except (SettingsError, server.ServerError, ModelError, RunFileError, OSError) as error:
        _fail(error)
    typer.echo(f"Saved to {baseline}\n\nReplay score: {score(replayed)}")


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
