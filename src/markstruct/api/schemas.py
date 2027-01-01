"""API response schemas for MarkStruct AI FastAPI service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from markstruct.core.models import (
    ClassificationResult,
    DetectionResult,
    EmbeddedContentMarker,
    ValidationReport,
)


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    ai_enabled_by_default: bool = False
    supported_formats: list[str] = Field(default_factory=list)


class ProfileSummary(BaseModel):
    profile_id: str
    name: str
    description: str
    include_front_matter: bool
    use_wikilinks: bool
    allow_html_tables: bool
    include_toc: bool


class ConvertResponse(BaseModel):
    filename: str
    output_filename: str
    markdown: str
    yaml_front_matter: str
    body_markdown: str
    detection: DetectionResult
    classification: ClassificationResult
    metadata: dict[str, Any]
    metadata_provenance: dict[str, str]
    embedded_blocks: list[EmbeddedContentMarker] = Field(default_factory=list)
    report: ValidationReport


class BatchConvertResponse(BaseModel):
    total: int
    succeeded: int
    failed: int
    results: list[ConvertResponse] = Field(default_factory=list)
    errors: list[dict[str, str]] = Field(default_factory=list)
