# Copyright (c) 2026 commons-research
"""Write Enriched library files: each Library spectrum preceded by its MS1 window."""

import os
import re
import tempfile
import zipfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cache
from itertools import repeat
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import numpy as np
from psims.controlled_vocabulary.controlled_vocabulary import ControlledVocabulary
from psims.controlled_vocabulary.vendor import _use_vendored_psims_obo
from pyteomics import mzml

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

    import numpy.typing as npt

PRECURSOR_TOLERANCE_PPM = 10.0
"""How close an MS1 peak must be to PEPMASS to count as the precursor."""
MS1_WINDOW_DA = 50.0
"""Half-width of the MS1 window around PEPMASS."""

REPORT_NAME = "run_report.json"
"""The run report's name in the output directory."""

_USI_RAW_FILE = re.compile(r"mzspec:[^:\s]+:([^:\s,;\[\]\"]+):")
_SCANS = re.compile(r"\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*")
_SCAN_NUMBER = re.compile(r"\bscan=(\d+)\b")
_SECONDS_PER_UNIT = {"second": 1.0, "minute": 60.0, "hour": 3600.0}


class EnrichError(Exception):
    """The inputs cannot be enriched; the message says why."""


@dataclass(frozen=True)
class _LibrarySpectrum:
    lines: list[str]
    """The entry's lines from ``BEGIN IONS`` to ``END IONS``, with line endings."""
    feature_id_line: int
    msnlib_feature_id: str
    pepmass: str
    precursor_mz: float
    charge: str | None
    raw_file: str
    scans: tuple[int, ...]


@dataclass(frozen=True)
class _Ms1Scan:
    number: int
    rt_seconds: float
    mzs: npt.NDArray[np.float64]
    intensities: npt.NDArray[np.float64]


@dataclass(frozen=True)
class FileCounts:
    """Per Enriched library file counts of the run report."""

    library_spectra: int
    with_ms1: int
    without_ms1: int


@runtime_checkable
class _EncodedArray(Protocol):
    def decode(self) -> npt.NDArray[np.float64]: ...


def _scans(value: str, where: str) -> tuple[int, ...]:
    """Expand ``217-219,425`` into its scan numbers, ascending."""
    malformed = EnrichError(f"{where}: malformed SCANS {value!r}")
    if not _SCANS.fullmatch(value):
        raise malformed
    scans: set[int] = set()
    for part in value.split(","):
        first, _, last = part.partition("-")
        start, stop = int(first), int(last or first)
        if stop < start:
            raise malformed
        scans.update(range(start, stop + 1))
    return tuple(sorted(scans))


def _parse_entry(lines: list[str], where: str) -> _LibrarySpectrum:
    fields: dict[str, tuple[int, str]] = {}
    for index, line in enumerate(lines[1:-1], start=1):
        key, sep, value = line.rstrip("\r\n").partition("=")
        if sep and key not in fields:
            fields[key] = (index, value)
    for required in ("FEATURE_ID", "PEPMASS", "SCANS"):
        if required not in fields:
            msg = f"{where}: no {required}"
            raise EnrichError(msg)
    # 2025 MSnLib library files name the Raw file in SOURCE_SCAN_USI; their USI
    # names the MSnLib library file itself, so it is ignored when both exist.
    usi_key = "SOURCE_SCAN_USI" if "SOURCE_SCAN_USI" in fields else "USI"
    if usi_key not in fields:
        msg = f"{where}: no SOURCE_SCAN_USI or USI"
        raise EnrichError(msg)
    raw_files = sorted(set(_USI_RAW_FILE.findall(fields[usi_key][1])))
    if len(raw_files) != 1:
        msg = (
            f"{where}: {usi_key} names {len(raw_files)} Raw files {raw_files}, "
            "expected 1"
        )
        raise EnrichError(msg)
    pepmass = fields["PEPMASS"][1]
    try:
        precursor_mz = float(pepmass.split()[0])
    except (IndexError, ValueError) as error:
        msg = f"{where}: malformed PEPMASS {pepmass!r}"
        raise EnrichError(msg) from error
    charge = fields.get("CHARGE")
    return _LibrarySpectrum(
        lines=lines,
        feature_id_line=fields["FEATURE_ID"][0],
        msnlib_feature_id=fields["FEATURE_ID"][1],
        pepmass=pepmass,
        precursor_mz=precursor_mz,
        charge=None if charge is None else charge[1],
        raw_file=raw_files[0],
        scans=_scans(fields["SCANS"][1], where),
    )


