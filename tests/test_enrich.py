# Copyright (c) 2026 commons-research

import base64
import json
import struct
import zipfile
from typing import TYPE_CHECKING

import click
from click.testing import CliRunner, Result

from msnlib_with_ms1.cli import main
from msnlib_with_ms1.download import LIBRARY_RECORD_ID, RAW_DATA_RECORD_ID

if TYPE_CHECKING:
    from pathlib import Path

type Peaks = list[tuple[float, float]]
type Scan = tuple[int, int, float, Peaks]
"""Scan number, MS level, scan start time in minutes, peaks."""


def _array(values: list[float], accession: str, name: str) -> str:
    encoded = base64.b64encode(struct.pack(f"<{len(values)}d", *values)).decode()
    return (
        f'<binaryDataArray encodedLength="{len(encoded)}">'
        '<cvParam cvRef="MS" accession="MS:1000523" name="64-bit float"/>'
        '<cvParam cvRef="MS" accession="MS:1000576" name="no compression"/>'
        f'<cvParam cvRef="MS" accession="{accession}" name="{name}"/>'
        f"<binary>{encoded}</binary></binaryDataArray>"
    )


def _mzml(scans: list[Scan]) -> str:
    spectra = []
    for index, (number, level, minutes, peaks) in enumerate(scans):
        spectra.append(
            f'<spectrum index="{index}" id="controllerType=0 controllerNumber=1 '
            f'scan={number}" defaultArrayLength="{len(peaks)}">'
            f'<cvParam cvRef="MS" accession="MS:1000511" name="ms level" '
            f'value="{level}"/>'
            '<scanList count="1"><scan>'
            '<cvParam cvRef="MS" accession="MS:1000016" name="scan start time" '
            f'value="{minutes}" unitCvRef="UO" unitAccession="UO:0000031" '
            'unitName="minute"/></scan></scanList>'
            '<binaryDataArrayList count="2">'
            + _array([mz for mz, _ in peaks], "MS:1000514", "m/z array")
            + _array([i for _, i in peaks], "MS:1000515", "intensity array")
            + "</binaryDataArrayList></spectrum>"
        )
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<mzML xmlns="http://psi.hupo.org/ms/mzml" version="1.1.0">'
        '<cvList count="2"><cv id="MS" fullName="PSI-MS"/>'
        '<cv id="UO" fullName="Unit Ontology"/></cvList>'
        '<run id="run"><spectrumList count="'
        + str(len(scans))
        + '">'
        + "".join(spectra)
        + "</spectrumList></run></mzML>"
    )


