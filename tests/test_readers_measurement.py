"""قارئ ملفات القياس: قنوات وقراءات، والوحدة اللي في الملف بس.

كل رقم هنا متوقع بالحرف من ملف مكتوب جوّه التست، فأي تغيير في العدّ أو في معنى
عمود بيكسّر التست. والوحدة والوقت النسبي مش بيتخترعوا: لو الملف ماقالش وحدة،
الوحدة فاضية والتحذير بيقول كده.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from omni.core.exceptions import OmniError
from omni.engineering.series import clean
from omni.imports.service import ImportRequest, measurement_series, preview_measurement
from omni.readers.measurement import read_measurement_csv

#: ملف قياس عادي: عمود وقت + قناتين، وفيه خلية فاضية واحدة في الضغط.
RUN = """Time,Flow (m3/h),Pressure (bar)
2026-01-05 08:00:00,12.5,2.10
2026-01-05 08:00:30,12.7,2.12
2026-01-05 08:01:00,12.6,
2026-01-05 08:01:30,13.0,2.15
"""

#: وقت نسبي (ثواني من بداية التسجيل) وقناة واحدة.
RELATIVE = """time;value (V)
0;1.10
1;1.20
2;1.30
"""

#: عناوين عربية وفاصل منقوطة، ومفيش وحدة.
ARABIC = """الوقت;الحرارة
2026-02-01 10:00;21.5
2026-02-01 10:01;21.7
"""


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_every_channel_is_counted_with_its_own_unit(tmp_path: Path) -> None:
    """قناتين، بأعدادهما ووحداتهما من العنوان نفسه."""
    measurement = read_measurement_csv(_write(tmp_path, "run.csv", RUN))
    assert [(channel.name, channel.unit, channel.points) for channel in measurement.channels] == [
        ("Flow", "m3/h", 4),
        ("Pressure", "bar", 3),
    ]
    assert measurement.points == 7


def test_the_range_and_the_average_are_the_readings_themselves(tmp_path: Path) -> None:
    """أدنى وأعلى ومتوسط القناة الأولى: 12.5 · 13.0 · 12.7."""
    flow = read_measurement_csv(_write(tmp_path, "run.csv", RUN)).channels[0]
    assert flow.minimum == Decimal("12.5")
    assert flow.maximum == Decimal("13.0")
    assert flow.average == Decimal("12.7")
    # الوقت زي ما الملف كتبه: ساعة حيطة بلا منطقة زمنية، وده اللي بنتوقعه.
    assert flow.first == datetime(2026, 1, 5, 8, 0, 0)  # noqa: DTZ001 - the file's own clock
    assert flow.last == datetime(2026, 1, 5, 8, 1, 30)  # noqa: DTZ001 - the file's own clock


def test_an_empty_cell_is_a_missing_reading_not_a_zero(tmp_path: Path) -> None:
    """الخلية الفاضية اتجاهلت واتعدّت: الضغط ٣ قراءات وواحدة ناقصة."""
    measurement = read_measurement_csv(_write(tmp_path, "run.csv", RUN))
    pressure = measurement.channels[1]
    assert pressure.points == 3
    assert pressure.missing == 1
    assert pressure.minimum == Decimal("2.10")
    assert any("اتجاهلت" in warning for warning in measurement.warnings)


def test_the_typical_interval_is_measured(tmp_path: Path) -> None:
    """القراءات كل ٣٠ ثانية، والفاصل بيتقاس من الأوقات."""
    measurement = read_measurement_csv(_write(tmp_path, "run.csv", RUN))
    assert measurement.interval_seconds == pytest.approx(30.0)


def test_a_time_without_a_date_is_relative_and_says_so(tmp_path: Path) -> None:
    """الملف مفيهوش تاريخ: الوقت نسبي، والتحذير بيقول كده — مفيش تاريخ اتخترع."""
    measurement = read_measurement_csv(_write(tmp_path, "relative.csv", RELATIVE))
    assert measurement.absolute_time is False
    assert any("نسبي" in warning for warning in measurement.warnings)
    assert measurement.channels[0].points == 3
    assert measurement.channels[0].unit == "V"


def test_a_missing_unit_stays_empty(tmp_path: Path) -> None:
    """مفيش وحدة في الملف: العمود فاضي، والتحذير بيقول إن الملف ماقالش وحدة."""
    measurement = read_measurement_csv(_write(tmp_path, "arabic.csv", ARABIC))
    assert measurement.channels[0].name == "الحرارة"
    assert measurement.channels[0].unit == ""
    assert any("مفيش وحدة اتخترعت" in warning for warning in measurement.warnings)


def test_arabic_headers_and_a_semicolon_are_read(tmp_path: Path) -> None:
    """«الوقت» عمود وقت، والمنقوطة فاصل، والقراءات زي ما هي."""
    measurement = read_measurement_csv(_write(tmp_path, "arabic.csv", ARABIC))
    assert measurement.delimiter == ";"
    assert measurement.channels[0].points == 2
    assert measurement.channels[0].average == Decimal("21.6")


def test_the_rows_are_the_shape_the_cleaning_step_reads(tmp_path: Path) -> None:
    """الصفوف `{"at", "value"}` بالحرف، و`clean` بتشتغل عليها من غير تحويل."""
    measurement = read_measurement_csv(_write(tmp_path, "run.csv", RUN))
    rows = measurement.channels[0].rows()
    assert rows[0] == {"at": "2026-01-05T08:00:00", "value": Decimal("12.5")}
    report = clean(rows)
    assert len(report.kept) == 4
    assert report.flags == ()


def test_the_cleaning_step_flags_a_repeated_time(tmp_path: Path) -> None:
    """وقت مكرر في الملف: `clean` بتعدّه وتعلّمه — القارئ مابيشيلهوش في صمت."""
    repeated = """Time,Flow