def _read_library_file(path: Path) -> list[_LibrarySpectrum]:
    spectra: list[_LibrarySpectrum] = []
    entry: list[str] | None = None
    with path.open(encoding="utf-8", newline="") as stream:
        for number, line in enumerate(stream, start=1):
            text = line.strip()
            if entry is None:
                if text == "BEGIN IONS":
                    entry = [line]
                elif text:
                    msg = f"{path.name} line {number}: content outside an entry"
                    raise EnrichError(msg)
                continue
            entry.append(line)
            if text == "END IONS":
                where = f"{path.name} Library spectrum {len(spectra) + 1}"
                spectra.append(_parse_entry(entry, where))
                entry = None
    if entry is not None:
        msg = f"{path.name}: last entry has no END IONS"
        raise EnrichError(msg)
    return spectra


def _index_archives(mzml_dir: Path) -> dict[str, tuple[Path, str]]:
    """Each Raw file's (archive, member), keyed by Raw file stem."""
    index: dict[str, tuple[Path, str]] = {}
    for archive in sorted(mzml_dir.glob("*.zip")):
        with zipfile.ZipFile(archive) as zf:
            members = [n for n in zf.namelist() if n.lower().endswith(".mzml")]
        for member in members:
            stem = PurePosixPath(member).stem
            if stem in index:
                msg = (
                    f"Raw file {stem!r} is in both {index[stem][0].name} "
                    f"and {archive.name}"
                )
                raise EnrichError(msg)
            index[stem] = (archive, member)
    return index


def _decoded(spectrum: Mapping[str, object], key: str) -> npt.NDArray[np.float64]:
    array = spectrum[key]
    if not isinstance(array, _EncodedArray):
        msg = f"unexpected {key} {array!r}"
        raise TypeError(msg)
    return np.asarray(array.decode(), dtype=np.float64)


def _rt_seconds(spectrum: Mapping[str, object], raw_file: str, number: int) -> float:
    scan_list = spectrum.get("scanList")
    scans = scan_list.get("scan") if isinstance(scan_list, dict) else None
    first = scans[0] if isinstance(scans, list) and scans else None
    start = first.get("scan start time") if isinstance(first, dict) else None
    unit = getattr(start, "unit_info", None)
    if not isinstance(start, float) or unit not in _SECONDS_PER_UNIT:
        msg = f"Raw file {raw_file!r} scan {number}: no scan start time in seconds"
        raise EnrichError(msg)
    return start * _SECONDS_PER_UNIT[unit]


@cache
def _psi_ms_cv() -> object:
    """PSI-MS from psims' bundled copy; psims' default loader downloads it."""
    with _use_vendored_psims_obo() as obo:
        cv: object = ControlledVocabulary.from_obo(obo)
    return cv


def _preceding_ms1_scans(
    archive: Path, member: str, raw_file: str, needed: set[int]
) -> dict[int, _Ms1Scan | None]:
    """Each needed scan's immediately preceding MS1 scan, or None if it has none.

    Only those MS1 scans' peaks are decoded.
    """
    preceding: dict[int, _Ms1Scan | None] = {}
    decoded: dict[int, _Ms1Scan] = {}
    last_ms1: tuple[int, Mapping[str, object]] | None = None
    with zipfile.ZipFile(archive) as zf, zf.open(member) as stream:
        spectra: Iterable[Mapping[str, object]] = mzml.MzML(
            stream, use_index=False, decode_binary=False, cv=_psi_ms_cv()
        )
        for spectrum in spectra:
            match = _SCAN_NUMBER.search(str(spectrum["id"]))
            if match is None:
                msg = f"Raw file {raw_file!r}: spectrum {spectrum['id']!r} has no scan"
                raise EnrichError(msg)
            number = int(match[1])
            if number in needed:
                if last_ms1 is None:
                    preceding[number] = None
                else:
                    ms1_number, ms1 = last_ms1
                    if ms1_number not in decoded:
                        decoded[ms1_number] = _Ms1Scan(
                            ms1_number,
                            _rt_seconds(ms1, raw_file, ms1_number),
                            _decoded(ms1, "m/z array"),
                            _decoded(ms1, "intensity array"),
                        )
                    preceding[number] = decoded[ms1_number]
            if spectrum.get("ms level") == 1:
                last_ms1 = (number, spectrum)
    missing = sorted(needed - preceding.keys())
    if missing:
        msg = f"Raw file {raw_file!r} has no scan(s) {missing}"
        raise EnrichError(msg)
    return preceding


def _precursor_intensity(scan: _Ms1Scan, precursor_mz: float) -> float:
    tolerance = precursor_mz * PRECURSOR_TOLERANCE_PPM * 1e-6
    near = np.abs(scan.mzs - precursor_mz) <= tolerance
    return float(scan.intensities[near].max()) if near.any() else 0.0


