<div align="center">

<img src="src/markstruct/api/static/logo.png" alt="MarkStruct AI Logo" width="110" />

# MarkStruct AI

**Local-first, plugin-based engine that converts any format into clean, validated Markdown with safe YAML front matter.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-markstruct--ai.onrender.com-22c55e?logo=render&logoColor=white)](https://markstruct-ai.onrender.com)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![CI](https://github.com/SynaHex/markstruct-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/SynaHex/markstruct-ai/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-29%20passing-22c55e)](#-verification--testing)
[![Zero AI Required](https://img.shields.io/badge/AI-Optional%20%2F%20Local--First-6366f1)](#-security--privacy)
[![License: MIT](https://img.shields.io/badge/License-MIT-0ea5e9)](pyproject.toml)

No sign-in. No sign-up. No cloud lock-in.

[Screenshots](#-screenshots) · [Features](#-key-features) · [Supported Formats](#-supported-formats) · [Quick Start](#-quick-start) · [API](#-rest-api) · [Architecture](#-architecture) · [Deploy](#-deployment)

</div>

---

## 🎬 Demo

![MarkStruct AI Demo](docs/screenshots/demo.gif)

## 📸 Screenshots

### Document Workspace
Modern dark-mode workspace featuring drag-and-drop batch uploads, automatic format detection, configurable conversion modes, and a side-by-side Markdown editor with live preview.

![MarkStruct AI Document Workspace](docs/screenshots/workspace-landing.png)

### YAML Metadata Inspector & Conversion Quality Dashboard
Live field-level provenance (`existing_front_matter`, `extracted`, `inferred`, `user_edited`), one-click exports (`.md`, `.json`, `.zip`, copy), and a transparent **10-check deterministic quality score ring**.

![MarkStruct AI YAML Metadata Inspector and Quality Dashboard](docs/screenshots/conversion-quality-dashboard.png)

---

## ✨ Why MarkStruct AI?

| Capability | Traditional Converters | MarkStruct AI |
| --- | --- | --- |
| Format Detection | File extension only | Extension + MIME + magic bytes + ZIP inspection + encoding + trial parsing + Pygments |
| YAML Front Matter | Missing or duplicated | Safe round-trip YAML with provenance tracking; never fabricates missing fields |
| Embedded Content | Left as raw prose | Detects embedded JSON, YAML, XML, SQL, Python, config, and tables |
| Complex Tables | Flattened / broken | Semantic HTML `<table>` fallback when merged/multiline cells cannot fit pipe tables |
| Quality Verification | None | 10 deterministic weighted checks producing a repeatable score out of 100 |
| Privacy | Often cloud-only | 100% local-first, no accounts, optional consent-gated AI only |

---

## 📄 Supported Formats

| Category | Formats | Engine |
| --- | --- | --- |
| **Documents** | `PDF`, `DOCX`, `TXT`, `Markdown` | PyMuPDF, `python-docx`, `markdown-it-py` |
| **Spreadsheets** | `XLSX`, `XLS`, `CSV`, `TSV` | `pandas`, `openpyxl` |
| **Presentations** | `PPTX` (incl. speaker notes) | `python-pptx` |
| **Structured Data** | `JSON`, `YAML`, `XML`, `TOML` | stdlib `json`/`tomllib`, PyYAML (`safe_load`), `defusedxml` |
| **Web Content** | `HTML` (+ SSRF-safe URL helper) | BeautifulSoup4, `httpx` |
| **Source Code** | Python, SQL, JS, TS, Java, CSS, Go, Rust, etc. | Pygments |
| **Images (Optional)** | `PNG`, `JPG`, `JPEG` | Tesseract OCR (graceful fallback when absent) |

> **Plugin Architecture:** Add new formats by implementing `BaseExtractor` and registering it with `ExtractorRegistry` — zero changes to the core pipeline.

---

## 🚀 Key Features

- **No Sign-In / No Sign-Up:** Open the workspace, drop a file, and download clean `.md` immediately.
- **8 Output Profiles:** Standard CommonMark, GitHub Flavored Markdown (GFM), Obsidian Markdown, AI & RAG-Ready, Technical, Research, Business, and Custom templates.
- **3 Conversion Modes:** `preserve` (default), `smart` (heading normalization & embedded code fencing), and opt-in `ai_enhanced`.
- **11 Document Categories:** Automatic rule-based classification (`business_report`, `research_paper`, `technical_documentation`, `project_documentation`, `resume`, `financial_report`, `meeting_notes`, `educational_material`, `configuration_file`, `dataset`, `general_document`).
- **Interactive Web UI (Zero Build Step):** Served directly by FastAPI — no Node.js required. Includes dark/light themes, one-click sample loader, auto-reconvert, XSS-safe GFM preview, batch queue, and ZIP export.
- **Optional AI Layer:** Lightweight `httpx` adapters for **Ollama** (local), **Google Gemini**, and **OpenAI** — strictly disabled by default and protected with prompt-injection delimiters.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    A["Input File"] --> B["Security Gate"]
    B --> C["Multi-Signal Detector"]
    C --> D["Plugin Extractor Registry"]
    D --> E["Classifier & Embedded Detector"]
    E --> F["Intermediate Document Model"]
    F --> G["Metadata & Safe YAML"]
    G --> H["Smart Formatter & Profiles"]
    H --> I["10-Check Quality Validator"]
    I --> J["Web UI / REST API / Export"]
```

For deep-dive package layout and plugin examples, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## ⚡ Quick Start

### Windows (PowerShell)

```powershell
git clone https://github.com/SynaHex/markstruct-ai.git
cd markstruct-ai

py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[api,dev]"

# Launch Web UI + REST API (http://127.0.0.1:8000)
.\.venv\Scripts\uvicorn.exe markstruct.api.app:app --app-dir src --host 127.0.0.1 --port 8000
```

### macOS / Linux

```bash
git clone https://github.com/SynaHex/markstruct-ai.git
cd markstruct-ai

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[api,dev]"

uvicorn markstruct.api.app:app --app-dir src --host 127.0.0.1 --port 8000
```

- **Web Workspace:** `http://127.0.0.1:8000`
- **Interactive OpenAPI Docs:** `http://127.0.0.1:8000/docs`

### CLI Usage

```bash
markstruct convert samples/sample_report.md -o out.md --mode smart
markstruct detect samples/sample_payload.json
markstruct formats
```

---

## 🔌 REST API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health, version, supported formats |
| `GET` | `/formats` | Registered input format IDs |
| `GET` | `/profiles` | All 8 Markdown output profiles |
| `GET` | `/samples` | Bundled read-only sample documents |
| `POST` | `/detect` | Multi-signal format detection |
| `POST` | `/convert` | Single-file conversion + YAML + validation report |
| `POST` | `/convert/batch` | Multi-file JSON batch conversion |
| `POST` | `/convert/zip` | Multi-file conversion streamed as `.zip` |

See [docs/API.md](docs/API.md) for `curl` examples and error codes.

---

## 🔒 Security & Privacy

- **Local-first by default:** Zero outbound requests and zero AI calls unless explicitly enabled.
- **Safe parsing:** `yaml.safe_load`/`safe_dump` and `defusedxml` (mitigates unsafe YAML tags and XML entity bombs).
- **Upload defenses:** Configurable file size limits, ZIP decompression-ratio (zip-bomb) checks, and strict path-traversal sanitization.
- **Network defenses:** IPv4/IPv6/scheme SSRF validator for optional URL fetching.
- **Prompt-injection isolation:** Untrusted document text is wrapped inside `<untrusted_document_content>` delimiters with strict JSON output parsing and mandatory user consent before calling external AI providers.
- **XSS-safe preview:** Live Markdown preview HTML-escapes content and allows only `http://`/`https://` links.

---

## ☁️ Deployment

- **Render (Recommended, Free Tier):** Includes [render.yaml](render.yaml) — connect this repo on [render.com](https://render.com) → **New + → Blueprint**.
- **Docker:** `docker compose up --build` (serves Web UI & API on port `8000`).
- **Cloudflare Tunnel:** See [docs/CLOUDFLARE_DEPLOY.md](docs/CLOUDFLARE_DEPLOY.md).

---

## 🧪 Verification & Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

Latest verified run: **`29 passed, 1 warning`** across Phases 02–10 (architecture, detection, extraction, classification, YAML/formatting, validation, API/Web UI, AI guardrails, security/performance, and CLI). The single warning is an upstream Starlette `TestClient` notice regarding `httpx` vs `httpx2`.

---

## 📚 Documentation

- [Architecture Guide](docs/ARCHITECTURE.md)
- [REST API Reference](docs/API.md)
- [Installation, User & Troubleshooting Guide](docs/INSTALLATION_AND_USER_GUIDE.md)
- [Cloudflare Tunnel & Proxy Guide](docs/CLOUDFLARE_DEPLOY.md)

---

## ⚖️ License

- Project metadata specifies the **MIT** license.
- **Dependency Note:** `PyMuPDF` (`pymupdf`) is licensed under **AGPL-3.0** unless commercially licensed. Evaluate permissive alternatives (`pypdf` / `pdfplumber`) if your distribution requires permissive-only dependencies.
