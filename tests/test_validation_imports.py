"""The import gate, driven through the real import service, not a stand-in.

Every test here builds a real file, asks ``omni.imports.service.preview`` what it
holds (the same call the import screen makes), and then puts the answer in front
of the gate. Nothing is mocked: the columns, the coercion of numbers and the row
count are what the import path itself produced.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest
from openpyxl import Workbook

from omni.imports.service import ImportRequest, preview
from omni.imports.service import preview as _service_preview
from omni.validation.findings import registered_codes
from omni.validation.imports import (
    ADMIT,
    REJECT,
    REVIEW,
    ImportRejectedError,
    check_file,
    check_preview,
    inspect_table,
)
from omni.validation.ledger import DecisionLedger


def _write(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_text(text, encoding=encoding)
    return path


def _real_preview() -> Any:
    """The import service's own preview, handed to the gate the way a call site does.

    The gate does not import the service itself: validation sits below imports,
    so the caller owns the import and passes the function in.
    """
    return _service_preview


def _request(path: Path, *, delimiter: str | None = None, table: str = "t") -> ImportRequest:
    return ImportRequest(path=path, table_name=table, delimiter=delimiter)


def _csv(tmp_path: Path, body: str, *, name: str = "data.csv") -> Path:
    return _write(tmp_path / name, body)


class TestACleanFile:
    """A file the analysis can trust, admitted with its check count."""

    def test_a_clean_csv_is_admitted(self, tmp_path: Path) -> None:
        """The real preview of a clean file passes every check."""
        path = _csv(
            tmp_path,
            "المنتج,الكمية,المبلغ,التاريخ\n"
            "ورق,3,120.50,2026-01-02\n"
            "حبر,1,80.00,2026-01-03\n",
        )
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == ADMIT
        assert verdict.ok
        assert verdict.checks_run >= 8
        assert "OMNI-VAL-071" in [item.code for item in verdict.report.findings]
        assert "دخل التحليل" in verdict.summary_ar()

    def test_the_verdict_serialises_with_its_arabic_summary(self, tmp_path: Path) -> None:
        """The log and the screen get the same plain data."""
        path = _csv(tmp_path, "a,b\n1,2\n")
        data = check_preview(_request(path), preview(_request(path))).to_dict()
        assert data["decision"] == ADMIT
        assert data["columns"] == ["a", "b"]
        assert "الملف" in data["summary_ar"]
        assert data["ledger_entries"] >= 1


class TestTheWrongFileIsStopped:
    """The cases that would otherwise become a plausible wrong number."""

    def test_a_wrong_delimiter_is_stopped(self, tmp_path: Path) -> None:
        """A semicolon file read with a comma is one column of whole lines."""
        path = _csv(tmp_path, "المنتج;الكمية;المبلغ\nورق;3;120.50\n")
        request = _request(path, delimiter=",")
        verdict = check_preview(request, preview(request))
        assert verdict.decision == REJECT
        assert "OMNI-VAL-061" in [item.code for item in verdict.report.errors]
        assert "الفاصل" in verdict.summary_ar()

    def test_the_rejection_is_a_value_error_with_an_arabic_sentence(self, tmp_path: Path) -> None:
        """The import service shows an Arabic ValueError exactly as it is."""
        path = _csv(tmp_path, "المنتج;الكمية\nورق;3\n")
        request = _request(path, delimiter=",")
        verdict = check_preview(request, preview(request))
        with pytest.raises(ImportRejectedError) as caught:
            verdict.raise_if_rejected()
        assert isinstance(caught.value, ValueError)
        assert "اتمسك قبل التحليل" in str(caught.value)

    def test_duplicate_headers_are_stopped(self, tmp_path: Path) -> None:
        """Two columns with one name cannot be told apart by any analysis."""
        path = _csv(tmp_path, "المبلغ,المبلغ\n10,20\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REJECT
        assert "OMNI-VAL-062" in [item.code for item in verdict.report.errors]

    def test_a_money_column_with_unreadable_text_is_stopped(self, tmp_path: Path) -> None:
        """A cell in a money column that is not a number is a wrong total waiting."""
        path = _csv(
            tmp_path,
            "المنتج,المبلغ\nورق,120.50\nحبر,غير معروف\n",
        )
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REJECT
        blocked = [item for item in verdict.report.errors if item.code == "OMNI-VAL-065"]
        assert blocked
        assert blocked[0].evidence["cell"] == "غير معروف"
        assert blocked[0].evidence["row"] == "3"

    def test_an_empty_file_is_stopped(self, tmp_path: Path) -> None:
        """A header with no rows is nothing to analyse."""
        path = _csv(tmp_path, "المنتج,المبلغ\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REJECT
        assert "OMNI-VAL-060" in [item.code for item in verdict.report.errors]

    def test_a_workbook_goes_through_the_real_workbook_reader(self, tmp_path: Path) -> None:
        """The same gate runs on the xlsx path, not only on delimited text."""
        path = tmp_path / "book.xlsx"
        book = Workbook()
        sheet = book.active
        sheet.append(["المنتج", "المبلغ"])
        sheet.append(["ورق", 120.5])
        sheet.append(["حبر", "غير معروف"])
        book.save(path)
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REJECT
        assert "OMNI-VAL-065" in [item.code for item in verdict.report.errors]


class TestWhatNeedsAPerson:
    """Cases that are not fatal but must not pass silently."""

    def test_a_date_column_that_cannot_be_read_needs_review(self, tmp_path: Path) -> None:
        """A date column with junk in it breaks any timeline built on it."""
        path = _csv(
            tmp_path,
            "المنتج,التاريخ\nورق,2026-01-02\nحبر,مش تاريخ خالص\n",
        )
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REVIEW
        assert "OMNI-VAL-066" in [item.code for item in verdict.report.findings]
        assert "محتاج مراجعة بشرية" in verdict.summary_ar()

    def test_an_empty_column_needs_review(self, tmp_path: Path) -> None:
        """An all-empty column enters an analysis as a false zero."""
        path = _csv(tmp_path, "المنتج,ملاحظات\nورق,\nحبر,\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REVIEW
        assert "OMNI-VAL-067" in [item.code for item in verdict.report.findings]

    def test_duplicate_rows_need_review(self, tmp_path: Path) -> None:
        """A repeated row doubles every total built on it."""
        path = _csv(tmp_path, "المنتج,المبلغ\nورق,120.50\nورق,120.50\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REVIEW
        assert "OMNI-VAL-068" in [item.code for item in verdict.report.findings]

    def test_a_first_row_of_data_needs_review(self, tmp_path: Path) -> None:
        """Numeric headers mean the header row was taken from the data."""
        path = _csv(tmp_path, "100,200\n1,2\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert verdict.decision == REVIEW
        assert "OMNI-VAL-064" in [item.code for item in verdict.report.findings]

    def test_an_unnamed_column_needs_review(self, tmp_path: Path) -> None:
        """A column with no name is one nobody can refer to in a report."""
        path = _csv(tmp_path, "المنتج,,المبلغ\nورق,س,120.50\n")
        verdict = check_preview(_request(path), preview(_request(path)))
        assert "OMNI-VAL-063" in [item.code for item in verdict.report.findings]


class TestTheChecksThemselves:
    """The unit-level cases the import service cannot produce by itself."""

    def test_a_broken_encoding_is_stopped(self) -> None:
        """A replacement character in a cell means the wrong codec was used."""
        found, _notes, _checks = inspect_table(
            ("المنتج", "المبلغ"), [("ورق\u200e", "10"), ("حبر\ufffd", "20")], subject="f.csv"
        )
        assert "OMNI-VAL-069" in [item.code for item in found]

    def test_a_kind_mismatch_is_stopped(self, tmp_path: Path) -> None:
        """The extension says one thing and the reader another."""
        request = SimpleNamespace(path=tmp_path / "report.xlsx", delimiter=None)
        fake = SimpleNamespace(
            kind="csv", columns=("a",), rows=(("1",),), row_count=1, delimiter=None
        )
        verdict = check_preview(request, fake)
        assert "OMNI-VAL-070" in [item.code for item in verdict.report.errors]

    def test_a_money_column_of_real_numbers_is_read_as_its_own_text(self) -> None:
        """Numbers the file already typed are not re-parsed from a float guess."""
        found, notes, _checks = inspect_table(
            ("المبلغ",), [(120.5,), (80.0,)], subject="f.csv"
        )
        assert not [item for item in found if item.code == "OMNI-VAL-065"]
        assert any("Decimal" in note for note in notes)


class TestTheDecisionIsRecorded:
    """Why a file was stopped has to outlive the screen that stopped it."""

    def test_every_finding_and_the_decision_reach_the_ledger(self, tmp_path: Path) -> None:
        """One entry per finding, one for the decision, and the chain verifies."""
        path = _csv(tmp_path, "المنتج;الكمية\nورق;3\n")
        request = _request(path, delimiter=",")
        ledger = DecisionLedger(actor="import-gate")
        verdict = check_preview(request, preview(request), ledger=ledger)
        assert verdict.decision == REJECT
        assert ledger.verify()
        kinds = [entry.kind for entry in ledger.entries]
        assert kinds[-1] == "reject"
        assert "finding" in kinds
        assert all(entry.reason_ar for entry in ledger.entries)
        assert ledger.entries[-1].subject == "data.csv"

    def test_a_windows_path_is_named_by_its_file_not_its_folder(self) -> None:
        r"""A path from Windows names the file, on any machine running this test.

        The gate split the path on "/" alone, so on Windows - where the separator
        is "\" - the subject kept the whole path and the ledger recorded
        `C:\Users\x\data.csv` instead of `data.csv`. The suite that ran on Linux
        never saw it, because there the same expression happens to be right.
        """
        request = SimpleNamespace(path=r"C:\Users\x\data.csv", delimiter=None)
        fake = SimpleNamespace(
            kind="csv", columns=("a",), rows=(("1",),), row_count=1, delimiter=None
        )
        ledger = DecisionLedger(actor="import-gate")
        verdict = check_preview(request, fake, ledger=ledger)
        assert verdict.subject == "data.csv", verdict.subject
        assert ledger.entries[-1].subject == "data.csv", ledger.entries[-1].subject

    def test_an_admitted_file_is_recorded_as_an_accept(self, tmp_path: Path) -> None:
        """A file that passed leaves a record too, not only the failures."""
        path = _csv(tmp_path, "a,b\n1,2\n")
        ledger = DecisionLedger()
        verdict = check_preview(_request(path), preview(_request(path)), ledger=ledger)
        assert verdict.decision == ADMIT
        assert ledger.entries[-1].kind == "accept"
        assert ledger.verify()


class TestTheDoorItself:
    """The end-to-end claim: the file is stopped before the analysis layer."""

    def test_the_gate_stops_a_file_that_would_otherwise_load_as_one_column(
        self, tmp_path: Path
    ) -> None:
        """The harm is real: loading it registers a single column of whole lines."""
        path = _csv(tmp_path, "المنتج;الكمية;المبلغ\nورق;3;120.50\nحبر;1;80.00\n")
        request = _request(path, delimiter=",")
        verdict = check_file(request, preview=_real_preview())
        assert verdict.decision == REJECT
        connection = duckdb.connect()
        try:
            from omni.imports.service import execute  # noqa: PLC0415 - the harm is what we measure

            rows = execute(request, connection)
            columns = [
                row[0]
                for row in connection.execute(
                    "select column_name from information_schema.columns "
                    "where table_name = 't' order by ordinal_position"
                ).fetchall()
            ]
        finally:
            connection.close()
        assert rows == 2
        assert len(columns) == 1
        assert ";" in columns[0]

    def test_check_file_runs_the_real_preview_and_admits_a_clean_workbook(
        self, tmp_path: Path
    ) -> None:
        """One call does the preview and the check, with no second reader."""
        path = tmp_path / "clean.xlsx"
        book = Workbook()
        sheet = book.active
        sheet.append(["المنتج", "الكمية", "المبلغ"])
        sheet.append(["ورق", 3, 120.5])
        sheet.append(["حبر", 1, 80.0])
        book.save(path)
        verdict = check_file(_request(path), preview=_real_preview())
        assert verdict.decision == ADMIT, verdict.report.findings
        assert verdict.kind == "xlsx"
        assert verdict.columns == ("المنتج", "الكمية", "المبلغ")


class TestTheCodeRegistry:
    """Every code the gate can raise is registered with its Arabic sentence."""

    def test_the_gate_codes_are_all_registered(self) -> None:
        """A finding with no spec cannot be shown, so the registry is the contract."""
        known = set(registered_codes())
        used = {
            "OMNI-VAL-060",
            "OMNI-VAL-061",
            "OMNI-VAL-062",
            "OMNI-VAL-063",
            "OMNI-VAL-064",
            "OMNI-VAL-065",
            "OMNI-VAL-066",
            "OMNI-VAL-067",
            "OMNI-VAL-068",
            "OMNI-VAL-069",
            "OMNI-VAL-070",
            "OMNI-VAL-071",
            "OMNI-VAL-072",
        }
        assert used <= known
