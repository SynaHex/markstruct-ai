"""Plain text and existing Markdown extractors."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import (
    BlockquoteBlock,
    CodeBlock,
    ConversionOptions,
    DetectionResult,
    DocumentBlock,
    DocumentMetadata,
    HeadingBlock,
    HorizontalRuleBlock,
    IntermediateDocument,
    ListBlock,
    ListItem,
    MetadataProvenance,
    ParagraphBlock,
    TableBlock,
)
from markstruct.detection.detector import detect_encoding

_FRONT_MATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_HR_RE = re.compile(r"^(?:---+|\*\*\*+|___+)\s*$")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})([A-Za-z0-9_+\-#.]*)\s*$")
_TASK_RE = re.compile(r"^\[([ xX])\]\s+(.*)$")
_UNORDERED_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_ORDERED_RE = re.compile(r"^(\s*)(\d+)\.\s+(.*)$")


def _split_front_matter(text: str) -> tuple[dict[str, Any] | None, str, list[str]]:
    """Safely extract leading YAML front matter if present."""
    warnings: list[str] = []
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return None, text, warnings
    raw_yaml = match.group(1)
    body = text[match.end() :]
    try:
        loaded = yaml.safe_load(raw_yaml)
        if isinstance(loaded, dict):
            return loaded, body, warnings
        warnings.append("Leading YAML front matter did not parse as a mapping.")
    except yaml.YAMLError as exc:
        warnings.append(f"Invalid existing YAML front matter preserved as text: {exc}")
        return None, text, warnings
    return None, body, warnings


def _parse_pipe_table(lines: list[str]) -> TableBlock | None:
    if len(lines) < 2:
        return None
    sep = lines[1].strip().strip("|")
    if not re.match(r"^[\s:\-|]+$", sep) or "-" not in sep:
        return None

    def _split_row(row_line: str) -> list[str]:
        cleaned = row_line.strip()
        if cleaned.startswith("|"):
            cleaned = cleaned[1:]
        if cleaned.endswith("|"):
            cleaned = cleaned[:-1]
        return [cell.strip() for cell in cleaned.split("|")]

    headers = _split_row(lines[0])
    rows = [_split_row(ln) for ln in lines[2:]]
    return TableBlock(headers=headers, rows=rows)


def _parse_markdown_blocks(body: str) -> list[DocumentBlock]:
    """Parse Markdown body text into IDM blocks while preserving content."""
    blocks: list[DocumentBlock] = []
    lines = body.splitlines()
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        fence_match = _FENCE_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            lang = fence_match.group(2).strip() or None
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].strip().startswith(marker):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            blocks.append(CodeBlock(code="\n".join(code_lines), language=lang))
            continue

        # Heading
        h_match = _HEADING_RE.match(stripped)
        if h_match:
            blocks.append(HeadingBlock(level=len(h_match.group(1)), text=h_match.group(2).strip()))
            i += 1
            continue

        # Horizontal rule
        if _HR_RE.match(stripped):
            blocks.append(HorizontalRuleBlock())
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append(BlockquoteBlock(text="\n".join(quote_lines).strip()))
            continue

        # Pipe table
        if "|" in line and i + 1 < n and "-" in lines[i + 1] and "|" in lines[i + 1]:
            table_lines: list[str] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                table_lines.append(lines[i])
                i += 1
            table = _parse_pipe_table(table_lines)
            if table is not None:
                blocks.append(table)
                continue
            blocks.append(ParagraphBlock(text="\n".join(table_lines)))
            continue

        # List (unordered / ordered / task)
        u_match = _UNORDERED_RE.match(line)
        o_match = _ORDERED_RE.match(line)
        if u_match or o_match:
            ordered = bool(o_match and not u_match)
            items: list[ListItem] = []
            while i < n:
                cur_u = _UNORDERED_RE.match(lines[i])
                cur_o = _ORDERED_RE.match(lines[i])
                if not cur_u and not cur_o:
                    break
                item_text = cur_u.group(2) if cur_u else cur_o.group(3)  # type: ignore[union-attr]
                checked: bool | None = None
                task_m = _TASK_RE.match(item_text)
                if task_m:
                    checked = task_m.group(1).lower() == "x"
                    item_text = task_m.group(2)
                items.append(ListItem(text=item_text.strip(), checked=checked))
                i += 1
            blocks.append(ListBlock(ordered=ordered, items=items))
            continue

        # Paragraph
        para_lines: list[str] = []
        while i < n and lines[i].strip():
            cur_s = lines[i].strip()
            if (
                _HEADING_RE.match(cur_s)
                or _FENCE_RE.match(cur_s)
                or _HR_RE.match(cur_s)
                or cur_s.startswith(">")
                or _UNORDERED_RE.match(lines[i])
                or _ORDERED_RE.match(lines[i])
            ):
                break
            para_lines.append(lines[i])
            i += 1
        blocks.append(ParagraphBlock(text="\n".join(para_lines).strip()))

    return blocks


class PlainTextExtractor(BaseExtractor):
    """Extracts plain text files into paragraph blocks."""

    name = "plain_text"
    supported_formats = ("txt", "text", "log")
    priority = 50

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        _, text = detect_encoding(content)
        paragraphs = [p.strip() for p in re.split(r"\r?\n\s*\r?\n", text) if p.strip()]
        blocks: list[DocumentBlock] = [ParagraphBlock(text=p) for p in paragraphs]
        meta = DocumentMetadata()
        meta.set_field("source_format", detection.detected_format, MetadataProvenance.EXTRACTED)
        if not blocks and text.strip():
            blocks.append(ParagraphBlock(text=text.strip()))
        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot=text,
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=list(detection.warnings),
        )


class MarkdownExtractor(BaseExtractor):
    """Extracts existing Markdown files while preserving YAML front matter."""

    name = "markdown"
    supported_formats = ("markdown", "md")
    priority = 20

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        _, text = detect_encoding(content)
        existing_fm, body, warnings = _split_front_matter(text)
        blocks = _parse_markdown_blocks(body)

        meta = DocumentMetadata(existing_front_matter=existing_fm)
        if existing_fm:
            for key, value in existing_fm.items():
                meta.set_field(str(key), value, MetadataProvenance.EXISTING_FRONT_MATTER)
        if meta.source_format is None:
            meta.set_field("source_format", "markdown", MetadataProvenance.EXTRACTED)
        if meta.title is None:
            first_h1 = next((b.text for b in blocks if isinstance(b, HeadingBlock) and b.level == 1), None)
            if first_h1:
                meta.set_field("title", first_h1, MetadataProvenance.EXTRACTED)
            else:
                meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot=body,
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=list(detection.warnings) + warnings,
        )
