"""Smart Markdown formatter and profile-based renderer for MarkStruct AI."""

from __future__ import annotations

import html
import re

from markstruct.core.interfaces import BaseFormatter, ProfileDefinition
from markstruct.core.models import (
    BlockquoteBlock,
    CodeBlock,
    ConversionMode,
    ConversionOptions,
    DocumentBlock,
    EmbeddedContentType,
    FootnoteBlock,
    HeadingBlock,
    HorizontalRuleBlock,
    ImageBlock,
    IntermediateDocument,
    ListBlock,
    MathBlock,
    OutputProfile,
    ParagraphBlock,
    RawHtmlBlock,
    ReferenceBlock,
    TableBlock,
    TableOfContentsBlock,
)
from markstruct.core.registry import ProfileRegistry
from markstruct.metadata.yaml_engine import generate_yaml_front_matter

_SLUG_RE = re.compile(r"[^a-z0-9\s\-]")
_MULTI_SPACE_RE = re.compile(r"\s+")
_LEADING_FM_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", re.DOTALL)


def _slugify(text: str) -> str:
    cleaned = _SLUG_RE.sub("", text.lower().strip())
    return _MULTI_SPACE_RE.sub("-", cleaned).strip("-") or "section"


def _escape_pipe(cell: str) -> str:
    return cell.replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def _render_html_table(table: TableBlock) -> str:
    """Render complex tables (merged cells / multiline) as clean semantic HTML."""
    lines = ["<table>"]
    if table.caption:
        lines.append(f"  <caption>{html.escape(table.caption)}</caption>")
    if table.cells:
        for r_idx, row in enumerate(table.cells):
            if r_idx == 0 and any(c.is_header for c in row):
                lines.append("  <thead>")
                lines.append("    <tr>")
                for c in row:
                    attrs = []
                    if c.row_span > 1:
                        attrs.append(f'rowspan="{c.row_span}"')
                    if c.col_span > 1:
                        attrs.append(f'colspan="{c.col_span}"')
                    attr_str = (" " + " ".join(attrs)) if attrs else ""
                    content = html.escape(c.content).replace("\n", "<br>")
                    lines.append(f"      <th{attr_str}>{content}</th>")
                lines.append("    </tr>")
                lines.append("  </thead>")
                lines.append("  <tbody>")
            else:
                if r_idx == 0:
                    lines.append("  <tbody>")
                lines.append("    <tr>")
                for c in row:
                    tag = "th" if c.is_header else "td"
                    attrs = []
                    if c.row_span > 1:
                        attrs.append(f'rowspan="{c.row_span}"')
                    if c.col_span > 1:
                        attrs.append(f'colspan="{c.col_span}"')
                    attr_str = (" " + " ".join(attrs)) if attrs else ""
                    content = html.escape(c.content).replace("\n", "<br>")
                    lines.append(f"      <{tag}{attr_str}>{content}</{tag}>")
                lines.append("    </tr>")
        lines.append("  </tbody>")
    else:
        if table.headers:
            lines.append("  <thead><tr>" + "".join(f"<th>{html.escape(h)}</th>" for h in table.headers) + "</tr></thead>")
        lines.append("  <tbody>")
        for row in table.rows:
            lines.append("    <tr>" + "".join(f"<td>{html.escape(c).replace(chr(10), '<br>')}</td>" for c in row) + "</tr>")
        lines.append("  </tbody>")
    lines.append("</table>")
    return "\n".join(lines)


def _render_pipe_table(table: TableBlock) -> str:
    headers = table.headers
    rows = table.rows
    if not headers and rows:
        headers = [f"Col {i + 1}" for i in range(len(rows[0]))]
    if not headers:
        return ""
    col_count = len(headers)
    header_line = "| " + " | ".join(_escape_pipe(h) for h in headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in range(col_count)) + " |"
    body_lines: list[str] = []
    for row in rows:
        padded = list(row[:col_count]) + [""] * max(0, col_count - len(row))
        body_lines.append("| " + " | ".join(_escape_pipe(c) for c in padded) + " |")
    return "\n".join([header_line, sep_line, *body_lines])


def _render_list(block: ListBlock, indent: int = 0) -> str:
    lines: list[str] = []
    prefix_space = "  " * indent
    for idx, item in enumerate(block.items, start=block.start_index):
        bullet = f"{idx}." if block.ordered else "-"
        if item.checked is True:
            marker = f"{bullet} [x]"
        elif item.checked is False:
            marker = f"{bullet} [ ]"
        else:
            marker = bullet
        lines.append(f"{prefix_space}{marker} {item.text}")
        for child in item.children:
            lines.append(_render_list(child, indent=indent + 1))
    return "\n".join(lines)


def _render_code_block(block: CodeBlock) -> str:
    lang = (block.language or "").strip()
    fence = "```"
    if "```" in block.code:
        fence = "````"
    return f"{fence}{lang}\n{block.code}\n{fence}"


def _build_toc_markdown(blocks: list[DocumentBlock]) -> str:
    entries: list[str] = []
    for block in blocks:
        if isinstance(block, HeadingBlock) and block.level <= 3:
            indent = "  " * (block.level - 1)
            entries.append(f"{indent}- [{block.text}](#{_slugify(block.text)})")
    if len(entries) < 2:
        return ""
    return "## Table of Contents\n\n" + "\n".join(entries)


