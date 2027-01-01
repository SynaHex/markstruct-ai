"""Phase 04 unit tests for document classification and embedded content detection."""

from __future__ import annotations

from markstruct.classification import EmbeddedContentDetector, RuleBasedClassifier
from markstruct.core.models import (
    CodeBlock,
    DetectionResult,
    DocumentCategory,
    EmbeddedContentType,
    HeadingBlock,
    IntermediateDocument,
    ParagraphBlock,
    TableBlock,
)


def _doc(filename: str, fmt: str, blocks: list) -> IntermediateDocument:
    return IntermediateDocument(
        source_filename=filename,
        detection=DetectionResult(detected_format=fmt, confidence=0.95),
        blocks=blocks,
    )


def test_classifier_categories() -> None:
    clf = RuleBasedClassifier()

    assert clf.classify(_doc("app.yaml", "yaml", [CodeBlock(code="a: 1", language="yaml")])).category == DocumentCategory.CONFIGURATION_FILE
    assert clf.classify(_doc("sales.csv", "csv", [TableBlock(headers=["A"], rows=[["1"]])])).category == DocumentCategory.DATASET

    resume_doc = _doc(
        "jane_resume.docx",
        "docx",
        [
            HeadingBlock(level=1, text="Jane Doe"),
            HeadingBlock(level=2, text="Experience"),
            HeadingBlock(level=2, text="Education"),
            HeadingBlock(level=2, text="Skills"),
        ],
    )
    assert clf.classify(resume_doc).category == DocumentCategory.RESUME

    research_doc = _doc(
        "transformers_paper.pdf",
        "pdf",
        [
            HeadingBlock(level=1, text="Abstract"),
            HeadingBlock(level=2, text="Methodology"),
            ParagraphBlock(text="As shown by Smith et al. (2025), doi:10.1000/xyz"),
            HeadingBlock(level=2, text="References"),
        ],
    )
    assert clf.classify(research_doc).category == DocumentCategory.RESEARCH_PAPER

    financial_doc = _doc(
        "fy2026_earnings.pdf",
        "pdf",
        [
            HeadingBlock(level=1, text="Balance Sheet"),
            HeadingBlock(level=2, text="Income Statement"),
            ParagraphBlock(text="EBITDA reached $12M in fiscal year 2026."),
            TableBlock(headers=["Metric", "Value"], rows=[["Revenue", "$50M"]]),
        ],
    )
    assert clf.classify(financial_doc).category == DocumentCategory.FINANCIAL_REPORT

    meeting_doc = _doc(
        "weekly_sync.txt",
        "txt",
        [
            HeadingBlock(level=1, text="Meeting Notes"),
            ParagraphBlock(text="Attendees: Alice, Bob. Agenda: launch readiness. Action Items: finalize docs."),
        ],
    )
    assert clf.classify(meeting_doc).category == DocumentCategory.MEETING_NOTES

    tech_doc = _doc(
        "api_guide.md",
        "markdown",
        [
            HeadingBlock(level=1, text="API Installation & Configuration"),
            ParagraphBlock(text="Authentication endpoint parameters."),
            CodeBlock(code="curl https://example.com/api", language="bash"),
        ],
    )
    assert clf.classify(tech_doc).category == DocumentCategory.TECHNICAL_DOCUMENTATION

    business_doc = _doc(
        "q4_sales_report.pdf",
        "pdf",
        [
            HeadingBlock(level=1, text="Executive Summary"),
            ParagraphBlock(text="Performance analysis and KPI recommendations for stakeholders."),
        ],
    )
    assert clf.classify(business_doc).category == DocumentCategory.BUSINESS_REPORT

    edu_doc = _doc(
        "python_lesson1.md",
        "markdown",
        [
            HeadingBlock(level=1, text="Lesson 1: Learning Objectives"),
            ParagraphBlock(text="Complete the chapter exercise and quiz."),
        ],
    )
    assert clf.classify(edu_doc).category == DocumentCategory.EDUCATIONAL_MATERIAL

    project_doc = _doc(
        "README.md",
        "markdown",
        [
            HeadingBlock(level=1, text="Project Overview"),
            HeadingBlock(level=2, text="Roadmap"),
            ParagraphBlock(text="Scope, milestones, and deliverables."),
        ],
    )
    assert clf.classify(project_doc).category == DocumentCategory.PROJECT_DOCUMENTATION

    generic_doc = _doc("notes.txt", "txt", [ParagraphBlock(text="Just a short plain sentence.")])
    assert clf.classify(generic_doc).category == DocumentCategory.GENERAL_DOCUMENT


def test_embedded_structured_content_detection() -> None:
    detector = EmbeddedContentDetector()
    doc = _doc(
        "mixed.txt",
        "txt",
        [
            ParagraphBlock(text="Normal introductory paragraph explaining the setup."),
            ParagraphBlock(text='{"service": "api", "port": 8080}'),
            ParagraphBlock(text="host: localhost\nport: 5432\nssl: true"),
            ParagraphBlock(text="<config><mode>prod</mode></config>"),
            ParagraphBlock(text="SELECT id, name FROM users WHERE active = 1;"),
            ParagraphBlock(text="from pathlib import Path\ndef read(p: Path) -> str:\n    return p.read_text()"),
            ParagraphBlock(text="DB_HOST=localhost\nDB_PORT=5432\nDB_NAME=app"),
            ParagraphBlock(text="Region\tQ1\tQ2\nNorth\t10\t12\nSouth\t8\t9"),
        ],
    )

    markers = detector.detect(doc)
    found_types = [m.content_type for m in markers]
    assert EmbeddedContentType.JSON in found_types
    assert EmbeddedContentType.YAML in found_types
    assert EmbeddedContentType.XML in found_types
    assert EmbeddedContentType.SQL in found_types
    assert EmbeddedContentType.PYTHON in found_types
    assert EmbeddedContentType.CONFIG in found_types
    assert EmbeddedContentType.TABLE in found_types
    # Normal prose paragraph (index 0) should not be flagged
    assert all(m.block_index != 0 for m in markers)
