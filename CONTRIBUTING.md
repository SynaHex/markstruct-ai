# Contributing to MarkStruct AI

Thank you for your interest in improving **MarkStruct AI**!

## Development Setup

```bash
git clone https://github.com/SynaHex/markstruct-ai.git
cd markstruct-ai
python3 -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[api,dev]"
pytest tests/ -v
```

## Adding a New Format Extractor (Plugin)

1. Create or extend a module under `src/markstruct/extractors/`.
2. Subclass `BaseExtractor` from `markstruct.core.interfaces` and define `name`, `supported_formats`, and `extract(...)`.
3. Register it in `src/markstruct/extractors/factory.py`.
4. Add unit tests under `tests/` covering real fixture extraction and edge cases.

## Pull Request Checklist

- All existing and new tests pass (`pytest tests/ -v`).
- Type hints are included for new public functions and classes.
- No secrets, `.env` files, or large binary test fixtures are committed.
- Security guidelines are respected (`yaml.safe_load`, `defusedxml`, path-traversal guards).
