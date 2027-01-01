"""Spreadsheet extractors (XLSX, XLS, CSV, TSV)."""

from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path

import pandas as pd

from markstruct.core.exceptions import ExtractionError
from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import (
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


def _dataframe_to_table(df: pd.DataFrame, max_rows: int = 1000) -> tuple[TableBlock, bool]:
    truncated = len(df) > max_rows
    work = df.head(max_rows).fillna("")
    headers = [str(col) for col in work.columns]
    rows = [[str(cell) for cell in row] for row in work.itertuples(index=False, name=None)]
    return TableBlock(headers=headers, rows=rows), truncated


class SpreadsheetExtractor(BaseExtractor):
    """Extracts XLSX, XLS, CSV, and TSV files into structured table blocks."""

    name = "spreadsheet"
    supported_formats = ("xlsx", "xls", "csv", "tsv")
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
        warnings = list(detection.warnings)
        blocks: list[DocumentBlock] = [HeadingBlock(level=1, text=Path(filename).stem)]
        meta = DocumentMetadata()
        meta.set_field("title", Path(filename).stem, MetadataProvenance.EXTRACTED)
        meta.set_field("source_format", fmt, MetadataProvenance.EXTRACTED)
        snapshot_parts: list[str] = []

        try:
            if fmt in {"csv", "tsv"}:
                _, text = detect_encoding(content)
                snapshot_parts.append(text)
                sep = "\t" if fmt == "tsv" else ","
                df = pd.read_csv(StringIO(text), sep=sep)
                table, truncated = _dataframe_to_table(df)
                blocks.append(table)
                if truncated:
                    warnings.append(
                        f"Dataset truncated to 1,000 rows for Markdown rendering ({len(df)} total rows)."
                    )
            else:
                engine = "openpyxl" if fmt == "xlsx" else None
                sheets = pd.read_excel(BytesIO(content), sheet_name=None, engine=engine)
                for sheet_name, df in sheets.items():
                    blocks.append(HeadingBlock(level=2, text=str(sheet_name)))
                    if df.empty:
                        blocks.append(ParagraphBlock(text="*Empty sheet.*"))
                        continue
                    table, truncated = _dataframe_to_table(df)
                    blocks.append(table)
                    snapshot_parts.append(" ".join(table.headers))
                    snapshot_parts.extend(" ".join(r) for r in table.rows)
                    if truncated:
                        warnings.append(
                            f"Sheet '{sheet_name}' truncated to 1,000 rows ({len(df)} total rows)."
                        )
        except Exception as exc:
            raise ExtractionError(f"Failed to extract spreadsheet '{filename}': {exc}") from exc

        return IntermediateDocument(
            source_filename=filename,
            source_text_snapshot="\n".join(snapshot_parts),
            detection=detection,
            metadata=meta,
            blocks=blocks,
            warnings=warnings,
        )
