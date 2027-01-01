"""Multi-signal intelligent format detection for MarkStruct AI."""

from __future__ import annotations

import json
import mimetypes
import re
import tomllib
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import filetype
import yaml
from charset_normalizer import from_bytes
from defusedxml import ElementTree as SafeET
from pygments.lexers import guess_lexer, guess_lexer_for_filename
from pygments.util import ClassNotFound

from markstruct.core.interfaces import BaseDetector
from markstruct.core.models import DetectionCandidate, DetectionResult

_EXTENSION_MAP: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".txt": "txt",
    ".text": "txt",
    ".log": "txt",
    ".rtf": "rtf",
    ".odt": "odt",
    ".xlsx": "xlsx",
    ".xls": "xls",
    ".csv": "csv",
    ".tsv": "tsv",
    ".pptx": "pptx",
    ".ppt": "ppt",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".xml": "xml",
    ".toml": "toml",
    ".html": "html",
    ".htm": "html",
    ".md": "markdown",
    ".markdown": "markdown",
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpeg",
    ".py": "code",
    ".sql": "code",
    ".js": "code",
    ".jsx": "code",
    ".ts": "code",
    ".tsx": "code",
    ".java": "code",
    ".css": "code",
    ".scss": "code",
    ".c": "code",
    ".cpp": "code",
    ".h": "code",
    ".cs": "code",
    ".go": "code",
    ".rs": "code",
    ".rb": "code",
    ".php": "code",
    ".sh": "code",
    ".bash": "code",
    ".ps1": "code",
    ".r": "code",
    ".swift": "code",
    ".kt": "code",
}

_EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".sql": "sql",
    ".js": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".css": "css",
    ".scss": "scss",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".r": "r",
    ".swift": "swift",
    ".kt": "kotlin",
}

_MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+\S", re.MULTILINE)
_MD_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\S", re.MULTILINE)
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\([^)]+\)")
_MD_FENCE_RE = re.compile(r"^```", re.MULTILINE)
_MD_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<!DOCTYPE\s+html|<html[\s>]|<head[\s>]|<body[\s>]|<(?:div|p|h[1-6]|table|section|article)[\s>]", re.IGNORECASE)
_CODE_HINT_RE = re.compile(
    r"(?:^\s*(?:def|class|import|from)\s+\w+|^\s*SELECT\s+.+\s+FROM\s+|^\s*(?:function|const|let|var|export)\s+\w+|^\s*public\s+class\s+\w+|^\s*package\s+\w+)",
    re.IGNORECASE | re.MULTILINE,
)


def detect_encoding(content: bytes) -> tuple[str, str]:
    """Detect encoding and decode bytes safely."""
    if not content:
        return "utf-8", ""
    if content.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", content.decode("utf-8-sig", errors="replace")
    match = from_bytes(content).best()
    if match is not None and match.encoding:
        return match.encoding, str(match)
    return "utf-8", content.decode("utf-8", errors="replace")


