"""Phase 06 unit & end-to-end tests for validation scoring and default pipeline."""

from __future__ import annotations

from io import BytesIO

from docx import Document as DocxDocument

from markstruct.core.models import (
    CheckStatus,
    ConversionMode,
    ConversionOptions,
    ConversionStatus,
    DetectionResult,
    IntermediateDocument,
    OutputProfile,
)
from markstruct.factory import create_default_pipeline
from markstruct.validation import QualityValidator


def _make_docx_bytes() -> bytes:
    doc = DocxDocument()
    doc.core_properties.title = "Q1 Engineering Plan"
    doc.core_properties.author = "Platform Team"
    doc.add_heading("Roadmap", level=1)
    doc.add_paragraph("Key deliverables and milestones for the first quarter.")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Milestone"
    tbl.cell(0, 1).text = "Status"
    tbl.cell(1, 0).text = "Validation Engine"
    tbl.cell(1, 1).text = "Done"
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_transparent_weighted_score_math() -> None:
    doc = IntermediateDocument(
        source_filename="demo.txt",
        source_text_snapshot="hello world alpha beta",
        detection=DetectionResult(detected_format="txt", confidence=0.95),
    )
    validator = QualityValidator()
    report = validator.validate(
        document=doc,
        full_markdown="---\ntitle: Demo\nsource_format: txt\n---\n\n# Demo\n\nhello world alpha beta\n",
        yaml_front_matter="---\ntitle: Demo\nsource_format: txt\n---",
        body_markdown="# Demo\n\nhello world alpha beta",
        processing_time_ms=12.5,
        corrections_applied=[],
    )
    total_w = sum(c.weight for c in report.checks)
    expected = round(sum((c.score / c.max_score) * c.weight for c in report.checks) / total_w * 100.0, 2)
    assert report.quality_score == expected
    assert len(report.checks) == 10
    assert report.processing_time_ms == 12.5


def test_validator_catches_structural_and_syntax_defects() -> None:
    doc = IntermediateDocument(
        source_filename="broken.md",
        source_text_snapshot="alpha beta gamma delta epsilon",
        detection=DetectionResult(detected_format="markdown", confidence=0.9),
        unsupported_elements=["embedded_macro"],
    )
    validator = QualityValidator()
    bad_body = (
        "# Title\n\n"
        "### Skipped Level\n\n"
        "[empty link]()\n"
        "<table><tr><td>no closing tag\n"
        "bad char \ufffd\n"
        "```python\nprint('unclosed'\n"
    )
    bad_fm = "---\ntitle: [broken\n---"
    report = validator.validate(
        document=doc,
        full_markdown=f"{bad_fm}\n\n{bad_body}",
        yaml_front_matter=bad_fm,
        body_markdown=bad_body,
        processing_time_ms=1.0,
        corrections_applied=[],
    )
    by_name = {c.name: c for c in report.checks}
    assert report.status == ConversionStatus.FAILED
    assert by_name["yaml_syntax"].status == CheckStatus.FAIL
    assert by_name["code_block_integrity"].status == CheckStatus.FAIL
    assert by_name["table_integrity"].status == CheckStatus.FAIL
    assert by_name["heading_hierarchy"].status == CheckStatus.WARN
    assert by_name["link_preservation"].status == CheckStatus.WARN
    assert by_name["unsupported_content"].status == CheckStatus.WARN
    assert by_name["encoding_integrity"].status == CheckStatus.WARN
    assert report.quality_score < 60.0


def test_end_to_end_real_pipeline_no_ai() -> None:
    pipeline = create_default_pipeline()

    # 1. DOCX end-to-end
    docx_res = pipeline.convert(
        filename="plan.docx",
        content=_make_docx_bytes(),
        options=ConversionOptions(mode=ConversionMode.SMART, profile=OutputProfile.GFM),
    )
    assert docx_res.report.status in {ConversionStatus.SUCCESS, ConversionStatus.SUCCESS_WITH_WARNINGS}
    assert docx_res.report.quality_score >= 90.0
    assert "title: Q1 Engineering Plan" in docx_res.yaml_front_matter
    assert "Validation Engine" in docx_res.body_markdown

    # 2. JSON misleadingly named .txt end-to-end
    json_res = pipeline.convert(
        filename="payload.txt",
        content=b'[{"id": 1, "service": "markstruct"}, {"id": 2, "service": "validator"}]',
    )
    assert json_res.document.detection.detected_format == "json"
    assert json_res.document.detection.extension_mismatch is True
    assert json_res.report.quality_score >= 90.0
    assert "```json" in json_res.body_markdown
