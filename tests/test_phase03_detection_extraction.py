"""Phase 03 unit & integration tests for format detection and extractor plugins."""

from __future__ import annotations

from io import BytesIO

import pymupdf
import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook
from pptx import Presentation

from markstruct.core.exceptions import ExtractionError
from markstruct.core.models import (
    CodeBlock,
    ConversionOptions,
    HeadingBlock,
    ListBlock,
    MetadataProvenance,
    ParagraphBlock,
    TableBlock,
)
from markstruct.detection import IntelligentDetector
from markstruct.extractors import create_default_registry


def _make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Annual Summary", fontsize=22)
    page.insert_text((72, 120), "Revenue grew by 18% year over year.", fontsize=11)
    doc.set_metadata({"title": "Annual Summary", "author": "Finance Team"})
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes() -> bytes:
    doc = DocxDocument()
    doc.core_properties.title = "Project Spec"
    doc.core_properties.author = "Engineering"
    doc.add_heading("Architecture Overview", level=1)
    doc.add_paragraph("Core pipeline uses a modular registry.")
    doc.add_paragraph("First item", style="List Bullet")
    doc.add_paragraph("Second item", style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Component"
    table.cell(0, 1).text = "Owner"
    table.cell(1, 0).text = "Detector"
    table.cell(1, 1).text = "Platform"
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_pptx_bytes() -> bytes:
    prs = Presentation()
    prs.core_properties.title = "Launch Deck"
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Q1 Milestones"
    tf = slide.placeholders[1].text_frame
    tf.text = "Core engine complete"
    p = tf.add_paragraph()
    p.text = "Validation rules passing"
    slide.notes_slide.notes_text_frame.text = "Mention local-first privacy."
    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Region", "Revenue"])
    ws.append(["North", 1200])
    ws.append(["South", 950])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_detector_multiformat_and_mismatch() -> None:
    detector = IntelligentDetector()

    # Misleading extension: JSON saved as .txt
    json_bytes = b'{"service": "markstruct", "version": 1}'
    res = detector.detect(filename="notes.txt", content=json_bytes)
    assert res.detected_format == "json"
    assert res.extension_mismatch is True
    assert res.confidence >= 0.90

    # Manual override
    override = detector.detect(filename="notes.txt", content=json_bytes, format_override="txt")
    assert override.detected_format == "txt"
    assert override.manual_override is True
    assert override.confidence == 1.0

    # XML, TOML, YAML, HTML, CSV, Markdown, Python
    assert detector.detect(filename="data.xml", content=b"<root><item>1</item></root>").detected_format == "xml"
    assert detector.detect(filename="cfg.toml", content=b'[app]\nname = "demo"\n').detected_format == "toml"
    assert detector.detect(filename="cfg.yaml", content=b"name: demo\nversion: 1\n").detected_format == "yaml"
    assert detector.detect(filename="page.txt", content=b"<!DOCTYPE html><html><body><h1>Hi</h1></body></html>").detected_format == "html"
    assert detector.detect(filename="data.csv", content=b"a,b,c\n1,2,3\n4,5,6\n").detected_format == "csv"
    assert detector.detect(filename="doc.md", content=b"---\ntitle: Test\n---\n# Heading\nBody").detected_format == "markdown"

    py_res = detector.detect(filename="script.py", content=b"def hello(name: str) -> str:\n    return f'hi {name}'\n")
    assert py_res.detected_format == "code"
    assert py_res.language == "python"

    # Binary container detection
    assert detector.detect(filename="file.bin", content=_make_pdf_bytes()).detected_format == "pdf"
    assert detector.detect(filename="file.bin", content=_make_docx_bytes()).detected_format == "docx"
    assert detector.detect(filename="file.bin", content=_make_xlsx_bytes()).detected_format == "xlsx"
    assert detector.detect(filename="file.bin", content=_make_pptx_bytes()).detected_format == "pptx"


def test_pdf_docx_pptx_xlsx_extractors() -> None:
    detector = IntelligentDetector()
    registry = create_default_registry()
    opts = ConversionOptions()

    # PDF
    pdf_bytes = _make_pdf_bytes()
    pdf_det = detector.detect(filename="summary.pdf", content=pdf_bytes)
    pdf_doc = registry.resolve(pdf_det).extract(content=pdf_bytes, filename="summary.pdf", detection=pdf_det, options=opts)
    assert pdf_doc.metadata.title == "Annual Summary"
    assert pdf_doc.metadata.author == "Finance Team"
    assert any(isinstance(b, HeadingBlock) for b in pdf_doc.blocks)

    # DOCX
    docx_bytes = _make_docx_bytes()
    docx_det = detector.detect(filename="spec.docx", content=docx_bytes)
    docx_doc = registry.resolve(docx_det).extract(content=docx_bytes, filename="spec.docx", detection=docx_det, options=opts)
    assert docx_doc.metadata.title == "Project Spec"
    assert any(isinstance(b, HeadingBlock) for b in docx_doc.blocks)
    assert any(isinstance(b, ListBlock) for b in docx_doc.blocks)
    assert any(isinstance(b, TableBlock) and b.headers == ["Component", "Owner"] for b in docx_doc.blocks)

    # PPTX
    pptx_bytes = _make_pptx_bytes()
    pptx_det = detector.detect(filename="deck.pptx", content=pptx_bytes)
    pptx_doc = registry.resolve(pptx_det).extract(content=pptx_bytes, filename="deck.pptx", detection=pptx_det, options=opts)
    assert pptx_doc.metadata.title == "Launch Deck"
    assert any(isinstance(b, ParagraphBlock) and "local-first privacy" in b.text for b in pptx_doc.blocks)

    # XLSX
    xlsx_bytes = _make_xlsx_bytes()
    xlsx_det = detector.detect(filename="sales.xlsx", content=xlsx_bytes)
    xlsx_doc = registry.resolve(xlsx_det).extract(content=xlsx_bytes, filename="sales.xlsx", detection=xlsx_det, options=opts)
    assert any(isinstance(b, HeadingBlock) and b.text == "Sales" for b in xlsx_doc.blocks)
    assert any(isinstance(b, TableBlock) and b.headers == ["Region", "Revenue"] for b in xlsx_doc.blocks)


def test_markdown_and_structured_extractors() -> None:
    detector = IntelligentDetector()
    registry = create_default_registry()
    opts = ConversionOptions()

    # Markdown with existing front matter + task list + table
    md_bytes = (
        "---\ntitle: Existing Note\ntags:\n  - alpha\n---\n\n"
        "# Body Heading\n\n- [x] Done task\n- [ ] Open task\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n"
    ).encode("utf-8")
    md_det = detector.detect(filename="note.md", content=md_bytes)
    md_doc = registry.resolve(md_det).extract(content=md_bytes, filename="note.md", detection=md_det, options=opts)
    assert md_doc.metadata.existing_front_matter == {"title": "Existing Note", "tags": ["alpha"]}
    assert md_doc.metadata.provenance["title"] == MetadataProvenance.EXISTING_FRONT_MATTER
    assert any(isinstance(b, ListBlock) and b.items[0].checked is True for b in md_doc.blocks)
    assert any(isinstance(b, TableBlock) for b in md_doc.blocks)

    # JSON array of objects produces table + code block
    json_bytes = b'[{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}]'
    j_det = detector.detect(filename="items.json", content=json_bytes)
    j_doc = registry.resolve(j_det).extract(content=json_bytes, filename="items.json", detection=j_det, options=opts)
    assert any(isinstance(b, TableBlock) for b in j_doc.blocks)
    assert any(isinstance(b, CodeBlock) and b.language == "json" for b in j_doc.blocks)

    # YAML config kept in body, not confused with front matter
    yaml_bytes = b"server:\n  host: localhost\n  port: 8080\n"
    y_det = detector.detect(filename="config.yaml", content=yaml_bytes)
    y_doc = registry.resolve(y_det).extract(content=yaml_bytes, filename="config.yaml", detection=y_det, options=opts)
    assert y_doc.metadata.existing_front_matter is None
    assert any(isinstance(b, CodeBlock) and b.language == "yaml" for b in y_doc.blocks)


def test_html_and_security_rejections() -> None:
    detector = IntelligentDetector()
    registry = create_default_registry()
    opts = ConversionOptions()

    html_bytes = (
        b"<!DOCTYPE html><html lang='en'><head><title>Guide</title>"
        b"<meta name='author' content='Alice'></head>"
        b"<body><h1>Intro</h1><p>Hello world.</p><script>alert(1)</script>"
        b"<table><tr><th colspan='2'>Header</th></tr><tr><td>A</td><td>B</td></tr></table>"
        b"</body></html>"
    )
    h_det = detector.detect(filename="guide.html", content=html_bytes)
    h_doc = registry.resolve(h_det).extract(content=html_bytes, filename="guide.html", detection=h_det, options=opts)
    assert h_doc.metadata.title == "Guide"
    assert h_doc.metadata.author == "Alice"
    assert h_doc.metadata.language == "en"
    assert "alert(1)" not in (h_doc.source_text_snapshot or "")
    assert any(isinstance(b, TableBlock) and b.is_complex for b in h_doc.blocks)

    # Unsafe YAML tag rejected by safe_load
    unsafe_yaml = b"!!python/object/apply:os.system ['echo pwned']"
    uy_det = detector.detect(filename="bad.yaml", content=unsafe_yaml, format_override="yaml")
    with pytest.raises(ExtractionError):
        registry.resolve(uy_det).extract(content=unsafe_yaml, filename="bad.yaml", detection=uy_det, options=opts)

    # XML entity expansion bomb rejected by defusedxml
    xml_bomb = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
        b'<lolz>&lol2;</lolz>'
    )
    xb_det = detector.detect(filename="bomb.xml", content=xml_bomb, format_override="xml")
    with pytest.raises(ExtractionError):
        registry.resolve(xb_det).extract(content=xml_bomb, filename="bomb.xml", detection=xb_det, options=opts)
