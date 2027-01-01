"""FastAPI REST backend for MarkStruct AI."""

from __future__ import annotations

import json
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from markstruct import __version__
from markstruct.api.schemas import (
    BatchConvertResponse,
    ConvertResponse,
    HealthResponse,
    ProfileSummary,
)
from markstruct.core.config import AppSettings
from markstruct.core.exceptions import (
    AIConsentError,
    ExtractionError,
    FileSizeLimitError,
    MarkStructError,
    MetadataError,
    SecurityError,
    UnsupportedFormatError,
)
from markstruct.core.models import ConversionMode, ConversionOptions, OutputProfile
from markstruct.core.registry import ProfileRegistry
from markstruct.core.security import sanitize_filename
from markstruct.factory import create_default_pipeline


def _unique_arcname(name: str, used: set[str]) -> str:
    if name not in used:
        used.add(name)
        return name
    stem = Path(name).stem
    suffix = Path(name).suffix
    idx = 1
    while True:
        cand = f"{stem}_{idx}{suffix}"
        if cand not in used:
            used.add(cand)
            return cand
        idx += 1


def _parse_custom_metadata(raw: str | None) -> dict[str, Any]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=400, detail="custom_metadata must be a JSON object.")
        return parsed
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid custom_metadata JSON: {exc}") from exc


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or AppSettings.from_env()
    pipeline = create_default_pipeline(settings=cfg)
    profile_registry = ProfileRegistry()

    app = FastAPI(
        title="MarkStruct AI API",
        version=__version__,
        description="Intelligent, local-first Markdown conversion engine with YAML front matter and quality validation.",
    )

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

        @app.get("/", include_in_schema=False)
        def serve_ui() -> FileResponse:
            return FileResponse(str(static_dir / "index.html"))

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=__version__,
            ai_enabled_by_default=False,
            supported_formats=pipeline.extractor_registry.list_supported_formats(),
        )

    @app.get("/formats", response_model=list[str])
    def list_formats() -> list[str]:
        return pipeline.extractor_registry.list_supported_formats()

    repo_samples = Path(__file__).resolve().parents[3] / "samples"
    cwd_samples = Path.cwd() / "samples"
    samples_dir = repo_samples if repo_samples.is_dir() else cwd_samples

    @app.get("/samples", response_model=list[str])
    def list_samples() -> list[str]:
        if not samples_dir.is_dir():
            return []
        return sorted(p.name for p in samples_dir.iterdir() if p.is_file())

    @app.get("/samples/{sample_name}")
    def get_sample(sample_name: str) -> FileResponse:
        safe = sanitize_filename(sample_name)
        target = (samples_dir / safe).resolve()
        if not samples_dir.is_dir() or target.parent != samples_dir.resolve() or not target.is_file():
            raise HTTPException(status_code=404, detail="Sample file not found.")
        return FileResponse(str(target), filename=safe)

    @app.get("/profiles", response_model=list[ProfileSummary])
    def list_profiles() -> list[ProfileSummary]:
        return [
            ProfileSummary(
                profile_id=p.profile_id.value,
                name=p.name,
                description=p.description,
                include_front_matter=p.include_front_matter,
                use_wikilinks=p.use_wikilinks,
                allow_html_tables=p.allow_html_tables,
                include_toc=p.include_toc,
            )
            for p in profile_registry.list_profiles()
        ]

    @app.post("/detect")
    async def detect_format(
        file: UploadFile = File(...),
        format_override: str | None = Form(default=None),
    ) -> dict[str, Any]:
        content = await file.read()
        try:
            safe_name = sanitize_filename(file.filename or "document")
            if len(content) > cfg.max_file_size_bytes:
                raise FileSizeLimitError(f"File exceeds {cfg.max_file_size_mb} MB limit.")
            result = pipeline.detector.detect(
                filename=safe_name,
                content=content,
                format_override=format_override or None,
            )
            return result.model_dump()
        except FileSizeLimitError as exc:
            raise HTTPException(status_code=413, detail=exc.message) from exc
        except SecurityError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc

    @app.post("/convert", response_model=ConvertResponse)
    async def convert_file(
        file: UploadFile = File(...),
        mode: ConversionMode = Form(default=ConversionMode.PRESERVE),
        profile: OutputProfile = Form(default=OutputProfile.GFM),
        format_override: str | None = Form(default=None),
        include_front_matter: bool = Form(default=True),
        custom_metadata: str | None = Form(default=None),
        custom_template: str | None = Form(default=None),
    ) -> ConvertResponse:
        content = await file.read()
        extra_meta = _parse_custom_metadata(custom_metadata)
        opts = ConversionOptions(
            mode=mode,
            profile=profile,
            format_override=format_override or None,
            include_front_matter=include_front_matter,
            custom_metadata=extra_meta,
            custom_template=custom_template or None,
        )
        try:
            res = pipeline.convert(
                filename=file.filename or "document",
                content=content,
                options=opts,
            )
        except FileSizeLimitError as exc:
            raise HTTPException(status_code=413, detail=exc.message) from exc
        except (AIConsentError, SecurityError) as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        except UnsupportedFormatError as exc:
            raise HTTPException(status_code=415, detail=exc.message) from exc
        except (ExtractionError, MetadataError) as exc:
            raise HTTPException(status_code=422, detail=exc.message) from exc
        except MarkStructError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc

        out_name = f"{Path(res.document.source_filename).stem}.md"
        return ConvertResponse(
            filename=res.document.source_filename,
            output_filename=out_name,
            markdown=res.markdown,
            yaml_front_matter=res.yaml_front_matter,
            body_markdown=res.body_markdown,
            detection=res.document.detection,
            classification=res.document.classification,
            metadata=res.document.metadata.to_front_matter_dict(),
            metadata_provenance={
                k: v.value for k, v in res.document.metadata.provenance.items()
            },
            embedded_blocks=res.document.embedded_blocks,
            report=res.report,
        )

    @app.post("/convert/batch", response_model=BatchConvertResponse)
    async def convert_batch(
        files: list[UploadFile] = File(...),
        mode: ConversionMode = Form(default=ConversionMode.PRESERVE),
        profile: OutputProfile = Form(default=OutputProfile.GFM),
        include_front_matter: bool = Form(default=True),
    ) -> BatchConvertResponse:
        if len(files) > cfg.max_batch_files:
            raise HTTPException(
                status_code=400,
                detail=f"Batch exceeds maximum allowed {cfg.max_batch_files} files.",
            )
        results: list[ConvertResponse] = []
        errors: list[dict[str, str]] = []
        opts = ConversionOptions(
            mode=mode,
            profile=profile,
            include_front_matter=include_front_matter,
        )
        for uf in files:
            raw_name = uf.filename or "document"
            try:
                content = await uf.read()
                res = pipeline.convert(filename=raw_name, content=content, options=opts)
                out_name = f"{Path(res.document.source_filename).stem}.md"
                results.append(
                    ConvertResponse(
                        filename=res.document.source_filename,
                        output_filename=out_name,
                        markdown=res.markdown,
                        yaml_front_matter=res.yaml_front_matter,
                        body_markdown=res.body_markdown,
                        detection=res.document.detection,
                        classification=res.document.classification,
                        metadata=res.document.metadata.to_front_matter_dict(),
                        metadata_provenance={
                            k: v.value for k, v in res.document.metadata.provenance.items()
                        },
                        embedded_blocks=res.document.embedded_blocks,
                        report=res.report,
                    )
                )
            except MarkStructError as exc:
                errors.append({"filename": raw_name, "error": exc.message, "code": exc.code})
            except Exception as exc:
                errors.append({"filename": raw_name, "error": str(exc), "code": "unexpected_error"})

        return BatchConvertResponse(
            total=len(files),
            succeeded=len(results),
            failed=len(errors),
            results=results,
            errors=errors,
        )

    @app.post("/convert/zip")
    async def convert_zip(
        files: list[UploadFile] = File(...),
        mode: ConversionMode = Form(default=ConversionMode.PRESERVE),
        profile: OutputProfile = Form(default=OutputProfile.GFM),
        include_front_matter: bool = Form(default=True),
    ) -> StreamingResponse:
        if len(files) > cfg.max_batch_files:
            raise HTTPException(
                status_code=400,
                detail=f"Batch exceeds maximum allowed {cfg.max_batch_files} files.",
            )
        opts = ConversionOptions(
            mode=mode,
            profile=profile,
            include_front_matter=include_front_matter,
        )
        zip_buf = BytesIO()
        used_names: set[str] = set()
        manifest: list[dict[str, Any]] = []

        with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for uf in files:
                raw_name = uf.filename or "document"
                try:
                    content = await uf.read()
                    res = pipeline.convert(filename=raw_name, content=content, options=opts)
                    out_name = _unique_arcname(
                        f"{Path(res.document.source_filename).stem}.md",
                        used_names,
                    )
                    zf.writestr(out_name, res.markdown.encode("utf-8"))
                    manifest.append(
                        {
                            "source_filename": res.document.source_filename,
                            "output_filename": out_name,
                            "status": res.report.status.value,
                            "quality_score": res.report.quality_score,
                            "detected_type": res.report.detected_type,
                        }
                    )
                except MarkStructError as exc:
                    manifest.append(
                        {
                            "source_filename": raw_name,
                            "status": "failed",
                            "error": exc.message,
                        }
                    )
            zf.writestr("conversion_report.json", json.dumps(manifest, indent=2))

        zip_buf.seek(0)
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="markstruct_export.zip"'},
        )

    return app


app = create_app()
