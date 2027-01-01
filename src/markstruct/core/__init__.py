"""Core architecture package for MarkStruct AI."""

from markstruct.core.config import AppSettings
from markstruct.core.models import (
    ConversionMode,
    ConversionOptions,
    ConversionResult,
    DocumentCategory,
    DocumentMetadata,
    IntermediateDocument,
    MetadataProvenance,
    OutputProfile,
    ValidationReport,
)
from markstruct.core.pipeline import ConversionPipeline
from markstruct.core.registry import ExtractorRegistry, ProfileRegistry

__all__ = [
    "AppSettings",
    "ConversionMode",
    "ConversionOptions",
    "ConversionPipeline",
    "ConversionResult",
    "DocumentCategory",
    "DocumentMetadata",
    "ExtractorRegistry",
    "IntermediateDocument",
    "MetadataProvenance",
    "OutputProfile",
    "ProfileRegistry",
    "ValidationReport",
]
