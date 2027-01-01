"""Consent-gated AI assistant service built on top of BaseAIProvider."""

from __future__ import annotations

from typing import Any

from markstruct.core.interfaces import BaseAIProvider
from markstruct.core.models import (
    ClassificationResult,
    DocumentCategory,
    DocumentMetadata,
    IntermediateDocument,
    MetadataProvenance,
)
from markstruct.core.security import require_ai_consent

_ALLOWED_INFERRED_FIELDS = {"description", "keywords", "tags", "language"}


class AIAssistantService:
    """Provides optional AI enrichment while preserving provenance and consent rules."""

    def __init__(self, provider: BaseAIProvider) -> None:
        self.provider = provider

    def _guard(self, *, consent_granted: bool) -> None:
        require_ai_consent(
            enable_ai=True,
            consent_granted=consent_granted,
            requires_external_network=self.provider.requires_external_network,
        )

    def suggest_classification(
        self,
        document: IntermediateDocument,
        *,
        consent_granted: bool = False,
    ) -> ClassificationResult:
        self._guard(consent_granted=consent_granted)
        result = self.provider.analyze_document(document, task="classify")
        raw_cat = str(result.get("category", "general_document")).strip().lower()
        try:
            category = DocumentCategory(raw_cat)
        except ValueError:
            category = DocumentCategory.GENERAL_DOCUMENT
        raw_conf = float(result.get("confidence", 0.5))
        conf = max(0.0, min(1.0, raw_conf))
        reason = str(result.get("reason", "ai_classification"))
        return ClassificationResult(
            category=category,
            confidence=round(conf, 3),
            signals=[reason],
            source="ai_inferred",
        )

    def infer_metadata(
        self,
        document: IntermediateDocument,
        *,
        consent_granted: bool = False,
    ) -> DocumentMetadata:
        """Infer missing optional metadata fields without overwriting extracted fields."""
        self._guard(consent_granted=consent_granted)
        result = self.provider.analyze_document(document, task="infer_metadata")
        meta = document.metadata.model_copy(deep=True)
        for key, value in result.items():
            if key not in _ALLOWED_INFERRED_FIELDS:
                continue
            existing_prov = meta.provenance.get(key)
            # Never overwrite extracted, existing front matter, or user-edited fields
            if existing_prov in {
                MetadataProvenance.EXTRACTED,
                MetadataProvenance.EXISTING_FRONT_MATTER,
                MetadataProvenance.USER_EDITED,
            }:
                continue
            if value not in (None, "", []):
                meta.set_field(key, value, MetadataProvenance.INFERRED)
        return meta

    def detect_anomalies_and_recommendations(
        self,
        document: IntermediateDocument,
        *,
        consent_granted: bool = False,
    ) -> dict[str, Any]:
        self._guard(consent_granted=consent_granted)
        result = self.provider.analyze_document(document, task="anomalies")
        return {
            "anomalies": list(result.get("anomalies", [])),
            "recommendations": list(result.get("recommendations", [])),
        }
