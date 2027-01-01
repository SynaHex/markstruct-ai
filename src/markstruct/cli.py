"""Command-line interface for MarkStruct AI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from markstruct import __version__
from markstruct.core.exceptions import MarkStructError
from markstruct.core.models import ConversionMode, ConversionOptions, OutputProfile
from markstruct.factory import create_default_pipeline


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="markstruct",
        description="Convert documents into clean, validated Markdown with YAML front matter.",
    )
    parser.add_argument("--version", action="version", version=f"markstruct {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    convert_cmd = sub.add_parser("convert", help="Convert a file to Markdown.")
    convert_cmd.add_argument("input", type=Path, help="Path to the input file.")
    convert_cmd.add_argument("-o", "--output", type=Path, default=None, help="Output .md file path (defaults to stdout).")
    convert_cmd.add_argument(
        "--mode",
        choices=[m.value for m in ConversionMode if m != ConversionMode.AI_ENHANCED],
        default=ConversionMode.PRESERVE.value,
        help="Conversion mode (default: preserve).",
    )
    convert_cmd.add_argument(
        "--profile",
        choices=[p.value for p in OutputProfile],
        default=OutputProfile.GFM.value,
        help="Markdown output profile (default: gfm).",
    )
    convert_cmd.add_argument("--format", dest="format_override", default=None, help="Manual format override.")
    convert_cmd.add_argument("--no-front-matter", action="store_true", help="Omit YAML front matter.")
    convert_cmd.add_argument("--report", action="store_true", help="Print validation report JSON to stderr.")

    detect_cmd = sub.add_parser("detect", help="Detect a file's format using multi-signal analysis.")
    detect_cmd.add_argument("input", type=Path, help="Path to the input file.")

    sub.add_parser("formats", help="List all supported input formats.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    pipeline = create_default_pipeline()

    if args.command == "formats":
        for fmt in pipeline.extractor_registry.list_supported_formats():
            print(fmt)
        return 0

    input_path: Path = args.input
    if not input_path.is_file():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        return 1

    raw = input_path.read_bytes()

    if args.command == "detect":
        result = pipeline.detector.detect(filename=input_path.name, content=raw)
        print(json.dumps(result.model_dump(), indent=2))
        return 0

    if args.command == "convert":
        opts = ConversionOptions(
            mode=ConversionMode(args.mode),
            profile=OutputProfile(args.profile),
            format_override=args.format_override,
            include_front_matter=not args.no_front_matter,
        )
        try:
            res = pipeline.convert(filename=input_path.name, content=raw, options=opts)
        except MarkStructError as exc:
            print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
            return 2

        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(res.markdown, encoding="utf-8")
            print(
                f"Converted {input_path.name} -> {args.output} "
                f"(score: {res.report.quality_score:.1f}/100, status: {res.report.status.value})",
                file=sys.stderr,
            )
        else:
            sys.stdout.write(res.markdown)

        if args.report:
            print(res.report.model_dump_json(indent=2), file=sys.stderr)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
