# Copyright (c) 2026 commons-research
"""Smoke test against the real Zenodo records; run with ``pytest -m network``."""

from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from msnlib_with_ms1.cli import main

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.network

LIBRARY_FILE = "20241003_otavapep_neg_ms2.mgf"


def _headers(path: Path) -> list[dict[str, str]]:
    """Each entry's ``KEY=value`` lines, first occurrence of a key wins."""
    entries: list[dict[str, str]] = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            text = line.strip()
            if text == "BEGIN IONS":
                entries.append({})
            elif "=" in text and text != "END IONS":
                key, _, value = text.partition("=")
                entries[-1].setdefault(key, value)
    return entries


def test_download_and_enrich_otavapep(tmp_path: Path) -> None:
    runner = CliRunner()
    data_dir_args = ["--data-dir", str(tmp_path)]

    downloaded = runner.invoke(
        main, ["download", *data_dir_args, "--library", "otavapep"]
    )
    assert downloaded.exit_code == 0, downloaded.output
    enriched = runner.invoke(main, ["enrich", *data_dir_args, "--jobs", "2"])
    assert enriched.exit_code == 0, enriched.output

    library_spectra = _headers(tmp_path / "libraries" / LIBRARY_FILE)
    enriched_file = LIBRARY_FILE.replace(".mgf", "_with_ms1.mgf")
    entries = _headers(tmp_path / "output" / enriched_file)
    ms1 = [entry for entry in entries if entry["MSLEVEL"] == "1"]
    ms2 = [entry for entry in entries if entry["MSLEVEL"] != "1"]
    assert library_spectra
    assert [e["MSNLIB_FEATURE_ID"] for e in ms2] == [
        e["FEATURE_ID"] for e in library_spectra
    ]
    # Most Features have an MS1 window: over half the Library spectra.
    assert len(ms1) > len(library_spectra) / 2
