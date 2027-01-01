"""Rule-based semantic document classifier for MarkStruct AI."""

from __future__ import annotations

import re
from pathlib import Path

from markstruct.core.interfaces import BaseClassifier
from markstruct.core.models import (
    ClassificationResult,
    CodeBlock,
    DocumentCategory,
    HeadingBlock,
    IntermediateDocument,
    ParagraphBlock,
    TableBlock,
)

# Weighted keyword/phrase rules per category (never mutates document content)
_CATEGORY_RULES: dict[DocumentCategory, tuple[tuple[str, float], ...]] = {
    DocumentCategory.RESUME: (
        ("experience", 2.0),
        ("education", 2.0),
        ("skills", 2.0),
        ("work history", 2.5),
        ("certifications", 1.8),
        ("curriculum vitae", 3.5),
        ("resume", 3.5),
        ("summary", 0.8),
        ("projects", 1.0),
        ("references", 0.7),
    ),
    DocumentCategory.RESEARCH_PAPER: (
        ("abstract", 3.5),
        ("introduction", 1.0),
        ("methodology", 2.5),
        ("literature review", 3.0),
        ("results", 1.2),
        ("discussion", 1.5),
        ("conclusion", 1.2),
        ("references", 2.0),
        ("et al.", 2.5),
        ("doi:", 3.0),
        ("hypothesis", 2.2),
    ),
    DocumentCategory.FINANCIAL_REPORT: (
        ("balance sheet", 3.5),
        ("income statement", 3.5),
        ("cash flow", 3.0),
        ("revenue", 1.8),
        ("ebitda", 3.5),
        ("net income", 2.5),
        ("fiscal year", 2.5),
        ("quarterly earnings", 3.0),
        ("assets", 1.2),
        ("liabilities", 1.8),
    ),
    DocumentCategory.BUSINESS_REPORT: (
        ("executive summary", 3.5),
        ("market analysis", 2.8),
        ("recommendations", 2.0),
        ("stakeholders", 2.0),
        ("kpi", 2.2),
        ("performance analysis", 2.8),
        ("sales", 1.4),
        ("strategy", 1.5),
        ("outlook", 1.4),
        ("overview", 0.8),
    ),
    DocumentCategory.MEETING_NOTES: (
        ("meeting notes", 3.5),
        ("minutes", 2.0),
        ("attendees", 3.0),
        ("agenda", 2.8),
        ("action items", 3.2),
        ("decisions", 2.0),
        ("follow-up", 2.0),
        ("next steps", 1.6),
    ),
    DocumentCategory.TECHNICAL_DOCUMENTATION: (
        ("api", 2.2),
        ("endpoint", 2.5),
        ("installation", 2.0),
        ("configuration", 1.8),
        ("architecture", 2.0),
        ("authentication", 2.0),
        ("parameters", 2.0),
        ("sdk", 2.2),
        ("cli", 1.8),
        ("deployment", 1.6),
    ),
    DocumentCategory.PROJECT_DOCUMENTATION: (
        ("roadmap", 2.5),
        ("milestones", 2.5),
        ("scope", 1.8),
        ("deliverables", 2.5),
        ("requirements", 2.0),
        ("contributing", 2.5),
        ("changelog", 2.8),
        ("readme", 2.5),
        ("project overview", 2.5),
    ),
    DocumentCategory.EDUCATIONAL_MATERIAL: (
        ("chapter", 2.2),
        ("lesson", 2.5),
        ("learning objectives", 3.2),
        ("exercise", 2.0),
        ("quiz", 2.5),
        ("homework", 2.5),
        ("course", 1.8),
        ("syllabus", 3.2),
        ("tutorial", 2.5),
        ("definition", 1.4),
    ),
}

_FILENAME_HINTS: dict[DocumentCategory, tuple[str, ...]] = {
    DocumentCategory.RESUME: ("resume", "cv"),
    DocumentCategory.MEETING_NOTES: ("meeting", "minutes", "standup", "sync"),
    DocumentCategory.FINANCIAL_REPORT: ("financial", "balance", "earnings", "10k", "10q"),
    DocumentCategory.BUSINESS_REPORT: ("business", "sales", "quarterly", "report"),
    DocumentCategory.PROJECT_DOCUMENTATION: ("readme", "roadmap", "changelog", "contributing", "project"),
    DocumentCategory.TECHNICAL_DOCUMENTATION: ("api", "spec", "architecture", "tech", "guide", "docs"),
    DocumentCategory.RESEARCH_PAPER: ("paper", "thesis", "journal", "study", "preprint"),
    DocumentCategory.EDUCATIONAL_MATERIAL: ("lesson", "syllabus", "lecture", "tutorial", "chapter"),
}


