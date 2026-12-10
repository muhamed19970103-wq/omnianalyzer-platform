"""The other doors into analysis: a saved dataset, an api table, a connector batch.

Every test drives a real object from the layer that owns it - ``omni.dataset``,
``omni.api``, a DuckDB connection, a Polars frame a connector would return - and
puts it in front of the gate. Nothing is faked: if the layer's own shape changes,
these tests fail, which is the point.
"""

from __future__ import annotations

import ast
from pathlib import Path

import duckdb
import polars as pl
import pytest

from omni.api import LoadedTable, load_table, profile_table
from omni.dataset import load_csv
from omni.validation.datasets import (
    ENTRY_PATHS,
    GATED,
    SCAN_ROWS,
    check_dataset,
    check_frame,
    check_relation,
    check_table,
    gated,
    shape_of,
    verdict_for,
)
from omni.validation.imports import ADMIT, REJECT, ImportRejectedError

GOOD_CSV = (
    "المنتج,الكمية,المبلغ,التاريخ\n"
    "ورق,3,120.50,2026-01-02\n"
    "حبر,1,80.00,2026-01-03\n"
)
BAD_MONEY_CSV = (
    "المنتج,الكمية,المبلغ,التاريخ\n"
    "ورق,3,120.50,2026-01-02\n"
    "حبر,1,غير معروف,2026-01-03\n"
)


def _csv(tmp_path: Path, body: str, name: str = "data.csv") -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def _frame(body: str) -> pl.DataFrame:
    """The shape a connector or a notebook hands to analysis."""
    rows = [line.split(",") for line in body.strip().splitlines()]
    header = rows[0]
    columns = {name: [row[index] for row in rows[1:]] for index, name in enumerate(header)}
    return pl.DataFrame(columns)


class TestSavedDatasets:
    """A dataset read back from disk is a door like any other."""

    def test_a_saved_dataset_is_checked_before_analysis(self, tmp_path: Path) -> None:
        """The dataset the analysis would read is judged, and rejected."""
        dataset = load_csv(_csv(tmp_path, BAD_MONEY_CSV))
        verdict = check_dataset(dataset)
        assert verdict.decision == REJECT
        assert "OMNI-VAL-065" in [item.code for item in verdict.report.errors]
        assert verdict.row_count == 2

    def test_a_clean_dataset_is_admitted(self, tmp_path: Path) -> None:
        """The same door lets a clean dataset through, with its own row count."""
        dataset = load_csv(_csv(tmp_path, GOOD_CSV))
        verdict = check_dataset(dataset)
        assert verdict.decision == ADMIT, verdict.report.findings
        assert verdict.row_count == 2
        assert verdict.kind == "dataset"

    def test_the_dataset_identity_travels_with_the_verdict(self, tmp_path: Path) -> None:
        """A verdict names the dataset it judged, so it can be found again."""
        dataset = load_csv(_csv(tmp_path, BAD_MONEY_CSV))
        verdict = check_dataset(dataset)
        assert dataset.dataset_id in verdict.subject


class TestTheApiPath:
    """``omni.api.load_table`` is what a script calls before it profiles."""

    def test_a_loaded_table_from_the_api_is_checked(self, tmp_path: Path) -> None:
        """A LoadedTable is read through its frame and rejected on the money column."""
        loaded = load_table(_csv(tmp_path, BAD_MONEY_CSV))
        verdict = check_frame(loaded, subject=loaded.name, kind="loaded-table")
        assert verdict.decision == REJECT
        assert "OMNI-VAL-065" in [item.code for item in verdict.report.errors]

    def test_a_clean_loaded_table_is_admitted(self, tmp_path: Path) -> None:
        """And the clean one passes, so the door is not simply shut."""
        loaded = load_table(_csv(tmp_path, GOOD_CSV))
        assert check_frame(loaded, subject=loaded.name).decision == ADMIT


class TestTheStoragePath:
    """A table registered on a DuckDB connection, as the import and storage layers hold it."""

    def test_a_duckdb_table_is_checked_before_analysis(self) -> None:
        """The relation is read by its schema and its first rows."""
        connection = duckdb.connect()
        try:
            connection.execute(
                "create table t as select * from (values (1, '120.50'), (2, 'غير معروف')) "
                'v(id, "المبلغ")'
            )
            verdict = check_relation(connection, "t")
        finally:
            connection.close()
        assert verdict.decision == REJECT
        assert verdict.kind == "relation"
        assert verdict.row_count == 2

    def test_a_clean_duckdb_table_is_admitted(self) -> None:
        """A clean relation passes, and its row count is the table's own."""
        connection = duckdb.connect()
        try:
            connection.execute(
                "create table t as select * from (values (1, '120.50'), (2, '80.00')) "
                'v(id, "المبلغ")'
            )
            verdict = check_relation(connection, "t")
        finally:
            connection.close()
        assert verdict.decision == ADMIT, verdict.report.findings


