"""Unit tests for the markstruct CLI."""

from __future__ import annotations

import json
from pathlib import Path

from markstruct.cli import main

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_cli_formats_detect_and_convert(tmp_path: Path, capsys) -> None:
    assert main(["formats"]) == 0
    out_formats = capsys.readouterr().out
    assert "pdf" in out_formats
    assert "docx" in out_formats

    sample = SAMPLES_DIR / "sample_data.csv"
    assert main(["detect", str(sample)]) == 0
    det = json.loads(capsys.readouterr().out)
    assert det["detected_format"] == "csv"

    dest = tmp_path / "out.md"
    assert main(["convert", str(sample), "-o", str(dest), "--mode", "smart"]) == 0
    assert dest.is_file()
    content = dest.read_text(encoding="utf-8")
    assert content.startswith("---")
    assert "North" in content
