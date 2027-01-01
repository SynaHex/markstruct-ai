"""Phase 02 unit tests verifying the architecture, IDM, registry, security, and pipeline."""

from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from markstruct.core.config import AppSettings
from markstruct.core.exceptions import (
    AIConsentError,
    DecompressionLimitError,
    FileSizeLimitError,
    PathTraversalError,
    SSRFBlockedError,
    UnsupportedFormatError,
)
from markstruct.core.interfaces import (
    BaseAIProvider,
    BaseClassifier,
    BaseDetector,
    BaseExtractor,
    BaseFormatter,
    BaseMetadataExtractor,
    BaseValidator,
)
from markstruct.core.models import (
    BlockquoteBlock,
    CheckStatus,
    ClassificationResult,
    CodeBlock,
    ConversionMode,
    ConversionOptions,
    ConversionStatus,
    DetectionResult,
    DocumentCategory,
    DocumentMetadata,
    HeadingBlock,
    IntermediateDocument,
    ListBlock,
    ListItem,
    MetadataProvenance,
    OutputProfile,
    ParagraphBlock,
    TableBlock,
    TableCell,
    ValidationCheck,
    ValidationReport,
)
from markstruct.core.pipeline import ConversionPipeline
from markstruct.core.registry import ExtractorRegistry, ProfileRegistry
from markstruct.core.security import (
    ensure_within_directory,
    require_ai_consent,
    resolve_non_overwriting_path,
    sanitize_filename,
    validate_file_size,
    validate_url_for_ssrf,
    validate_zip_decompression,
)


# ---------------------------------------------------------------------------
# Minimal mock implementations for pipeline contract verification
# ---------------------------------------------------------------------------


class _MockDetector(BaseDetector):
    def detect(
        self,
        *,
        filename: str,
        content: bytes,
        format_override: str | None = None,
    ) -> DetectionResult:
        fmt = format_override or Path(filename).suffix.lstrip(".").lower() or "txt"
        return DetectionResult(
            detected_format=fmt,
            mime_type="text/plain",
            extension=Path(filename).suffix.lower(),
            encoding="utf-8",
            confidence=0.95,
            manual_override=bool(format_override),
        )


class _MockTextExtractor(BaseExtractor):
    name = "mock_txt"
    supported_formats = ("txt",)
    priority = 10

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        text = content.decode("utf-8")
        return IntermediateDocument(
            source_filename=filename,
            detection=detection,
            blocks=[
                HeadingBlock(level=1, text="Sample"),
                ParagraphBlock(text=text),
            ],
        )


class _MockClassifier(BaseClassifier):
    def classify(self, document: IntermediateDocument) -> ClassificationResult:
        return ClassificationResult(
            category=DocumentCategory.TECHNICAL_DOCUMENTATION,
            confidence=0.8,
            signals=["mock"],
        )


class _MockMetadataExtractor(BaseMetadataExtractor):
    def extract_metadata(self, document: IntermediateDocument) -> DocumentMetadata:
        meta = DocumentMetadata()
        meta.set_field("title", "Sample", MetadataProvenance.EXTRACTED)
        meta.set_field("source_format", document.detection.detected_format, MetadataProvenance.EXTRACTED)
        return meta


class _MockFormatter(BaseFormatter):
    def render(
        self,
        document: IntermediateDocument,
        options: ConversionOptions,
    ) -> tuple[str, str, str, list[str]]:
        fm = "---\ntitle: \"Sample\"\n---"
        body = "# Sample\n\n" + document.blocks[1].text  # type: ignore[union-attr]
        return f"{fm}\n\n{body}\n", fm, body, []


class _MockValidator(BaseValidator):
    def validate(
        self,
        *,
        document: IntermediateDocument,
        full_markdown: str,
        yaml_front_matter: str,
        body_markdown: str,
        processing_time_ms: float,
        corrections_applied: list[str],
    ) -> ValidationReport:
        check = ValidationCheck(
            name="yaml_syntax",
            status=CheckStatus.PASS,
            score=100.0,
            max_score=100.0,
            message="Valid",
        )
        return ValidationReport(
            status=ConversionStatus.SUCCESS,
            quality_score=100.0,
            checks=[check],
            processing_time_ms=processing_time_ms,
            source_size_bytes=document.source_size_bytes,
            output_size_bytes=len(full_markdown.encode("utf-8")),
            detected_type=document.detection.detected_format,
        )


class _MockExternalAIProvider(BaseAIProvider):
    provider_name = "mock_cloud"
    requires_external_network = True

    def is_available(self) -> bool:
        return True

    def analyze_document(
        self,
        document: IntermediateDocument,
        *,
        task: str,
    ) -> dict[str, Any]:
        return {"task": task}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_idm_round_trip_serialization() -> None:
    detection = DetectionResult(detected_format="docx", confidence=0.98)
    doc = IntermediateDocument(
        source_filename="report.docx",
        detection=detection,
        blocks=[
            HeadingBlock(level=1, text="Quarterly Report"),
            ParagraphBlock(text="Overview text."),
            ListBlock(
                ordered=False,
                items=[
                    ListItem(text="Parent item", checked=True, children=[
                        ListBlock(ordered=False, items=[ListItem(text="Nested item")])
                    ])
                ],
            ),
            TableBlock(
                headers=["Col A", "Col B"],
                rows=[["1", "2"]],
                cells=[[TableCell(content="Merged", col_span=2, is_header=True)]],
            ),
            BlockquoteBlock(text="Important note", blocks=[ParagraphBlock(text="Important note")]),
            CodeBlock(code="print('hi')", language="python", language_confidence=0.99),
        ],
    )

    assert doc.blocks[3].is_complex is True  # type: ignore[union-attr]
    payload = doc.model_dump_json()
    restored = IntermediateDocument.model_validate_json(payload)
    assert restored.source_filename == "report.docx"
    assert len(restored.blocks) == 6
    assert isinstance(restored.blocks[0], HeadingBlock)
    assert isinstance(restored.blocks[5], CodeBlock)


