# Copyright (c) 2026 commons-research
"""Create a draft Zenodo deposition holding the Enriched library files."""

import json
from importlib.resources import files
from typing import TYPE_CHECKING, Any

import requests

from msnlib_with_ms1.download import LIBRARY_RECORD_ID, RAW_DATA_RECORD_ID
from msnlib_with_ms1.enrich import REPORT_NAME

if TYPE_CHECKING:
    from pathlib import Path

MSNLIB_PAPER_DOI = "10.1038/s41592-025-02813-0"
"""The MSnLib paper, cited by the deposition."""

REPOSITORY_URL = "https://github.com/commons-research/msnlib-with-ms1"
"""This repository, which compiles the deposition."""

_TIMEOUT_SECONDS = 60


class UploadError(Exception):
    """The upload cannot start or Zenodo rejected a request."""


def _metadata() -> dict[str, Any]:
    """Return the checked-in metadata plus the related identifiers."""
    text = files(__package__).joinpath("zenodo_metadata.json").read_text("utf-8")
    metadata: dict[str, Any] = json.loads(text)
    metadata["related_identifiers"] = [
        *(
            {
                "identifier": f"10.5281/zenodo.{record_id}",
                "relation": "isDerivedFrom",
                "scheme": "doi",
            }
            for record_id in (LIBRARY_RECORD_ID, RAW_DATA_RECORD_ID)
        ),
        {"identifier": MSNLIB_PAPER_DOI, "relation": "cites", "scheme": "doi"},
        {
            "identifier": REPOSITORY_URL,
            "relation": "isCompiledBy",
            "resource_type": "software",
            "scheme": "url",
        },
    ]
    return metadata


def _checked(response: requests.Response) -> requests.Response:
    """Return response, or raise UploadError with Zenodo's status and message.

    The message is followed by Zenodo's per-field errors, if any.
    """
    if response.ok:
        return response
    try:
        body = response.json()
        message = body["message"]
        if errors := body.get("errors"):
            message += " " + "; ".join(f"{e['field']}: {e['message']}" for e in errors)
    except requests.JSONDecodeError, KeyError, TypeError:
        message = response.text or response.reason
    msg = f"Zenodo API error {response.status_code}: {message}"
    raise UploadError(msg)


def upload(data_dir: Path, zenodo_url: str, token: str) -> str:
    """Upload data_dir/output to a new draft deposition; return the draft's URL.

    Creates the deposition, streams each file to its bucket, then sets the
    metadata. Never publishes.
    """
    output = data_dir / "output"
    report_path = output / REPORT_NAME
    if not report_path.is_file():
        msg = f"{report_path} is missing; run enrich"
        raise UploadError(msg)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    paths = [output / name for name in report["files"]] + [report_path]
    for path in paths:
        if not path.is_file():
            msg = f"{path} is missing; rerun enrich"
            raise UploadError(msg)
    metadata = _metadata()
    depositions_url = f"{zenodo_url.rstrip('/')}/api/deposit/depositions"
    with requests.Session() as session:
        session.headers["Authorization"] = f"Bearer {token}"
        deposition = _checked(
            session.post(depositions_url, json={}, timeout=_TIMEOUT_SECONDS)
        ).json()
        for path in paths:
            with path.open("rb") as stream:
                _checked(
                    session.put(
                        f"{deposition['links']['bucket']}/{path.name}",
                        data=stream,
                        timeout=_TIMEOUT_SECONDS,
                    )
                )
        _checked(
            session.put(
                f"{depositions_url}/{deposition['id']}",
                json={"metadata": metadata},
                timeout=_TIMEOUT_SECONDS,
            )
        )
    url: str = deposition["links"]["html"]
    return url
