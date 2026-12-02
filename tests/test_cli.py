# Copyright (c) 2026 commons-research

from typing import TYPE_CHECKING

import click
from click.testing import CliRunner

from msnlib_with_ms1.cli import data_dir_option

if TYPE_CHECKING:
    from pathlib import Path


@click.command()
@data_dir_option
def probe(data_dir: Path) -> None:
    click.echo(data_dir)


def test_fails_without_data_dir() -> None:
    result = CliRunner().invoke(probe, [], env={"MSNLIB_WITH_MS1_DATA_DIR": None})

    assert result.exit_code == click.UsageError.exit_code
    assert (
        "Missing option '--data-dir' (env var: 'MSNLIB_WITH_MS1_DATA_DIR')."
        in result.output
    )


def test_rejects_empty_data_dir() -> None:
    result = CliRunner().invoke(probe, ["--data-dir", ""])

    assert result.exit_code == click.UsageError.exit_code
    assert "Invalid value for '--data-dir'" in result.output
    assert "must not be empty" in result.output


def test_reads_data_dir_from_environment(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        probe, [], env={"MSNLIB_WITH_MS1_DATA_DIR": str(tmp_path)}
    )

    assert result.exit_code == 0
    assert result.output == f"{tmp_path}\n"
