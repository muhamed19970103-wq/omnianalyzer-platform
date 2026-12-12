"""الجمع العربي في الشاشات اللي محمد بيستخدمها: قراءات، قنوات، ثوانٍ، خلايا، أوراق.

قبل الإصلاح: «5 قراءة على 3 قناة»، «فاصل القراءات: 5 ثانية»، «3 خلية قراءة فاضية»،
و«محتوى مخفي: أوراق 1، صفوف 1، أعمدة 1». الصيغة في `omni.branding.counts.count_of`.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from typer.testing import CliRunner

from omni.branding.counts import count_of
from omni.cli.main import app
from omni.imports.service import _interval_text, _measurement_notes
from omni.readers.measurement import Channel, Measurement, Reading, read_measurement_csv

START = datetime(2026, 1, 1, 8, 0, 0)  # noqa: DTZ001 - a file with no timezone, like the export


def _readings(count: int, *, step: int = 5) -> tuple[Reading, ...]:
    return tuple(
        Reading(at=START + timedelta(seconds=step * index), value=Decimal(index), absolute=True)
        for index in range(count)
    )


def _measurement(*, points: int, channels: int, step: int = 5) -> Measurement:
    """قياس فيه `channels` قناة و`points` قراءة موزّعين عليها."""
    each = points // channels
    rest = points - each * channels
    built = []
    for index in range(channels):
        count = each + (1 if index < rest else 0)
        built.append(Channel(name=f"ch{index}", unit="C", readings=_readings(count, step=step)))
    return Measurement(
        source="قياس.csv",
        channels=tuple(built),
        delimiter=",",
        encoding="utf-8",
        absolute_time=True,
    )


def test_five_readings_on_three_channels_read_as_a_plural() -> None:
    """«5 قراءات على 3 قنوات» — مش «5 قراءة على 3 قناة»."""
    notes = _measurement_notes(_measurement(points=5, channels=3))
    assert notes[0] == "5 قراءات على 3 قنوات"


def test_one_reading_on_one_channel_reads_as_a_singular() -> None:
    notes = _measurement_notes(_measurement(points=1, channels=1))
    assert notes[0] == "قراءة واحدة على قناة واحدة"


def test_two_readings_on_two_channels_read_as_a_dual() -> None:
    notes = _measurement_notes(_measurement(points=2, channels=2))
    assert notes[0] == "قراءتان على قناتين"


def test_an_eleven_point_measurement_goes_back_to_the_singular() -> None:
    notes = _measurement_notes(_measurement(points=11, channels=11))
    assert notes[0] == "11 قراءة على 11 قناة"


def test_a_five_second_interval_reads_as_seconds() -> None:
    """«فاصل القراءات: 5 ثوانٍ»، و0.5 ثانية سليمة زي ما هي."""
    assert _interval_text(5) == "5 ثوانٍ"
    assert _interval_text(2) == "ثانيتان"
    assert _interval_text(1) == "ثانية واحدة"
    assert _interval_text(11) == "11 ثانية"
    assert _interval_text(0.5) == "0.5 ثانية"


def test_the_interval_note_in_the_measurement_notes(tmp_path: Path) -> None:
    path = tmp_path / "قياس.csv"
    path.write_text(
        "time,ch1,ch2\n0,1,2\n5,1,2\n10,1,2\n",
        encoding="utf-8",
    )
    notes = _measurement_notes(read_measurement_csv(path))
    assert notes[1] == "فاصل القراءات: 5 ثوانٍ"


def test_three_skipped_cells_read_as_cells(tmp_path: Path) -> None:
    """«3 خلايا قراءة فاضية اتجاهلت» — مش «3 خلية»."""
    path = tmp_path / "قياس.csv"
    path.write_text("time,ch1\n0,1\n5,\n10,\n15,\n", encoding="utf-8")
    warnings = read_measurement_csv(path).warnings
    assert any(line.startswith("3 خلايا قراءة فاضية اتجاهلت") for line in warnings), warnings


def test_a_hidden_sheet_row_and_column_read_in_the_singular(tmp_path: Path) -> None:
    """رسالة `--check`: «ورقة واحدة، صف واحد، عمود واحد»."""
    openpyxl = __import__("openpyxl")
    path = tmp_path / "مخفي.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "ظاهر"
    sheet["A1"] = "بند"
    sheet["B1"] = "قيمة"
    sheet["A2"] = "أ"
    sheet["B2"] = 1
    hidden_sheet = workbook.create_sheet("مخفي")
    hidden_sheet["A1"] = "x"
    hidden_sheet.sheet_state = "hidden"
    sheet.row_dimensions[3].hidden = True
    sheet.column_dimensions["C"].hidden = True
    workbook.save(path)

    result = CliRunner().invoke(app, ["ingest", str(path)])
    assert result.exit_code == 0, result.output
    assert "محتوى مخفي: ورقة واحدة، صف واحد، عمود واحد" in result.output, result.output


def test_the_count_forms_the_four_messages_use() -> None:
    """الصيغ اللي الرسايل الأربعة بتحتاجها، على مفاتيحها."""
    assert count_of(3, "imports.measurement.cells", latin=True) == "3 خلايا"
    assert count_of(11, "imports.measurement.cells", latin=True) == "11 خلية"
    assert count_of(2, "report.sheets", latin=True) == "ورقتان"
    assert count_of(3, "report.rows", latin=True) == "3 صفوف"
    assert count_of(3, "report.columns", latin=True) == "3 أعمدة"


def test_an_old_xls_does_not_print_no_macros_and_zero_links() -> None:
    """ملف OLE قديم مش بيتفحص: «لا» و«0» على ماكرو وروابط صفر كدّاب.

    نفس قاعدة المحتوى المخفي: البروبات التلاتة بتتقرا من أجزاء XML جوه ZIP،
    والصيغة القديمة حاوية OLE، فالصفر «مش معروف» مش «مفيش».
    """
    result = CliRunner().invoke(app, ["ingest", "tests/fuzz/fixtures/seed.xls"])
    assert result.exit_code == 0, result.output
    assert "محتوى مخفي: مش معروف" in result.output, result.output
    assert "وحدات ماكرو: مش معروف" in result.output, result.output
    assert "روابط خارجية: مش معروف" in result.output, result.output
    assert "وحدات ماكرو: لا" not in result.output, result.output
    assert "روابط خارجية: 0" not in result.output, result.output
