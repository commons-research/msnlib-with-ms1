# Copyright (c) 2026 commons-research
"""The ``msnlib-with-ms1`` command line interface."""

from pathlib import Path

import click

from msnlib_with_ms1 import download as _download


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


@main.command()
@data_dir_option
@click.option("--sandbox", is_flag=True, help="Fetch from sandbox.zenodo.org instead.")
@click.option(
    "--library",
    "libraries",
    multiple=True,
    help="Download only this Library (e.g. otavapep); repeatable.",
)
@click.option("--zenodo-url", hidden=True)
def download(
    data_dir: Path,
    *,
    sandbox: bool,
    libraries: tuple[str, ...],
    zenodo_url: str | None,
) -> None:
    """Fetch the MSnLib library files and the zipped Raw-file archives."""
    if zenodo_url is None:
        zenodo_url = (
            _download.SANDBOX_ZENODO_URL if sandbox else _download.PRODUCTION_ZENODO_URL
        )
    try:
        _download.download(data_dir, zenodo_url, list(libraries))
    except (
        _download.ChecksumMismatchError,
        _download.UnknownLibraryError,
    ) as error:
        raise click.ClickException(str(error)) from error
