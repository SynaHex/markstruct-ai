# MarkStruct AI — REST API Reference

Base URL (local default): `http://127.0.0.1:8000`  
Interactive OpenAPI docs: `/docs`

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Service status, version, AI default flag, supported formats. |
| `GET` | `/formats` | List all registered input format IDs. |
| `GET` | `/profiles` | List all 8 Markdown output profile definitions. |
| `POST` | `/detect` | Multi-signal format detection (`file`, optional `format_override`). |
| `POST` | `/convert` | Convert a single file and return Markdown, YAML, metadata, provenance, and validation report. |
| `POST` | `/convert/batch` | Convert multiple uploaded files in one request. |
| `POST` | `/convert/zip` | Convert multiple files and stream a downloadable `.zip` with `conversion_report.json`. |

## Examples

### Health Check
```bash
curl http://127.0.0.1:8000/health
```

### Convert a Single File
```bash
curl -X POST http://127.0.0.1:8000/convert \
  -F "file=@samples/sample_report.md" \
  -F "mode=smart" \
  -F "profile=gfm" \
  -F 'custom_metadata={"owner":"docs"}'
```

### Batch ZIP Export
```bash
curl -X POST http://127.0.0.1:8000/convert/zip \
  -F "files=@samples/sample_report.md" \
  -F "files=@samples/sample_data.csv" \
  -o markstruct_export.zip
```

## Error Status Codes

- `400`: Security violation (path traversal, missing AI consent) or invalid `custom_metadata` JSON.
- `413`: Upload exceeds `MARKSTRUCT_MAX_FILE_SIZE_MB`.
- `415`: Unsupported format (no registered extractor).
- `422`: Extraction or YAML metadata error.
