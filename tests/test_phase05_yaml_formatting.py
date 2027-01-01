"""Phase 05 unit tests for YAML generation and smart Markdown formatting."""

from __future__ import annotations

import yaml

from markstruct.classification import EmbeddedContentDetector
from markstruct.core.models import (
    BlockquoteBlock,
    CodeBlock,
    ConversionMode,
    ConversionOptions,
    DetectionResult,
    DocumentCategory,
    DocumentMetadata,
    FootnoteBlock,
    HeadingBlock,
    ImageBlock,
    IntermediateDocument,
    ListBlock,
    ListItem,
    MathBlock,
    MetadataProvenance,
    OutputProfile,
    ParagraphBlock,
    ReferenceBlock,
    TableBlock,
    TableCell,
)
from markstruct.formatting import MarkdownFormatter
from markstruct.metadata import MetadataExtractorImpl, generate_yaml_front_matter, validate_yaml_block


def _sample_doc() -> IntermediateDocument:
    return IntermediateDocument(
        source_filename="sales_analysis.pdf",
        detection=DetectionResult(detected_format="pdf", confidence=0.98),
        blocks=[
            HeadingBlock(level=1, text="Sales Performance Analysis"),
            ParagraphBlock(text="Quarterly revenue summary."),
            HeadingBlock(level=3, text="Regional Breakdown"),  # skipped H2 intentionally
            ParagraphBlock(text='{"region": "North", "revenue": 1200}'),
            ListBlock(
                ordered=False,
                items=[
                    ListItem(
                        text="Parent task",
                        checked=True,
                        children=[ListBlock(ordered=False, items=[ListItem(text="Sub item")])],
                    )
                ],
            ),
            TableBlock(
                headers=["Region", "Q1", "Q2"],
                rows=[["North", "100", "120"]],
            ),
            TableBlock(
                headers=["Merged A", "Merged B"],
                cells=[
                    [TableCell(content="Header Span", col_span=2, is_header=True)],
                    [TableCell(content="Val 1"), TableCell(content="Val 2")],
                ],
                has_merged_cells=True,
            ),
            BlockquoteBlock(text="Focus on retention."),
            ImageBlock(alt_text="Chart", asset_path="assets/chart.png"),
            MathBlock(expression="E = mc^2", display=True),
            FootnoteBlock(identifier="1", text="Audited figures."),
            ReferenceBlock(label="R1", citation="Annual Report 2026", url="https://example.com"),
        ],
    )


def test_yaml_generation_and_no_fabrication() -> None:
    doc = _sample_doc()
    meta_ext = MetadataExtractorImpl()
    meta = meta_ext.extract_metadata(doc)

    assert meta.title == "Sales Performance Analysis"
    assert meta.provenance["title"] == MetadataProvenance.EXTRACTED
    assert meta.author is None
    assert meta.version is None

    fm = generate_yaml_front_matter(meta)
    ok, err = validate_yaml_block(fm)
    assert ok is True
    assert err is None

    parsed = yaml.safe_load(fm.strip().strip("-").strip())
    assert parsed["title"] == "Sales Performance Analysis"
    assert parsed["source_format"] == "pdf"
    assert "author" not in parsed
    assert "version" not in parsed


def test_preserve_vs_smart_mode_and_embedded_fencing() -> None:
    doc = _sample_doc()
    doc.embedded_blocks = EmbeddedContentDetector().detect(doc)
    doc.metadata = MetadataExtractorImpl().extract_metadata(doc)
    formatter = MarkdownFormatter()

    # Preserve mode leaves H3 skipped and embedded JSON paragraph unwrapped
    full_p, fm_p, body_p, corr_p = formatter.render(doc, ConversionOptions(mode=ConversionMode.PRESERVE))
    assert "### Regional Breakdown" in body_p
    assert "```json" not in body_p
    assert "<table>" in body_p  # complex table still preserved safely as HTML
    assert full_p.startswith("---")
    assert full_p.count("\n---\n") == 1  # single front matter block

    # Smart mode normalizes H3 -> H2 and wraps embedded JSON in fenced code block
    full_s, fm_s, body_s, corr_s = formatter.render(doc, ConversionOptions(mode=ConversionMode.SMART))
    assert "## Regional Breakdown" in body_s
    assert "```json" in body_s
    assert any("Normalized heading level" in c for c in corr_s)
    assert any("Wrapped embedded json" in c for c in corr_s)
    assert fm_s == fm_p


def test_output_profiles_and_custom_template() -> None:
    doc = _sample_doc()
    doc.metadata = MetadataExtractorImpl().extract_metadata(doc)
    formatter = MarkdownFormatter()

    # Obsidian uses wikilinks for images
    _, _, obs_body, _ = formatter.render(doc, ConversionOptions(profile=OutputProfile.OBSIDIAN))
    assert "![[assets/chart.png]]" in obs_body

    # AI & RAG disables HTML tables
    _, _, rag_body, _ = formatter.render(doc, ConversionOptions(profile=OutputProfile.AI_RAG))
    assert "<table>" not in rag_body

    # Technical / Research / Business include generated Table of Contents
    for prof in (OutputProfile.TECHNICAL, OutputProfile.RESEARCH, OutputProfile.BUSINESS):
        _, _, body, _ = formatter.render(doc, ConversionOptions(profile=prof))
        assert "## Table of Contents" in body

    # Custom template
    tpl = "{{front_matter}}\n\n<!-- DOC: {{title}} -->\n{{body}}"
    custom_md, _, _, _ = formatter.render(
        doc,
        ConversionOptions(profile=OutputProfile.CUSTOM, custom_template=tpl),
    )
    assert "<!-- DOC: Sales Performance Analysis -->" in custom_md


def test_invalid_yaml_validation() -> None:
    ok, err = validate_yaml_block("---\ntitle: [unclosed\n---")
    assert ok is False
    assert err is not None

    ok2, err2 = validate_yaml_block("title: missing delimiters")
    assert ok2 is False
    assert err2 is not None