class TestConnectorBatches:
    """A batch a connector pulled out of a customer's database arrives as a frame."""

    def test_a_connector_style_frame_is_checked(self) -> None:
        """A Polars frame with junk in the money column is stopped."""
        verdict = check_frame(_frame(BAD_MONEY_CSV), subject="batch:invoices", kind="connector")
        assert verdict.decision == REJECT
        assert "OMNI-VAL-065" in [item.code for item in verdict.report.errors]

    def test_a_clean_connector_frame_is_admitted(self) -> None:
        """The clean batch passes."""
        verdict = check_frame(_frame(GOOD_CSV), subject="batch:invoices")
        assert verdict.decision == ADMIT, verdict.report.findings

    def test_records_from_a_json_payload_are_read(self) -> None:
        """A list of records is a table shape the gate understands too."""
        records = [
            {"المنتج": "ورق", "المبلغ": "120.50"},
            {"المنتج": "حبر", "المبلغ": "غير معروف"},
        ]
        verdict = check_frame(records, subject="payload")
        assert verdict.decision == REJECT
        assert "OMNI-VAL-065" in [item.code for item in verdict.report.errors]

    def test_the_scan_cap_is_reported_not_hidden(self) -> None:
        """A big table is scanned up to the cap, and the note says so."""
        rows = [(f"صنف {index}", "1", "10.00") for index in range(SCAN_ROWS + 25)]
        verdict = check_table(("المنتج", "الكمية", "المبلغ"), rows, subject="big")
        assert verdict.row_count == SCAN_ROWS + 25
        assert verdict.decision == ADMIT, verdict.report.findings


class TestTheDecorator:
    """``gated`` is the whole wiring an analysis entry function needs."""

    def test_the_decorator_stops_the_analysis_function_before_it_runs(self, tmp_path: Path) -> None:
        """The body never executes when the table is rejected."""
        loaded = load_table(_csv(tmp_path, BAD_MONEY_CSV))
        ran: list[LoadedTable] = []

        @gated
        def analyse(table: LoadedTable) -> str:
            ran.append(table)
            return "done"

        with pytest.raises(ImportRejectedError) as caught:
            analyse(loaded)
        assert ran == []
        assert "اتمسك قبل التحليل" in str(caught.value)

    def test_the_decorator_lets_a_clean_table_reach_the_real_analyser(self, tmp_path: Path) -> None:
        """A clean table goes through and the real profiler runs on it."""
        loaded = load_table(_csv(tmp_path, GOOD_CSV))
        guarded = gated(profile_table)
        profile = guarded(loaded)
        assert profile.rows == 2
        assert profile.columns == 4

    def test_the_decorator_ignores_arguments_that_are_not_tables(self) -> None:
        """A number or a string is not a table, and is not judged as one."""
        assert verdict_for(42) is None
        assert verdict_for("not a table") is None

        @gated
        def compute(values: list[int], *, top: int = 3) -> int:
            return sum(values[:top])

        assert compute([1, 2, 3, 4]) == 6

    def test_an_unknown_shape_raises_instead_of_passing(self) -> None:
        """A gate that silently accepts a shape it cannot read is not a gate."""
        with pytest.raises(TypeError):
            shape_of(object())

    def test_the_decorator_keeps_the_function_contract(self) -> None:
        """The name, the docstring and the keyword-only arguments survive."""

        @gated(limit=10)
        def analyse(_table: pl.DataFrame, *, top: int = 3) -> int:
            """Docstring stays."""
            return top

        assert analyse.__name__ == "analyse"
        assert analyse.__doc__ == "Docstring stays."
        assert analyse(_frame(GOOD_CSV), top=7) == 7


class TestThePathList:
    """The list of doors is data, so the report cannot drift from the code."""

    def test_every_gated_path_names_a_test_that_exists(self) -> None:
        """A door marked gated must name a test in this file."""
        source = Path(__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        gated_paths = [path for path in ENTRY_PATHS if path.status == GATED]
        assert gated_paths
        for path in gated_paths:
            assert path.test in names, f"{path.name} names a test that does not exist: {path.test}"

    def test_the_import_paths_are_listed_as_not_wired(self) -> None:
        """The two doors that need a shared file are recorded as they are."""
        status = {path.name: path.status for path in ENTRY_PATHS}
        assert status["import-preview"] != GATED
        assert status["import-execute"] != GATED
        assert all(path.note_ar for path in ENTRY_PATHS)
