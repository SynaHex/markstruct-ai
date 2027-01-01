"""Default wiring factory for the complete local-first MarkStruct AI pipeline."""

from __future__ import annotations

from markstruct.classification import EmbeddedContentDetector, RuleBasedClassifier
from markstruct.core.config import AppSettings
from markstruct.core.interfaces import BaseAIProvider
from markstruct.core.pipeline import ConversionPipeline
from markstruct.detection import IntelligentDetector
from markstruct.extractors import create_default_registry
from markstruct.formatting import MarkdownFormatter
from markstruct.metadata import MetadataExtractorImpl
from markstruct.validation import QualityValidator


def create_default_pipeline(
    *,
    settings: AppSettings | None = None,
    ai_provider: BaseAIProvider | None = None,
) -> ConversionPipeline:
    """Create a fully wired, zero-AI-by-default ConversionPipeline."""
    return ConversionPipeline(
        settings=settings or AppSettings.from_env(),
        detector=IntelligentDetector(),
        extractor_registry=create_default_registry(),
        classifier=RuleBasedClassifier(),
        embedded_detector=EmbeddedContentDetector(),
        metadata_extractor=MetadataExtractorImpl(),
        formatter=MarkdownFormatter(),
        validator=QualityValidator(),
        ai_provider=ai_provider,
    )