class MarkdownFormatter(BaseFormatter):
    """Renders an IntermediateDocument according to profile and conversion mode."""

    def __init__(self, profile_registry: ProfileRegistry | None = None) -> None:
        self.profile_registry = profile_registry or ProfileRegistry()

    def render(
        self,
        document: IntermediateDocument,
        options: ConversionOptions,
    ) -> tuple[str, str, str, list[str]]:
        profile: ProfileDefinition = self.profile_registry.get(options.profile)
        smart_mode = options.mode in {ConversionMode.SMART, ConversionMode.AI_ENHANCED}
        corrections: list[str] = []

        # Map embedded content detections by block index for smart fencing
        embedded_map = {
            m.block_index: m
            for m in document.embedded_blocks
            if m.content_type
            in {
                EmbeddedContentType.JSON,
                EmbeddedContentType.YAML,
                EmbeddedContentType.XML,
                EmbeddedContentType.SQL,
                EmbeddedContentType.PYTHON,
                EmbeddedContentType.CONFIG,
            }
        }

        rendered_parts: list[str] = []
        last_heading_level = 0
        footnotes: list[FootnoteBlock] = []
        references: list[ReferenceBlock] = []

        for idx, block in enumerate(document.blocks):
            if isinstance(block, HeadingBlock):
                level = block.level
                if smart_mode and last_heading_level > 0 and level > last_heading_level + 1:
                    new_level = last_heading_level + 1
                    corrections.append(
                        f"Normalized heading level H{level} -> H{new_level} for '{block.text[:40]}'."
                    )
                    level = new_level
                last_heading_level = level
                rendered_parts.append(f"{'#' * level} {block.text.strip()}")

            elif isinstance(block, ParagraphBlock):
                if smart_mode and idx in embedded_map:
                    marker = embedded_map[idx]
                    lang = marker.language or marker.content_type.value
                    rendered_parts.append(_render_code_block(CodeBlock(code=block.text.strip(), language=lang)))
                    corrections.append(
                        f"Wrapped embedded {marker.content_type.value} block (index {idx}) in fenced code block."
                    )
                else:
                    rendered_parts.append(block.text.strip())

            elif isinstance(block, ListBlock):
                rendered_parts.append(_render_list(block))

            elif isinstance(block, TableBlock):
                if block.is_complex and profile.allow_html_tables:
                    rendered_parts.append(_render_html_table(block))
                    corrections.append("Used HTML table fallback to preserve complex/merged table structure.")
                else:
                    rendered_parts.append(_render_pipe_table(block))

            elif isinstance(block, BlockquoteBlock):
                quote_lines = [f"> {line}" if line.strip() else ">" for line in block.text.splitlines()]
                rendered_parts.append("\n".join(quote_lines))

            elif isinstance(block, CodeBlock):
                rendered_parts.append(_render_code_block(block))

            elif isinstance(block, ImageBlock):
                target = block.asset_path or block.source_ref or ""
                if profile.use_wikilinks and block.asset_path:
                    rendered_parts.append(f"![[{block.asset_path}]]")
                else:
                    rendered_parts.append(f"![{block.alt_text}]({target})")

            elif isinstance(block, FootnoteBlock):
                footnotes.append(block)

            elif isinstance(block, MathBlock):
                if block.display:
                    rendered_parts.append(f"$$\n{block.expression.strip()}\n$$")
                else:
                    rendered_parts.append(f"${block.expression.strip()}$")

            elif isinstance(block, HorizontalRuleBlock):
                rendered_parts.append("---")

            elif isinstance(block, TableOfContentsBlock):
                if block.entries:
                    toc_lines = [
                        f"{'  ' * (e.level - 1)}- [{e.title}](#{e.anchor})"
                        for e in block.entries
                    ]
                    rendered_parts.append("## Table of Contents\n\n" + "\n".join(toc_lines))

            elif isinstance(block, ReferenceBlock):
                references.append(block)

            elif isinstance(block, RawHtmlBlock):
                rendered_parts.append(block.html)

        # Optional Table of Contents based on profile
        toc_md = _build_toc_markdown(document.blocks) if profile.include_toc else ""
        if toc_md and not any("## Table of Contents" in part for part in rendered_parts):
            # Insert TOC after leading H1 if present
            if rendered_parts and rendered_parts[0].startswith("# "):
                rendered_parts.insert(1, toc_md)
            else:
                rendered_parts.insert(0, toc_md)

        # Append footnotes and references cleanly at end
        if footnotes:
            fn_lines = [f"[^{fn.identifier}]: {fn.text}" for fn in footnotes]
            rendered_parts.append("\n".join(fn_lines))
        if references:
            ref_lines = ["## References", ""]
            for ref in references:
                suffix = f" ({ref.url})" if ref.url else ""
                ref_lines.append(f"- **[{ref.label}]** {ref.citation}{suffix}")
            rendered_parts.append("\n".join(ref_lines))

        body_md = "\n\n".join(part for part in rendered_parts if part.strip()).strip()

        # Guard against accidentally duplicating leading front matter inside body
        if _LEADING_FM_RE.match(body_md):
            body_md = _LEADING_FM_RE.sub("", body_md).lstrip()
            corrections.append("Removed duplicate leading YAML front matter block from body.")

        # YAML Front Matter
        yaml_fm = ""
        if options.include_front_matter and profile.include_front_matter:
            yaml_fm = generate_yaml_front_matter(document.metadata)

        # Custom user template rendering
        if options.profile == OutputProfile.CUSTOM and options.custom_template:
            title = document.metadata.title or document.source_filename
            full_md = (
                options.custom_template.replace("{{front_matter}}", yaml_fm)
                .replace("{{title}}", title)
                .replace("{{toc}}", toc_md)
                .replace("{{body}}", body_md)
                .strip()
                + "\n"
            )
            return full_md, yaml_fm, body_md, corrections

        if yaml_fm:
            full_md = f"{yaml_fm}\n\n{body_md}\n" if body_md else f"{yaml_fm}\n"
        else:
            full_md = f"{body_md}\n" if body_md else ""

        return full_md, yaml_fm, body_md, corrections
