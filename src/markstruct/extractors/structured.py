"""Structured data extractors (JSON, YAML, XML, TOML)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import yaml
from defusedxml import ElementTree as SafeET

from markstruct.core.exceptions import ExtractionError
from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import (
    CodeBlock,
    ConversionOptions,
    DetectionResult,
    DocumentBlock,
    DocumentMetadata,
    HeadingBlock,
    IntermediateDocument,
    MetadataProvenance,
    ParagraphBlock,
    TableBlock,
)
from markstruct.detection.detector import detect_encoding


def _build_table_if_uniform_records(data: Any) -> TableBlock | None:
    """Convert a list of flat dicts into a Markdown table preview when appropriate."""
    if not isinstance(data, list) or not data or len(data) > 500:
        return None
    if not all(isinstance(item, dict) for item in data):
        return None
    keys: list[str] = []
    for item in data:
        for k in item.keys():
            ks = str(k)
            if ks not in keys:
                keys.append(ks)
    if not keys or len(keys) > 20:
        return None
    rows: list[list[str]] = []
    for item in data:
        row: list[str] = []
        for k in keys:
            val = item.get(k, "")
            if isinstance(val, (dict, list)):
                row.append(json.dumps(val, ensure_ascii=False))
            else:
                row.append("" if val is None else str(val))
        rows.append(row)
    return TableBlock(headers=keys, rows=rows)


class StructuredDataExtractor(BaseExtractor):
    """Extracts JSON, YAML, XML, and TOML safely without confusing payloads with front matter."""

    name = "structured_data"
    supported_formats = ("json", "yaml", "yml", "xml", "toml")
    priority = 25

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        fmt = detection.detected_format.lower()
        if fmt == "yml":
            fmt = "yaml"
        _, text = detect_encoding(content)
        warnings = list(detection.warnings)
        blocks: list[DocumentBlock] = [HeadingBlock(level=1, text=Path(filename).stem)]
        parsed: Any = None

        if fmt == "json":
            try:
                parsed = json.loads(text)
                pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
            except (json.JSONDecodeError, ValueError) as exc:
                raise ExtractionError(f"Failed to parse JSON '{filename}': {exc}") from exc
            table = _build_table_if_uniform_records(parsed)
            if table is not None:
                blocks.append(table)
            blocks.append(CodeBlock(code=pretty, language="json", filename=filename))

        elif fmt == "yaml":
            try:
                parsed = yaml.safe_load(text)
            except yaml.YAMLError as exc:
                raise ExtractionError(f"Failed to safely parse YAML '{filename}': {exc}") from exc
            # Explicitly distinguish YAML configuration payload from Markdown front matter
            blocks.append(
                ParagraphBlock(
                    text="Structured YAML configuration content (kept in document body, separate from YAML front matter)."
                )
            )
            blocks.append(CodeBlock(code=text.strip(), language="yaml", filename=filename))

        elif fmt == "toml":
            try:
                parsed = tomllib.loads(text)
            except (tomllib.TOMLDecodeError, ValueError) as exc:
                raise ExtractionError(f"Failed to parse TOML '{filename}': {exc}") from exc
            blocks.append(CodeBlock(code=text.strip(), language="toml", filename=filename))

        elif fmt == "xml":
            try:
                root = SafeET.fromstring(text.encode("utf-8", errors="ignore"))
                blocks.append(ParagraphBlock(text=f"Root element: `{root.tag}`"))
            except Exception as exc:
                raise ExtractionError(f"Failed to safely parse XML '{filename}': {exc}") from exc
            blocks.append(CodeBlock(code=text.strip(), language="xml", filename=filename))

        meta = DocumentMetadata()
        meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)
        meta.set_field("source_format", fmt, MetadataProvenance.EXTRACTED)

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot=text,
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=warnings,
        )
