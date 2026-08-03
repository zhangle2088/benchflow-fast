"""Public BenchFlow Fast CLI with one mounted-only evaluation path."""

from __future__ import annotations

import sys
from typing import Annotated

import typer

from benchflow import __version__
from benchflow.cli.main import eval_run

_TAGLINE = "Mounted-only ACP agent benchmarks on Apple Container or Docker."

app = typer.Typer(name="bff", help=_TAGLINE, no_args_is_help=True)
eval_app = typer.Typer(help="Run mounted BFF evaluations.")
eval_app.command("run")(eval_run)
app.add_typer(eval_app, name="eval")

FAST_DEFAULT_MAP = {"eval": {"run": {"provisioning": "mounted"}}}


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"benchflow-fast {__version__}")
        raise typer.Exit()


@app.callback()
def _cli_main(
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = None,
) -> None:
    """Run BenchFlow Fast through its mounted-only entry point."""


def main() -> None:
    if any(
        arg == "--provisioning" or arg.startswith("--provisioning=")
        for arg in sys.argv[1:]
    ):
        raise typer.BadParameter(
            "bff is mounted-only; remove --provisioning and choose only "
            "--sandbox apple-container|docker"
        )
    if any(
        arg == "--source-env" or arg.startswith("--source-env=")
        for arg in sys.argv[1:]
    ):
        raise typer.BadParameter(
            "bff does not support hosted environments; provide a BFF task directory"
        )
    app(default_map=FAST_DEFAULT_MAP)
