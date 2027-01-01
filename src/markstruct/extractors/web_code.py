"""HTML/web, source code, and optional OCR image extractors."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import httpx
from bs4 import BeautifulSoup, Tag

from markstruct.core.exceptions import ExtractionError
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
    ImageBlock,
    IntermediateDocument,
    ListBlock,
    ListItem,
    MetadataProvenance,
    ParagraphBlock,
    TableBlock,
    TableCell,
)
from markstruct.core.security import validate_url_for_ssrf
from markstruct.detection.detector import detect_encoding


def fetch_url_safely(url: str, *, timeout_seconds: int = 15, max_bytes: int = 10 * 1024 * 1024) -> tuple[bytes, str]:
    """Fetch a webpage with strict SSRF validation and response size cap."""
    validate_url_for_ssrf(url)
    with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
        response = client.get(url, headers={"User-Agent": "MarkStructAI/0.1 (+local-first)"})
        response.raise_for_status()
        content = response.content[: max_bytes + 1]
        if len(content) > max_bytes:
            raise ExtractionError(f"Fetched response exceeded {max_bytes:,} bytes limit.")
        return content, response.headers.get("content-type", "text/html")


class HTMLExtractor(BaseExtractor):
    """Extracts semantic structure from HTML documents via BeautifulSoup."""

    name = "html_bs4"
    supported_formats = ("html", "htm")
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
        soup = BeautifulSoup(text, "html.parser")
        warnings = list(detection.warnings)

        # Strip non-content elements
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()

        meta = DocumentMetadata()
        meta.set_field("source_format", "html", MetadataProvenance.EXTRACTED)

        if soup.title and soup.title.string:
            meta.set_field("title", soup.title.string.strip(), MetadataProvenance.EXTRACTED)
        if soup.html and soup.html.get("lang"):
            meta.set_field("language", str(soup.html.get("lang")).strip(), MetadataProvenance.EXTRACTED)
        for m in soup.find_all("meta"):
            name = str(m.get("name") or m.get("property") or "").lower()
            val = str(m.get("content") or "").strip()
            if not val:
                continue
            if name == "description" and meta.description is None:
                meta.set_field("description", val, MetadataProvenance.EXTRACTED)
            elif name == "author" and meta.author is None:
                meta.set_field("author", val, MetadataProvenance.EXTRACTED)
            elif name == "keywords" and not meta.keywords:
                meta.set_field("keywords", [k.strip() for k in val.split(",") if k.strip()], MetadataProvenance.EXTRACTED)

        blocks: list[DocumentBlock] = []
        snapshot_parts: list[str] = []
        root: Tag = soup.body if soup.body else soup

        for el in root.children:
            if not isinstance(el, Tag):
                continue
            tag_name = el.name.lower()
            if tag_name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                t = el.get_text(" ", strip=True)
                if t:
                    blocks.append(HeadingBlock(level=int(tag_name[1]), text=t))
                    snapshot_parts.append(t)
            elif tag_name == "p":
                t = el.get_text(" ", strip=True)
                if t:
                    blocks.append(ParagraphBlock(text=t))
                    snapshot_parts.append(t)
            elif tag_name in {"ul", "ol"}:
                items = [
                    ListItem(text=li.get_text(" ", strip=True))
                    for li in el.find_all("li", recursive=False)
                    if li.get_text(" ", strip=True)
                ]
                if items:
                    blocks.append(ListBlock(ordered=(tag_name == "ol"), items=items))
                    snapshot_parts.extend(it.text for it in items)
            elif tag_name == "pre":
                code_el = el.find("code")
                lang = None
                if code_el and code_el.get("class"):
                    for cls in code_el.get("class", []):
                        if str(cls).startswith("language-"):
                            lang = str(cls).replace("language-", "", 1)
                            break
                code_text = code_el.get_text() if code_el else el.get_text()
                blocks.append(CodeBlock(code=code_text.rstrip("\n"), language=lang))
                snapshot_parts.append(code_text)
            elif tag_name == "blockquote":
                t = el.get_text(" ", strip=True)
                if t:
                    blocks.append(BlockquoteBlock(text=t))
                    snapshot_parts.append(t)
            elif tag_name == "hr":
                blocks.append(HorizontalRuleBlock())
            elif tag_name == "img":
                src = str(el.get("src") or "")
                alt = str(el.get("alt") or "")
                blocks.append(ImageBlock(alt_text=alt, source_ref=src or None))
            elif tag_name == "table":
                has_merged = False
                cell_grid: list[list[TableCell]] = []
                all_rows: list[list[str]] = []
                for tr in el.find_all("tr"):
                    r_cells: list[TableCell] = []
                    r_vals: list[str] = []
                    for c in tr.find_all(["th", "td"]):
                        cs = int(c.get("colspan", 1) or 1)
                        rs = int(c.get("rowspan", 1) or 1)
                        if cs > 1 or rs > 1:
                            has_merged = True
                        txt = c.get_text(" ", strip=True)
                        r_vals.append(txt)
                        r_cells.append(
                            TableCell(
                                content=txt,
                                row_span=max(1, rs),
                                col_span=max(1, cs),
                                is_header=(c.name == "th"),
                            )
                        )
                    if r_vals:
                        all_rows.append(r_vals)
                        cell_grid.append(r_cells)
                        snapshot_parts.append(" ".join(r_vals))
                if all_rows:
                    blocks.append(
                        TableBlock(
                            headers=all_rows[0],
                            rows=all_rows[1:],
                            cells=cell_grid,
                            has_merged_cells=has_merged,
                        )
                    )
            else:
                t = el.get_text(" ", strip=True)
                if t:
                    blocks.append(ParagraphBlock(text=t))
                    snapshot_parts.append(t)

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


class SourceCodeExtractor(BaseExtractor):
    """Extracts source code files into fenced code blocks with detected language tags."""

    name = "source_code"
    supported_formats = ("code",)
    priority = 30

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        _, text = detect_encoding(content)
        lang = detection.language or Path(filename).suffix.lstrip(".").lower() or None

        meta = DocumentMetadata()
        meta.set_field("title", filename, MetadataProvenance.EXTRACTED)
        meta.set_field("source_format", "code", MetadataProvenance.EXTRACTED)
        if lang:
            meta.set_field("tags", [lang], MetadataProvenance.EXTRACTED)

        blocks: list[DocumentBlock] = [
            HeadingBlock(level=1, text=filename),
            CodeBlock(
                code=text.rstrip("\n"),
                language=lang,
                language_confidence=detection.confidence,
                filename=filename,
            ),
        ]

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot=text,
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=list(detection.warnings),
        )


class ImageOCRExtractor(BaseExtractor):
    """Optional OCR extractor for images (gracefully degrades if Tesseract is unavailable)."""

    name = "image_ocr"
    supported_formats = ("png", "jpg", "jpeg")
    priority = 40

    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        warnings = list(detection.warnings)
        unsupported: list[str] = []
        blocks: list[DocumentBlock] = [
            HeadingBlock(level=1, text=Path(filename).stem),
            ImageBlock(alt_text=Path(filename).stem, asset_path=f"assets/{filename}"),
        ]
        snapshot = ""

        try:
            import pytesseract  # type: ignore[import-untyped]
            from PIL import Image  # type: ignore[import-untyped]

            img = Image.open(BytesIO(content))
            ocr_text = pytesseract.image_to_string(img).strip()
            snapshot = ocr_text
            if ocr_text:
                blocks.append(ParagraphBlock(text=ocr_text))
            else:
                warnings.append("OCR completed but no readable text was detected.")
        except ImportError:
            warnings.append("OCR unavailable: install optional extras (`pip install .[ocr]`) and Tesseract binary.")
            unsupported.append("ocr_engine_not_installed")
        except Exception as exc:
            warnings.append(f"OCR extraction failed: {exc}")
            unsupported.append("ocr_runtime_error")

        meta = DocumentMetadata()
        meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)
        meta.set_field("source_format", detection.detected_format, MetadataProvenance.EXTRACTED)

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot=snapshot,
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=warnings,
            unsupported_elements=unsupported,
        )
