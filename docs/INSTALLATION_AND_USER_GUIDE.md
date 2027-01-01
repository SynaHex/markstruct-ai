# Installation, User & Troubleshooting Guide

## Prerequisites

- **Python 3.12+** (verified on Python `3.13.17` on Windows)
- Optional: **Tesseract OCR** binary (only required for image/scanned-PDF OCR)
- Optional: **Ollama** running locally (only required for local AI analysis)

## Installation Options

```powershell
# Core engine + FastAPI + Streamlit + dev tools
pip install -e ".[api,ui,dev]"

# Optional OCR extras (also install system Tesseract binary)
pip install -e ".[ocr]"

# Optional heavy extraction adapters (MarkItDown / Docling)
pip install -e ".[advanced]"

# Optional cloud AI SDKs (REST adapters also work without these)
pip install -e ".[ai]"
```

## Using the Streamlit UI

1. Start the UI: `.\.venv\Scripts\streamlit.exe run src\markstruct\ui\app.py`
2. Choose **Output profile**, **Conversion mode** (`Preserve` default), and optional **Manual format override** in the sidebar.
3. Toggle **Dark mode** if desired.
4. Drag and drop one or more files, then click **Convert uploaded files**.
5. Inspect and edit output across four tabs:
   - **Markdown & Live Preview** — edit Markdown and view safe live preview; download `.md`.
   - **YAML Metadata Editor** — validate edits and view field provenance.
   - **Validation Report** — inspect weighted 0–100 score, warnings, corrections, and per-check details.
   - **Source Preview** — inspect detection candidates, embedded structured blocks, and extracted text snapshot.
6. For multi-file uploads, click **Download all as ZIP** to export `.md` files plus `conversion_report.json`.

## Using Docker

```bash
docker compose up --build
```

- FastAPI backend: `http://localhost:8000`
- Streamlit UI: `http://localhost:8501`

## Troubleshooting

| Issue | Resolution |
| --- | --- |
| `OCR unavailable` warning on PNG/JPG | Install optional extras (`pip install -e ".[ocr]"`) and ensure `tesseract` is on `PATH`. |
| `HTTP 413` on large upload | Increase `MARKSTRUCT_MAX_FILE_SIZE_MB` in `.env` (default `50`). |
| `AIConsentError` | External AI requires explicit opt-in consent (`consent_granted=True` or UI checkbox). |
| `Extension mismatch` warning | Expected when file contents differ from extension (e.g., JSON saved as `.txt`). Use manual override if needed. |
| Scanned PDF returns minimal text | Low-text PDFs emit an OCR warning; run OCR once Tesseract is installed or use the optional Docling adapter. |
