# Copyright (c) 2026 commons-research

import hashlib
import io
import zipfile
from typing import TYPE_CHECKING

import click
import pytest
from click.testing import CliRunner, Result

from msnlib_with_ms1.cli import main
from msnlib_with_ms1.download import (
    ARCHIVE_STEMS,
    LIBRARY_RECORD_ID,
    RAW_DATA_RECORD_ID,
    RecordFile,
    msnlib_library_files,
    raw_file_archives,
)

if TYPE_CHECKING:
    from pathlib import Path

    from pytest_httpserver import HTTPServer

LIBRARY_RECORD_FILES = {
    "20241003_otavapep_neg_ms2.mgf": b"BEGIN IONS\nEND IONS\n",
    "20241003_otavapep_neg_msn.mgf": b"not wanted",
}
ARCHIVE_BYTES = io.BytesIO()
with zipfile.ZipFile(ARCHIVE_BYTES, "w") as archive:
    archive.writestr("run.mzML", "<mzML/>")
RAW = {"otavapep_neg.zip": ARCHIVE_BYTES.getvalue()}


def _serve(
    server: HTTPServer,
    record_id: int,
    files: dict[str, bytes],
    md5s: dict[str, str] | None = None,
) -> None:
    md5s = md5s or {}
    entries = []
    for key, content in files.items():
        path = f"/files/{record_id}/{key}"
        server.expect_request(path).respond_with_data(content)
        md5 = md5s.get(key, hashlib.md5(content).hexdigest())  # noqa: S324
        entries.append(
            {
                "key": key,
                "checksum": f"md5:{md5}",
                "links": {"self": server.url_for(path)},
            }
        )
    server.expect_request(f"/api/records/{record_id}").respond_with_json(
        {"files": entries}
    )


def _run(server: HTTPServer, data_dir: Path, *libraries: str) -> Result:
    return CliRunner().invoke(
        main,
        [
            "download",
            "--data-dir",
            str(data_dir),
            "--zenodo-url",
            server.url_for("/"),
            *(arg for library in libraries for arg in ("--library", library)),
        ],
    )


def _downloads(server: HTTPServer) -> list[str]:
    return [r.path for r, _ in server.log if r.path.startswith("/files/")]


def test_downloads_msnlib_library_files_and_raw_file_archives(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, LIBRARY_RECORD_FILES)
    _serve(httpserver, RAW_DATA_RECORD_ID, RAW)

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "libraries").iterdir()) == [
        "20241003_otavapep_neg_ms2.mgf"
    ]
    assert sorted(p.name for p in (tmp_path / "mzml").iterdir()) == ["otavapep_neg.zip"]
    assert (tmp_path / "mzml" / "otavapep_neg.zip").read_bytes() == RAW[
        "otavapep_neg.zip"
    ]


def test_shows_download_progress(httpserver: HTTPServer, tmp_path: Path) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, LIBRARY_RECORD_FILES)
    _serve(httpserver, RAW_DATA_RECORD_ID, RAW)

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 0, result.output
    assert "Downloading to" in result.stderr


def test_skips_valid_file_on_disk(httpserver: HTTPServer, tmp_path: Path) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, LIBRARY_RECORD_FILES)
    _serve(httpserver, RAW_DATA_RECORD_ID, RAW)
    (tmp_path / "mzml").mkdir()
    (tmp_path / "mzml" / "otavapep_neg.zip").write_bytes(RAW["otavapep_neg.zip"])

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 0, result.output
    assert _downloads(httpserver) == [
        f"/files/{LIBRARY_RECORD_ID}/20241003_otavapep_neg_ms2.mgf"
    ]


def test_corrupt_file_on_disk_is_deleted_and_named(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, LIBRARY_RECORD_FILES)
    _serve(httpserver, RAW_DATA_RECORD_ID, RAW)
    corrupt = tmp_path / "mzml" / "otavapep_neg.zip"
    corrupt.parent.mkdir()
    corrupt.write_bytes(b"truncated")

    result = _run(httpserver, tmp_path)

    assert result.exit_code == click.ClickException.exit_code
    assert str(corrupt) in result.output
    assert not corrupt.exists()


