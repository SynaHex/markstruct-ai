"""Document classification and embedded content detection package."""

from markstruct.classification.classifier import RuleBasedClassifier
from markstruct.classification.embedded_detector import EmbeddedContentDetector

__all__ = ["EmbeddedContentDetector", "RuleBasedClassifier"]