2026-01-05 08:00:00,12.5
2026-01-05 08:00:00,99.0
2026-01-05 08:00:30,12.7
"""
    measurement = read_measurement_csv(_write(tmp_path, "repeated.csv", repeated))
    report = clean(measurement.channels[0].rows())
    assert len(report.kept) == 2
    assert [flag["step"] for flag in report.flags] == ["duplicate_timestamp"]


def test_a_file_without_a_time_column_is_refused(tmp_path: Path) -> None:
    """مفيش عمود وقت: `OMNI-RDR-077`، مش قراءة بأوقات مخترعة."""
    path = _write(tmp_path, "no_time.csv", "Flow,Pressure\n12.5,2.1\n12.7,2.2\n")
    with pytest.raises(OmniError) as refused:
        read_measurement_csv(path)
    assert refused.value.code == "OMNI-RDR-077"
    assert "عمود وقت" in str(refused.value)


def test_a_value_that_is_not_a_number_is_refused(tmp_path: Path) -> None:
    """خلية قيمة فيها كلام: رفض بكود، مش صفر بدالها."""
    path = _write(
        tmp_path, "bad.csv", "Time,Flow\n2026-01-05 08:00:00,12.5\n2026-01-05 08:00:30,مش رقم\n"
    )
    with pytest.raises(OmniError) as refused:
        read_measurement_csv(path)
    assert refused.value.code == "OMNI-RDR-077"
    assert "مش رقم" in str(refused.value)


def test_a_file_with_no_readings_is_refused(tmp_path: Path) -> None:
    """ملف فيه عناوين بس: `OMNI-RDR-078`، مش نتيجة فاضية."""
    path = _write(tmp_path, "empty.csv", "Time,Flow\n")
    with pytest.raises(OmniError) as refused:
        read_measurement_csv(path)
    assert refused.value.code == "OMNI-RDR-078"


def test_the_screen_gets_one_row_per_channel(tmp_path: Path) -> None:
    """المعاينة: صف لكل قناة، والملاحظات فيها الوحدات والفاصل والتحذيرات."""
    path = _write(tmp_path, "run.csv", RUN)
    shown = preview_measurement(ImportRequest(path=path, table_name="run"))
    assert shown.kind == "measurement"
    assert shown.row_count == 2
    assert shown.columns[:3] == ("القناة", "الوحدة", "عدد النقاط")
    assert shown.rows[0][:3] == ("Flow", "m3/h", 4)
    assert shown.rows[1][2] == 3
    assert any("30" in note for note in shown.notes)


def test_the_series_comes_back_for_the_engineering_step(tmp_path: Path) -> None:
    """الدالة اللي بترجّع السلسلة بترجّع قناة لكل عمود، بنفس عدد القراءات."""
    path = _write(tmp_path, "run.csv", RUN)
    series = measurement_series(ImportRequest(path=path, table_name="run"))
    assert [len(channel) for channel in series] == [4, 3]
    assert series[0][0]["value"] == Decimal("12.5")


def test_the_reader_never_holds_the_whole_file_in_memory(tmp_path, monkeypatch) -> None:
    """القراءة ستريم: مفيش `read_bytes()` للملف كله، فالسقف بيتحسب مش بيتفاجأ بيه.

    الملف بيتقرا سطر ورا سطر، وأول بايتات بس هي اللي بتتقرا مرة واحدة (ترميز
    وفاصل). لو حد رجّع القراءة الكاملة، التست ده بيسقط.
    """
    path = tmp_path / "قياس.csv"
    path.write_text("time,ch1\n" + "".join(f"{index},{index}.5\n" for index in range(200)), "utf-8")

    from omni.readers import measurement

    def refuse_all(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError("read_bytes() on the whole file")

    monkeypatch.setattr(Path, "read_bytes", refuse_all)
    result = measurement.read_measurement_csv(path)
    assert result.points == 200


def test_a_file_past_the_row_cap_is_refused_with_its_number(tmp_path, monkeypatch) -> None:
    """ملف فوق حد الصفوف بيترفض بكود ورسالة، مش بيقتل البرنامج."""
    from omni.readers import measurement

    monkeypatch.setattr(measurement, "MAX_ROWS", 10)
    path = tmp_path / "كبير.csv"
    path.write_text("time,ch1\n" + "".join(f"{index},{index}\n" for index in range(40)), "utf-8")
    with pytest.raises(measurement.ReaderError) as caught:
        measurement.read_measurement_csv(path)
    assert caught.value.code == "OMNI-RDR-079"
    assert "10" in str(caught.value)


def test_a_file_past_the_column_cap_is_refused(tmp_path, monkeypatch) -> None:
    """أعمدة أكتر من الحد: ده مش ملف قياس."""
    from omni.readers import measurement

    monkeypatch.setattr(measurement, "MAX_COLUMNS", 3)
    path = tmp_path / "عريض.csv"
    path.write_text("time,a,b,c,d\n0,1,2,3,4\n1,1,2,3,4\n", "utf-8")
    with pytest.raises(measurement.ReaderError) as caught:
        measurement.read_measurement_csv(path)
    assert caught.value.code == "OMNI-RDR-079"


def test_a_file_past_the_memory_budget_is_refused_before_it_fills_it(tmp_path, monkeypatch) -> None:
    """ميزانية الذاكرة بتوقف الملف قبل ما ياخد الرام، والرسالة بتقول التقدير."""
    from omni.readers import measurement

    monkeypatch.setattr(measurement, "MAX_ESTIMATED_BYTES", 1)
    path = tmp_path / "ضخم.csv"
    rows = "".join(f"{index},{index}.5\n" for index in range(60_000))
    path.write_text("time,ch1\n" + rows, "utf-8")
    with pytest.raises(measurement.ReaderError) as caught:
        measurement.read_measurement_csv(path)
    assert caught.value.code == "OMNI-RDR-080"
    assert "ميجا" in str(caught.value)


def test_the_header_row_does_not_use_up_a_row_of_the_cap(tmp_path, monkeypatch) -> None:
    """ملف فيه `MAX_ROWS` صف بيانات بالظبط بيعدّي؛ سطر العناوين مش صف قراءة."""
    from omni.readers import measurement

    monkeypatch.setattr(measurement, "MAX_ROWS", 10)
    exact = "time,ch1\n" + "".join(f"{index},{index}\n" for index in range(10))
    path = tmp_path / "بالظبط.csv"
    path.write_text(exact, encoding="utf-8")
    assert measurement.read_measurement_csv(path).points == 10

    over = tmp_path / "زيادة.csv"
    over.write_text(exact + "10,10\n", encoding="utf-8")
    with pytest.raises(measurement.ReaderError) as caught:
        measurement.read_measurement_csv(over)
    assert caught.value.code == "OMNI-RDR-079"


def test_the_memory_estimate_matches_what_a_reading_really_costs(tmp_path, monkeypatch) -> None:
    """التقدير 320 بايت للقراءة: ملف جوه الحدود ما ياخدش جيجا وهو «مسموح»."""
    from omni.readers import measurement

    assert measurement.BYTES_PER_READING >= 320
    monkeypatch.setattr(measurement, "MAX_ESTIMATED_BYTES", 1)
    path = tmp_path / "متوسط.csv"
    rows = "".join(f"{index},{index}.5\n" for index in range(12_000))
    path.write_text("time,ch1\n" + rows, encoding="utf-8")
    with pytest.raises(measurement.ReaderError) as caught:
        measurement.read_measurement_csv(path)
    assert caught.value.code == "OMNI-RDR-080"
