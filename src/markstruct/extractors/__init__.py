"""Pluggable document extractor modules for MarkStruct AI."""

from markstruct.extractors.factory import create_default_registry

__all__ = ["create_default_registry"]
