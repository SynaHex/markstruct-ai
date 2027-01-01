"""Streamlit user interface for MarkStruct AI — Intelligent Markdown Conversion Engine."""

from __future__ import annotations

import json
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

# Ensure src/ is importable even if launched without editable install
_SRC_DIR = str(Path(__file__).resolve().parents[2])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import streamlit as st
import yaml

from markstruct import __version__
from markstruct.core.exceptions import MarkStructError
from markstruct.core.models import (
    CheckStatus,
    ConversionMode,
    ConversionOptions,
    ConversionResult,
    OutputProfile,
)
from markstruct.core.registry import ProfileRegistry
from markstruct.factory import create_default_pipeline


@st.cache_resource
def get_pipeline():
    return create_default_pipeline()


@st.cache_resource
def get_profile_registry():
    return ProfileRegistry()


def _apply_minimal_theme(dark_mode: bool) -> None:
    if dark_mode:
        bg = "#0f1117"
        surface = "#161a23"
        border = "#2a3140"
        text = "#e6edf3"
        muted = "#94a3b8"
    else:
        bg = "#ffffff"
        surface = "#f8fafc"
        border = "#e2e8f0"
        text = "#0f172a"
        muted = "#475569"

    st.markdown(
        f"""
        <style>
        .stApp {{
            background-color: {bg};
            color: {text};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {surface};
            border-right: 1px solid {border};
        }}
        .ms-muted {{
            color: {muted};
            font-size: 0.9rem;
        }}
        .ms-card {{
            border: 1px solid {border};
            background-color: {surface};
            border-radius: 6px;
            padding: 0.75rem 1rem;
            margin-bottom: 0.75rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _build_zip_bytes(results: list[tuple[str, str, dict[str, Any]]]) -> bytes:
    buf = BytesIO()
    used: set[str] = set()
    manifest: list[dict[str, Any]] = []
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, markdown, meta in results:
            stem = Path(filename).stem
            out_name = f"{stem}.md"
            idx = 1
            while out_name in used:
                out_name = f"{stem}_{idx}.md"
                idx += 1
            used.add(out_name)
            zf.writestr(out_name, markdown.encode("utf-8"))
            manifest.append({"source": filename, "output": out_name, **meta})
        zf.writestr("conversion_report.json", json.dumps(manifest, indent=2))
    return buf.getvalue()


def _render_validation_report(res: ConversionResult) -> None:
    report = res.report
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Quality Score", f"{report.quality_score:.1f} / 100")
    c2.metric("Status", report.status.value.replace("_", " ").title())
    c3.metric("Detected Type", (report.detected_type or "general").replace("_", " ").title())
    c4.metric("Time", f"{report.processing_time_ms:.1f} ms")

    st.caption(
        f"Source: {report.source_size_bytes:,} bytes | Output: {report.output_size_bytes:,} bytes | "
        f"Format: `{res.document.detection.detected_format}` "
        f"({res.document.detection.confidence:.0%} confidence)"
    )

    if res.document.detection.extension_mismatch:
        st.warning("Extension mismatch detected — classification used file signature/content analysis.")

    if report.corrections_applied:
        with st.expander(f"Formatting Corrections Applied ({len(report.corrections_applied)})"):
            for item in report.corrections_applied:
                st.write(f"- {item}")

    if report.warnings:
        with st.expander(f"Warnings ({len(report.warnings)})"):
            for w in report.warnings:
                st.warning(w)

    if report.unsupported_elements:
        st.info("Unsupported elements: " + ", ".join(report.unsupported_elements))

    rows = []
    for chk in report.checks:
        icon = {
            CheckStatus.PASS: "PASS",
            CheckStatus.WARN: "WARN",
            CheckStatus.FAIL: "FAIL",
            CheckStatus.SKIP: "SKIP",
        }[chk.status]
        rows.append(
            {
                "Check": chk.name,
                "Status": icon,
                "Score": f"{chk.score:.1f}/{chk.max_score:.0f}",
                "Weight": chk.weight,
                "Details": chk.message,
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title="MarkStruct AI — Markdown Conversion Engine",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    if "history" not in st.session_state:
        st.session_state["history"] = []
    if "converted" not in st.session_state:
        st.session_state["converted"] = {}

    pipeline = get_pipeline()
    profiles = get_profile_registry().list_profiles()

    with st.sidebar:
        st.title("MarkStruct AI")
        st.markdown(f"<span class='ms-muted'>v{__version__} · Local-First Engine</span>", unsafe_allow_html=True)
        st.divider()

        dark_mode = st.toggle("Dark mode", value=False)
        _apply_minimal_theme(dark_mode)

        profile_options = {p.profile_id: p.name for p in profiles}
        selected_profile = st.selectbox(
            "Output profile",
            options=list(profile_options.keys()),
            index=1,  # GFM default
            format_func=lambda pid: profile_options[pid],
        )

        selected_mode = st.radio(
            "Conversion mode",
            options=[ConversionMode.PRESERVE, ConversionMode.SMART, ConversionMode.AI_ENHANCED],
            index=0,  # Preserve default
            format_func=lambda m: {
                ConversionMode.PRESERVE: "Preserve (default)",
                ConversionMode.SMART: "Smart (normalize & fence)",
                ConversionMode.AI_ENHANCED: "AI-enhanced (opt-in)",
            }[m],
        )

        include_fm = st.checkbox("Include YAML front matter", value=True)
        supported_fmts = pipeline.extractor_registry.list_supported_formats()
        format_override = st.selectbox(
            "Manual format override",
            options=["auto", *supported_fmts],
            index=0,
        )

        custom_template = ""
        if selected_profile == OutputProfile.CUSTOM:
            custom_template = st.text_area(
                "Custom template",
                value="{{front_matter}}\n\n# {{title}}\n\n{{toc}}\n\n{{body}}",
                height=120,
            )

        enable_ai = st.toggle("Enable optional AI layer", value=False)
        ai_consent = False
        if enable_ai:
            ai_consent = st.checkbox(
                "I consent to sending extracted text to the configured AI provider",
                value=False,
            )
            st.caption("Phase 08 will connect Ollama / Gemini / OpenAI adapters. Core conversion works offline.")

        st.divider()
        st.caption(f"Supported formats: {', '.join(supported_fmts)}")

    st.header("Intelligent Markdown Conversion Engine")
    st.markdown(
        "<p class='ms-muted'>Convert documents, spreadsheets, slides, structured data, web HTML, and source code "
        "into validated Markdown with YAML front matter. Processing stays local by default.</p>",
        unsafe_allow_html=True,
    )

    uploaded_files = st.file_uploader(
        "Upload one or more files",
        accept_multiple_files=True,
        help="Drag and drop files here. Original files are never modified.",
    )

    if not uploaded_files:
        st.info("Upload one or more files to begin detection, conversion, and quality validation.")
        if st.session_state["history"]:
            with st.expander(f"Recent conversion history ({len(st.session_state['history'])})"):
                st.dataframe(st.session_state["history"], use_container_width=True, hide_index=True)
        return

    convert_clicked = st.button("Convert uploaded files", type="primary")
    if convert_clicked:
        st.session_state["converted"] = {}
        opts = ConversionOptions(
            mode=selected_mode,
            profile=selected_profile,
            format_override=None if format_override == "auto" else format_override,
            include_front_matter=include_fm,
            custom_template=custom_template or None,
            enable_ai=enable_ai,
            ai_consent_granted=ai_consent,
        )
        for uf in uploaded_files:
            raw_bytes = uf.getvalue()
            try:
                res = pipeline.convert(filename=uf.name, content=raw_bytes, options=opts)
                st.session_state["converted"][uf.name] = res
                st.session_state["history"].append(
                    {
                        "File": uf.name,
                        "Format": res.document.detection.detected_format,
                        "Category": res.report.detected_type,
                        "Score": res.report.quality_score,
                        "Status": res.report.status.value,
                    }
                )
            except MarkStructError as exc:
                st.error(f"**{uf.name}**: {exc.message}")
            except Exception as exc:
                st.error(f"**{uf.name}**: Unexpected error: {exc}")

    converted: dict[str, ConversionResult] = st.session_state.get("converted", {})
    if not converted:
        return

    active_name = st.selectbox("Inspect file", options=list(converted.keys()))
    res = converted[active_name]
    out_file = f"{Path(active_name).stem}.md"
    current_md = st.session_state.get(f"md_edit_{active_name}", res.markdown)

    # Prominent download action bar right above the tabs
    st.success(
        f"Converted **{active_name}** -> `{out_file}` | "
        f"Quality Score: **{res.report.quality_score:.1f}/100**"
    )
    dl_col1, dl_col2, dl_col3 = st.columns(3)
    with dl_col1:
        st.download_button(
            label=f"Download {out_file}",
            data=current_md.encode("utf-8"),
            file_name=out_file,
            mime="text/markdown",
            type="primary",
            use_container_width=True,
            key=f"dl_md_top_{active_name}",
        )
    with dl_col2:
        st.download_button(
            label="Download Validation Report (.json)",
            data=res.report.model_dump_json(indent=2).encode("utf-8"),
            file_name=f"{Path(active_name).stem}_report.json",
            mime="application/json",
            use_container_width=True,
            key=f"dl_report_{active_name}",
        )
    with dl_col3:
        zip_items = [
            (
                name,
                st.session_state.get(f"md_edit_{name}", item.markdown),
                {
                    "status": item.report.status.value,
                    "quality_score": item.report.quality_score,
                    "detected_type": item.report.detected_type,
                },
            )
            for name, item in converted.items()
        ]
        st.download_button(
            label=f"Download ZIP ({len(converted)} file{'s' if len(converted) != 1 else ''})",
            data=_build_zip_bytes(zip_items),
            file_name="markstruct_export.zip",
            mime="application/zip",
            use_container_width=True,
            key="dl_zip_top",
        )

    tabs = st.tabs(["Markdown & Live Preview", "YAML Metadata Editor", "Validation Report", "Source Preview"])

    with tabs[0]:
        col_left, col_right = st.columns(2)
        with col_left:
            st.subheader("Markdown Editor")
            edited_md = st.text_area(
                "Markdown source",
                value=res.markdown,
                height=460,
                label_visibility="collapsed",
                key=f"md_edit_{active_name}",
            )
            with st.expander("Quick Copy Markdown (click copy icon top-right)"):
                st.code(edited_md, language="markdown")
        with col_right:
            st.subheader("Live Preview")
            # Safe preview: never pass unsafe_allow_html=True for untrusted content
            preview_body = edited_md
            if edited_md.startswith("---\n"):
                parts = edited_md.split("\n---\n", 1)
                if len(parts) == 2:
                    preview_body = parts[1]
            st.markdown(preview_body, unsafe_allow_html=False)

    with tabs[1]:
        st.subheader("YAML Front Matter")
        edited_yaml = st.text_area(
            "YAML metadata",
            value=res.yaml_front_matter or "---\n\n---",
            height=220,
            key=f"yaml_edit_{active_name}",
        )
        try:
            inner = edited_yaml.strip().removeprefix("---").removesuffix("---").strip()
            parsed = yaml.safe_load(inner) if inner else {}
            if isinstance(parsed, dict):
                st.success("Valid YAML front matter.")
                st.json(parsed)
            else:
                st.error("YAML front matter must be a key-value mapping.")
        except yaml.YAMLError as exc:
            st.error(f"YAML syntax error: {exc}")

        if res.document.metadata.provenance:
            st.caption("Field provenance:")
            st.json({k: v.value for k, v in res.document.metadata.provenance.items()})

    with tabs[2]:
        _render_validation_report(res)

    with tabs[3]:
        st.subheader("Detected Source Info")
        st.json(res.document.detection.model_dump())
        if res.document.embedded_blocks:
            st.subheader("Embedded Structured Content Detected")
            st.json([b.model_dump() for b in res.document.embedded_blocks])
        if res.document.source_text_snapshot:
            st.subheader("Extracted Source Text Snapshot")
            st.text(res.document.source_text_snapshot[:4000])


if __name__ == "__main__":
    main()
