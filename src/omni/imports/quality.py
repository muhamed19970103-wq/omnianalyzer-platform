"""بوابة الجودة على مسار الاستيراد: تطبيع النص ثم تحقّق، قبل ما الملف يدخل.

القراءة بتقول «الملف اتقرأ». البوابة دي بتقول «الملف اقرأ وفهمنا اللي جواه»:
كل خلية نصية بتعدّي على `normalization.pipeline.normalize_field` (تطبيع عربي:
تشكيل، مسافات، أرقام هندية، تطويل)، وكل عمود لازم يكون فيه قيمة في كل صف
بيعدّي على `validation.checks.check_required`.

النتيجة تروح كملاحظات عربية على المعاينة، لأن المستخدم لازم يشوف إن الملف
عدّى على تحقق، وإن عددًا من الخلايا اتغيّر شكله، مش يفتكر إن القراءة الخام هي
اللي دخلت.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from omni.normalization.numbers import read_number
from omni.normalization.pipeline import FieldPolicy, normalize_field
from omni.validation.checks import check_required
from omni.validation.findings import Finding

__all__ = ["ImportQuality", "check_rows"]

#: أقصى عدد خلايا يتم تطبيعها في المعاينة؛ المعاينة بتقرأ صفوفًا قليلة أصلًا،
#: والسقف ده بيمنع ملفًا ضخمًا من إنه يبطّئ شاشة الاستيراد.
MAX_NORMALIZED_CELLS = 600

#: الحقل النصي في سياسة التطبيع، لما الخلية ما تكونش رقم.
TEXT_KIND = "text"


def _cell_kind(value: str) -> str:
    """نوع الحقل اللي الخلية بتحمله فعلًا: رقم، مبلغ، أو نص.

    كل خلية كانت بتتطبّع كنص، فقارئ الأرقام ما كانش بيوصل لمسار المعاينة أصلًا:
    «12.5%» و«1,234.50» كانوا بيعدّوا كنص، والتحقق ما كانش شايف فيهم رقم.
    """
    if value.isascii() and value.isdigit():
        # The reader would answer «number» for this and nothing else, and a wide file
        # is mostly digits: reading every cell of a 400,000-cell row cost 3.3 s.
        return "number"
    reading = read_number(value)
    if reading.value is None:
        return "text"
    # A percent is still a number to the gate; the «%» stays in the displayed text,
    # and the key is the value the reader measured.
    return "money" if reading.currency else "number"


@dataclass(frozen=True, slots=True)
class ImportQuality:
    """ما جرى على الملف قبل عرضه: تطبيع وتحقّق."""

    preview_rows: int
    columns: int
    normalized_cells: int = 0
    normalized_columns: tuple[str, ...] = ()
    #: أرقام الصفوف اللي فيها خلايا بعدد مختلف عن الأعمدة (فاصلة آلاف مش مقتبسة).
    ragged_rows: tuple[int, ...] = ()
    findings: tuple[Finding, ...] = ()
    #: الصفوف كما هي في الملف: اللي بيتعرض للمستخدم.
    rows: tuple[tuple[Any, ...], ...] = ()
    #: نفس الصفوف بمفاتيح المطابقة: للربط والمقارنة، مش للعرض.
    keys: tuple[tuple[Any, ...], ...] = ()

    @property
    def ok(self) -> bool:
        """هل الملف نضيف: مفيش خلية اتغيرت ومفيش مخالفة تحقّق."""
        return self.normalized_cells == 0 and not self.findings

    def notes_ar(self) -> tuple[str, ...]:
        """جُمل عربية تُضاف لملاحظات المعاينة."""
        notes: list[str] = []
        if self.normalized_cells:
            columns = "، ".join(self.normalized_columns)
            notes.append(f"طُبّع {self.normalized_cells} خلية في: {columns}")
        if self.ragged_rows:
            rows = "، ".join(str(number) for number in self.ragged_rows)
            notes.append(
                f"الصفوف {rows} فيها خلايا أكتر من الأعمدة — القيمة غالبًا اتقسمت "
                f"على فاصلة آلاف؛ الأرقام اللي في الصف مش مبلغ كامل"
            )
        if self.findings:
            notes.append(f"التحقّق وجد {len(self.findings)} مخالفة قبل الاستيراد")
        if not notes:
            notes.append("التحقّق والتطبيع مرّا على الملف ولم يتغيّر شيء")
        return tuple(notes)


def _key_of(row: Sequence[Any]) -> list[Any]:
    """The match key of one row: the normalized text of each cell it holds."""
    return [
        normalize_field("", value, FieldPolicy(kind=_cell_kind(value))).value  # type: ignore[arg-type]
        if isinstance(value, str) and value
        else value
        for value in row
    ]


def check_rows(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> ImportQuality:
    """طبّع النص وتحقّق من الحقول المطلوبة على صفوف المعاينة."""
    names = [str(name) for name in columns]
    normalized_cells = 0
    changed: list[str] = []
    budget = MAX_NORMALIZED_CELLS
    cleaned: list[tuple[Any, ...]] = []
    keys: list[tuple[Any, ...]] = []

    for row in rows:
        cells: list[Any] = []
        for index, value in enumerate(row):
            if budget <= 0 or not isinstance(value, str) or not value:
                cells.append(value)
                continue
            budget -= 1
            name = names[index] if index < len(names) else ""
            kind = _cell_kind(value)
            policy = FieldPolicy(kind=kind)  # type: ignore[arg-type]
            field = normalize_field(name, value, policy)
            if str(field.value) != value:
                normalized_cells += 1
                if name not in changed:
                    changed.append(name)
            # اللي بيتعرض هو نص الملف، مش مفتاح المطابقة: «أرباح» مش «ارباح»،
            # و«تسوية» مش «تسويه». المفتاح بيتحسب ويتعدّ، وما بيتعرضش.
            cells.append(value)
        cleaned.append(tuple(cells))
        keys.append(tuple(_key_of(row)))

    ragged = tuple(position for position, row in enumerate(rows, start=1) if len(row) != len(names))
    as_dicts = [
        {names[index]: value for index, value in enumerate(row) if index < len(names)}
        for row in rows
    ]
    findings: list[Finding] = []
    for name in names:
        if not name:
            continue
        findings.extend(check_required(as_dicts, name, subject="preview"))

    return ImportQuality(
        preview_rows=len(rows),
        columns=len(names),
        normalized_cells=normalized_cells,
        normalized_columns=tuple(changed),
        ragged_rows=ragged,
        findings=tuple(findings),
        rows=tuple(cleaned),
        keys=tuple(keys),
    )