class RuleBasedClassifier(BaseClassifier):
    """Deterministic, zero-AI document classifier using format, filename, and content signals."""

    def classify(self, document: IntermediateDocument) -> ClassificationResult:
        fmt = document.detection.detected_format.lower()
        stem = Path(document.source_filename).stem.lower()

        # Strong format-level classifications first
        if fmt in {"yaml", "yml", "toml", "xml"}:
            return ClassificationResult(
                category=DocumentCategory.CONFIGURATION_FILE,
                confidence=0.90,
                signals=[f"source_format:{fmt}"],
                source="rule_based",
            )
        if fmt in {"csv", "tsv", "xlsx", "xls"}:
            return ClassificationResult(
                category=DocumentCategory.DATASET,
                confidence=0.92,
                signals=[f"source_format:{fmt}"],
                source="rule_based",
            )
        if fmt == "json":
            has_table = any(isinstance(b, TableBlock) for b in document.blocks)
            cat = DocumentCategory.DATASET if has_table else DocumentCategory.CONFIGURATION_FILE
            return ClassificationResult(
                category=cat,
                confidence=0.84,
                signals=[f"source_format:{fmt}", "tabular_records" if has_table else "object_payload"],
                source="rule_based",
            )

        # Collect text and headings
        headings_text = " ".join(
            b.text.lower() for b in document.blocks if isinstance(b, HeadingBlock)
        )
        body_parts = [
            b.text.lower() for b in document.blocks if isinstance(b, ParagraphBlock)
        ]
        if document.source_text_snapshot:
            full_text = document.source_text_snapshot.lower()
        else:
            full_text = f"{headings_text} {' '.join(body_parts)}"

        has_code = any(isinstance(b, CodeBlock) for b in document.blocks)
        has_tables = any(isinstance(b, TableBlock) for b in document.blocks)

        scores: dict[DocumentCategory, float] = {}
        matched_signals: dict[DocumentCategory, list[str]] = {}

        for category, rules in _CATEGORY_RULES.items():
            score = 0.0
            signals: list[str] = []

            for hint in _FILENAME_HINTS.get(category, ()):
                if re.search(rf"(?:^|[_\-\s]){re.escape(hint)}(?:$|[_\-\s0-9])", stem):
                    score += 2.5
                    signals.append(f"filename:{hint}")

            for term, weight in rules:
                if term in headings_text:
                    score += weight * 1.4
                    signals.append(f"heading:{term}")
                elif term in full_text:
                    score += weight
                    signals.append(f"keyword:{term}")

            if category == DocumentCategory.TECHNICAL_DOCUMENTATION and has_code:
                score += 1.8
                signals.append("structure:code_blocks")
            if category in {DocumentCategory.FINANCIAL_REPORT, DocumentCategory.BUSINESS_REPORT} and has_tables:
                score += 1.0
                signals.append("structure:tables")

            if score > 0:
                scores[category] = score
                matched_signals[category] = signals[:8]

        if not scores:
            if fmt == "code":
                return ClassificationResult(
                    category=DocumentCategory.TECHNICAL_DOCUMENTATION,
                    confidence=0.72,
                    signals=["source_format:code"],
                    source="rule_based",
                )
            return ClassificationResult(
                category=DocumentCategory.GENERAL_DOCUMENT,
                confidence=0.60,
                signals=["default_fallback"],
                source="rule_based",
            )

        best_cat = max(scores, key=lambda c: scores[c])
        best_score = scores[best_cat]
        # Require a minimal signal threshold before leaving general_document
        if best_score < 2.2:
            return ClassificationResult(
                category=DocumentCategory.GENERAL_DOCUMENT,
                confidence=0.55,
                signals=["weak_signals", *matched_signals[best_cat][:3]],
                source="rule_based",
            )

        confidence = min(0.96, round(0.45 + (best_score / 12.0) * 0.50, 3))
        return ClassificationResult(
            category=best_cat,
            confidence=confidence,
            signals=matched_signals[best_cat],
            source="rule_based",
        )
