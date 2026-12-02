# Copyright (c) 2026 commons-research
"""Fetch the pinned MSnLib Zenodo records and verify them against Zenodo's MD5s."""

import hashlib
import re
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

ARCHIVE_STEMS = {
    "enamdisc": "enamdisc",
    "enammol": "enammol",
    "mcebio": "mce_bioactive",
    "mcediv_50k_sub": "mcediv_20k",
    "mcedrug": "mcedrug",
    "mcescaf": "mce_scaffold",
    "nihnp": "nih",
    "otavapep": "otavapep",
    "targetmol_hts_np": "targetmolnphts",
}
"""Library name -> the ``_<stem>_`` part naming its Raw-file archives."""

_LIBRARY_FILE = re.compile(r"^\d{8}_(?P<library>.+)_(?:pos|neg)_ms2\.mgf$")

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


class UnknownLibraryError(Exception):
    """A requested Library is not in the pinned library record."""

    def __init__(self, unknown: list[str], valid: list[str]) -> None:
        """Name the unknown and the valid Libraries."""
        super().__init__(
            f"unknown Library {', '.join(unknown)}; valid Libraries: {', '.join(valid)}"
        )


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


def library_name(key: str) -> str | None:
    """Return the Library of an MSnLib MS2 library file, or None for other files."""
    match = _LIBRARY_FILE.match(key)
    return match["library"] if match else None


def select(
    library_files: list[RecordFile],
    archives: list[RecordFile],
    libraries: list[str],
) -> tuple[list[RecordFile], list[RecordFile]]:
    """Keep the MS2 library files and archives of libraries (all when empty)."""
    library_files = [f for f in library_files if library_name(f.key) is not None]
    if not libraries:
        return library_files, archives
    valid = sorted({library_name(f.key) or "" for f in library_files})
    unknown = [name for name in libraries if name not in valid]
    if unknown:
        raise UnknownLibraryError(unknown, valid)
    stems = [f"_{ARCHIVE_STEMS[name]}_" for name in libraries]
    return (
        [f for f in library_files if library_name(f.key) in libraries],
        [f for f in archives if any(stem in f.key for stem in stems)],
    )


def download(data_dir: Path, zenodo_url: str, libraries: list[str]) -> None:
    """Fetch the pinned records' files of libraries (all when empty) into data_dir."""
    library_files, archives = select(
        _record_files(zenodo_url, LIBRARY_RECORD_ID),
        _record_files(zenodo_url, RAW_DATA_RECORD_ID),
        libraries,
    )
    _fetch(library_files, data_dir / "libraries")
    _fetch(archives, data_dir / "mzml")
