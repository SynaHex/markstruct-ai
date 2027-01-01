"""Core conversion pipeline orchestrator for MarkStruct AI."""

from __future__ import annotations

from time import perf_counter
from typing import Any

from markstruct.core.config import AppSettings
from markstruct.core.interfaces import (
    BaseAIProvider,
    BaseClassifier,
    BaseDetector,
    BaseFormatter,
    BaseMetadataExtractor,
    BaseValidator,
)
from markstruct.core.logging import get_logger
from markstruct.core.models import (
    ConversionMode,
    ConversionOptions,
    ConversionResult,
    EmbeddedContentMarker,
    MetadataProvenance,
)
from markstruct.core.registry import ExtractorRegistry
from markstruct.core.security import (
    require_ai_consent,
    sanitize_filename,
    validate_file_size,
    validate_zip_decompression,
)

logger = get_logger("pipeline")

_ZIP_MAGIC = b"PK\x03\x04"


class ConversionPipeline:
    """Executes the standardized 10-stage MarkStruct AI conversion pipeline.

    Core processing runs strictly locally without any AI provider or API key.
    """

    def __init__(
        self,
        *,
        settings: AppSettings | None = None,
        detector: BaseDetector,
        extractor_registry: ExtractorRegistry,
        classifier: BaseClassifier,
        metadata_extractor: BaseMetadataExtractor,
        formatter: BaseFormatter,
        validator: BaseValidator,
        embedded_detector: Any | None = None,
        ai_provider: BaseAIProvider | None = None,
    ) -> None:
        self.settings = settings or AppSettings.from_env()
        self.detector = detector
        self.extractor_registry = extractor_registry
        self.classifier = classifier
        self.metadata_extractor = metadata_extractor
        self.formatter = formatter
        self.validator = validator
        self.embedded_detector = embedded_detector
        self.ai_provider = ai_provider

    def convert(
        self,
        *,
        filename: str,
        content: bytes,
        options: ConversionOptions | None = None,
    ) -> ConversionResult:
        """Convert raw file bytes into a validated Markdown ConversionResult."""
        start = perf_counter()
        opts = options or ConversionOptions()

        # Stage 0: Security checks
        safe_name = sanitize_filename(filename)
        validate_file_size(len(content), self.settings)
        if content.startswith(_ZIP_MAGIC):
            validate_zip_decompression(content, self.settings)

        if opts.enable_ai or opts.mode == ConversionMode.AI_ENHANCED:
            if self.ai_provider is not None:
                require_ai_consent(
                    enable_ai=True,
                    consent_granted=opts.ai_consent_granted,
                    requires_external_network=self.ai_provider.requires_external_network,
                )

        # Stage 1: Format detection
        detection = self.detector.detect(
            filename=safe_name,
            content=content,
            format_override=opts.format_override,
        )
        logger.info(
            "Detected format='%s' confidence=%.2f for '%s'",
            detection.detected_format,
            detection.confidence,
            safe_name,
        )

        # Stage 2 & 3: Resolve plugin extractor & extract into IDM
        extractor = self.extractor_registry.resolve(detection)
        document = extractor.extract(
            content=content,
            filename=safe_name,
            detection=detection,
            options=opts,
        )
        document.source_size_bytes = len(content)

        # Stage 4: Document classification & embedded structured block detection
        document.classification = self.classifier.classify(document)
        if self.embedded_detector is not None:
            detected_blocks: list[EmbeddedContentMarker] = self.embedded_detector.detect(document)
            document.embedded_blocks = detected_blocks

        # Stage 5 & 6: Metadata extraction + user overrides
        extracted_meta = self.metadata_extractor.extract_metadata(document)
        for key, value in opts.custom_metadata.items():
            extracted_meta.set_field(key, value, MetadataProvenance.USER_EDITED)
        document.metadata = extracted_meta

        # Stage 7 & 8: Smart formatting & Markdown rendering
        full_md, yaml_fm, body_md, corrections = self.formatter.render(document, opts)

        elapsed_ms = (perf_counter() - start) * 1000.0

        # Stage 9: Quality validation
        report = self.validator.validate(
            document=document,
            full_markdown=full_md,
            yaml_front_matter=yaml_fm,
            body_markdown=body_md,
            processing_time_ms=elapsed_ms,
            corrections_applied=corrections,
        )

        # Stage 10: Return structured result
        return ConversionResult(
            document=document,
            markdown=full_md,
            yaml_front_matter=yaml_fm,
            body_markdown=body_md,
            report=report,
            assets=document.assets,
        )
