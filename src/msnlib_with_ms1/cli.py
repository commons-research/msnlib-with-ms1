# Copyright (c) 2026 commons-research
"""The ``msnlib-with-ms1`` command line interface."""

from pathlib import Path

import click


def _non_empty_path(_ctx: click.Context, _param: click.Parameter, value: str) -> Path:
    if not value:
        msg = "must not be empty"
        raise click.BadParameter(msg)
    return Path(value)


data_dir_option = click.option(
    "--data-dir",
    required=True,
    envvar="MSNLIB_WITH_MS1_DATA_DIR",
    show_envvar=True,
    type=click.Path(file_okay=False),
    callback=_non_empty_path,
    help="Directory holding all downloaded and generated data.",
)
"""The data directory every command requires; passes it as ``data_dir``."""


@click.group()
def main() -> None:
    """Republish MSnLib's MS2 spectral libraries with their MS1 windows."""
