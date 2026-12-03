# Copyright (c) 2026 commons-research

import json
from typing import TYPE_CHECKING, Any

from click.testing import CliRunner, Result

from msnlib_with_ms1.cli import main

if TYPE_CHECKING:
    from pathlib import Path

    from pytest_httpserver import HTTPServer

TOKEN = "secret-token"  # noqa: S105 - fake token for the fake Zenodo
DEPOSITION = "/api/deposit/depositions"
BUCKET = "/api/files/bucket-1"
FILES = {
    "20241003_otavapep_neg_ms2_with_ms1.mgf": b"BEGIN IONS\nEND IONS\n",
    "20250828_mcebio_pos_ms2_with_ms1.mgf": b"BEGIN IONS\nMSLEVEL=1\nEND IONS\n",
}
REPORT = {
    "library_record_id": 21105617,
    "raw_data_record_id": 15683784,
    "files": {
        name: {"library_spectra": 1, "with_ms1": 1, "without_ms1": 0} for name in FILES
    },
}


def _write_output(data_dir: Path) -> bytes:
    output = data_dir / "output"
    output.mkdir()
    for name, content in FILES.items():
        (output / name).write_bytes(content)
    report = json.dumps(REPORT).encode()
    (output / "run_report.json").write_bytes(report)
    return report


def _serve_deposit_api(server: HTTPServer) -> None:
    server.expect_request(DEPOSITION, method="POST").respond_with_json(
        {
            "id": 42,
            "links": {
                "bucket": server.url_for(BUCKET),
                "html": server.url_for("/deposit/42"),
            },
        },
        status=201,
    )
    server.expect_request(f"{BUCKET}/run_report.json", method="PUT").respond_with_json(
        {}, status=201
    )
    for name in FILES:
        server.expect_request(f"{BUCKET}/{name}", method="PUT").respond_with_json(
            {}, status=201
        )
    server.expect_request(f"{DEPOSITION}/42", method="PUT").respond_with_json({})


def _run(
    server: HTTPServer,
    data_dir: Path,
    env: dict[str, str | None] | None = None,
    extra_args: tuple[str, ...] = (),
) -> Result:
    return CliRunner().invoke(
        main,
        [
            "upload",
            "--data-dir",
            str(data_dir),
            "--zenodo-url",
            server.url_for("/"),
            *extra_args,
        ],
        env={"ZENODO_ACCESS_TOKEN": TOKEN} if env is None else env,
    )


def _metadata(server: HTTPServer) -> dict[str, Any]:
    [body] = [
        json.loads(r.get_data())
        for r, _ in server.log
        if r.method == "PUT" and r.path == f"{DEPOSITION}/42"
    ]
    metadata: dict[str, Any] = body["metadata"]
    return metadata


def test_creates_draft_with_every_file_and_prints_its_url(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    report = _write_output(tmp_path)
    _serve_deposit_api(httpserver)

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 0, result.output
    uploaded = {
        r.path.removeprefix(f"{BUCKET}/"): r.get_data()
        for r, _ in httpserver.log
        if r.path.startswith(f"{BUCKET}/")
    }
    assert uploaded == {**FILES, "run_report.json": report}
    assert all(
        r.headers["Authorization"] == f"Bearer {TOKEN}" for r, _ in httpserver.log
    )
    assert httpserver.url_for("/deposit/42") in result.stdout


def test_sets_checked_in_metadata_and_never_publishes(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    _serve_deposit_api(httpserver)

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 0, result.output
    metadata = _metadata(httpserver)
    assert metadata["upload_type"] == "dataset"
    assert metadata["license"] == "cc-by-4.0"
    assert metadata["version"] == "v1"
    assert metadata["creators"] == [
        {"name": "Visani, Marco", "affiliation": "University of Fribourg"}
    ]
    assert metadata["title"]
    assert metadata["description"]
    assert metadata["related_identifiers"] == [
        {
            "identifier": "10.5281/zenodo.21105617",
            "relation": "isDerivedFrom",
            "scheme": "doi",
        },
        {
            "identifier": "10.5281/zenodo.15683784",
            "relation": "isDerivedFrom",
            "scheme": "doi",
        },
        {
            "identifier": "10.1038/s41592-025-02813-0",
            "relation": "cites",
            "scheme": "doi",
        },
        {
            "identifier": "https://github.com/commons-research/msnlib-with-ms1",
            "relation": "isCompiledBy",
            "resource_type": "software",
            "scheme": "url",
        },
    ]
    assert [r.path for r, _ in httpserver.log if "publish" in r.path] == []
    assert [r.method for r, _ in httpserver.log if r.path.startswith(DEPOSITION)] == [
        "POST",
        "PUT",
    ]


def test_missing_token_fails_before_any_request(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)

    result = _run(httpserver, tmp_path, env={"ZENODO_ACCESS_TOKEN": None})

    assert result.exit_code == 1
    assert "ZENODO_ACCESS_TOKEN is not set" in result.output
    assert httpserver.log == []


def test_sandbox_needs_the_sandbox_token(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)

    result = _run(
        httpserver,
        tmp_path,
        env={"ZENODO_ACCESS_TOKEN": TOKEN, "ZENODO_ACCESS_TOKEN_SANDBOX": None},
        extra_args=("--sandbox",),
    )

    assert result.exit_code == 1
    assert "ZENODO_ACCESS_TOKEN_SANDBOX is not set" in result.output
    assert httpserver.log == []


def test_sandbox_sends_the_sandbox_token(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    _serve_deposit_api(httpserver)

    result = _run(
        httpserver,
        tmp_path,
        env={"ZENODO_ACCESS_TOKEN": "production", "ZENODO_ACCESS_TOKEN_SANDBOX": TOKEN},
        extra_args=("--sandbox",),
    )

    assert result.exit_code == 0, result.output
    assert {r.headers["Authorization"] for r, _ in httpserver.log} == {
        f"Bearer {TOKEN}"
    }


def test_missing_run_report_fails_before_any_request(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    (tmp_path / "output" / "run_report.json").unlink()

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 1
    assert f"{tmp_path / 'output' / 'run_report.json'} is missing" in result.output
    assert "run enrich" in result.output
    assert httpserver.log == []


def test_missing_listed_file_fails_before_any_request(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    missing = tmp_path / "output" / "20250828_mcebio_pos_ms2_with_ms1.mgf"
    missing.unlink()

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 1
    assert f"{missing} is missing" in result.output
    assert httpserver.log == []


def test_api_error_fails_with_status_and_message(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    httpserver.expect_request(DEPOSITION, method="POST").respond_with_json(
        {"status": 403, "message": "Permission denied."}, status=403
    )

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 1
    assert "Error: Zenodo API error 403: Permission denied." in result.output


def test_metadata_rejection_names_each_rejected_field(
    httpserver: HTTPServer, tmp_path: Path
) -> None:
    _write_output(tmp_path)
    httpserver.expect_request(f"{DEPOSITION}/42", method="PUT").respond_with_json(
        {
            "status": 400,
            "message": "Validation error.",
            "errors": [
                {"field": "metadata.license", "message": "Invalid license."},
                {"field": "metadata.title", "message": "Field may not be blank."},
            ],
        },
        status=400,
    )
    _serve_deposit_api(httpserver)

    result = _run(httpserver, tmp_path)

    assert result.exit_code == 1
    assert result.output == (
        "Error: Zenodo API error 400: Validation error. "
        "metadata.license: Invalid license.; "
        "metadata.title: Field may not be blank.\n"
    )
