# Copyright (c) 2026 commons-research
"""Fetch the pinned MSnLib Zenodo records and verify them against Zenodo's MD5s."""

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import requests
from downloaders import BaseDownloader

if TYPE_CHECKING:
    from pathlib import Path

PRODUCTION_ZENODO_URL = "https://zenodo.org"
SANDBOX_ZENODO_URL = "https://sandbox.zenodo.org"

LIBRARY_RECORD_ID = 21105617
"""The pinned MSnLib library record holding the MSnLib library files."""
RAW_DATA_RECORD_ID = 15683784
"""The pinned MSnLib raw-data record holding the Raw-file zip archives."""

_TIMEOUT_SECONDS = 60
_HASH_BLOCK_SIZE = 1 << 20


@dataclass(frozen=True)
class RecordFile:
    """One file of a Zenodo record."""

    key: str
    url: str
    md5: str


class ChecksumMismatchError(Exception):
    """A downloaded file does not match Zenodo's MD5; the file was deleted."""

    def __init__(self, path: Path) -> None:
        """Name the deleted file."""
        super().__init__(f"MD5 mismatch for {path}; the file was deleted")
        self.path = path


def _record_files(zenodo_url: str, record_id: int) -> list[RecordFile]:
    """List the files of a Zenodo record with their download URLs and MD5s."""
    response = requests.get(
        f"{zenodo_url.rstrip('/')}/api/records/{record_id}", timeout=_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    files = []
    for entry in response.json()["files"]:
        algorithm, _, digest = entry["checksum"].partition(":")
        if algorithm != "md5":
            msg = f"unsupported checksum {entry['checksum']!r} for {entry['key']}"
            raise ValueError(msg)
        files.append(RecordFile(entry["key"], entry["links"]["self"], digest))
    return files


def _md5(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324 - Zenodo publishes MD5
    with path.open("rb") as stream:
        while block := stream.read(_HASH_BLOCK_SIZE):
            digest.update(block)
    return digest.hexdigest()


def _verify(file: RecordFile, path: Path) -> None:
    if _md5(path) != file.md5:
        path.unlink()
        raise ChecksumMismatchError(path)


def _fetch(files: list[RecordFile], directory: Path) -> None:
    """Download files into directory, skip valid ones on disk, verify every MD5."""
    directory.mkdir(parents=True, exist_ok=True)
    targets = [(file, directory / file.key) for file in files]
    on_disk = [(file, path) for file, path in targets if path.exists()]
    for file, path in on_disk:
        _verify(file, path)
    missing = [(file, path) for file, path in targets if not path.exists()]
    if missing:
        BaseDownloader(
            process_number=1,
            auto_extract=False,
            target_directory=str(directory),
        ).download([file.url for file, _ in missing], [str(p) for _, p in missing])
    for file, path in missing:
        _verify(file, path)


def download(data_dir: Path, zenodo_url: str) -> None:
    """Fetch the pinned library and raw-data records from zenodo_url into data_dir."""
    library_files = [
        f
        for f in _record_files(zenodo_url, LIBRARY_RECORD_ID)
        if f.key.endswith("_ms2.mgf")
    ]
    _fetch(library_files, data_dir / "libraries")
    _fetch(_record_files(zenodo_url, RAW_DATA_RECORD_ID), data_dir / "mzml")
