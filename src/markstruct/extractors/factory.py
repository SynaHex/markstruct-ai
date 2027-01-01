"""Factory building the default pluggable ExtractorRegistry."""

from __future__ import annotations

from markstruct.core.registry import ExtractorRegistry
from markstruct.extractors.office import DocxExtractor, PDFExtractor, PptxExtractor
from markstruct.extractors.spreadsheet import SpreadsheetExtractor
from markstruct.extractors.structured import StructuredDataExtractor
from markstruct.extractors.text_md import MarkdownExtractor, PlainTextExtractor
from markstruct.extractors.web_code import HTMLExtractor, ImageOCRExtractor, SourceCodeExtractor


def create_default_registry() -> ExtractorRegistry:
    """Register all built-in MarkStruct AI extractor plugins."""
    registry = ExtractorRegistry()
    for extractor in (
        PDFExtractor(),
        DocxExtractor(),
        PptxExtractor(),
        SpreadsheetExtractor(),
        StructuredDataExtractor(),
        HTMLExtractor(),
        MarkdownExtractor(),
        SourceCodeExtractor(),
        ImageOCRExtractor(),
        PlainTextExtractor(),
    ):
        registry.register(extractor)
    return registry
