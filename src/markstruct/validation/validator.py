"""Deterministic rule-based conversion quality validation engine."""

from __future__ import annotations

import re

from markdown_it import MarkdownIt

from markstruct.core.interfaces import BaseValidator
from markstruct.core.models import (
    CheckStatus,
    ConversionStatus,
    IntermediateDocument,
    ValidationCheck,
    ValidationReport,
)
from markstruct.metadata.yaml_engine import validate_yaml_block

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_FENCE_LINE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+\S")
_EMPTY_LINK_RE = re.compile(r"\[[^\]]*\]\(\s*\)")
_DUP_FM_RE = re.compile(r"\A---\r?\n.*?\r?\n---\s*\r?\n---\r?\n", re.DOTALL)


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _strip_fenced_blocks(md: str) -> list[str]:
    """Return lines outside fenced code blocks for accurate heading/link checks."""
    out: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in md.splitlines():
        m = _FENCE_LINE_RE.match(line)
        if m:
            marker = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                in_fence = False
            continue
        if not in_fence:
            out.append(line)
    return out


class QualityValidator(BaseValidator):
    """Evaluates conversion quality using 10 transparent, weighted deterministic checks."""

    def __init__(self) -> None:
        self._md_parser = MarkdownIt("commonmark")

    def validate(
        self,
        *,
        document: IntermediateDocument,
        full_markdown: str,
        yaml_front_matter: str,
        body_markdown: str,
        processing_time_ms: float,
        corrections_applied: list[str],
    ) -> ValidationReport:
        checks: list[ValidationCheck] = [
            self._check_content_preservation(document, body_markdown),
            self._check_heading_hierarchy(body_markdown),
            self._check_yaml_syntax(full_markdown, yaml_front_matter),
            self._check_markdown_syntax(body_markdown),
            self._check_table_integrity(body_markdown),
            self._check_code_block_integrity(body_markdown),
            self._check_link_preservation(body_markdown),
            self._check_metadata_completeness(document),
            self._check_unsupported_content(document),
            self._check_encoding_integrity(full_markdown),
        ]

        total_weight = sum(c.weight for c in checks)
        weighted_sum = sum((c.score / c.max_score) * c.weight for c in checks)
        quality_score = round((weighted_sum / total_weight) * 100.0, 2) if total_weight > 0 else 0.0

        all_warnings = list(document.warnings)
        for c in checks:
            if c.status == CheckStatus.WARN:
                all_warnings.append(f"[{c.name}] {c.message}")

        has_fail = any(c.status == CheckStatus.FAIL for c in checks)
        has_warn = any(c.status == CheckStatus.WARN for c in checks) or bool(document.warnings)

        if has_fail:
            status = ConversionStatus.FAILED
        elif has_warn:
            status = ConversionStatus.SUCCESS_WITH_WARNINGS
        else:
            status = ConversionStatus.SUCCESS

        return ValidationReport(
            status=status,
            quality_score=quality_score,
            checks=checks,
            processing_time_ms=round(processing_time_ms, 2),
            source_size_bytes=document.source_size_bytes,
            output_size_bytes=len(full_markdown.encode("utf-8")),
            detected_type=document.classification.category.value,
            warnings=all_warnings,
            corrections_applied=list(corrections_applied),
            unsupported_elements=list(document.unsupported_elements),
        )

    def _check_content_preservation(self, document: IntermediateDocument, body_md: str) -> ValidationCheck:
        source = document.source_text_snapshot or ""
        if not source.strip():
            return ValidationCheck(
                name="content_preservation",
                status=CheckStatus.PASS,
                score=100.0,
                max_score=100.0,
                weight=2.5,
                message="No source text snapshot provided for token retention check.",
                details={"retention_ratio": 1.0},
            )
        src_tokens = _tokenize(source)
        out_tokens = _tokenize(body_md)
        if not src_tokens:
            ratio = 1.0
        else:
            retained = len(src_tokens & out_tokens)
            ratio = retained / len(src_tokens)
        score = round(min(100.0, ratio * 100.0), 2)
        if ratio >= 0.90:
            status = CheckStatus.PASS
        elif ratio >= 0.70:
            status = CheckStatus.WARN
        else:
            status = CheckStatus.FAIL
        return ValidationCheck(
            name="content_preservation",
            status=status,
            score=score,
            max_score=100.0,
            weight=2.5,
            message=f"Retained {ratio:.1%} of unique source tokens.",
            details={"source_tokens": len(src_tokens), "retention_ratio": round(ratio, 4)},
        )

    def _check_heading_hierarchy(self, body_md: str) -> ValidationCheck:
        lines = _strip_fenced_blocks(body_md)
        prev_level = 0
        skips: list[str] = []
        for line in lines:
            m = _HEADING_LINE_RE.match(line.strip())
            if not m:
                continue
            level = len(m.group(1))
            if prev_level > 0 and level > prev_level + 1:
                skips.append(f"H{prev_level}->H{level}")
            prev_level = level
        if not skips:
            return ValidationCheck(
                name="heading_hierarchy",
                status=CheckStatus.PASS,
                score=100.0,
                max_score=100.0,
                weight=1.0,
                message="Heading hierarchy is consistent.",
            )
        penalty = min(60.0, len(skips) * 20.0)
        return ValidationCheck(
            name="heading_hierarchy",
            status=CheckStatus.WARN,
            score=100.0 - penalty,
            max_score=100.0,
            weight=1.0,
            message=f"Detected skipped heading levels: {', '.join(skips[:5])}.",
            details={"skips": skips},
        )

    def _check_yaml_syntax(self, full_md: str, yaml_fm: str) -> ValidationCheck:
        if _DUP_FM_RE.match(full_md):
            return ValidationCheck(
                name="yaml_syntax",
                status=CheckStatus.FAIL,
                score=0.0,
                max_score=100.0,
                weight=1.5,
                message="Duplicate YAML front matter blocks detected.",
            )
        if not yaml_fm.strip():
            return ValidationCheck(
                name="yaml_syntax",
                status=CheckStatus.PASS,
                score=100.0,
                max_score=100.0,
                weight=1.5,
                message="No YAML front matter emitted.",
            )
        ok, err = validate_yaml_block(yaml_fm)
        return ValidationCheck(
            name="yaml_syntax",
            status=CheckStatus.PASS if ok else CheckStatus.FAIL,
            score=100.0 if ok else 0.0,
            max_score=100.0,
            weight=1.5,
            message="YAML front matter is valid." if ok else (err or "Invalid YAML."),
        )

    def _check_markdown_syntax(self, body_md: str) -> ValidationCheck:
        try:
            tokens = self._md_parser.parse(body_md)
            return ValidationCheck(
                name="markdown_syntax",
                status=CheckStatus.PASS,
                score=100.0,
                max_score=100.0,
                weight=1.0,
                message=f"Parsed cleanly into {len(tokens)} CommonMark tokens.",
                details={"token_count": len(tokens)},
            )
        except Exception as exc:
            return ValidationCheck(
                name="markdown_syntax",
                status=CheckStatus.FAIL,
                score=0.0,
                max_score=100.0,
                weight=1.0,
                message=f"Markdown parse error: {exc}",
            )

    def _check_table_integrity(self, body_md: str) -> ValidationCheck:
        open_tables = len(re.findall(r"<table\b", body_md, re.IGNORECASE))
        close_tables = len(re.findall(r"</table>", body_md, re.IGNORECASE))
        if open_tables != close_tables:
            return ValidationCheck(
                name="table_integrity",
                status=CheckStatus.FAIL,
                score=0.0,
                max_score=100.0,
                weight=1.0,
                message=f"Unbalanced HTML table tags (open={open_tables}, close={close_tables}).",
            )
        # Validate pipe table column counts outside code fences
        lines = _strip_fenced_blocks(body_md)
        mismatches = 0
        i = 0
        while i < len(lines) - 1:
            if "|" in lines[i] and "|" in lines[i + 1] and "-" in lines[i + 1]:
                sep_clean = lines[i + 1].strip().strip("|")
                if re.match(r"^[\s:\-|]+$", sep_clean):
                    expected = len(lines[i].strip().strip("|").split("|"))
                    j = i + 2
                    while j < len(lines) and lines[j].strip().startswith("|"):
                        actual = len(lines[j].strip().strip("|").split("|"))
                        if actual != expected:
                            mismatches += 1
                        j += 1
                    i = j
                    continue
            i += 1
        if mismatches > 0:
            return ValidationCheck(
                name="table_integrity",
                status=CheckStatus.WARN,
                score=max(40.0, 100.0 - mismatches * 15.0),
                max_score=100.0,
                weight=1.0,
                message=f"Found {mismatches} pipe table row(s) with inconsistent column count.",
            )
        return ValidationCheck(
            name="table_integrity",
            status=CheckStatus.PASS,
            score=100.0,
            max_score=100.0,
            weight=1.0,
            message="All Markdown and HTML tables appear structurally valid.",
        )

    def _check_code_block_integrity(self, body_md: str) -> ValidationCheck:
        in_fence = False
        fence_char = ""
        fence_len = 0
        for line in body_md.splitlines():
            m = _FENCE_LINE_RE.match(line)
            if m:
                marker = m.group(1)
                if not in_fence:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len:
                    in_fence = False
        if in_fence:
            return ValidationCheck(
                name="code_block_integrity",
                status=CheckStatus.FAIL,
                score=0.0,
                max_score=100.0,
                weight=1.0,
                message="Unclosed fenced code block detected.",
            )
        return ValidationCheck(
            name="code_block_integrity",
            status=CheckStatus.PASS,
            score=100.0,
            max_score=100.0,
            weight=1.0,
            message="All fenced code blocks are properly closed.",
        )

    def _check_link_preservation(self, body_md: str) -> ValidationCheck:
        text = "\n".join(_strip_fenced_blocks(body_md))
        broken = _EMPTY_LINK_RE.findall(text)
        if broken:
            return ValidationCheck(
                name="link_preservation",
                status=CheckStatus.WARN,
                score=max(50.0, 100.0 - len(broken) * 15.0),
                max_score=100.0,
                weight=0.75,
                message=f"Found {len(broken)} link(s) with empty target URL.",
                details={"empty_links": len(broken)},
            )
        return ValidationCheck(
            name="link_preservation",
            status=CheckStatus.PASS,
            score=100.0,
            max_score=100.0,
            weight=0.75,
            message="No broken/empty Markdown link targets found.",
        )

    def _check_metadata_completeness(self, document: IntermediateDocument) -> ValidationCheck:
        fm = document.metadata.to_front_matter_dict()
        core_fields = ("title", "document_type", "source_format")
        present = sum(1 for f in core_fields if fm.get(f))
        score = round((present / len(core_fields)) * 100.0, 2)
        status = CheckStatus.PASS if present >= 2 else CheckStatus.WARN
        return ValidationCheck(
            name="metadata_completeness",
            status=status,
            score=score,
            max_score=100.0,
            weight=0.75,
            message=f"{present}/{len(core_fields)} core metadata fields present ({len(fm)} total).",
            details={"fields_present": sorted(fm.keys())},
        )

    def _check_unsupported_content(self, document: IntermediateDocument) -> ValidationCheck:
        count = len(document.unsupported_elements)
        if count == 0:
            return ValidationCheck(
                name="unsupported_content",
                status=CheckStatus.PASS,
                score=100.0,
                max_score=100.0,
                weight=0.5,
                message="No unsupported elements reported.",
            )
        return ValidationCheck(
            name="unsupported_content",
            status=CheckStatus.WARN,
            score=max(40.0, 100.0 - count * 20.0),
            max_score=100.0,
            weight=0.5,
            message=f"{count} unsupported element(s) encountered during extraction.",
            details={"unsupported_elements": list(document.unsupported_elements)},
        )

    def _check_encoding_integrity(self, full_md: str) -> ValidationCheck:
        bad_null = full_md.count("\x00")
        bad_repl = full_md.count("\ufffd")
        if bad_null > 0 or bad_repl > 0:
            return ValidationCheck(
                name="encoding_integrity",
                status=CheckStatus.FAIL if bad_null > 0 else CheckStatus.WARN,
                score=0.0 if bad_null > 0 else 70.0,
                max_score=100.0,
                weight=0.5,
                message=f"Encoding anomalies detected (null={bad_null}, replacement={bad_repl}).",
            )
        return ValidationCheck(
            name="encoding_integrity",
            status=CheckStatus.PASS,
            score=100.0,
            max_score=100.0,
            weight=0.5,
            message="Output is clean UTF-8 without null or replacement characters.",
        )
