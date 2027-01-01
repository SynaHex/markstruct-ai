"""Office and PDF document extractors (PDF, DOCX, PPTX)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document as DocxDocument
from pptx import Presentation

from markstruct.core.exceptions import ExtractionError
from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import (
    AssetItem,
    ConversionOptions,
    DetectionResult,
    DocumentBlock,
    DocumentMetadata,
    HeadingBlock,
    HorizontalRuleBlock,
    ImageBlock,
    IntermediateDocument,
    ListBlock,
    ListItem,
    MetadataProvenance,
    ParagraphBlock,
    TableBlock,
    TableCell,
)


def _clean_date(val: Any) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return str(val.isoformat())
    text = str(val).strip()
    return text or None


class PDFExtractor(BaseExtractor):
    """Extracts PDF text, heading heuristics, metadata, and image references via PyMuPDF."""

    name = "pdf_pymupdf"
    supported_formats = ("pdf",)
    priority = 20

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        warnings = list(detection.warnings)
        blocks: list[DocumentBlock] = []
        assets: list[AssetItem] = []
        snapshot_parts: list[str] = []
        meta = DocumentMetadata()
        meta.set_field("source_format", "pdf", MetadataProvenance.EXTRACTED)

        try:
            doc = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise ExtractionError(f"Failed to open PDF '{filename}': {exc}") from exc

        try:
            raw_meta = doc.metadata or {}
            if raw_meta.get("title"):
                meta.set_field("title", str(raw_meta["title"]).strip(), MetadataProvenance.EXTRACTED)
            if raw_meta.get("author"):
                meta.set_field("author", str(raw_meta["author"]).strip(), MetadataProvenance.EXTRACTED)
            if raw_meta.get("subject"):
                meta.set_field("description", str(raw_meta["subject"]).strip(), MetadataProvenance.EXTRACTED)
            if raw_meta.get("keywords"):
                kws = [k.strip() for k in str(raw_meta["keywords"]).split(",") if k.strip()]
                if kws:
                    meta.set_field("keywords", kws, MetadataProvenance.EXTRACTED)
            if raw_meta.get("creationDate"):
                meta.set_field("created_date", str(raw_meta["creationDate"]), MetadataProvenance.EXTRACTED)
            if raw_meta.get("modDate"):
                meta.set_field("modified_date", str(raw_meta["modDate"]), MetadataProvenance.EXTRACTED)

            # Weight font sizes by character count so body text dominates over short headings
            size_char_counts: dict[float, int] = {}
            pages_data: list[dict[str, Any]] = []
            total_text_chars = 0

            for page_idx, page in enumerate(doc):
                page_dict = page.get_text("dict")
                pages_data.append(page_dict)
                for block in page_dict.get("blocks", []):
                    if block.get("type") == 0:  # text block
                        for line in block.get("lines", []):
                            for span in line.get("spans", []):
                                text = span.get("text", "").strip()
                                if text:
                                    sz = round(float(span.get("size", 11.0)), 1)
                                    size_char_counts[sz] = size_char_counts.get(sz, 0) + len(text)
                                    total_text_chars += len(text)
                    elif block.get("type") == 1:  # image block
                        img_name = f"{Path(filename).stem}_page{page_idx + 1}_img.png"
                        assets.append(
                            AssetItem(
                                filename=img_name,
                                mime_type="image/png",
                                relative_path=f"assets/{img_name}",
                                alt_text=f"Image on page {page_idx + 1}",
                            )
                        )

            body_size = (
                max(size_char_counts.items(), key=lambda item: (item[1], -item[0]))[0]
                if size_char_counts
                else 11.0
            )

            if total_text_chars < 20 and len(doc) > 0:
                warnings.append(
                    "Low extractable text detected; this PDF may be scanned. "
                    "Enable OCR (Tesseract) for full extraction."
                )

            for page_idx, page_dict in enumerate(pages_data):
                if page_idx > 0 and blocks:
                    blocks.append(HorizontalRuleBlock())
                for block in page_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    lines_text: list[str] = []
                    max_size = 0.0
                    for line in block.get("lines", []):
                        spans_text = "".join(s.get("text", "") for s in line.get("spans", []))
                        for s in line.get("spans", []):
                            if s.get("text", "").strip():
                                max_size = max(max_size, float(s.get("size", body_size)))
                        if spans_text.strip():
                            lines_text.append(spans_text.strip())
                    if not lines_text:
                        continue
                    joined = " ".join(lines_text).strip()
                    snapshot_parts.append(joined)
                    if max_size >= body_size * 1.45 and len(joined) <= 160:
                        blocks.append(HeadingBlock(level=1, text=joined))
                    elif max_size >= body_size * 1.22 and len(joined) <= 160:
                        blocks.append(HeadingBlock(level=2, text=joined))
                    elif max_size >= body_size * 1.12 and len(joined) <= 140:
                        blocks.append(HeadingBlock(level=3, text=joined))
                    else:
                        blocks.append(ParagraphBlock(text=joined))

            if meta.title is None:
                first_h1 = next((b.text for b in blocks if isinstance(b, HeadingBlock) and b.level == 1), None)
                meta.set_field("title", first_h1 or Path(filename).stem, MetadataProvenance.EXTRACTED)

        finally:
            doc.close()

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot="\n".join(snapshot_parts),
            detection=detection,
            metadata=meta,
            blocks=blocks,
            assets=assets,
            warnings=warnings,
        )


class DocxExtractor(BaseExtractor):
    """Extracts DOCX headings, paragraphs, lists, tables, and metadata via python-docx."""

    name = "docx_python_docx"
    supported_formats = ("docx",)
    priority = 20

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        warnings = list(detection.warnings)
        blocks: list[DocumentBlock] = []
        snapshot_parts: list[str] = []
        meta = DocumentMetadata()
        meta.set_field("source_format", "docx", MetadataProvenance.EXTRACTED)

        try:
            doc = DocxDocument(BytesIO(content))
        except Exception as exc:
            raise ExtractionError(f"Failed to open DOCX '{filename}': {exc}") from exc

        cp = doc.core_properties
        if cp.title:
            meta.set_field("title", cp.title.strip(), MetadataProvenance.EXTRACTED)
        if cp.author:
            meta.set_field("author", cp.author.strip(), MetadataProvenance.EXTRACTED)
        if cp.subject:
            meta.set_field("description", cp.subject.strip(), MetadataProvenance.EXTRACTED)
        if cp.created:
            meta.set_field("created_date", _clean_date(cp.created), MetadataProvenance.EXTRACTED)
        if cp.modified:
            meta.set_field("modified_date", _clean_date(cp.modified), MetadataProvenance.EXTRACTED)
        if cp.keywords:
            kws = [k.strip() for k in cp.keywords.split(",") if k.strip()]
            if kws:
                meta.set_field("keywords", kws, MetadataProvenance.EXTRACTED)

        # Preserve document order across paragraphs and tables
        para_map = {p._element: p for p in doc.paragraphs}
        table_map = {t._element: t for t in doc.tables}

        pending_list: ListBlock | None = None

        def _flush_list() -> None:
            nonlocal pending_list
            if pending_list is not None:
                blocks.append(pending_list)
                pending_list = None

        for child in doc.element.body.iterchildren():
            if child in para_map:
                para = para_map[child]
                text = para.text.strip()
                if not text:
                    _flush_list()
                    continue
                snapshot_parts.append(text)
                style_name = (para.style.name if para.style else "").lower()
                if style_name.startswith("heading"):
                    _flush_list()
                    parts = style_name.split()
                    level = int(parts[-1]) if parts[-1].isdigit() else 2
                    blocks.append(HeadingBlock(level=max(1, min(6, level)), text=text))
                elif style_name == "title":
                    _flush_list()
                    blocks.append(HeadingBlock(level=1, text=text))
                elif "list" in style_name:
                    ordered = "number" in style_name
                    if pending_list is None or pending_list.ordered != ordered:
                        _flush_list()
                        pending_list = ListBlock(ordered=ordered, items=[])
                    pending_list.items.append(ListItem(text=text))
                else:
                    _flush_list()
                    blocks.append(ParagraphBlock(text=text))

            elif child in table_map:
                _flush_list()
                tbl = table_map[child]
                if not tbl.rows:
                    continue
                all_rows: list[list[str]] = []
                cell_grid: list[list[TableCell]] = []
                has_merged = False

                for r_idx, row in enumerate(tbl.rows):
                    seen_tcs: set[int] = set()
                    row_vals: list[str] = []
                    row_cells: list[TableCell] = []
                    for cell in row.cells:
                        tc_id = id(cell._tc)
                        if tc_id in seen_tcs:
                            has_merged = True
                            continue
                        seen_tcs.add(tc_id)
                        cell_text = cell.text.strip()
                        row_vals.append(cell_text)
                        row_cells.append(
                            TableCell(
                                content=cell_text,
                                is_header=(r_idx == 0),
                            )
                        )
                    all_rows.append(row_vals)
                    cell_grid.append(row_cells)
                    snapshot_parts.append(" ".join(row_vals))

                headers = all_rows[0] if all_rows else []
                data_rows = all_rows[1:] if len(all_rows) > 1 else []
                blocks.append(
                    TableBlock(
                        headers=headers,
                        rows=data_rows,
                        cells=cell_grid,
                        has_merged_cells=has_merged,
                    )
                )

        _flush_list()

        if meta.title is None:
            meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot="\n".join(snapshot_parts),
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=warnings,
        )


class PptxExtractor(BaseExtractor):
    """Extracts PPTX slide titles, body text, tables, and speaker notes."""

    name = "pptx_python_pptx"
    supported_formats = ("pptx",)
    priority = 20

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        warnings = list(detection.warnings)
        blocks: list[DocumentBlock] = []
        snapshot_parts: list[str] = []
        meta = DocumentMetadata()
        meta.set_field("source_format", "pptx", MetadataProvenance.EXTRACTED)

        try:
            prs = Presentation(BytesIO(content))
        except Exception as exc:
            raise ExtractionError(f"Failed to open PPTX '{filename}': {exc}") from exc

        cp = prs.core_properties
        if cp.title:
            meta.set_field("title", cp.title.strip(), MetadataProvenance.EXTRACTED)
        if cp.author:
            meta.set_field("author", cp.author.strip(), MetadataProvenance.EXTRACTED)
        if cp.created:
            meta.set_field("created_date", _clean_date(cp.created), MetadataProvenance.EXTRACTED)
        if cp.modified:
            meta.set_field("modified_date", _clean_date(cp.modified), MetadataProvenance.EXTRACTED)

        for idx, slide in enumerate(prs.slides, start=1):
            if idx > 1:
                blocks.append(HorizontalRuleBlock())
            slide_title = None
            if slide.shapes.title and slide.shapes.title.text.strip():
                slide_title = slide.shapes.title.text.strip()
            blocks.append(HeadingBlock(level=2, text=slide_title or f"Slide {idx}"))
            if slide_title:
                snapshot_parts.append(slide_title)

            for shape in slide.shapes:
                if shape == slide.shapes.title:
                    continue
                if shape.has_text_frame:
                    items = [p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip()]
                    if items:
                        snapshot_parts.extend(items)
                        if len(items) > 1:
                            blocks.append(ListBlock(ordered=False, items=[ListItem(text=t) for t in items]))
                        else:
                            blocks.append(ParagraphBlock(text=items[0]))
                elif shape.has_table:
                    tbl = shape.table
                    rows = [[c.text.strip() for c in row.cells] for row in tbl.rows]
                    if rows:
                        blocks.append(TableBlock(headers=rows[0], rows=rows[1:]))
                        for r in rows:
                            snapshot_parts.append(" ".join(r))
                elif shape.shape_type == 13:  # PICTURE
                    blocks.append(ImageBlock(alt_text=f"Slide {idx} image"))

            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    snapshot_parts.append(notes)
                    blocks.append(ParagraphBlock(text=f"**Speaker Notes:** {notes}"))

        if meta.title is None:
            meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot="\n".join(snapshot_parts),
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=warnings,
        )
