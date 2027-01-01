"""Detector for embedded structured blocks inside ordinary prose documents."""

from __future__ import annotations

import json
import re

import yaml
from defusedxml import ElementTree as SafeET

from markstruct.core.models import (
    EmbeddedContentMarker,
    EmbeddedContentType,
    IntermediateDocument,
    ParagraphBlock,
)

_SQL_RE = re.compile(
    r"^\s*(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|WITH\s+\w+\s+AS)\b",
    re.IGNORECASE | re.MULTILINE,
)
_PYTHON_RE = re.compile(
    r"(?:^\s*def\s+\w+\s*\(.*?\)\s*:|^\s*class\s+\w+.*?:|^\s*(?:import|from)\s+[A-Za-z0-9_.]+\s+import\s+)",
    re.MULTILINE,
)
_CONFIG_KV_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]{1,40}\s*=\s*.+$")
_YAML_KV_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]{1,40}:\s+\S.*$")
_TABLE_DELIM_RE = re.compile(r"(?:\t|\s{2,}|\|)")


def _detect_paragraph_content(text: str) -> tuple[EmbeddedContentType, float, str | None, str | None] | None:
    stripped = text.strip()
    if len(stripped) < 12:
        return None

    # JSON block
    if (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, (dict, list)):
                return EmbeddedContentType.JSON, 0.95, "json", "Valid embedded JSON object/array"
        except (json.JSONDecodeError, ValueError):
            pass

    # XML block
    if stripped.startswith("<") and stripped.endswith(">"):
        try:
            root = SafeET.fromstring(stripped.encode("utf-8", errors="ignore"))
            return EmbeddedContentType.XML, 0.92, "xml", f"Embedded XML root <{root.tag}>"
        except Exception:
            pass

    # SQL statement
    if _SQL_RE.search(stripped) and (";" in stripped or "FROM" in stripped.upper() or "VALUES" in stripped.upper()):
        return EmbeddedContentType.SQL, 0.88, "sql", "Detected SQL query/DDL statement"

    # Python snippet
    lines = [ln for ln in stripped.splitlines() if ln.strip()]
    if _PYTHON_RE.search(stripped) and len(lines) >= 2:
        return EmbeddedContentType.PYTHON, 0.86, "python", "Detected Python code snippet"

    # INI / .env style config block
    if len(lines) >= 2:
        kv_hits = sum(1 for ln in lines if _CONFIG_KV_RE.match(ln.strip()))
        if kv_hits >= 2 and kv_hits / len(lines) >= 0.75:
            return EmbeddedContentType.CONFIG, 0.82, "ini", "Detected key=value configuration block"

    # Embedded YAML block (require at least 2 key: value lines)
    if len(lines) >= 2:
        yaml_hits = sum(1 for ln in lines if _YAML_KV_RE.match(ln.strip()))
        if yaml_hits >= 2 and yaml_hits / len(lines) >= 0.75:
            try:
                loaded = yaml.safe_load(stripped)
                if isinstance(loaded, dict) and len(loaded) >= 2:
                    return EmbeddedContentType.YAML, 0.84, "yaml", "Detected embedded YAML mapping"
            except yaml.YAMLError:
                pass

    # Aligned / delimited tabular text inside a paragraph
    if len(lines) >= 3:
        col_counts = [len([c for c in _TABLE_DELIM_RE.split(ln.strip()) if c.strip()]) for ln in lines]
        if col_counts[0] >= 2 and sum(1 for c in col_counts if c == col_counts[0]) / len(col_counts) >= 0.8:
            return EmbeddedContentType.TABLE, 0.76, None, f"Detected {col_counts[0]}-column tabular text"

    return None


class EmbeddedContentDetector:
    """Scans IDM paragraph blocks and annotates embedded structured content."""

    def detect(self, document: IntermediateDocument) -> list[EmbeddedContentMarker]:
        markers: list[EmbeddedContentMarker] = []
        for idx, block in enumerate(document.blocks):
            if not isinstance(block, ParagraphBlock):
                continue
            hit = _detect_paragraph_content(block.text)
            if hit is None:
                continue
            c_type, conf, lang, notes = hit
            markers.append(
                EmbeddedContentMarker(
                    content_type=c_type,
                    block_index=idx,
                    confidence=conf,
                    language=lang,
                    notes=notes,
                )
            )
        return markers
