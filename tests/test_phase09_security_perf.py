"""Phase 09 regression tests covering security, extensibility, accuracy, and performance."""

from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import Path
from time import perf_counter

import pytest
import yaml
from fastapi.testclient import TestClient

from markstruct.api import create_app
from markstruct.core.config import AppSettings
from markstruct.core.exceptions import DecompressionLimitError, PathTraversalError, SSRFBlockedError
from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import (
    ConversionOptions,
    ConversionStatus,
    DetectionResult,
    HeadingBlock,
    IntermediateDocument,
    ParagraphBlock,
)
from markstruct.core.security import validate_url_for_ssrf, validate_zip_decompression
from markstruct.factory import create_default_pipeline

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_all_sample_documents_convert_cleanly_zero_ai() -> None:
    pipeline = create_default_pipeline()
    sample_files = sorted(SAMPLES_DIR.iterdir())
    assert len(sample_files) >= 6

    for sample_path in sample_files:
        raw = sample_path.read_bytes()
        t0 = perf_counter()
        result = pipeline.convert(filename=sample_path.name, content=raw)
        elapsed = perf_counter() - t0

        assert elapsed < 3.0, f"{sample_path.name} exceeded 3s SLA ({elapsed:.2f}s)"
        assert result.report.status in {ConversionStatus.SUCCESS, ConversionStatus.SUCCESS_WITH_WARNINGS}
        assert result.report.quality_score >= 80.0

        # Verify emitted YAML front matter always parses cleanly & has no duplicates
        if result.yaml_front_matter:
            inner = result.yaml_front_matter.strip().removeprefix("---").removesuffix("---").strip()
            parsed = yaml.safe_load(inner)
            assert isinstance(parsed, dict)
            assert result.markdown.count("\n---\n") == 1


def test_security_zip_traversal_and_ssrf_and_upload_limit() -> None:
    settings = AppSettings(max_file_size_mb=1, max_decompressed_ratio=10, max_decompressed_size_mb=1)

    # Path traversal entry inside a ZIP archive
    evil_zip = BytesIO()
    with zipfile.ZipFile(evil_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../escape.txt", "nope")
    with pytest.raises(PathTraversalError):
        validate_zip_decompression(evil_zip.getvalue(), settings)

    # Zip bomb compression ratio check
    bomb_zip = BytesIO()
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.bin", b"\x00" * 100_000)
    with pytest.raises(DecompressionLimitError):
        validate_zip_decompression(bomb_zip.getvalue(), settings)

    # Extended SSRF blocklist including IPv6 loopback and ftp://
    for url in (
        "ftp://example.com/file",
        "http://[::1]/secret",
        "http://0.0.0.0/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "http://169.254.169.254/latest/meta-data/",
    ):
        with pytest.raises(SSRFBlockedError):
            validate_url_for_ssrf(url)

    # Oversized upload rejected with HTTP 413 by FastAPI
    small_app = create_app(settings=AppSettings(max_file_size_mb=1))
    client = TestClient(small_app)
    oversized = b"x" * (1024 * 1024 + 10)
    resp = client.post(
        "/convert",
        files={"file": ("big.txt", oversized, "text/plain")},
    )
    assert resp.status_code == 413


def test_plugin_extensibility_without_pipeline_changes() -> None:
    class _CustomMiniExtractor(BaseExtractor):
        name = "custom_mini"
        supported_formats = ("mini",)
        priority = 5

        def extract(
            self,
            *,
            content: bytes,
            filename: str,
            detection: DetectionResult,
            options: ConversionOptions,
        ) -> IntermediateDocument:
            text = content.decode("utf-8").strip()
            return IntermediateDocument(
                source_filename=filename,
                source_text_snapshot=text,
                detection=detection,
                blocks=[HeadingBlock(level=1, text="Custom Mini"), ParagraphBlock(text=text)],
            )

    pipeline = create_default_pipeline()
    pipeline.extractor_registry.register(_CustomMiniExtractor())

    res = pipeline.convert(
        filename="demo.mini",
        content=b"Plugin registry works cleanly.",
        options=ConversionOptions(format_override="mini"),
    )
    assert res.report.status == ConversionStatus.SUCCESS
    assert "Plugin registry works cleanly." in res.body_markdown
