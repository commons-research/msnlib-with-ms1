# Copyright (c) 2026 commons-research
"""The ``msnlib-with-ms1`` command line interface."""

import json
import os
from pathlib import Path

import click
from dotenv import find_dotenv, load_dotenv

from msnlib_with_ms1 import download as _download
from msnlib_with_ms1 import enrich as _enrich
from msnlib_with_ms1 import upload as _upload

load_dotenv(find_dotenv(usecwd=True))
"""Fill unset environment variables from the nearest ``.env`` above the cwd."""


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


def _zenodo_url(zenodo_url: str | None, *, sandbox: bool) -> str:
    """Return the hidden --zenodo-url if given, else the --sandbox-selected URL."""
    if zenodo_url is not None:
        return zenodo_url
    return _download.SANDBOX_ZENODO_URL if sandbox else _download.PRODUCTION_ZENODO_URL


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
    type=click.Choice(sorted(_download.ARCHIVE_STEMS)),
    help="Download only this Library; repeatable.",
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
    zenodo_url = _zenodo_url(zenodo_url, sandbox=sandbox)
    try:
        _download.download(data_dir, zenodo_url, list(libraries))
    except _download.ChecksumMismatchError as error:
        raise click.ClickException(str(error)) from error


@main.command()
@data_dir_option
@click.option(
    "--jobs",
    type=click.IntRange(min=1),
    default=1,
    show_default=True,
    help="Worker processes, each taking one MSnLib library file at a time; "
    "1 runs in-process.",
)
def enrich(data_dir: Path, jobs: int) -> None:
    """Write the Enriched library files and the run report into output/."""
    try:
        counts = _enrich.enrich(data_dir, jobs)
    except _enrich.EnrichError as error:
        raise click.ClickException(str(error)) from error
    report = {
        "library_record_id": _download.LIBRARY_RECORD_ID,
        "raw_data_record_id": _download.RAW_DATA_RECORD_ID,
        "files": {name: vars(c) for name, c in counts.items()},
    }
    _enrich.write_atomically(
        data_dir / "output" / _enrich.REPORT_NAME, json.dumps(report, indent=2) + "\n"
    )


@main.command()
@data_dir_option
@click.option("--sandbox", is_flag=True, help="Upload to sandbox.zenodo.org instead.")
@click.option("--zenodo-url", hidden=True)
def upload(data_dir: Path, *, sandbox: bool, zenodo_url: str | None) -> None:
    """Create a draft Zenodo deposition of output/; never publish it.

    The Zenodo token is read from the ZENODO_ACCESS_TOKEN environment variable,
    or ZENODO_ACCESS_TOKEN_SANDBOX with --sandbox; a .env file may set either.
    """
    zenodo_url = _zenodo_url(zenodo_url, sandbox=sandbox)
    token_var = "ZENODO_ACCESS_TOKEN_SANDBOX" if sandbox else "ZENODO_ACCESS_TOKEN"
    token = os.environ.get(token_var)
    if not token:
        msg = f"{token_var} is not set"
        raise click.ClickException(msg)
    try:
        url = _upload.upload(data_dir, zenodo_url, token)
    except _upload.UploadError as error:
        raise click.ClickException(str(error)) from error
    click.echo(url)
