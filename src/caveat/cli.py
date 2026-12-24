"""The caveat command."""

from importlib.metadata import version
from typing import Annotated

import typer

from caveat import doctor as pc

app = typer.Typer(help="Find the edit that broke your AI agent.", no_args_is_help=True)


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