def _zip(path: Path, members: dict[str, list[Scan]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, scans in members.items():
            archive.writestr(name, _mzml(scans))


RAW_SCANS: list[Scan] = [
    (1, 2, 0.25, [(100.0, 1.0)]),
    (2, 1, 0.5, [(600.0, 50.0), (500.0049, 100.0), (700.0071, 80.0), (650.0, 5.0)]),
    (3, 2, 0.6, [(100.0, 1.0)]),
    (4, 2, 0.7, [(100.0, 1.0)]),
    (
        5,
        1,
        1.0,
        [
            (550.01, 1.0),
            (550.0, 2.0),
            (500.0, 300.0),
            (450.0, 3.0),
            (449.99, 4.0),
            (600.0, 50.0),
        ],
    ),
    (6, 2, 1.1, [(100.0, 1.0)]),
]


def _entry(feature_id: str, pepmass: str, scans: str, usi: str, spectype: str) -> str:
    return (
        "BEGIN IONS\n"
        f"FEATURE_ID={feature_id}\n"
        "MSLEVEL=2\n"
        f"PEPMASS={pepmass}\n"
        "CHARGE=1-\n"
        f"SPECTYPE={spectype}\n"
        "NAME=compound\n"
        f"SCANS={scans}\n"
        f"USI={usi}\n"
        "Num peaks=2\n"
        "101.5 20\n"
        "120.25 1E3\n"
        "END IONS\n"
    )


def _usi(raw_file: str, scan: int) -> str:
    return f"mzspec:MSVPLACEHOLDER:{raw_file}:scan:{scan}"


ENTRIES = [
    _entry(
        "7",
        "500.0",
        "3-4,6",
        f"{_usi('run_a', 3)};{_usi('run_a', 6)}",
        "ALL_ENERGIES",
    ),
    _entry("7", "500.0", "3", _usi("run_a", 3), "SAME_ENERGY"),
    _entry("8", "700.0", "4", _usi("run_a", 4), "SINGLE_BEST_SCAN"),
    _entry("9", "600.0", "3,6", _usi("run_a", 3), "ALL_MSN_TO_PSEUDO_MS2"),
    _entry("10", "500.0", "1", _usi("run_a", 1), "SINGLE_SCAN"),
]
LIBRARY = "\n".join(ENTRIES)
STEM = "20241003_otavapep_neg_ms2"
STEM_2025 = "20250828_mcediv_50k_sub_neg_ms2"


def _ms2(lines: str, feature_id: str, original: str) -> str:
    return lines.replace(
        f"FEATURE_ID={original}\n",
        f"FEATURE_ID={feature_id}\nMSNLIB_FEATURE_ID={original}\n",
        1,
    )


def _ms1(feature_id: str, pepmass: str, rt: str, scan: int, peaks: str) -> str:
    return (
        "BEGIN IONS\n"
        f"FEATURE_ID={feature_id}\n"
        "MSLEVEL=1\n"
        f"PEPMASS={pepmass}\n"
        "CHARGE=1-\n"
        f"RTINSECONDS={rt}\n"
        "MS1_SOURCE_FILE=run_a\n"
        f"MS1_SCAN={scan}\n"
        f"{peaks}"
        "END IONS\n"
    )


def _setup(data_dir: Path, library: str = LIBRARY, name: str = f"{STEM}.mgf") -> None:
    (data_dir / "libraries").mkdir(parents=True, exist_ok=True)
    (data_dir / "libraries" / name).write_text(library)
    _zip(data_dir / "mzml" / "otavapep_negative.zip", {"neg/run_a.mzML": RAW_SCANS})


def _run(data_dir: Path, *options: str) -> Result:
    return CliRunner().invoke(main, ["enrich", "--data-dir", str(data_dir), *options])


def test_writes_enriched_library_file_and_run_report(tmp_path: Path) -> None:
    _setup(tmp_path)

    result = _run(tmp_path)

    assert result.exit_code == 0, result.output
    expected = "\n".join(
        [
            _ms1(
                f"{STEM}:1", "500.0", "60.0", 5, "450.0 3.0\n500.0 300.0\n550.0 2.0\n"
            ),
            _ms2(ENTRIES[0], f"{STEM}:1", "7"),
            _ms1(f"{STEM}:2", "500.0", "30.0", 2, "500.0049 100.0\n"),
            _ms2(ENTRIES[1], f"{STEM}:2", "7"),
            _ms2(ENTRIES[2], f"{STEM}:3", "8"),
            _ms1(f"{STEM}:4", "600.0", "30.0", 2, "600.0 50.0\n650.0 5.0\n"),
            _ms2(ENTRIES[3], f"{STEM}:4", "9"),
            _ms2(ENTRIES[4], f"{STEM}:5", "10"),
        ]
    )
    output = tmp_path / "output"
    assert (output / f"{STEM}_with_ms1.mgf").read_text() == expected + "\n"
    assert json.loads((output / "run_report.json").read_text()) == {
        "library_record_id": LIBRARY_RECORD_ID,
        "raw_data_record_id": RAW_DATA_RECORD_ID,
        "files": {
            f"{STEM}_with_ms1.mgf": {
                "library_spectra": 5,
                "with_ms1": 3,
                "without_ms1": 2,
            }
        },
    }
    assert sorted(p.name for p in output.iterdir()) == [
        f"{STEM}_with_ms1.mgf",
        "run_report.json",
    ]


def test_fails_without_library_files(tmp_path: Path) -> None:
    result = _run(tmp_path)

    assert result.exit_code == 1
    assert "no MSnLib library files" in result.output
    assert "run download" in result.output


def test_fails_on_missing_raw_file(tmp_path: Path) -> None:
    _setup(tmp_path, LIBRARY + "\n" + _entry("1", "500.0", "3", _usi("x", 3), "S"))

    result = _run(tmp_path)

    assert result.exit_code == 1
    assert (
        f"{STEM}.mgf Library spectrum 6: Raw file 'x' is in no archive" in result.output
    )
    assert not (tmp_path / "output" / f"{STEM}_with_ms1.mgf").exists()


def test_fails_on_missing_scan(tmp_path: Path) -> None:
    _setup(tmp_path, _entry("1", "500.0", "3,40-41", _usi("run_a", 3), "S"))

    result = _run(tmp_path)

    assert result.exit_code == 1
    assert "Raw file 'run_a' has no scan(s) [40, 41]" in result.output


def test_fails_on_library_spectrum_naming_two_raw_files(tmp_path: Path) -> None:
    usi = f"{_usi('run_a', 3)};{_usi('run_b', 3)}"
    _setup(tmp_path, _entry("1", "500.0", "3", usi, "S"))

    result = _run(tmp_path)

    assert result.exit_code == 1
    assert f"{STEM}.mgf Library spectrum 1: USI names 2 Raw files" in result.output


def test_fails_on_raw_file_in_two_archives(tmp_path: Path) -> None:
    _setup(tmp_path)
    _zip(tmp_path / "mzml" / "other.zip", {"run_a.mzML": RAW_SCANS})

    result = _run(tmp_path)

    assert result.exit_code == 1
    assert (
        "Raw file 'run_a' is in both otavapep_negative.zip and other.zip"
        in result.output
    )


def _entry_2025(feature_id: str, scans: str, source_scan_usi: str) -> str:
    return (
        "BEGIN IONS\n"
        f"FEATURE_ID={feature_id}\n"
        "MSLEVEL=2\n"
        "PEPMASS=500.0\n"
        "CHARGE=1-\n"
        "SPECTYPE=ALL_ENERGIES\n"
        f"SPECTRUMID=mcediv_50k_sub_neg_{feature_id}\n"
        f"USI=mzspec:MSV000099999:{STEM_2025}:index:{feature_id}\n"
        f"SCANS={scans}\n"
        f"SOURCE_SCAN_USI={source_scan_usi}\n"
        "DATASET_ID=MSV000099999\n"
        "Num peaks=1\n"
        "101.5 20\n"
        "END IONS\n"
    )


def test_2025_schema_finds_raw_file_in_source_scan_usi(tmp_path: Path) -> None:
    entries = [
        _entry_2025("1", "3-4,6", f"{_usi('run_a', 3)};{_usi('run_a', 6)}"),
        _entry_2025("1", "1", _usi("run_a", 1)),
    ]
    _setup(tmp_path, "\n".join(entries), f"{STEM_2025}.mgf")

    result = _run(tmp_path)

    assert result.exit_code == 0, result.output
    expected = "\n".join(
        [
            _ms1(
                f"{STEM_2025}:1",
                "500.0",
                "60.0",
                5,
                "450.0 3.0\n500.0 300.0\n550.0 2.0\n",
            ),
            _ms2(entries[0], f"{STEM_2025}:1", "1"),
            _ms2(entries[1], f"{STEM_2025}:2", "1"),
        ]
    )
    output = tmp_path / "output" / f"{STEM_2025}_with_ms1.mgf"
    assert output.read_text() == expected + "\n"


def test_2025_schema_fails_on_source_scan_usi_naming_two_raw_files(
    tmp_path: Path,
) -> None:
    usi = f"{_usi('run_a', 3)};{_usi('run_b', 3)}"
    _setup(tmp_path, _entry_2025("1", "3", usi), f"{STEM_2025}.mgf")

    result = _run(tmp_path)

    assert result.exit_code == 1
    assert (
        f"{STEM_2025}.mgf Library spectrum 1: SOURCE_SCAN_USI names 2 Raw files"
        in result.output
    )


def _outputs(data_dir: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (data_dir / "output").iterdir()}


def test_parallel_output_is_identical_to_serial(tmp_path: Path) -> None:
    serial, parallel = tmp_path / "serial", tmp_path / "parallel"
    for data_dir in (serial, parallel):
        _setup(data_dir)
        _setup(
            data_dir, _entry_2025("1", "3-4,6", _usi("run_a", 3)), f"{STEM_2025}.mgf"
        )
    assert _run(serial, "--jobs", "1").exit_code == 0

    result = _run(parallel, "--jobs", "2")

    assert result.exit_code == 0, result.output
    assert sorted(_outputs(serial)) == [
        f"{STEM}_with_ms1.mgf",
        f"{STEM_2025}_with_ms1.mgf",
        "run_report.json",
    ]
    assert _outputs(parallel) == _outputs(serial)


def test_parallel_fails_with_the_failing_workers_error(tmp_path: Path) -> None:
    _setup(tmp_path)
    _setup(tmp_path, _entry_2025("1", "3", _usi("x", 3)), f"{STEM_2025}.mgf")

    result = _run(tmp_path, "--jobs", "2")

    assert result.exit_code == 1
    assert (
        f"{STEM_2025}.mgf Library spectrum 1: Raw file 'x' is in no archive"
        in result.output
    )
    assert not (tmp_path / "output" / "run_report.json").exists()


def test_rejects_jobs_below_one(tmp_path: Path) -> None:
    _setup(tmp_path)

    result = _run(tmp_path, "--jobs", "0")

    assert result.exit_code == click.UsageError.exit_code
    assert "Invalid value for '--jobs'" in result.output
    assert not (tmp_path / "output").exists()
