"""Measurement files: a time column, value columns, and the unit the file states.

A measurement export is a table where one column is when the reading was taken and
the rest are readings. What an engineer needs from it, before any analysis, is: how
many readings per channel, over what period, at what interval, and the range — and
the series itself in the shape the rest of the program already cleans
(``{"at": iso, "value": Decimal}``, the rows ``omni.engineering.series.clean`` takes).

Two rules this reader keeps, because the alternative is a plausible wrong number:

* the unit is the file's own. When the header does not carry one, the channel's unit
  is empty and a note says the file did not state one. No unit is ever assumed.
* a time with no date is **relative to the start of the recording**, and it is said
  that way. A wall-clock date is never invented for it.

A cell that is not a number is a refusal, not a zero. An empty cell is a missing
reading: it is skipped and counted in the notes, never filled.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import mean, median
from typing import Any

from omni.branding.counts import count_of
from omni.readers.ooxml import ReaderError

#: Header words that name the time column, in the languages these exports arrive in.
TIME_WORDS = (
    "time",
    "timestamp",
    "date/time",
    "datetime",
    "date",
    "t",
    "الوقت",
    "التاريخ",
    "الزمن",
    "الوقت والتاريخ",
    "وقت",
    "تاريخ",
)

#: Separators tried, in the order a measurement export usually uses them.
DELIMITERS = (",", ";", "\t", "|")

#: ``name (unit)`` or ``name [unit]`` in a header cell.
UNIT_IN_HEADER = re.compile(r"^(?P<name>.*?)\s*[\(\[](?P<unit>[^\)\]]{1,20})[\)\]]\s*$")

#: A file needs a header and at least one reading row.
MIN_ROWS = 2

#: How many of the shapes above are tried before a time cell is refused.
TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%d/%m/%Y",
    "%Y-%m-%d",
)


@dataclass(frozen=True, slots=True)
class Reading:
    """One reading: when it was taken, and what it said."""

    at: datetime
    value: Decimal
    #: False when the file carried no date, only an elapsed time.
    absolute: bool

    def row(self) -> dict[str, Any]:
        """The shape ``omni.engineering.series.clean`` reads."""
        return {"at": self.at.isoformat(), "value": self.value}


@dataclass(frozen=True, slots=True)
class Channel:
    """One measured quantity: its name, its unit, and its readings."""

    name: str
    unit: str
    readings: tuple[Reading, ...]
    #: Cells that were empty in the file. Skipped and counted, never filled.
    missing: int = 0

    @property
    def points(self) -> int:
        """How many readings this channel carries."""
        return len(self.readings)

    @property
    def first(self) -> datetime | None:
        """The earliest reading, or ``None`` for an empty channel."""
        return self.readings[0].at if self.readings else None

    @property
    def last(self) -> datetime | None:
        """The latest reading, or ``None`` for an empty channel."""
        return self.readings[-1].at if self.readings else None

    @property
    def minimum(self) -> Decimal | None:
        """The smallest reading."""
        return min((r.value for r in self.readings), default=None)

    @property
    def maximum(self) -> Decimal | None:
        """The largest reading."""
        return max((r.value for r in self.readings), default=None)

    @property
    def average(self) -> Decimal | None:
        """The arithmetic mean of the readings."""
        if not self.readings:
            return None
        return Decimal(str(mean(value.value for value in self.readings)))

    def rows(self) -> tuple[dict[str, Any], ...]:
        """The readings in the shape the cleaning step reads."""
        return tuple(reading.row() for reading in self.readings)


@dataclass(frozen=True, slots=True)
class Measurement:
    """A measurement file, read as channels of readings."""

    source: str
    channels: tuple[Channel, ...]
    delimiter: str
    encoding: str
    #: True when the file carried dates; False when the times are elapsed seconds.
    absolute_time: bool
    warnings: tuple[str, ...] = field(default=())

    @property
    def points(self) -> int:
        """Total readings across every channel."""
        return sum(channel.points for channel in self.channels)

    @property
    def interval_seconds(self) -> float | None:
        """The typical gap between two readings of the first channel."""
        first = self.channels[0] if self.channels else None
        if first is None or first.points < MIN_ROWS:
            return None
        gaps = [
            (later.at - earlier.at).total_seconds()
            for earlier, later in zip(first.readings, first.readings[1:], strict=False)
        ]
        return median(gaps) if gaps else None


def _decode(data: bytes) -> tuple[str, str]:
    """Decode the file, and say which encoding was used."""
    for encoding in ("utf-8-sig", "utf-16", "cp1256"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


def _delimiter(text: str) -> str:
    """The separator the file actually uses, judged on its first non-empty lines."""
    sample = "\n".join(line for line in text.splitlines()[:20] if line.strip())
    if not sample:
        return ","
    try:
        return csv.Sniffer().sniff(sample, delimiters="".join(DELIMITERS)).delimiter
    except csv.Error:
        counts = {separator: sample.count(separator) for separator in DELIMITERS}
        best = max(counts, key=lambda separator: counts[separator])
        return best if counts[best] else ","


def _split_unit(header: str) -> tuple[str, str]:
    """``Flow (m3/h)`` → ``("Flow", "m3/h")``; a header without a unit keeps none."""
    match = UNIT_IN_HEADER.match(header.strip())
    if not match:
        return header.strip(), ""
    return match.group("name").strip(), match.group("unit").strip()


def _is_time_header(header: str) -> bool:
    """True when the header names the time column."""
    return header.strip().casefold() in {word.casefold() for word in TIME_WORDS}


def _parse_time(cell: str) -> tuple[datetime, bool] | None:
    """A time cell as ``(datetime, absolute)``, or ``None`` when it is not a time."""
    text = cell.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text), True
    except ValueError:
        pass
    for shape in TIME_FORMATS:
        try:
            return datetime.strptime(text, shape), True  # noqa: DTZ007 - a file's own wall clock
        except ValueError:
            continue
    try:
        seconds = float(text.replace(",", "."))
    except ValueError:
        return None
    # رقم بلا تاريخ: ثواني من بداية التسجيل، مش تاريخ مخترَع.
    return datetime(1970, 1, 1) + timedelta(seconds=seconds), False  # noqa: DTZ001 - elapsed time


def _parse_value(cell: str) -> Decimal | None:
    """A reading as ``Decimal``; ``None`` for an empty cell, raise for text."""
    text = cell.strip().replace(" ", "")
    if not text:
        return None
    try:
        return Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise ReaderError(
            f"خلية قيمة مش رقم: {cell.strip()[:40]!r} — القراءة وقفت بدل ما تحوّلها لصفر.",
            code="OMNI-RDR-077",
            context={"cell": cell.strip()[:40]},
        ) from None


def _refuse(path: Path, message: str, *, code: str, **extra: Any) -> ReaderError:
    """A refusal with a code, the path, and why."""
    return ReaderError(message, code=code, context={"path": str(path), **extra})


#: حدود الملف، صريحة ومكتوبة: ملف قياس أكبر من كده بيتقسم، مش بيتقرا كله.
#: الملف كان بيتقرا `read_bytes()` مرة واحدة وكل صفوفه في قايمة، فملف 76 ميجا
#: (مليوني صف) كان بيقتل البرنامج على جهاز ٢ جيجا.
MAX_COLUMNS = 64
MAX_ROWS = 1_000_000
MAX_ESTIMATED_BYTES = 512 * 1024 * 1024
#: تكلفة القراءة الواحدة في الذاكرة، **مقاسة** مش مخمّنة: 900 ألف صف / 4 أعمدة
#: (2.7 مليون قراءة) وصلت ذروة 946 ميجا، يعني ~320 بايت للقراءة (Decimal +
#: datetime + مراجع القوايم + سطر CSV). الرقم القديم (96) كان بيسمح بملف ياخد
#: قرابة جيجا وهو «جوه» السقف.
BYTES_PER_READING = 320
#: بايتات أول الملف اللي منها بيحدد الترميز والفاصل. مش الملف كله.
SAMPLE_BYTES = 64 * 1024


def _sample(path: Path) -> bytes:
    """أول بايتات الملف، للترميز والفاصل بس."""
    with path.open("rb") as handle:
        return handle.read(SAMPLE_BYTES)


def _refuse_too_big(path: Path, message: str, *, code: str, **extra: Any) -> ReaderError:
    return _refuse(path, message, code=code, **extra)


def _table(path: Path, encoding: str | None) -> tuple[list[list[str]], str, str]:
    """الصفوف، والفاصل، والترميز — بستريم وبحدود، مش بقراءة الملف كله.

    القراءة ستريم سطر ورا سطر، والحدود بتوقف الملف اللي مش هيتقرا على الجهاز:
    أعمدة كتير، صفوف أكتر من ``MAX_ROWS``، أو تقدير ذاكرة فوق
    ``MAX_ESTIMATED_BYTES``. الرفض بكود ورسالة، قبل ما الذاكرة تخلص.
    """
    head = _sample(path)
    _text, used = _decode(head)
    if encoding:
        used = encoding
    delimiter = _delimiter(_text)
    rows: list[list[str]] = []
    estimated = 0
    try:
        with path.open("r", encoding=used, errors="replace", newline="") as handle:
            for row in csv.reader(handle, delimiter=delimiter):
                if not any(cell.strip() for cell in row):
                    continue
                if len(row) > MAX_COLUMNS:
                    raise _refuse_too_big(
                        path,
                        f"الملف فيه {len(row)} عمود في صف واحد، والحد {MAX_COLUMNS}. "
                        "ده مش ملف قياس؛ اقصّ الأعمدة الزايدة أو قسّم الملف.",
                        code="OMNI-RDR-079",
                        columns=len(row),
                    )
                rows.append(row)
                # سطر العناوين مش صف قراءة: الحد على صفوف البيانات.
                data_rows = len(rows) - 1
                if len(rows) == 1:
                    # تقدير الذاكرة من عرض العناوين × الصفوف، وبيتحدّث مع كل صف.
                    estimated = len(row)
                if data_rows > MAX_ROWS:
                    raise _refuse_too_big(
                        path,
                        f"الملف فيه أكتر من {MAX_ROWS:,} صف، والحد ده مقصود: "
                        "قسّمه على فترات واقرأ كل فترة لوحدها.",
                        code="OMNI-RDR-079",
                        rows=MAX_ROWS,
                    )
                if data_rows and data_rows % 10_000 == 0:
                    estimate = estimated * data_rows * BYTES_PER_READING
                    if estimate > MAX_ESTIMATED_BYTES:
                        raise _refuse_too_big(
                            path,
                            "الملف كبير أكتر من ميزانية الذاكرة المقاسة للقراءة "
                            f"(تقدير {estimate // (1024 * 1024)} ميجا). قسّمه على فترات.",
                            code="OMNI-RDR-080",
                            rows=data_rows,
                            columns=estimated,
                        )
    except csv.Error as broken:
        # بايتات مش نص منسّق: الملف مش جدول قياس، والرد كود مش استثناء خام.
        raise _refuse(
            path,
            "الملف مش نص منسّق (CSV): مش قادر يتقسم لصفوف وأعمدة.",
            code="OMNI-RDR-077",
            detail=str(broken)[:160],
        ) from broken
    return rows, delimiter, used


def _time_column(path: Path, header: list[str]) -> int:
    """The index of the time column, or a coded refusal when the file has none."""
    for index, name in enumerate(header):
        if _is_time_header(name):
            return index
    raise _refuse(
        path,
        "مفيش عمود وقت في الملف. عمود الوقت لازم يكون اسمه Time أو التاريخ أو الزمن.",
        code="OMNI-RDR-077",
        header=header[:12],
    )


@dataclass(slots=True)
class _Collected:
    """What the body rows produced: the times, and the readings per column."""

    times: list[tuple[datetime, bool]]
    readings: dict[int, list[Reading]]
    missing: dict[int, int]


def _collect(
    path: Path, rows: list[list[str]], time_index: int, value_indexes: list[int]
) -> _Collected:
    """Walk the body once: parse every time, then every reading under it."""
    found = _Collected(
        times=[],
        readings={index: [] for index in value_indexes},
        missing=dict.fromkeys(value_indexes, 0),
    )
    for number, row in enumerate(rows[1:], start=2):
        cell = row[time_index] if time_index < len(row) else ""
        parsed_time = _parse_time(cell)
        if parsed_time is None:
            raise _refuse(
                path,
                f"خلية وقت مش مقروءة في السطر {number}: {cell.strip()[:40]!r}",
                code="OMNI-RDR-077",
                line=number,
            )
        found.times.append(parsed_time)
        for index in value_indexes:
            value = _parse_value(row[index] if index < len(row) else "")
            if value is None:
                found.missing[index] += 1
                continue
            found.readings[index].append(
                Reading(at=parsed_time[0], value=value, absolute=parsed_time[1])
            )
    return found


def _channels(header: list[str], found: _Collected) -> list[Channel]:
    """One channel per value column that carries at least one reading."""
    channels: list[Channel] = []
    for index, readings in found.readings.items():
        if not readings:
            continue
        name, unit = _split_unit(header[index])
        channels.append(
            Channel(
                name=name or f"عمود {index + 1}",
                unit=unit,
                readings=tuple(readings),
                missing=found.missing[index],
            )
        )
    return channels


def _notes(channels: list[Channel], found: _Collected, absolute: bool) -> tuple[str, ...]:
    """The three things the user has to know before trusting the numbers."""
    warnings: list[str] = []
    if not absolute:
        warnings.append("الوقت نسبي من بداية التسجيل: الملف مفيهوش تاريخ، فمفيش تاريخ اتخترع.")
    without_unit = [channel.name for channel in channels if not channel.unit]
    if without_unit:
        warnings.append(
            "الملف مش محدد وحدة للقنوات: " + " · ".join(without_unit) + " — مفيش وحدة اتخترعت."
        )
    missing_total = sum(found.missing.values())
    if missing_total:
        warnings.append(
            count_of(missing_total, "imports.measurement.cells", latin=True)
            + " قراءة فاضية اتجاهلت (مش صفر)."
        )
    return tuple(warnings)


def read_measurement_csv(path: Path, *, encoding: str | None = None) -> Measurement:
    """Read a delimited measurement export into channels of readings.

    Raises ``ReaderError`` with ``OMNI-RDR-077`` when there is no time column or a
    value cell is not a number, and ``OMNI-RDR-078`` when the file has no rows.
    """
    path = Path(path)
    rows, delimiter, used = _table(path, encoding)
    if len(rows) < MIN_ROWS:
        raise _refuse(
            path,
            "الملف مفيهوش صفوف قراءات بعد سطر العناوين.",
            code="OMNI-RDR-078",
            rows=len(rows),
        )
    header = [cell.strip() for cell in rows[0]]
    time_index = _time_column(path, header)
    value_indexes = [index for index in range(len(header)) if index != time_index]
    if not value_indexes:
        raise _refuse(
            path, "الملف فيه عمود وقت ومفيش أي عمود قراءات.", code="OMNI-RDR-077", header=header
        )
    found = _collect(path, rows, time_index, value_indexes)
    channels = _channels(header, found)
    if not channels:
        raise _refuse(
            path,
            "كل خلايا القراءات فاضية، فمفيش قناة فيها قراءة واحدة.",
            code="OMNI-RDR-078",
            columns=len(value_indexes),
        )
    absolute = all(flag for _at, flag in found.times)
    return Measurement(
        source=path.name,
        channels=tuple(channels),
        delimiter=delimiter,
        encoding=used,
        absolute_time=absolute,
        warnings=_notes(channels, found, absolute),
    )