def _matched_ms1_scan(
    spectrum: _LibrarySpectrum, preceding: Mapping[int, _Ms1Scan | None]
) -> _Ms1Scan | None:
    candidates = {s.number: s for n in spectrum.scans if (s := preceding[n])}
    best: _Ms1Scan | None = None
    best_intensity = 0.0
    for number in sorted(candidates):
        intensity = _precursor_intensity(candidates[number], spectrum.precursor_mz)
        if intensity > best_intensity:
            best, best_intensity = candidates[number], intensity
    return best


def _ms1_entry(
    feature_id: str, spectrum: _LibrarySpectrum, scan: _Ms1Scan
) -> list[str]:
    keep = np.abs(scan.mzs - spectrum.precursor_mz) <= MS1_WINDOW_DA
    mzs, intensities = scan.mzs[keep], scan.intensities[keep]
    order = np.argsort(mzs, kind="stable")
    lines = ["BEGIN IONS\n", f"FEATURE_ID={feature_id}\n", "MSLEVEL=1\n"]
    lines.append(f"PEPMASS={spectrum.pepmass}\n")
    if spectrum.charge is not None:
        lines.append(f"CHARGE={spectrum.charge}\n")
    lines += [
        f"RTINSECONDS={scan.rt_seconds}\n",
        f"MS1_SOURCE_FILE={spectrum.raw_file}\n",
        f"MS1_SCAN={scan.number}\n",
    ]
    lines += [f"{float(mzs[i])} {float(intensities[i])}\n" for i in order]
    lines.append("END IONS\n")
    return lines


def _ms2_entry(feature_id: str, spectrum: _LibrarySpectrum) -> list[str]:
    lines = list(spectrum.lines)
    lines[spectrum.feature_id_line : spectrum.feature_id_line + 1] = [
        f"FEATURE_ID={feature_id}\n",
        f"MSNLIB_FEATURE_ID={spectrum.msnlib_feature_id}\n",
    ]
    return lines


def write_atomically(path: Path, text: str) -> None:
    """Write text to path through a temporary file, so path is never partial."""
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _enrich_file(
    path: Path, archives: Mapping[str, tuple[Path, str]], output: Path
) -> FileCounts:
    spectra = _read_library_file(path)
    needed: dict[str, set[int]] = {}
    for position, spectrum in enumerate(spectra, start=1):
        if spectrum.raw_file not in archives:
            msg = (
                f"{path.name} Library spectrum {position}: Raw file "
                f"{spectrum.raw_file!r} is in no archive of mzml/"
            )
            raise EnrichError(msg)
        needed.setdefault(spectrum.raw_file, set()).update(spectrum.scans)
    preceding = {
        raw_file: _preceding_ms1_scans(*archives[raw_file], raw_file, scans)
        for raw_file, scans in needed.items()
    }
    lines: list[str] = []
    with_ms1 = 0
    for position, spectrum in enumerate(spectra, start=1):
        feature_id = f"{path.stem}:{position}"
        matched = _matched_ms1_scan(spectrum, preceding[spectrum.raw_file])
        if matched is not None:
            with_ms1 += 1
            lines += _ms1_entry(feature_id, spectrum, matched)
            lines.append("\n")
        lines += _ms2_entry(feature_id, spectrum)
        lines.append("\n")
    write_atomically(output, "".join(lines))
    return FileCounts(len(spectra), with_ms1, len(spectra) - with_ms1)


def enrich(data_dir: Path, jobs: int) -> dict[str, FileCounts]:
    """Write every Enriched library file into data_dir/output.

    Processes the MSnLib library files in ``jobs`` worker processes, one file per
    task, or in this process if ``jobs`` is 1. Returns the counts per Enriched
    library file name, in MSnLib library file order, for the run report.
    """
    library_files = sorted((data_dir / "libraries").glob("*_ms2.mgf"))
    if not library_files:
        msg = f"no MSnLib library files in {data_dir / 'libraries'}; run download"
        raise EnrichError(msg)
    archives = _index_archives(data_dir / "mzml")
    output_dir = data_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = [output_dir / f"{path.stem}_with_ms1.mgf" for path in library_files]
    with ExitStack() as stack:
        # Both maps yield in MSnLib library file order and raise the first failure
        # in that order; the pool still finishes the files its workers had taken.
        map_files: Callable[..., Iterator[FileCounts]] = (
            map
            if jobs == 1
            else stack.enter_context(ProcessPoolExecutor(max_workers=jobs)).map
        )
        counts = list(map_files(_enrich_file, library_files, repeat(archives), outputs))
    return {
        output.name: file_counts
        for output, file_counts in zip(outputs, counts, strict=True)
    }
