"""The caveat command."""

from importlib.metadata import version
from typing import Annotated, NoReturn

import typer

from caveat import doctor as pc
from caveat import server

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
