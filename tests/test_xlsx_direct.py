"""The direct workbook writer: same cells as the xlsxwriter path, opt-in, much faster."""

from __future__ import annotations

import re
import zipfile
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from omni.storage import xlsx_stream
from omni.storage.xlsx_stream import ExportError, export_query

openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture(autouse=True)
def _the_export_gate_is_open_here(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests compare two writers, not the licence gate.

    Exporting a workbook is a paid surface, so an unlicensed run is refused
    before either writer starts. The gate has its own tests in
    ``test_commercial_guards``; here it is opened so the comparison is of the
    code under test.
    """
    from omni.commercial import guards

    monkeypatch.setattr(guards, "require_export", lambda: None)


def rows_of(path: Path, sheet: int = 0) -> list[tuple]:
    workbook = openpyxl.load_workbook(path)
    return list(workbook.worksheets[sheet].iter_rows())


def raw_values(path: Path) -> list[str]:
    """The ``<v>`` strings exactly as the writer put them in the sheet XML."""
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    return [text for text in re.findall(r"<v>([^<]*)</v>", xml) if text]


@pytest.fixture()
def connection() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()


def test_dates_money_and_integers_keep_their_types_and_formats(connection, tmp_path: Path) -> None:
    connection.execute(
        "CREATE TABLE t AS SELECT DATE '2024-03-05' AS d, TIMESTAMP '2024-03-05 13:30:15' AS ts, "
        "12.5::DECIMAL(18,2) AS m, 3.25::DOUBLE AS f, 7 AS i, true AS b"
    )
    target = tmp_path / "t.xlsx"
    export_query(connection, "SELECT * FROM t", target, writer="direct")
    row = rows_of(target)[1]
    assert row[0].number_format == "yyyy-mm-dd" and row[0].value == datetime(2024, 3, 5)
    assert row[1].value == datetime(2024, 3, 5, 13, 30, 15)
    assert row[1].number_format == "yyyy-mm-dd hh:mm:ss"
    assert row[2].number_format == "#,##0.00" and row[2].value == 12.5
    assert row[3].number_format == "#,##0.00" and row[3].value == 3.25
    # العدد الصحيح بقى عليه فاصل آلاف: كان General فـ1234567 كانت بتطلع بلا
    # فواصل (عيب مقيس 2026-12-11).
    assert row[4].value == 7 and row[4].number_format == "#,##0"
    assert row[5].value is True


def test_text_that_starts_with_equals_stays_text_and_specials_survive(
    connection, tmp_path: Path
) -> None:
    connection.execute(
        "CREATE TABLE t AS SELECT '=1+1' AS a, '&<>\"' AS b, ' padded ' AS c, "
        "'قيد رقم 1' AS d, '_x0041_ literal' AS e, chr(1) || 'ctl' AS f, '+cmd' AS g"
    )
    target = tmp_path / "t.xlsx"
    export_query(connection, "SELECT * FROM t", target, writer="direct")
    row = rows_of(target)[1]
    assert row[0].data_type == "s" and row[0].value == "=1+1"
    assert row[1].value == '&<>"'
    assert row[2].value == " padded "
    assert row[3].value == "قيد رقم 1"
    # Excel and LibreOffice decode "_x005F_" back to "_"; openpyxl does not, so read the XML
    with zipfile.ZipFile(target) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert "_x005F_x0041_ literal" in sheet and "_x0001_ctl" in sheet
    assert row[6].data_type == "s" and row[6].value == "+cmd"


def test_empty_cells_are_not_written(connection, tmp_path: Path) -> None:
    connection.execute(
        "CREATE TABLE t AS SELECT NULL::VARCHAR AS a, '' AS b, NULL::INTEGER AS c, 1 AS d"
    )
    target = tmp_path / "t.xlsx"
    export_query(connection, "SELECT * FROM t", target, writer="direct")
    row = rows_of(target)[1]
    assert [cell.value for cell in row] == [None, None, None, 1]
    with zipfile.ZipFile(target) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert 'r="A2"' not in sheet and 'r="D2"' in sheet


def test_a_big_table_splits_across_sheets_with_a_header_each(
    connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(xlsx_stream, "EXCEL_MAX_ROWS", 50)
    target = tmp_path / "big.xlsx"
    result = export_query(
        connection,
        "SELECT i AS n, 'row ' || i AS s FROM range(120) t(i)",
        target,
        title="Title",
        batch_rows=7,
        writer="direct",
    )
    assert result.rows == 120 and result.sheets == 3
    sheets = openpyxl.load_workbook(target).worksheets
    assert [sheet.title for sheet in sheets] == ["data", "data 2", "data 3"]
    assert sheets[0]["A1"].value == "Title" and sheets[0]["A2"].value == "n"
    assert sheets[1]["A1"].value == "n" and sheets[2]["A1"].value == "n"
    values = [
        cell.value
        for sheet in sheets
        for row in sheet.iter_rows(values_only=False)
        for cell in row[:1]
        if isinstance(cell.value, int)
    ]
    assert values == list(range(120)), "every row once, in order, across the sheets"
    assert all(sheet.max_row <= 50 for sheet in sheets)


def test_the_real_excel_row_limit_is_respected(connection, tmp_path: Path) -> None:
    """Header included, a sheet holds 1,048,576 rows; the next rows start sheet 2."""
    target = tmp_path / "limit.xlsx"
    result = export_query(
        connection, "SELECT i AS n FROM range(1048577) t(i)", target, writer="direct"
    )
    assert result.sheets == 2
    with zipfile.ZipFile(target) as archive:
        first = archive.read("xl/worksheets/sheet1.xml").decode()
        second = archive.read("xl/worksheets/sheet2.xml").decode()
    assert first.count("<row ") == 1_048_576
    assert second.count("<row ") == 3, "header plus the two rows that did not fit"


def test_the_two_writers_agree_cell_for_cell(connection, tmp_path: Path) -> None:
    connection.execute(
        "CREATE TABLE t AS SELECT 'JV' || i AS a, i AS b, (i * 1.37)::DECIMAL(18,2) AS c, "
        "DATE '2021-01-01' + i::INTEGER AS d, CASE WHEN i % 3 = 0 THEN NULL ELSE 'x' || i END AS e "
        "FROM range(500) t(i)"
    )
    left, right = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    export_query(connection, "SELECT * FROM t", left, title="T", writer="xlsxwriter")
    export_query(connection, "SELECT * FROM t", right, title="T", writer="direct")
    a = [[c.value for c in r] for r in rows_of(left)]
    b = [[c.value for c in r] for r in rows_of(right)]
    assert [r[:5] for r in a] == [r[:5] for r in b]


def test_the_default_writer_is_unchanged_and_the_key_selects_the_other(
    connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connection.execute("CREATE TABLE t AS SELECT 1 AS a")
    plain = tmp_path / "plain.xlsx"
    export_query(connection, "SELECT * FROM t", plain)
    with zipfile.ZipFile(plain) as archive:
        assert (
            "xl/sharedStrings.xml" in archive.namelist() or "docProps/app.xml" in archive.namelist()
        )
    monkeypatch.setenv("OMNI_XLSX_WRITER", "direct")
    chosen = tmp_path / "chosen.xlsx"
    export_query(connection, "SELECT * FROM t", chosen)
    with zipfile.ZipFile(chosen) as archive:
        assert "docProps/app.xml" not in archive.namelist()
    with pytest.raises(ExportError):
        export_query(connection, "SELECT * FROM t", tmp_path / "x.xlsx", writer="nope")


def test_cancellation_and_a_row_cap_stop_the_direct_writer(connection, tmp_path: Path) -> None:
    result = export_query(
        connection,
        "SELECT i FROM range(1000) t(i)",
        tmp_path / "cap.xlsx",
        max_rows=10,
        writer="direct",
    )
    assert result.rows == 10 and result.truncated_at == 10

    class Stop(Exception):
        pass

    class Token:
        def checkpoint(self) -> None:
            raise Stop

    with pytest.raises(Stop):
        export_query(
            connection,
            "SELECT i FROM range(1000) t(i)",
            tmp_path / "stop.xlsx",
            batch_rows=10,
            cancellation=Token(),
            writer="direct",
        )


def test_dates_before_1900_march_are_text_not_a_wrong_serial(connection, tmp_path: Path) -> None:
    connection.execute("CREATE TABLE t AS SELECT DATE '1899-12-25' AS d")
    target = tmp_path / "old.xlsx"
    export_query(connection, "SELECT * FROM t", target, writer="direct")
    assert rows_of(target)[1][0].value == date(1899, 12, 25).isoformat()


def test_the_command_line_picks_the_writer(tmp_path: Path) -> None:
    """`omni table export --writer direct` writes with the direct writer; default is unchanged."""
    import json

    from typer.testing import CliRunner

    from omni.cli.main import app

    table = tmp_path / "rows.csv"
    table.write_text(
        "day,amount,note\n2026-01-01,10.50,=SUM(A1)\n2026-01-02,20.25,قيد\n", encoding="utf-8"
    )
    runner = CliRunner()
    direct = tmp_path / "direct.xlsx"
    made = runner.invoke(
        app, ["table", "export", str(table), "--out", str(direct), "--writer", "direct"]
    )
    assert made.exit_code == 0, made.output
    assert json.loads(made.stdout)["rows"] == 2
    with zipfile.ZipFile(direct) as archive:
        assert "docProps/app.xml" not in archive.namelist()
    plain = tmp_path / "plain.xlsx"
    made = runner.invoke(app, ["table", "export", str(table), "--out", str(plain)])
    assert made.exit_code == 0, made.output
    with zipfile.ZipFile(plain) as archive:
        assert "docProps/app.xml" in archive.namelist()
    refused = runner.invoke(
        app, ["table", "export", str(table), "--out", str(plain), "--writer", "nope"]
    )
    assert refused.exit_code == 2
    sheet = openpyxl.load_workbook(direct).active
    assert [c.value for c in sheet[2]][2] == "=SUM(A1)" and sheet[2][2].data_type == "s"


class TestCellNumbersArePlainDecimal:
    """قيمة الخلية رقم بصيغة عشرية عادية، مش صيغة أسّية.

    العيب المقاس: `repr` للـfloat و`str` للـDecimal بيرجعوا `1e+20` و`1.5e-07`
    و`1.23E+3`، والقيم دي كانت بتتكتب جوه `<v>` كده. الصيغة الصح للخلية رقم
    عشري كامل، فالتصدير بيتقرا بنفس القيمة في أي أداة، مش أداة بتحب الأس.
    """

    def test_a_big_and_a_small_number_are_written_in_full(self, connection, tmp_path: Path) -> None:
        """1e+20 و1.5e-07 بيتكتبوا 100000000000000000000 و0.00000015."""
        connection.execute(
            "CREATE TABLE t AS SELECT * FROM (VALUES (1e20::DOUBLE), (1.5e-7::DOUBLE), "
            "(100.0::DOUBLE)) x(v)"
        )
        target = tmp_path / "numbers.xlsx"
        export_query(connection, "SELECT v FROM t", target, writer="direct")
        cells = raw_values(target)

        assert cells == ["100000000000000000000", "0.00000015", "100.0"]
        assert all("e" not in cell.lower() for cell in cells)

    def test_the_workbook_still_reads_back_the_same_values(
        self, connection, tmp_path: Path
    ) -> None:
        """وبنفس القيم لما الملف يتقرا تاني."""
        connection.execute(
            "CREATE TABLE t AS SELECT * FROM (VALUES (1e20::DOUBLE), (1.5e-7::DOUBLE), "
            "(0.1::DOUBLE + 0.2::DOUBLE)) x(v)"
        )
        target = tmp_path / "numbers2.xlsx"
        export_query(connection, "SELECT v FROM t", target, writer="direct")
        values = [row[0].value for row in rows_of(target)[1:]]

        assert values == [1e20, 1.5e-07, 0.30000000000000004]

    def test_a_decimal_amount_and_a_small_time_are_plain_too(
        self, connection, tmp_path: Path
    ) -> None:
        """والمبلغ الـDECIMAL والوقت بعد نص الليل: 1.23E+3 و1.15e-05 مش صيغة خلية."""
        connection.execute(
            "CREATE TABLE t AS SELECT 1234.50::DECIMAL(18,2) AS amount, TIME '00:00:01' AS t"
        )
        target = tmp_path / "amount.xlsx"
        export_query(connection, "SELECT amount, t FROM t", target, writer="direct")
        cells = raw_values(target)

        assert cells[0] == "1234.50"
        assert all("e" not in cell.lower() for cell in cells)
