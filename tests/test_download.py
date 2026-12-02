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
    library_name,
    select,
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


def _run(server: HTTPServer, data_dir: Path) -> Result:
    return CliRunner().invoke(
        main,
        ["download", "--data-dir", str(data_dir), "--zenodo-url", server.url_for("/")],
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
    _serve(httpserver, RAW_DATA_RECORD_ID, RAW)

    result = _run(httpserver, tmp_path)

    library_file = tmp_path / "libraries" / "20241003_otavapep_neg_ms2.mgf"
    assert result.exit_code == click.ClickException.exit_code
    assert str(library_file) in result.output
    assert not library_file.exists()


LIBRARIES = sorted(ARCHIVE_STEMS)
LIBRARY_KEYS = [
    f"{date}_{name}_{mode}_{level}.{ext}"
    for name in LIBRARIES
    for date in [
        "20250828" if name in {"mcediv_50k_sub", "targetmol_hts_np"} else "20241003"
    ]
    for mode in ("neg", "pos")
    for level in ("ms2", "msn")
    for ext in ("mgf", "json")
]
ARCHIVE_KEYS = [
    "20220601_mzml_mce_bioactive_positive.zip",
    "20230130_mzml_mce_bioactive_negative.zip",
    "20230404_mzml_pluskal_nih_negative.zip",
    "20230404_mzml_pluskal_nih_positive.zip",
    "20231123_mzml_mce_scaffold_negative.zip",
    "20231123_mzml_mce_scaffold_positive.zip",
    "20231124_mzml_otavapep_negative.zip",
    "20231124_mzml_otavapep_positive.zip",
    "mzml_20240405_pluskal_enammol_MSn_negative.zip",
    "mzml_20240405_pluskal_enammol_MSn_positive.zip",
    "mzml_20240408_pluskal_mcedrug_MSn_negative.zip",
    "mzml_20240408_pluskal_mcedrug_MSn_positive.zip",
    "mzml_20240502_pluskal_enamdisc_MSn_negative.zip",
    "mzml_20240502_pluskal_enamdisc_MSn_positive.zip",
    "mzml_20241113_pluskal_mcediv_20k_MSn_negative.zip",
    "mzml_20241113_pluskal_mcediv_20k_MSn_positive.zip",
    "mzml_20241120_pluskal_targetmolnphts_MSn_negative.zip",
    "mzml_20241120_pluskal_targetmolnphts_MSn_positive.zip",
]


def _listing(keys: list[str]) -> list[RecordFile]:
    return [RecordFile(key, f"http://x/{key}", "0" * 32) for key in keys]


@pytest.mark.parametrize("library", LIBRARIES)
def test_every_library_maps_to_its_two_files_and_two_archives(library: str) -> None:
    files, archives = select(
        _listing([*LIBRARY_KEYS, "20250828_9libraries.parquet"]),
        _listing(ARCHIVE_KEYS),
        [library],
    )

    assert sorted(library_name(f.key) or "" for f in files) == [library, library]
    assert sorted(f.key.rsplit("_", 1)[1] for f in archives) == [
        "negative.zip",
        "positive.zip",
    ]


def test_archives_partition_across_libraries() -> None:
    picked = [
        f.key
        for library in LIBRARIES
        for f in select(_listing(LIBRARY_KEYS), _listing(ARCHIVE_KEYS), [library])[1]
    ]

    assert sorted(picked) == sorted(ARCHIVE_KEYS)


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


def _run_libraries(server: HTTPServer, data_dir: Path, *names: str) -> Result:
    args = [arg for name in names for arg in ("--library", name)]
    return CliRunner().invoke(
        main,
        [
            "download",
            "--data-dir",
            str(data_dir),
            "--zenodo-url",
            server.url_for("/"),
            *args,
        ],
    )


def test_library_limits_files_and_archives(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, TWO_LIBRARIES)
    _serve(httpserver, RAW_DATA_RECORD_ID, TWO_ARCHIVES)

    result = _run_libraries(httpserver, tmp_path, "otavapep")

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

    result = _run_libraries(httpserver, tmp_path, "otavapep", "nihnp")

    assert result.exit_code == 0, result.output
    assert len(list((tmp_path / "libraries").iterdir())) == 3  # noqa: PLR2004
    assert sorted(p.name for p in (tmp_path / "mzml").iterdir()) == [
        "20230404_mzml_pluskal_nih_negative.zip",
        "20231124_mzml_otavapep_negative.zip",
        "20231124_mzml_otavapep_positive.zip",
    ]


def test_unknown_library_fails_before_download(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _serve(httpserver, LIBRARY_RECORD_ID, TWO_LIBRARIES)
    _serve(httpserver, RAW_DATA_RECORD_ID, TWO_ARCHIVES)

    result = _run_libraries(httpserver, tmp_path, "otavapep", "nope")

    assert result.exit_code == click.ClickException.exit_code
    assert "nope" in result.output
    assert "mcebio, nihnp, otavapep" in result.output
    assert _downloads(httpserver) == []
    assert not tmp_path.joinpath("libraries").exists()
