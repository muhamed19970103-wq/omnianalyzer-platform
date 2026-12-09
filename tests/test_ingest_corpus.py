"""Ingestion tests over the generated hostile corpus."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_builder import MARKER, PASSWORD, build_corpus, corpus_hashes
from omni.core.exceptions import OmniError
from omni.ingest import IngestOptions, ingest
from omni.ingest.models import ColumnKind, SourceFormat
from omni.ingest.protected import ProtectionError
from omni.ingest.sniff import SniffError


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    return build_corpus(tmp_path_factory.mktemp("corpus"))


def test_source_hashes_are_unchanged_by_ingestion(corpus: dict[str, Path]) -> None:
    before = corpus_hashes(corpus)
    for name, path in corpus.items():
        options = IngestOptions(password=PASSWORD) if name == "locked" else None
        try:
            ingest(path, options)
        except OmniError:
            pass
    after = corpus_hashes(corpus)
    assert before == after, "ingestion must never modify the source file"


def test_clean_workbook_types_and_values(corpus: dict[str, Path]) -> None:
    result = ingest(corpus["clean"])
    assert result.report.source_format is SourceFormat.XLSX
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.rows == 3
    kinds = {profile.name: profile.kind for profile in table.profiles}
    assert kinds["region"] is ColumnKind.TEXT
    assert kinds["qty"] is ColumnKind.INTEGER
    assert kinds["price"] is ColumnKind.DECIMAL
    assert table.table.column("qty").to_pylist() == [3, 2, 4]
    assert table.table.column("price").to_pylist()[0] == Decimal("12.500000")
    ref = table.cell_ref(0, 0)
    assert ref.sheet == "Sales"
    assert (ref.row, ref.column) == (1, 0)


def test_messy_workbook_reports_hidden_content_and_two_tables(corpus: dict[str, Path]) -> None:
    result = ingest(corpus["messy"])
    report = result.report
    assert len(result.tables) == 2
    assert "بيانات قديمة" in report.hidden.hidden_sheets
    assert "سري" in report.hidden.very_hidden_sheets
    assert report.hidden.hidden_rows >= 1
    assert report.hidden.hidden_columns >= 1
    assert report.external_links and "prices-2026.xlsx" in report.external_links[0]
    assert report.hidden.defined_names
    suspects = {(ref.sheet, ref.row, ref.column) for ref in report.hardcoded_suspects}
    assert ("تقرير", 5, 3) in suspects, (
        "the hardcoded number inside the formula column must be flagged"
    )
    first = result.tables[0]
    assert first.table.column("المنطقة").to_pylist()[:2] == ["الجيزة", "القاهرة"]


def test_macros_are_reported_hashed_and_never_executed(
    corpus: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("ingestion must never start a subprocess")

    monkeypatch.setattr(subprocess, "run", explode)
    monkeypatch.setattr(subprocess, "Popen", explode)
    result = ingest(corpus["macro"])
    report = result.report
    assert report.source_format is SourceFormat.XLSM
    assert report.macros.present is True
    assert report.macros.executed is False
    payload = MARKER.encode() + b"\x00" * 64
    assert report.macros.payload_sha256 == (hashlib.sha256(payload).hexdigest(),)
    assert any(issue["code"] == "OMNI-ING-102" for issue in report.issues)


def test_protected_workbook_requires_a_password_then_opens(corpus: dict[str, Path]) -> None:
    with pytest.raises(ProtectionError) as refused:
        ingest(corpus["locked"])
    assert refused.value.code == "OMNI-ING-034"
    workdir = corpus["locked"].parent / "unlock-work"
    result = ingest(corpus["locked"], IngestOptions(password=PASSWORD, workdir=workdir))
    assert result.report.protection.encrypted is True
    assert result.report.protection.unlocked is True
    assert result.tables[0].rows == 3
    leftovers = [path for path in workdir.rglob("*") if path.is_file()] if workdir.exists() else []
    assert leftovers == [], "the decrypted temporary copy must be deleted"


def test_wrong_password_is_refused(corpus: dict[str, Path]) -> None:
    with pytest.raises(ProtectionError) as refused:
        ingest(corpus["locked"], IngestOptions(password="wrong-password"))
    assert refused.value.code == "OMNI-ING-033"


def test_corrupt_file_fails_cleanly(corpus: dict[str, Path]) -> None:
    with pytest.raises((SniffError, OmniError)) as raised:
        ingest(corpus["corrupt"])
    assert raised.value.code in {"OMNI-ING-022", "OMNI-ING-041", "OMNI-ING-021"}


def test_encodings_are_detected(corpus: dict[str, Path]) -> None:
    legacy = ingest(corpus["arabic_cp1256"])
    assert legacy.report.encoding == "cp1256"
    assert legacy.tables[0].table.column("المنطقة").to_pylist() == ["الجيزة", "القاهرة"]
    bom = ingest(corpus["arabic_utf8_bom"])
    assert bom.report.encoding == "utf-8-sig"
    assert bom.tables[0].table.column("المنطقة").to_pylist() == ["الجيزة", "القاهرة"]


def test_european_numbers_are_parsed_with_the_right_locale(corpus: dict[str, Path]) -> None:
    result = ingest(corpus["euro"])
    price = result.tables[0].table.column("price").to_pylist()
    assert price[0] == Decimal("1234.560000")
    assert price[1] == Decimal("7.250000")


def test_legacy_and_ods_containers(corpus: dict[str, Path]) -> None:
    for name, expected in (("legacy", SourceFormat.XLS), ("ods", SourceFormat.ODS)):
        if name not in corpus:
            pytest.skip(f"{name} conversion unavailable")
        result = ingest(corpus[name])
        assert result.report.source_format is expected
        assert result.tables[0].rows == 3


def test_recalculated_formulas_agree_with_cached_values(corpus: dict[str, Path]) -> None:
    if "formulas_recalculated" not in corpus:
        pytest.skip("LibreOffice recalculation unavailable")
    result = ingest(corpus["formulas_recalculated"])
    audits = result.report.formulas
    assert len(audits) == 3
    assert all(audit.agrees for audit in audits)
    assert {audit.cached for audit in audits} == {"37.5", "14.5", "14"}


def test_missing_cached_values_are_reported_not_invented(corpus: dict[str, Path]) -> None:
    result = ingest(corpus["formulas"])
    audits = result.report.formulas
    assert audits and not any(audit.agrees for audit in audits)
    assert any(issue["code"] == "OMNI-ING-107" for issue in result.report.issues)


def test_no_header_file_still_produces_a_table(corpus: dict[str, Path]) -> None:
    result = ingest(corpus["no_header"])
    assert result.tables and result.tables[0].rows >= 2
    assert result.tables[0].table.num_columns == 3


def test_side_by_side_tables_are_one_table_for_now(corpus: dict[str, Path]) -> None:
    """Documented limitation: tables separated by columns, not rows, are merged."""
    result = ingest(corpus["side_by_side"])
    assert len(result.tables) == 1
    assert result.tables[0].table.num_columns == 6
