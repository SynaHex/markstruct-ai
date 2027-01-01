"""Intermediate Document Model (IDM) and domain schemas for MarkStruct AI."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Any, Literal, Union
from uuid import uuid4

from pydantic import BaseModel, Field


class DocumentCategory(str, Enum):
    """Supported semantic document categories."""

    BUSINESS_REPORT = "business_report"
    RESEARCH_PAPER = "research_paper"
    TECHNICAL_DOCUMENTATION = "technical_documentation"
    PROJECT_DOCUMENTATION = "project_documentation"
    RESUME = "resume"
    FINANCIAL_REPORT = "financial_report"
    MEETING_NOTES = "meeting_notes"
    EDUCATIONAL_MATERIAL = "educational_material"
    CONFIGURATION_FILE = "configuration_file"
    DATASET = "dataset"
    GENERAL_DOCUMENT = "general_document"


class ConversionMode(str, Enum):
    """Conversion strictness modes."""

    PRESERVE = "preserve"
    SMART = "smart"
    AI_ENHANCED = "ai_enhanced"


class OutputProfile(str, Enum):
    """Supported Markdown output profiles."""

    COMMONMARK = "commonmark"
    GFM = "gfm"
    OBSIDIAN = "obsidian"
    AI_RAG = "ai_rag"
    TECHNICAL = "technical"
    RESEARCH = "research"
    BUSINESS = "business"
    CUSTOM = "custom"


class MetadataProvenance(str, Enum):
    """Origin tracking for every metadata field."""

    EXTRACTED = "extracted"
    INFERRED = "inferred"
    USER_EDITED = "user_edited"
    EXISTING_FRONT_MATTER = "existing_front_matter"


class EmbeddedContentType(str, Enum):
    """Types of embedded structured blocks detected inside prose documents."""

    YAML = "yaml"
    JSON = "json"
    XML = "xml"
    SQL = "sql"
    PYTHON = "python"
    CONFIG = "config"
    TABLE = "table"


class CheckStatus(str, Enum):
    """Result status for an individual validation check."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


class ConversionStatus(str, Enum):
    """Overall conversion outcome status."""

    SUCCESS = "success"
    SUCCESS_WITH_WARNINGS = "success_with_warnings"
    FAILED = "failed"


# ---------------------------------------------------------------------------
# Format Detection & Classification
# ---------------------------------------------------------------------------


class DetectionCandidate(BaseModel):
    """A single candidate format with its detection confidence."""

    format_id: str
    mime_type: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class DetectionResult(BaseModel):
    """Outcome of multi-signal format detection."""

    detected_format: str
    mime_type: str | None = None
    extension: str | None = None
    magic_signature: str | None = None
    encoding: str | None = None
    language: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    extension_mismatch: bool = False
    manual_override: bool = False
    candidates: list[DetectionCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class EmbeddedContentMarker(BaseModel):
    """Annotation describing an embedded structured block inside a document."""

    content_type: EmbeddedContentType
    block_index: int = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    language: str | None = None
    notes: str | None = None


class ClassificationResult(BaseModel):
    """Document category classification result."""

    category: DocumentCategory = DocumentCategory.GENERAL_DOCUMENT
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)
    source: Literal["rule_based", "ai_inferred", "manual"] = "rule_based"


# ---------------------------------------------------------------------------
# Metadata & Provenance
# ---------------------------------------------------------------------------


