"""Security and privacy guardrails for MarkStruct AI."""

from __future__ import annotations

import ipaddress
import re
import socket
import zipfile
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from markstruct.core.config import AppSettings
from markstruct.core.exceptions import (
    AIConsentError,
    DecompressionLimitError,
    FileSizeLimitError,
    PathTraversalError,
    SSRFBlockedError,
)

_INVALID_FILENAME_CHARS = re.compile(r'[^A-Za-z0-9._\- ]+')
_SAFE_URL_SCHEMES = {"http", "https"}


def sanitize_filename(filename: str) -> str:
    """Return a safe single-component filename stripped of path traversal vectors."""
    if not filename or "\x00" in filename:
        raise PathTraversalError("Invalid filename.")

    # Reject explicit traversal segments before stripping directories
    normalized = filename.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        raise PathTraversalError(f"Path traversal detected in filename: {filename!r}")

    basename = parts[-1] if parts else "document"
    cleaned = _INVALID_FILENAME_CHARS.sub("_", basename).strip(" .")
    if not cleaned:
        cleaned = "document"
    return cleaned[:180]


def ensure_within_directory(base_dir: Path, target_path: Path) -> Path:
    """Ensure ``target_path`` resolves strictly inside ``base_dir``."""
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise PathTraversalError(
            f"Target path escapes allowed directory: {target_path}"
        ) from exc
    return resolved_target


def validate_file_size(size_bytes: int, settings: AppSettings) -> None:
    """Enforce maximum allowed input file size."""
    if size_bytes < 0:
        raise FileSizeLimitError("File size cannot be negative.")
    if size_bytes > settings.max_file_size_bytes:
        raise FileSizeLimitError(
            f"File size ({size_bytes:,} bytes) exceeds limit of "
            f"{settings.max_file_size_mb} MB."
        )


def validate_zip_decompression(data: bytes, settings: AppSettings) -> None:
    """Inspect ZIP-based documents (DOCX, XLSX, PPTX, ODT) for zip bombs."""
    compressed_size = max(len(data), 1)
    try:
        with zipfile.ZipFile(BytesIO(data), mode="r") as archive:
            total_uncompressed = 0
            for info in archive.infolist():
                if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                    raise PathTraversalError(
                        f"Unsafe entry path inside archive: {info.filename!r}"
                    )
                total_uncompressed += max(info.file_size, 0)
                if total_uncompressed > settings.max_decompressed_size_bytes:
                    raise DecompressionLimitError(
                        "Archive uncompressed content exceeds maximum allowed size "
                        f"({settings.max_decompressed_size_mb} MB)."
                    )
            ratio = total_uncompressed / compressed_size
            if ratio > settings.max_decompressed_ratio:
                raise DecompressionLimitError(
                    f"Archive compression ratio ({ratio:.1f}x) exceeds safety limit "
                    f"({settings.max_decompressed_ratio}x)."
                )
    except zipfile.BadZipFile:
        # Not a valid ZIP archive; caller handles format-specific errors.
        return


def validate_url_for_ssrf(url: str) -> None:
    """Validate an external URL against SSRF attacks.

    Blocks non-HTTP(S) schemes, credentials in URLs, localhost, and private,
    loopback, link-local, reserved, or multicast IP addresses.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in _SAFE_URL_SCHEMES:
        raise SSRFBlockedError(f"Disallowed URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("URLs containing embedded credentials are not allowed.")
    hostname = parsed.hostname
    if not hostname:
        raise SSRFBlockedError("URL must include a valid hostname.")

    lowered = hostname.lower()
    if lowered in {"localhost", "localhost.localdomain"}:
        raise SSRFBlockedError(f"Blocked loopback hostname: {hostname!r}")

    def _check_ip(ip_str: str) -> None:
        addr = ipaddress.ip_address(ip_str)
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            raise SSRFBlockedError(f"Blocked non-public IP address: {ip_str}")

    # Direct IP literal check first (works offline)
    try:
        _check_ip(hostname)
        return
    except ValueError:
        pass

    # DNS resolution check
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or 80, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise SSRFBlockedError(f"Could not resolve hostname: {hostname!r}") from exc

    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            _check_ip(str(sockaddr[0]))


def require_ai_consent(
    *,
    enable_ai: bool,
    consent_granted: bool,
    requires_external_network: bool,
) -> None:
    """Enforce explicit user consent before transmitting content to external AI."""
    if enable_ai and requires_external_network and not consent_granted:
        raise AIConsentError(
            "Explicit user consent is required before sending document content "
            "to an external AI provider."
        )


def resolve_non_overwriting_path(path: Path) -> Path:
    """Avoid accidentally overwriting an existing output file."""
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1
