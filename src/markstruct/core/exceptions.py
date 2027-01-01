"""Domain exception hierarchy for MarkStruct AI."""

from __future__ import annotations


class MarkStructError(Exception):
    """Base exception for all MarkStruct AI errors."""

    def __init__(self, message: str, *, code: str = "markstruct_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class SecurityError(MarkStructError):
    """Raised when a security policy check fails."""

    def __init__(self, message: str, *, code: str = "security_violation") -> None:
        super().__init__(message, code=code)


class FileSizeLimitError(SecurityError):
    """Raised when an input file exceeds configured size limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="file_size_limit_exceeded")


class PathTraversalError(SecurityError):
    """Raised when an unsafe or traversing file path is supplied."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="path_traversal_detected")


class DecompressionLimitError(SecurityError):
    """Raised when a compressed archive/document exceeds decompression limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="decompression_limit_exceeded")


class SSRFBlockedError(SecurityError):
    """Raised when a URL target is blocked by SSRF protections."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="ssrf_blocked")


class DetectionError(MarkStructError):
    """Raised when format detection fails unexpectedly."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="detection_failed")


class UnsupportedFormatError(MarkStructError):
    """Raised when no registered extractor supports the detected format."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="unsupported_format")


class ExtractionError(MarkStructError):
    """Raised when document extraction fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="extraction_failed")


class MetadataError(MarkStructError):
    """Raised when YAML metadata generation or validation fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="metadata_error")


class RenderingError(MarkStructError):
    """Raised when Markdown rendering fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="rendering_error")


class ValidationError(MarkStructError):
    """Raised when the validation engine encounters a fatal error."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="validation_error")


class AIConsentError(SecurityError):
    """Raised when external AI processing is requested without explicit consent."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="ai_consent_required")