class DocumentMetadata(BaseModel):
    """Structured metadata with field-level provenance tracking.

    Never fabricate missing fields: unset fields remain None or empty.
    """

    title: str | None = None
    author: str | None = None
    created_date: str | None = None
    modified_date: str | None = None
    document_type: DocumentCategory | None = None
    source_format: str | None = None
    language: str | None = None
    description: str | None = None
    keywords: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    version: str | None = None
    custom: dict[str, Any] = Field(default_factory=dict)

    # Preserves raw existing YAML front matter when present in Markdown inputs
    existing_front_matter: dict[str, Any] | None = None
    provenance: dict[str, MetadataProvenance] = Field(default_factory=dict)

    def set_field(
        self,
        name: str,
        value: Any,
        provenance: MetadataProvenance,
    ) -> None:
        """Set a metadata field and record its provenance atomically."""
        if value is None:
            return
        if name in type(self).model_fields and name not in {
            "custom",
            "existing_front_matter",
            "provenance",
        }:
            setattr(self, name, value)
        else:
            self.custom[name] = value
        self.provenance[name] = provenance

    def to_front_matter_dict(self) -> dict[str, Any]:
        """Serialize non-empty metadata fields suitable for YAML front matter."""
        data: dict[str, Any] = {}
        ordered_fields = [
            "title",
            "author",
            "created_date",
            "modified_date",
            "document_type",
            "source_format",
            "language",
            "description",
            "keywords",
            "tags",
            "version",
        ]
        for field_name in ordered_fields:
            val = getattr(self, field_name)
            if val is None or val == [] or val == "":
                continue
            if isinstance(val, Enum):
                data[field_name] = val.value
            else:
                data[field_name] = val
        for key, val in self.custom.items():
            if val is not None and val != "" and key not in data:
                data[key] = val
        return data


# ---------------------------------------------------------------------------
# Inline & Block AST (Intermediate Document Model)
# ---------------------------------------------------------------------------


class InlineSpan(BaseModel):
    """Inline rich-text span within a paragraph, heading, list item, or cell."""

    text: str
    bold: bool = False
    italic: bool = False
    strikethrough: bool = False
    code: bool = False
    link_url: str | None = None
    link_title: str | None = None
    footnote_ref: str | None = None
    math: bool = False


class HeadingBlock(BaseModel):
    type: Literal["heading"] = "heading"
    level: int = Field(ge=1, le=6)
    text: str
    spans: list[InlineSpan] = Field(default_factory=list)
    anchor: str | None = None


class ParagraphBlock(BaseModel):
    type: Literal["paragraph"] = "paragraph"
    text: str
    spans: list[InlineSpan] = Field(default_factory=list)


class ListItem(BaseModel):
    """A single list item supporting task checkboxes and nested child lists."""

    text: str
    spans: list[InlineSpan] = Field(default_factory=list)
    checked: bool | None = None
    children: list[ListBlock] = Field(default_factory=list)


class ListBlock(BaseModel):
    type: Literal["list"] = "list"
    ordered: bool = False
    start_index: int = Field(default=1, ge=0)
    items: list[ListItem] = Field(default_factory=list)


class TableCell(BaseModel):
    """Represents a table cell with optional row/column spanning."""

    content: str
    spans: list[InlineSpan] = Field(default_factory=list)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    is_header: bool = False
    align: Literal["left", "center", "right"] | None = None


class TableBlock(BaseModel):
    """Tabular block supporting both simple pipe tables and complex HTML fallback."""

    type: Literal["table"] = "table"
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    cells: list[list[TableCell]] = Field(default_factory=list)
    caption: str | None = None
    has_merged_cells: bool = False

    @property
    def is_complex(self) -> bool:
        """True when standard Markdown pipe tables cannot represent the table faithfully."""
        if self.has_merged_cells:
            return True
        for row in self.cells:
            for cell in row:
                if cell.row_span > 1 or cell.col_span > 1 or "\n" in cell.content:
                    return True
        return any("\n" in cell for row in self.rows for cell in row)


class BlockquoteBlock(BaseModel):
    type: Literal["blockquote"] = "blockquote"
    text: str
    blocks: list[DocumentBlock] = Field(default_factory=list)


class CodeBlock(BaseModel):
    type: Literal["code"] = "code"
    code: str
    language: str | None = None
    language_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    filename: str | None = None
    is_embedded_detection: bool = False


class ImageBlock(BaseModel):
    type: Literal["image"] = "image"
    alt_text: str = ""
    source_ref: str | None = None
    asset_path: str | None = None
    caption: str | None = None
    mime_type: str | None = None


class FootnoteBlock(BaseModel):
    type: Literal["footnote"] = "footnote"
    identifier: str
    text: str
    spans: list[InlineSpan] = Field(default_factory=list)