def test_downloaded_mismatch_is_deleted_and_named(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(
        httpserver,
        LIBRARY_RECORD_ID,
        LIBRARY_RECORD_FILES,
        md5s={"20241003_otavapep_neg_ms2.mgf": "0" * 32},
    )

    result = _run(httpserver, tmp_path)

    library_file = tmp_path / "libraries" / "20241003_otavapep_neg_ms2.mgf"
    assert result.exit_code == click.ClickException.exit_code
    assert str(library_file) in result.output
    assert not library_file.exists()


LIBRARY_FILE_PREFIXES = {
    "enamdisc": "20241003_enamdisc",
    "enammol": "20241003_enammol",
    "mcebio": "20241003_mcebio",
    "mcediv_50k_sub": "20250828_mcediv_50k_sub",
    "mcedrug": "20241003_mcedrug",
    "mcescaf": "20241003_mcescaf",
    "nihnp": "20241003_nihnp",
    "otavapep": "20241003_otavapep",
    "targetmol_hts_np": "20250828_targetmol_hts_np",
}
"""Library -> file-name prefix in the pinned library record, copied from Zenodo."""
LIBRARY_RECORD_KEYS = [
    f"{prefix}_{mode}_{level}.{ext}"
    for prefix in LIBRARY_FILE_PREFIXES.values()
    for mode in ("neg", "pos")
    for level in ("ms2", "msn")
    for ext in ("mgf", "json")
] + ["20250828_9libraries_only_detected_cleaned.parquet"]
EXPECTED_ARCHIVES = {
    "enamdisc": [
        "mzml_20240502_pluskal_enamdisc_MSn_negative.zip",
        "mzml_20240502_pluskal_enamdisc_MSn_positive.zip",
    ],
    "enammol": [
        "mzml_20240405_pluskal_enammol_MSn_negative.zip",
        "mzml_20240405_pluskal_enammol_MSn_positive.zip",
    ],
    "mcebio": [
        "20220601_mzml_mce_bioactive_positive.zip",
        "20230130_mzml_mce_bioactive_negative.zip",
    ],
    "mcediv_50k_sub": [
        "mzml_20241113_pluskal_mcediv_20k_MSn_negative.zip",
        "mzml_20241113_pluskal_mcediv_20k_MSn_positive.zip",
    ],
    "mcedrug": [
        "mzml_20240408_pluskal_mcedrug_MSn_negative.zip",
        "mzml_20240408_pluskal_mcedrug_MSn_positive.zip",
    ],
    "mcescaf": [
        "20231123_mzml_mce_scaffold_negative.zip",
        "20231123_mzml_mce_scaffold_positive.zip",
    ],
    "nihnp": [
        "20230404_mzml_pluskal_nih_negative.zip",
        "20230404_mzml_pluskal_nih_positive.zip",
    ],
    "otavapep": [
        "20231124_mzml_otavapep_negative.zip",
        "20231124_mzml_otavapep_positive.zip",
    ],
    "targetmol_hts_np": [
        "mzml_20241120_pluskal_targetmolnphts_MSn_negative.zip",
        "mzml_20241120_pluskal_targetmolnphts_MSn_positive.zip",
    ],
}
"""Library -> its two archives in the pinned raw-data record, copied from Zenodo."""
RAW_DATA_RECORD_KEYS = sorted(k for keys in EXPECTED_ARCHIVES.values() for k in keys)


def _listing(keys: list[str]) -> list[RecordFile]:
    return [RecordFile(key, f"http://x/{key}", "0" * 32) for key in keys]


def test_mapping_covers_exactly_the_record_libraries() -> None:
    assert sorted(ARCHIVE_STEMS) == sorted(LIBRARY_FILE_PREFIXES)


@pytest.mark.parametrize("library", sorted(LIBRARY_FILE_PREFIXES))
def test_library_selects_its_two_files_and_its_two_archives(library: str) -> None:
    files = msnlib_library_files(_listing(LIBRARY_RECORD_KEYS), [library])
    archives = raw_file_archives(_listing(RAW_DATA_RECORD_KEYS), [library])

    prefix = LIBRARY_FILE_PREFIXES[library]
    assert sorted(f.key for f in files) == [
        f"{prefix}_neg_ms2.mgf",
        f"{prefix}_pos_ms2.mgf",
    ]
    assert sorted(f.key for f in archives) == EXPECTED_ARCHIVES[library]


TWO_LIBRARIES = {
    "20241003_otavapep_neg_ms2.mgf": b"a",
    "20241003_otavapep_pos_ms2.mgf": b"b",
    "20241003_otavapep_pos_msn.mgf": b"c",
    "20241003_nihnp_neg_ms2.mgf": b"d",
    "20241003_mcebio_neg_ms2.mgf": b"e",
}
TWO_ARCHIVES = {
    "20231124_mzml_otavapep_negative.zip": b"1",
    "20231124_mzml_otavapep_positive.zip": b"2",
    "20230404_mzml_pluskal_nih_negative.zip": b"3",
    "20220601_mzml_mce_bioactive_positive.zip": b"4",
}


def test_library_limits_files_and_archives(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, TWO_LIBRARIES)
    _serve(httpserver, RAW_DATA_RECORD_ID, TWO_ARCHIVES)

    result = _run(httpserver, tmp_path, "otavapep")

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "libraries").iterdir()) == [
        "20241003_otavapep_neg_ms2.mgf",
        "20241003_otavapep_pos_ms2.mgf",
    ]
    assert sorted(p.name for p in (tmp_path / "mzml").iterdir()) == [
        "20231124_mzml_otavapep_negative.zip",
        "20231124_mzml_otavapep_positive.zip",
    ]


def test_several_libraries_combine(httpserver: HTTPServer, tmp_path: Path) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, TWO_LIBRARIES)
    _serve(httpserver, RAW_DATA_RECORD_ID, TWO_ARCHIVES)

    result = _run(httpserver, tmp_path, "otavapep", "nihnp")

    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "libraries").iterdir()) == [
        "20241003_nihnp_neg_ms2.mgf",
        "20241003_otavapep_neg_ms2.mgf",
        "20241003_otavapep_pos_ms2.mgf",
    ]
    assert sorted(p.name for p in (tmp_path / "mzml").iterdir()) == [
        "20230404_mzml_pluskal_nih_negative.zip",
        "20231124_mzml_otavapep_negative.zip",
        "20231124_mzml_otavapep_positive.zip",
    ]


def test_unknown_library_fails_before_download(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    result = _run(httpserver, tmp_path, "otavapep", "nope")

    assert result.exit_code == click.UsageError.exit_code
    assert "'nope' is not one of" in result.output
    for library in LIBRARY_FILE_PREFIXES:
        assert f"'{library}'" in result.output
    assert httpserver.log == []
    assert not tmp_path.joinpath("libraries").exists()
