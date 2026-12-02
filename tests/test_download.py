# Copyright (c) 2026 commons-research

import hashlib
import io
import zipfile
from typing import TYPE_CHECKING

import click
from click.testing import CliRunner, Result

from msnlib_with_ms1.cli import main
from msnlib_with_ms1.download import LIBRARY_RECORD_ID, RAW_DATA_RECORD_ID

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

    result = _run(httpserver, tmp_path)

    library_file = tmp_path / "libraries" / "20241003_otavapep_neg_ms2.mgf"
    assert result.exit_code == click.ClickException.exit_code
    assert str(library_file) in result.output
    assert not library_file.exists()