def test_metadata_provenance_and_no_fabrication() -> None:
    meta = DocumentMetadata()
    meta.set_field("title", "Architecture Guide", MetadataProvenance.EXTRACTED)
    meta.set_field("description", "Auto summary", MetadataProvenance.INFERRED)
    meta.set_field("author", None, MetadataProvenance.EXTRACTED)

    fm = meta.to_front_matter_dict()
    assert fm["title"] == "Architecture Guide"
    assert fm["description"] == "Auto summary"
    assert "author" not in fm
    assert meta.provenance["title"] == MetadataProvenance.EXTRACTED
    assert meta.provenance["description"] == MetadataProvenance.INFERRED
    assert "author" not in meta.provenance


def test_plugin_registry_and_profiles() -> None:
    registry = ExtractorRegistry()
    registry.register(_MockTextExtractor())
    assert registry.list_supported_formats() == ["txt"]

    resolved = registry.resolve(DetectionResult(detected_format="txt", confidence=1.0))
    assert resolved.name == "mock_txt"

    with pytest.raises(UnsupportedFormatError):
        registry.resolve(DetectionResult(detected_format="unknown_xyz", confidence=0.1))

    profiles = ProfileRegistry()
    assert len(profiles.list_profiles()) == 8
    assert profiles.get(OutputProfile.AI_RAG).allow_html_tables is False
    assert profiles.get(OutputProfile.OBSIDIAN).use_wikilinks is True


def test_security_guards(tmp_path: Path) -> None:
    settings = AppSettings(max_file_size_mb=1, max_decompressed_ratio=5, max_decompressed_size_mb=1)

    assert sanitize_filename("report 2027.pdf") == "report 2027.pdf"
    with pytest.raises(PathTraversalError):
        sanitize_filename("../../etc/passwd")
    with pytest.raises(PathTraversalError):
        sanitize_filename("dir\\..\\secret.txt")

    safe_child = tmp_path / "out.md"
    assert ensure_within_directory(tmp_path, safe_child) == safe_child.resolve()
    with pytest.raises(PathTraversalError):
        ensure_within_directory(tmp_path, tmp_path.parent / "escape.md")

    validate_file_size(1024, settings)
    with pytest.raises(FileSizeLimitError):
        validate_file_size(2 * 1024 * 1024, settings)

    # Zip bomb check
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", "A" * 50_000)
    with pytest.raises(DecompressionLimitError):
        validate_zip_decompression(buf.getvalue(), settings)

    # SSRF checks (offline IP literals & schemes)
    for bad_url in [
        "file:///etc/passwd",
        "http://127.0.0.1/admin",
        "http://localhost:8000",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/internal",
        "http://user:pass@example.com/",
    ]:
        with pytest.raises(SSRFBlockedError):
            validate_url_for_ssrf(bad_url)

    # AI consent gate
    with pytest.raises(AIConsentError):
        require_ai_consent(enable_ai=True, consent_granted=False, requires_external_network=True)
    require_ai_consent(enable_ai=True, consent_granted=True, requires_external_network=True)
    require_ai_consent(enable_ai=False, consent_granted=False, requires_external_network=True)

    # Non-overwriting path
    existing = tmp_path / "note.md"
    existing.write_text("existing", encoding="utf-8")
    assert resolve_non_overwriting_path(existing) == tmp_path / "note_1.md"


def test_pipeline_end_to_end_with_mock_plugins() -> None:
    registry = ExtractorRegistry()
    registry.register(_MockTextExtractor())

    pipeline = ConversionPipeline(
        detector=_MockDetector(),
        extractor_registry=registry,
        classifier=_MockClassifier(),
        metadata_extractor=_MockMetadataExtractor(),
        formatter=_MockFormatter(),
        validator=_MockValidator(),
        ai_provider=_MockExternalAIProvider(),
    )

    result = pipeline.convert(
        filename="hello.txt",
        content=b"Hello MarkStruct AI",
        options=ConversionOptions(custom_metadata={"owner": "docs-team"}),
    )
    assert result.report.status == ConversionStatus.SUCCESS
    assert result.report.quality_score == 100.0
    assert result.document.classification.category == DocumentCategory.TECHNICAL_DOCUMENTATION
    assert result.document.metadata.custom["owner"] == "docs-team"
    assert result.document.metadata.provenance["owner"] == MetadataProvenance.USER_EDITED
    assert "Hello MarkStruct AI" in result.markdown

    # Default mode must be PRESERVE and AI disabled
    default_opts = ConversionOptions()
    assert default_opts.mode == ConversionMode.PRESERVE
    assert default_opts.enable_ai is False

    # Requesting AI mode with external provider and no consent must fail
    with pytest.raises(AIConsentError):
        pipeline.convert(
            filename="hello.txt",
            content=b"Hello",
            options=ConversionOptions(mode=ConversionMode.AI_ENHANCED),
        )
