"""Plugin registries for extractors and Markdown output profiles."""

from __future__ import annotations

from markstruct.core.exceptions import UnsupportedFormatError
from markstruct.core.interfaces import BaseExtractor, ProfileDefinition
from markstruct.core.logging import get_logger
from markstruct.core.models import DetectionResult, OutputProfile

logger = get_logger("registry")


class ExtractorRegistry:
    """Registry managing pluggable document extractors sorted by priority."""

    def __init__(self) -> None:
        self._extractors: list[BaseExtractor] = []

    def register(self, extractor: BaseExtractor) -> None:
        """Register an extractor plugin (lower priority number runs first)."""
        self._extractors.append(extractor)
        self._extractors.sort(key=lambda item: item.priority)
        logger.debug(
            "Registered extractor '%s' for formats=%s (priority=%d)",
            extractor.name,
            extractor.supported_formats,
            extractor.priority,
        )

    def resolve(self, detection: DetectionResult) -> BaseExtractor:
        """Return the highest-priority extractor capable of handling ``detection``."""
        for extractor in self._extractors:
            if extractor.can_handle(detection):
                return extractor
        raise UnsupportedFormatError(
            f"No extractor registered for format '{detection.detected_format}'."
        )

    def list_supported_formats(self) -> list[str]:
        """Return a sorted list of unique supported format identifiers."""
        formats: set[str] = set()
        for extractor in self._extractors:
            for fmt in extractor.supported_formats:
                formats.add(fmt.lower())
        return sorted(formats)

    def list_extractors(self) -> list[str]:
        """Return registered extractor names in priority order."""
        return [ext.name for ext in self._extractors]


class ProfileRegistry:
    """Registry holding built-in and custom Markdown output profiles."""

    def __init__(self) -> None:
        self._profiles: dict[OutputProfile, ProfileDefinition] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        defaults = [
            ProfileDefinition(
                profile_id=OutputProfile.COMMONMARK,
                name="Standard CommonMark",
                description="Strict portable CommonMark syntax without extensions.",
                include_front_matter=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.GFM,
                name="GitHub Flavored Markdown",
                description="Tables, task lists, strikethrough, and fenced code blocks.",
                include_front_matter=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.OBSIDIAN,
                name="Obsidian Markdown",
                description="PKM-ready notes with YAML properties and wiki-style links.",
                include_front_matter=True,
                use_wikilinks=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.AI_RAG,
                name="AI & RAG-Ready Markdown",
                description="Clean semantic headings, explicit metadata, minimal noise for chunking.",
                include_front_matter=True,
                include_toc=False,
                allow_html_tables=False,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.TECHNICAL,
                name="Technical Documentation",
                description="Structured docs with TOC, fenced code blocks, and references.",
                include_front_matter=True,
                include_toc=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.RESEARCH,
                name="Research Documentation",
                description="Preserves footnotes, math expressions, and citations.",
                include_front_matter=True,
                include_toc=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.BUSINESS,
                name="Business Documentation",
                description="Executive-ready headings, clear tables, and key metadata.",
                include_front_matter=True,
                include_toc=True,
                allow_html_tables=True,
            ),
            ProfileDefinition(
                profile_id=OutputProfile.CUSTOM,
                name="Custom Template",
                description="User-defined Markdown rendering template.",
                include_front_matter=True,
                allow_html_tables=True,
            ),
        ]
        for profile in defaults:
            self._profiles[profile.profile_id] = profile

    def register(self, profile: ProfileDefinition) -> None:
        self._profiles[profile.profile_id] = profile

    def get(self, profile_id: OutputProfile) -> ProfileDefinition:
        return self._profiles[profile_id]

    def list_profiles(self) -> list[ProfileDefinition]:
        return list(self._profiles.values())
