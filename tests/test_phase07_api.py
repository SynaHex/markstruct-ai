"""Phase 07 tests verifying FastAPI REST backend endpoints and ZIP export."""

from __future__ import annotations

import json
import zipfile
from io import BytesIO

from fastapi.testclient import TestClient

from markstruct.api import create_app


def test_api_health_formats_and_profiles() -> None:
    client = TestClient(create_app())

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["ai_enabled_by_default"] is False
    assert "pdf" in body["supported_formats"]
    assert "docx" in body["supported_formats"]

    profiles = client.get("/profiles")
    assert profiles.status_code == 200
    assert len(profiles.json()) == 8

    # Web UI served directly by FastAPI
    ui = client.get("/")
    assert ui.status_code == 200
    assert "text/html" in ui.headers["content-type"]
    assert "MarkStruct AI" in ui.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    css = client.get("/static/styles.css")
    assert css.status_code == 200


def test_api_detect_convert_and_zip() -> None:
    client = TestClient(create_app())

    # Misleading extension detection
    json_bytes = b'[{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}]'
    det = client.post(
        "/detect",
        files={"file": ("data.txt", json_bytes, "text/plain")},
    )
    assert det.status_code == 200
    assert det.json()["detected_format"] == "json"
    assert det.json()["extension_mismatch"] is True

    # Single convert with custom metadata
    conv = client.post(
        "/convert",
        files={"file": ("notes.md", b"# Hello\n\nWorld paragraph.", "text/markdown")},
        data={
            "mode": "smart",
            "profile": "gfm",
            "custom_metadata": json.dumps({"author": "Docs Team"}),
        },
    )
    assert conv.status_code == 200
    data = conv.json()
    assert data["metadata"]["author"] == "Docs Team"
    assert data["metadata_provenance"]["author"] == "user_edited"
    assert data["report"]["quality_score"] >= 90.0

    # Batch convert
    batch = client.post(
        "/convert/batch",
        files=[
            ("files", ("a.txt", b"First document content.", "text/plain")),
            ("files", ("b.yaml", b"host: localhost\nport: 8080\n", "application/x-yaml")),
        ],
    )
    assert batch.status_code == 200
    bdata = batch.json()
    assert bdata["total"] == 2
    assert bdata["succeeded"] == 2
    assert bdata["failed"] == 0

    # ZIP export
    zresp = client.post(
        "/convert/zip",
        files=[
            ("files", ("doc1.txt", b"One.", "text/plain")),
            ("files", ("doc2.txt", b"Two.", "text/plain")),
        ],
    )
    assert zresp.status_code == 200
    assert zresp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(BytesIO(zresp.content), "r") as zf:
        names = set(zf.namelist())
        assert "doc1.md" in names
        assert "doc2.md" in names
        assert "conversion_report.json" in names


def test_api_rejects_path_traversal_and_bad_metadata() -> None:
    client = TestClient(create_app())

    bad_det = client.post(
        "/detect",
        files={"file": ("../../etc/passwd", b"root:x:0:0", "text/plain")},
    )
    assert bad_det.status_code == 400

    bad_meta = client.post(
        "/convert",
        files={"file": ("a.txt", b"hi", "text/plain")},
        data={"custom_metadata": "{invalid json"},
    )
    assert bad_meta.status_code == 400
