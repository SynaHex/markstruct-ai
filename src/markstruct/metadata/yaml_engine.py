"""Metadata enrichment and safe YAML front matter generation engine."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from markstruct.core.exceptions import MetadataError
from markstruct.core.interfaces import BaseMetadataExtractor
from markstruct.core.models import (
    DocumentCategory,
    DocumentMetadata,
    HeadingBlock,
    IntermediateDocument,
    MetadataProvenance,
)

_FM_STRIP_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)


class MetadataExtractorImpl(BaseMetadataExtractor):
    """Enriches verifiable document metadata with strict provenance tracking.

    Never fabricates missing fields such as author, dates, version, or description.
    """

    def extract_metadata(self, document: IntermediateDocument) -> DocumentMetadata:
        meta = document.metadata.model_copy(deep=True)

        if meta.source_format is None and document.detection.detected_format:
            meta.set_field(
                "source_format",
                document.detection.detected_format,
                MetadataProvenance.EXTRACTED,
            )

        if meta.title is None:
            first_h1 = next(
                (b.text.strip() for b in document.blocks if isinstance(b, HeadingBlock) and b.level == 1 and b.text.strip()),
                None,
            )
            if first_h1:
                meta.set_field("title", first_h1, MetadataProvenance.EXTRACTED)
            elif document.source_filename:
                meta.set_field("title", Path(document.source_filename).stem, MetadataProvenance.INFERRED)

        if meta.document_type is None and document.classification.category != DocumentCategory.GENERAL_DOCUMENT:
            meta.set_field(
                "document_type",
                document.classification.category,
                MetadataProvenance.INFERRED
                if document.classification.source == "rule_based"
                else MetadataProvenance.EXTRACTED,
            )
        elif meta.document_type is None:
            meta.set_field(
                "document_type",
                DocumentCategory.GENERAL_DOCUMENT,
                MetadataProvenance.INFERRED,
            )

        return meta


def generate_yaml_front_matter(metadata: DocumentMetadata) -> str:
    """Serialize DocumentMetadata to syntactically valid YAML front matter.

    Returns an empty string when no metadata fields are populated.
    """
    payload = metadata.to_front_matter_dict()
    if not payload:
        return ""

    try:
        dumped = yaml.safe_dump(
            payload,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
            width=100,
        ).strip()
        # Validate round-trip before returning
        parsed: Any = yaml.safe_load(dumped)
        if not isinstance(parsed, dict):
            raise MetadataError("Generated YAML front matter did not parse as a mapping.")
    except yaml.YAMLError as exc:
        raise MetadataError(f"Failed to serialize valid YAML front matter: {exc}") from exc

    return f"---\n{dumped}\n---"


def validate_yaml_block(yaml_front_matter: str) -> tuple[bool, str | None]:
    """Validate a fenced YAML front matter block (``--- ... ---``)."""
    stripped = yaml_front_matter.strip()
    if not stripped:
        return True, None
    match = _FM_STRIP_RE.match(stripped)
    if not match:
        return False, "YAML front matter is missing opening or closing '---' delimiters."
    inner = match.group(1)
    try:
        parsed = yaml.safe_load(inner)
    except yaml.YAMLError as exc:
        return False, f"Invalid YAML syntax: {exc}"
    if parsed is not None and not isinstance(parsed, dict):
        return False, "YAML front matter must be a key-value mapping."
    return True, None