class MathBlock(BaseModel):
    type: Literal["math"] = "math"
    expression: str
    display: bool = True


class HorizontalRuleBlock(BaseModel):
    type: Literal["hr"] = "hr"


class TableOfContentsEntry(BaseModel):
    title: str
    level: int = Field(ge=1, le=6)
    anchor: str


class TableOfContentsBlock(BaseModel):
    type: Literal["toc"] = "toc"
    entries: list[TableOfContentsEntry] = Field(default_factory=list)


class ReferenceBlock(BaseModel):
    type: Literal["reference"] = "reference"
    label: str
    citation: str
    url: str | None = None


class RawHtmlBlock(BaseModel):
    type: Literal["raw_html"] = "raw_html"
    html: str
    reason: str | None = None


DocumentBlock = Annotated[
    Union[
        HeadingBlock,
        ParagraphBlock,
        ListBlock,
        TableBlock,
        BlockquoteBlock,
        CodeBlock,
        ImageBlock,
        FootnoteBlock,
        MathBlock,
        HorizontalRuleBlock,
        TableOfContentsBlock,
        ReferenceBlock,
        RawHtmlBlock,
    ],
    Field(discriminator="type"),
]

# Resolve forward references for recursive models
ListItem.model_rebuild()
ListBlock.model_rebuild()
BlockquoteBlock.model_rebuild()


# ---------------------------------------------------------------------------
# Assets, Documents, Options & Reports
# ---------------------------------------------------------------------------


class AssetItem(BaseModel):
    """Binary or referenced asset extracted alongside a document."""

    asset_id: str = Field(default_factory=lambda: uuid4().hex[:12])
    filename: str
    mime_type: str | None = None
    size_bytes: int = Field(default=0, ge=0)
    relative_path: str | None = None
    alt_text: str | None = None


class IntermediateDocument(BaseModel):
    """Format-independent representation flowing through the MarkStruct AI pipeline."""

    doc_id: str = Field(default_factory=lambda: uuid4().hex)
    source_filename: str
    source_size_bytes: int = Field(default=0, ge=0)
    source_text_snapshot: str | None = None
    detection: DetectionResult
    classification: ClassificationResult = Field(default_factory=ClassificationResult)
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    blocks: list[DocumentBlock] = Field(default_factory=list)
    embedded_blocks: list[EmbeddedContentMarker] = Field(default_factory=list)
    assets: list[AssetItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    unsupported_elements: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConversionOptions(BaseModel):
    """User-configurable conversion options."""

    mode: ConversionMode = ConversionMode.PRESERVE
    profile: OutputProfile = OutputProfile.GFM
    format_override: str | None = None
    include_front_matter: bool = True
    custom_metadata: dict[str, Any] = Field(default_factory=dict)
    custom_template: str | None = None
    enable_ai: bool = False
    ai_consent_granted: bool = False


class ValidationCheck(BaseModel):
    """Single deterministic rule check inside the validation report."""

    name: str
    status: CheckStatus
    score: float = Field(ge=0.0)
    max_score: float = Field(gt=0.0)
    weight: float = Field(default=1.0, gt=0.0)
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ValidationReport(BaseModel):
    """Transparent conversion quality report with rule-based score out of 100."""

    status: ConversionStatus
    quality_score: float = Field(ge=0.0, le=100.0)
    checks: list[ValidationCheck] = Field(default_factory=list)
    processing_time_ms: float = Field(default=0.0, ge=0.0)
    source_size_bytes: int = Field(default=0, ge=0)
    output_size_bytes: int = Field(default=0, ge=0)
    detected_type: str | None = None
    warnings: list[str] = Field(default_factory=list)
    corrections_applied: list[str] = Field(default_factory=list)
    unsupported_elements: list[str] = Field(default_factory=list)


class ConversionResult(BaseModel):
    """Final output returned by the conversion pipeline."""

    document: IntermediateDocument
    markdown: str
    yaml_front_matter: str = ""
    body_markdown: str
    report: ValidationReport
    assets: list[AssetItem] = Field(default_factory=list)
