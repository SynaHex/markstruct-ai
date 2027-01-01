# MarkStruct AI — Intelligent Markdown Conversion Engine

MarkStruct AI is a local-first, plugin-based Python application that converts documents, spreadsheets, presentations, structured data, web HTML, source code, and existing Markdown into clean, validated `.md` files with schema-checked YAML front matter.

## Key Features

- **Zero-AI Core:** Full conversion, detection, classification, YAML generation, and quality validation run locally without any API key or external network call.
- **Multi-Signal Format Detection:** Combines file extension, MIME type, magic bytes, ZIP container inspection, character encoding (`charset-normalizer`), structured-data parsing (JSON, YAML, XML, TOML), Markdown/CSV/TSV heuristics, and Pygments language detection — with confidence scores, mismatch warnings, and manual override.
- **Plugin-Based Extraction:** Add new formats by implementing `BaseExtractor` and registering with `ExtractorRegistry` without modifying the core pipeline.
- **Document Classification & Embedded Block Detection:** Classifies into 11 categories and detects embedded JSON, YAML, XML, SQL, Python, config, and tabular blocks inside prose.
- **Safe YAML Front Matter:** Extracts verifiable metadata with field-level provenance (`extracted`, `inferred`, `existing_front_matter`, `user_edited`), never fabricates missing fields, prevents duplicate blocks, and distinguishes YAML config payloads from front matter.
- **8 Output Profiles & 3 Modes:** CommonMark, GFM, Obsidian, AI/RAG-ready, Technical, Research, Business, and Custom templates across `preserve` (default), `smart`, and opt-in `ai_enhanced` modes.
- **Transparent Quality Validation:** 10 deterministic weighted checks produce a repeatable score out of 100.
- **Security-First Defaults:** Safe YAML (`safe_load`), `defusedxml`, file size & zip-bomb limits, path traversal protection, SSRF URL guards, prompt-injection delimiter isolation, explicit consent before external AI calls, and safe Markdown preview (`unsafe_allow_html=False`).
- **Dual Interfaces:** FastAPI REST backend (`/health`, `/formats`, `/profiles`, `/detect`, `/convert`, `/convert/batch`, `/convert/zip`) and Streamlit web UI.

## Quick Start (Windows PowerShell)

```powershell
# 1. Create and activate virtual environment (Python 3.12+ recommended; tested on 3.13.17)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -e ".[api,ui,dev]"

# 3. Copy environment template (optional; works with defaults)
Copy-Item .env.example .env

# 4. Run tests
pytest tests/ -v
```

### Run the Backend API

```powershell
.\.venv\Scripts\uvicorn.exe markstruct.api.app:app --app-dir src --reload
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### Run the Streamlit UI

```powershell
.\.venv\Scripts\streamlit.exe run src\markstruct\ui\app.py
```

## Documentation

- [Architecture Guide](docs/ARCHITECTURE.md)
- [REST API Reference](docs/API.md)
- [Installation, User & Troubleshooting Guide](docs/INSTALLATION_AND_USER_GUIDE.md)

## Verified Test Status

Latest full run (`pytest tests/ -v`): **28 passed, 1 warning** across Phases 02–09 (Python `3.13.17`, Windows). The single warning is an upstream Starlette `TestClient` notice regarding `httpx` vs `httpx2`.

## License & Dependency Note

- Core project metadata specifies MIT license.
- `PyMuPDF` (`pymupdf`) is used for PDF extraction and is licensed under **AGPL-3.0** unless commercially licensed. Evaluate permissive alternatives (`pypdf` / `pdfplumber`) if your distribution requires permissive-only dependencies.
