# Architecture Overview — MarkStruct AI

## Processing Pipeline

```text
Input File
    │
Security Gate (filename sanitization, size limit, zip-bomb ratio, AI consent)
    │
Multi-Signal Format Detection (extension + MIME + magic bytes + encoding + parsing + lexing)
    │
Plugin Extractor Registry (PDF, DOCX, PPTX, XLSX/CSV/TSV, JSON/YAML/XML/TOML, HTML, Code, MD, OCR*)
    │
Document Classification & Embedded Structured Block Detection
    │
Intermediate Document Model (Pydantic v2 discriminated-union AST)
    │
Metadata Extraction & Provenance Tracking (extracted vs inferred vs user_edited)
    │
Safe YAML Front Matter Generation
    │
Smart Formatting & Profile-Based Markdown Rendering (HTML table fallback for complex grids)
    │
Deterministic Quality Validation (10 weighted checks -> 0–100 score)
    │
FastAPI Backend / Streamlit UI / Export (.md or .zip)
```

## Package Layout

- `src/markstruct/core/` — `AppSettings`, domain exceptions, logging, security guards, IDM (`models.py`), plugin ABCs (`interfaces.py`), `ExtractorRegistry` & `ProfileRegistry`, `ConversionPipeline`.
- `src/markstruct/detection/` — `IntelligentDetector` and `detect_encoding`.
- `src/markstruct/extractors/` — built-in extractor plugins + `create_default_registry()`.
- `src/markstruct/classification/` — `RuleBasedClassifier` (11 categories) and `EmbeddedContentDetector` (7 structured types).
- `src/markstruct/metadata/` — `MetadataExtractorImpl`, `generate_yaml_front_matter`, `validate_yaml_block`.
- `src/markstruct/formatting/` — `MarkdownFormatter` (8 profiles, `preserve`/`smart` modes, custom templates).
- `src/markstruct/validation/` — `QualityValidator` (10 weighted deterministic checks).
- `src/markstruct/ai/` — optional `OllamaProvider`, `GeminiProvider`, `OpenAIProvider`, prompt-injection guardrails, consent-gated `AIAssistantService`.
- `src/markstruct/api/` — FastAPI application and response schemas.
- `src/markstruct/ui/` — Streamlit frontend workspace.
- `src/markstruct/factory.py` — `create_default_pipeline()` wiring the full local-first engine.

## Extending with a New Input Format

Implement `BaseExtractor` from `markstruct.core.interfaces` and register it:

```python
from markstruct.core.interfaces import BaseExtractor
from markstruct.core.models import ConversionOptions, DetectionResult, IntermediateDocument, ParagraphBlock
from markstruct.factory import create_default_pipeline

class CustomExtractor(BaseExtractor):
    name = "custom_fmt"
    supported_formats = ("myfmt",)
    priority = 10

    def extract(self, *, content: bytes, filename: str, detection: DetectionResult, options: ConversionOptions) -> IntermediateDocument:
        return IntermediateDocument(
            source_filename=filename,
            detection=detection,
            blocks=[ParagraphBlock(text=content.decode("utf-8", errors="replace"))],
        )

pipeline = create_default_pipeline()
pipeline.extractor_registry.register(CustomExtractor())
```

## Key Security Boundaries

- **Stage 0 Gate:** rejects path traversal, oversized files, and zip-bombs before any extractor runs.
- **Safe Parsing:** `yaml.safe_load`/`safe_dump` and `defusedxml` everywhere.
- **SSRF Protection:** `validate_url_for_ssrf()` blocks non-HTTP(S) schemes, URL credentials, localhost, private/loopback/link-local/reserved IPs (IPv4 & IPv6).
- **AI Isolation:** external providers require explicit user consent; untrusted text is wrapped in `<untrusted_document_content>` delimiters with tag-escape neutralization; responses must be valid JSON objects.
- **Safe Preview:** Streamlit renders Markdown with `unsafe_allow_html=False`.
