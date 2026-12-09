"""Differential test: our values against LibreOffice's own calculation.

Excel is not installed here, so LibreOffice 7.3.7.2 is the reference. The test
converts the workbook to CSV with the reference engine and compares every
numeric cell with the value the ingestion engine produced from the same file.
"""

from __future__ import annotations

import csv
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_builder import build_corpus
from omni.ingest import ingest

SOFFICE = shutil.which("soffice")


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice is not installed")
def test_values_match_libreoffice(tmp_path: Path) -> None:
    corpus = build_corpus(tmp_path / "corpus")
    workbook = corpus.get("formulas_recalculated", corpus["formulas"])
    outdir = tmp_path / "csv"
    outdir.mkdir()
    completed = subprocess.run(  # noqa: S603 - fixed argv in a test
        [
            SOFFICE or "soffice",
            "--headless",
            "--convert-to",
            "csv",
            "--outdir",
            str(outdir),
            str(workbook),
        ],
        capture_output=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    reference_path = outdir / f"{workbook.stem}.csv"
    assert reference_path.exists()
    with reference_path.open(newline="", encoding="utf-8") as handle:
        reference = list(csv.reader(handle))

    result = ingest(workbook)
    table = result.tables[0].table
    header = reference[0]
    assert header == table.column_names
    mismatches: list[tuple[str, object, object]] = []
    for row_index, row in enumerate(reference[1:], start=1):
        for column_index, cell in enumerate(row):
            try:
                expected = Decimal(cell)
            except Exception:
                expected_value: object = cell
            else:
                expected_value = expected
            actual = table.column(column_index)[row_index - 1].as_py()
            if isinstance(expected_value, Decimal):
                if actual is None or Decimal(str(actual)) != expected_value:
                    mismatches.append(
                        (f"{header[column_index]}[{row_index}]", expected_value, actual)
                    )
            elif str(actual) != str(expected_value):
                mismatches.append((f"{header[column_index]}[{row_index}]", expected_value, actual))
    assert mismatches == [], f"values differ from LibreOffice: {mismatches[:5]}"