def _inspect_zip_container(content: bytes) -> tuple[str, str, str] | None:
    """Inspect ZIP-based document containers (DOCX, XLSX, PPTX, ODT)."""
    try:
        with zipfile.ZipFile(BytesIO(content), mode="r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" in names:
                return (
                    "docx",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "PK-OOXML-DOCX",
                )
            if "xl/workbook.xml" in names:
                return (
                    "xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "PK-OOXML-XLSX",
                )
            if "ppt/presentation.xml" in names:
                return (
                    "pptx",
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    "PK-OOXML-PPTX",
                )
            if "mimetype" in names:
                raw_mime = zf.read("mimetype").decode("ascii", errors="ignore").strip()
                if "opendocument.text" in raw_mime:
                    return ("odt", raw_mime, "PK-ODT")
    except (zipfile.BadZipFile, KeyError, RuntimeError):
        return None
    return None


def _looks_binary(content: bytes) -> bool:
    sample = content[:4096]
    if not sample:
        return False
    return b"\x00" in sample


def _is_delimited_table(text: str, delimiter: str) -> tuple[bool, float]:
    lines = [line for line in text.splitlines() if line.strip()][:20]
    if len(lines) < 2:
        return False, 0.0
    counts = [line.count(delimiter) for line in lines]
    if counts[0] < 1:
        return False, 0.0
    consistent = sum(1 for c in counts if c == counts[0])
    ratio = consistent / len(counts)
    if ratio >= 0.8:
        return True, min(0.92, 0.55 + ratio * 0.35)
    return False, 0.0


def _try_structured_data(text: str) -> tuple[str | None, float, str | None]:
    """Attempt safe trial parsing for JSON, XML, TOML, and YAML."""
    stripped = text.strip()
    if not stripped:
        return None, 0.0, None

    # JSON (must start with { or [)
    if stripped[0] in "{[":
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, (dict, list)):
                return "json", 0.96, "application/json"
        except (json.JSONDecodeError, ValueError):
            pass

    # XML (safe defusedxml)
    if stripped.startswith("<"):
        if _HTML_TAG_RE.search(stripped[:2000]):
            return "html", 0.92, "text/html"
        try:
            SafeET.fromstring(stripped.encode("utf-8", errors="ignore"))
            return "xml", 0.94, "application/xml"
        except Exception:
            pass

    # TOML (avoid matching simple markdown headings)
    if re.search(r"^\s*\[[A-Za-z0-9_.\-]+\]\s*$", stripped, re.MULTILINE) and "=" in stripped:
        try:
            parsed_toml = tomllib.loads(stripped)
            if isinstance(parsed_toml, dict) and parsed_toml:
                return "toml", 0.90, "application/toml"
        except (tomllib.TOMLDecodeError, ValueError):
            pass

    # YAML (only if it has key: value structure and isn't Markdown front matter)
    if not _MD_FRONTMATTER_RE.match(stripped) and ":" in stripped:
        yaml_lines = [ln for ln in stripped.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        if yaml_lines and any(re.match(r"^[A-Za-z0-9_.\-]+:\s*", ln) for ln in yaml_lines[:10]):
            try:
                loaded: Any = yaml.safe_load(stripped)
                if isinstance(loaded, dict) and loaded:
                    return "yaml", 0.84, "application/x-yaml"
            except yaml.YAMLError:
                pass

    return None, 0.0, None


def _detect_code_language(filename: str, text: str) -> tuple[str | None, float]:
    ext = Path(filename).suffix.lower()
    if ext in _EXT_TO_LANG:
        return _EXT_TO_LANG[ext], 0.92
    if not text.strip():
        return None, 0.0
    try:
        lexer = guess_lexer_for_filename(filename, text[:4000])
        alias = lexer.aliases[0] if lexer.aliases else lexer.name.lower()
        if alias not in {"text", "markdown", "md"}:
            return alias, 0.78
    except ClassNotFound:
        pass
    try:
        lexer = guess_lexer(text[:4000])
        alias = lexer.aliases[0] if lexer.aliases else lexer.name.lower()
        if alias not in {"text", "markdown", "md"} and _CODE_HINT_RE.search(text[:4000]):
            return alias, 0.72
    except ClassNotFound:
        pass
    return None, 0.0


class IntelligentDetector(BaseDetector):
    """Combines extension, MIME, magic bytes, encoding, parsing, and lexing signals."""

    def detect(
        self,
        *,
        filename: str,
        content: bytes,
        format_override: str | None = None,
    ) -> DetectionResult:
        ext = Path(filename).suffix.lower()
        ext_format = _EXTENSION_MAP.get(ext)
        guessed_mime, _ = mimetypes.guess_type(filename)

        if format_override:
            override_fmt = format_override.strip().lower().lstrip(".")
            encoding = None if _looks_binary(content) else detect_encoding(content)[0]
            return DetectionResult(
                detected_format=override_fmt,
                mime_type=guessed_mime,
                extension=ext or None,
                encoding=encoding,
                confidence=1.0,
                manual_override=True,
                candidates=[
                    DetectionCandidate(
                        format_id=override_fmt,
                        mime_type=guessed_mime,
                        confidence=1.0,
                        signals=["manual_override"],
                    )
                ],
            )

        candidates: list[DetectionCandidate] = []
        warnings: list[str] = []
        magic_sig: str | None = None
        detected_mime: str | None = guessed_mime
        detected_lang: str | None = None
        encoding: str | None = None

        # 1. Binary signature & container inspection
        if content.startswith(b"%PDF-"):
            magic_sig = "%PDF-"
            candidates.append(
                DetectionCandidate(
                    format_id="pdf",
                    mime_type="application/pdf",
                    confidence=0.99,
                    signals=["magic_bytes"],
                )
            )
        elif content.startswith(b"PK\x03\x04"):
            zip_hit = _inspect_zip_container(content)
            if zip_hit is not None:
                fmt_id, mime, sig = zip_hit
                magic_sig = sig
                candidates.append(
                    DetectionCandidate(
                        format_id=fmt_id,
                        mime_type=mime,
                        confidence=0.99,
                        signals=["zip_container_inspection"],
                    )
                )
        elif content.startswith(b"{\\rtf"):
            magic_sig = "{\\rtf"
            candidates.append(
                DetectionCandidate(
                    format_id="rtf",
                    mime_type="application/rtf",
                    confidence=0.97,
                    signals=["magic_bytes"],
                )
            )
        else:
            ft_kind = filetype.guess(content[:8192])
            if ft_kind is not None:
                magic_sig = f"filetype:{ft_kind.extension}"
                fmt_id = "jpeg" if ft_kind.extension == "jpg" and ext == ".jpeg" else ft_kind.extension
                candidates.append(
                    DetectionCandidate(
                        format_id=fmt_id,
                        mime_type=ft_kind.mime,
                        confidence=0.96,
                        signals=["magic_bytes", "filetype"],
                    )
                )

        # 2. Text-based analysis (when not definitively binary)
        if not candidates and not _looks_binary(content):
            encoding, text = detect_encoding(content)

            # 2a. Structured data / HTML trial parsing
            struct_fmt, struct_conf, struct_mime = _try_structured_data(text)
            if struct_fmt is not None:
                candidates.append(
                    DetectionCandidate(
                        format_id=struct_fmt,
                        mime_type=struct_mime,
                        confidence=struct_conf,
                        signals=["structured_parse"],
                    )
                )

            # 2b. Markdown heuristics
            md_score = 0.0
            md_signals: list[str] = []
            if _MD_FRONTMATTER_RE.match(text.lstrip()):
                md_score += 0.45
                md_signals.append("yaml_front_matter")
            if _MD_HEADING_RE.search(text):
                md_score += 0.30
                md_signals.append("md_heading")
            if _MD_LIST_RE.search(text):
                md_score += 0.15
                md_signals.append("md_list")
            if _MD_LINK_RE.search(text):
                md_score += 0.15
                md_signals.append("md_link")
            if _MD_FENCE_RE.search(text):
                md_score += 0.25
                md_signals.append("md_code_fence")
            if md_score >= 0.30 or ext in {".md", ".markdown"}:
                candidates.append(
                    DetectionCandidate(
                        format_id="markdown",
                        mime_type="text/markdown",
                        confidence=min(0.95, max(md_score, 0.72 if ext in {".md", ".markdown"} else 0.0)),
                        signals=md_signals or ["extension"],
                    )
                )

            # 2c. Delimited tables (CSV / TSV)
            is_csv, csv_conf = _is_delimited_table(text, ",")
            if is_csv and struct_fmt is None:
                candidates.append(
                    DetectionCandidate(
                        format_id="csv",
                        mime_type="text/csv",
                        confidence=csv_conf if ext == ".csv" else csv_conf - 0.10,
                        signals=["delimiter_consistency"],
                    )
                )
            is_tsv, tsv_conf = _is_delimited_table(text, "\t")
            if is_tsv and struct_fmt is None:
                candidates.append(
                    DetectionCandidate(
                        format_id="tsv",
                        mime_type="text/tab-separated-values",
                        confidence=tsv_conf if ext == ".tsv" else tsv_conf - 0.05,
                        signals=["delimiter_consistency"],
                    )
                )

            # 2d. Source code detection
            lang, lang_conf = _detect_code_language(filename, text)
            if lang is not None and (ext in _EXT_TO_LANG or _CODE_HINT_RE.search(text[:4000])):
                detected_lang = lang
                candidates.append(
                    DetectionCandidate(
                        format_id="code",
                        mime_type="text/plain",
                        confidence=lang_conf,
                        signals=["pygments_lexer", f"lang:{lang}"],
                    )
                )

        # 3. Extension signal boost or fallback
        if ext_format is not None:
            matched = False
            for cand in candidates:
                if cand.format_id == ext_format or {cand.format_id, ext_format} <= {"jpg", "jpeg"}:
                    cand.confidence = min(1.0, cand.confidence + 0.04)
                    if "extension" not in cand.signals:
                        cand.signals.append("extension")
                    matched = True
            if not matched:
                candidates.append(
                    DetectionCandidate(
                        format_id=ext_format,
                        mime_type=guessed_mime,
                        confidence=0.60,
                        signals=["extension"],
                    )
                )

        if not candidates:
            candidates.append(
                DetectionCandidate(
                    format_id="txt" if not _looks_binary(content) else "unknown",
                    mime_type=guessed_mime or ("text/plain" if not _looks_binary(content) else "application/octet-stream"),
                    confidence=0.40,
                    signals=["fallback"],
                )
            )

        candidates.sort(key=lambda c: c.confidence, reverse=True)
        winner = candidates[0]
        detected_mime = winner.mime_type or detected_mime

        mismatch = False
        if ext_format is not None and winner.format_id != ext_format:
            if not ({winner.format_id, ext_format} <= {"jpg", "jpeg"}):
                if winner.confidence >= 0.80:
                    mismatch = True
                    warnings.append(
                        f"Extension mismatch: file extension '{ext}' suggests '{ext_format}', "
                        f"but content analysis detected '{winner.format_id}' "
                        f"(confidence {winner.confidence:.0%})."
                    )

        return DetectionResult(
            detected_format=winner.format_id,
            mime_type=detected_mime,
            extension=ext or None,
            magic_signature=magic_sig,
            encoding=encoding,
            language=detected_lang,
            confidence=round(winner.confidence, 3),
            extension_mismatch=mismatch,
            manual_override=False,
            candidates=candidates[:5],
            warnings=warnings,
        )
