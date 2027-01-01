"""Plugin contracts and abstract interfaces for MarkStruct AI."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from markstruct.core.models import (
    ClassificationResult,
    ConversionOptions,
    DetectionResult,
    DocumentMetadata,
    IntermediateDocument,
    OutputProfile,
    ValidationReport,
)


class BaseDetector(ABC):
    """Multi-signal format detection interface."""

    @abstractmethod
    def detect(
        self,
        *,
        filename: str,
        content: bytes,
        format_override: str | None = None,
    ) -> DetectionResult:
        """Detect format, MIME, encoding, language, and confidence."""


class BaseExtractor(ABC):
    """Plugin interface for format-specific document extractors.

    New formats are supported by implementing this class and registering it
    in ``ExtractorRegistry`` without modifying the core pipeline.
    """

    name: str
    supported_formats: tuple[str, ...]
    priority: int = 100

    def can_handle(self, detection: DetectionResult) -> bool:
        """Return True if this extractor supports the detected format."""
        return detection.detected_format.lower() in {f.lower() for f in self.supported_formats}

    @abstractmethod
    def extract(
        self,
        *,
        content: bytes,
        filename: str,
        detection: DetectionResult,
        options: ConversionOptions,
    ) -> IntermediateDocument:
        """Extract raw input bytes into a standardized IntermediateDocument."""


class BaseClassifier(ABC):
    """Document category classification interface."""

    @abstractmethod
    def classify(self, document: IntermediateDocument) -> ClassificationResult:
        """Classify the document into a semantic DocumentCategory."""


class BaseMetadataExtractor(ABC):
    """Metadata extraction and enrichment interface."""

    @abstractmethod
    def extract_metadata(self, document: IntermediateDocument) -> DocumentMetadata:
        """Extract verifiable metadata with provenance tags."""


class BaseFormatter(ABC):
    """Smart formatting and Markdown rendering interface."""

    @abstractmethod
    def render(
        self,
        document: IntermediateDocument,
        options: ConversionOptions,
    ) -> tuple[str, str, str, list[str]]:
        """Render an IntermediateDocument to Markdown.

        Returns a tuple of:
        ``(full_markdown, yaml_front_matter, body_markdown, corrections_applied)``.
        """


class BaseValidator(ABC):
    """Conversion quality validation interface."""

    @abstractmethod
    def validate(
        self,
        *,
        document: IntermediateDocument,
        full_markdown: str,
        yaml_front_matter: str,
        body_markdown: str,
        processing_time_ms: float,
        corrections_applied: list[str],
    ) -> ValidationReport:
        """Evaluate conversion quality and return a transparent ValidationReport."""


class BaseAIProvider(ABC):
    """Optional AI intelligence provider interface (Ollama, Gemini, OpenAI)."""

    provider_name: str
    requires_external_network: bool = True

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the provider is configured and reachable."""

    @abstractmethod
    def analyze_document(
        self,
        document: IntermediateDocument,
        *,
        task: str,
    ) -> dict[str, Any]:
        """Run an explicit AI analysis task treating document content as untrusted data."""


class ProfileDefinition:
    """Declarative configuration for a Markdown output profile."""

    def __init__(
        self,
        *,
        profile_id: OutputProfile,
        name: str,
        description: str,
        include_front_matter: bool = True,
        use_wikilinks: bool = False,
        allow_html_tables: bool = True,
        include_toc: bool = False,
        template_path: Path | None = None,
    ) -> None:
        self.profile_id = profile_id
        self.name = name
        self.description = description
        self.include_front_matter = include_front_matter
        self.use_wikilinks = use_wikilinks
        self.allow_html_tables = allow_html_tables
        self.include_toc = include_toc
        self.template_path = template_path
