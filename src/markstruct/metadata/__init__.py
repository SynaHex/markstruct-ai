"""Metadata extraction and YAML front matter package."""

from markstruct.metadata.yaml_engine import (
    MetadataExtractorImpl,
    generate_yaml_front_matter,
    validate_yaml_block,
)

__all__ = [
    "MetadataExtractorImpl",
    "generate_yaml_front_matter",
    "validate_yaml_block",
]
