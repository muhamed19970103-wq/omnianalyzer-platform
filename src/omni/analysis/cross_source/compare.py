"""نفس الرقم من مصدرين: الصف قصاد الصف، والفرق كرقم.

`cross_source` بيقرر «الاتنين كيان واحد؟» وبيقوله بقاعدة. اللي بيقعد محمد يعمله
بالإيد حاجة تانية: بعد ما الصفين يتزوّجوا، **الفرق بين الرقمين**، والصفوف اللي
موجودة في مصدر ومش موجودة في التاني.

الوحدة دي بتعمل التلاتة من غير ما تلمس المحرك: بتقرأ الصفوف، بتسيب التزويج
للمحرك لما مفيش مفتاح، وبتستخدم `parse_amount` عشان الفرق يطلع decimal مش float.

اللي مش مفهوم بيظهر، مش بيتشال: كل تحذير من `ExtractionReport` بيتعلّق بالصف،
لأن الصف الغامض هو اللي بيتدور عليه في المراجعة.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from omni.analysis.cross_source.adapters import from_mapping, report_warnings
from omni.analysis.cross_source.amounts import parse_amount
from omni.analysis.cross_source.engine import MatchEngine
from omni.analysis.cross_source.records import SourceKind, SourceStamp
from omni.branding.catalog import t
from omni.core.sql_ident import quote_name

__all__ = [
    "STATUS_DIFFERS",
    "STATUS_ONLY_LEFT",
    "STATUS_ONLY_RIGHT",
    "STATUS_SAME",
    "STATUS_TOTAL",
    "STATUS_UNREADABLE",
    "RowComparison",
    "SourceComparison",
    "SourceSpec",
    "compare_sources",
    "normalise_key",
    "total_notes",
    "total_row_index",
]

#: الرقمين موجودين والفرق مش صفر — قلب الشاشة.
STATUS_DIFFERS = "differs"
#: الرقمين موجودين والفرق صفر.
STATUS_SAME = "same"
#: الصف موجود في المصدر الأول بس — أخطر حالة في المراجعة.
STATUS_ONLY_LEFT = "only_left"
#: الصف موجود في المصدر التاني بس.
STATUS_ONLY_RIGHT = "only_right"
#: الصف متزوّج بس خانة المبلغ مش رقم — بتظهر بتحذير، مش بتتشال.
STATUS_UNREADABLE = "unreadable"
#: صف إجمالي كتبه الملف بنفسه. بيظهر في الجدول زي ما هو في الملف، ومش بيدخل في
#: مجموع ولا فرق ولا عدّاد: الإجمالي مش صف بيانات، وحسابه مع الصفوف بيضاعفه.
STATUS_TOTAL = "total"


@dataclass(frozen=True)
class SourceSpec:
    """مصدر واحد زي ما الشاشة بتعرفه: عرض، وعمود مبلغ، ومفتاح اختياري."""

    label: str
    view: str
    amount_column: str
    key_column: str = ""
    #: مفتاح من أكتر من عمود: «رقم الفاتورة + كود العميل» بيميّز الصف اللي
    #: المفتاح الواحد بيلخبطه. لو موجود بيغلب `key_column`.
    key_columns: tuple[str, ...] = ()
    kind: SourceKind = SourceKind.EXCEL
    #: عمود بيقول مكان الصف في الملف الأصلي (صفحة في PDF، رقم صف في الشيت).
    #: لو مش محدد، رقم الصف في العرض هو اللي بيتكتب — أضعف، بس أصدق من سكوت.
    location_column: str = ""

    @property
    def keys(self) -> tuple[str, ...]:
        """أعمدة المفتاح اللي التزويج بيستخدمها فعلاً."""
        if self.key_columns:
            return tuple(name for name in self.key_columns if name)
        return (self.key_column,) if self.key_column else ()

    def stamp(self, location: str) -> SourceStamp:
        """مكان القراءة اللي بيتكتب في المحرك عشان القرار يفضل قابل للتتبع."""
        return SourceStamp(kind=self.kind, uri=self.view, location=location)


@dataclass(frozen=True)
class RowComparison:
    """صف واحد بعد التزويج: القيمتين والفرق والحالة."""

    key: str
    status: str
    left: Decimal | None = None
    right: Decimal | None = None
    difference: Decimal | None = None
    warnings: tuple[str, ...] = ()
    #: تحذيرات كل ناحية لوحدها: السطر فوق الجدول بيعدّ صفوف المصدر الواحد،
    #: ومجموع الاتنين في `warnings` بيفضل زي ما هو للعرض في خلية الصف.
    left_warnings: tuple[str, ...] = ()
    right_warnings: tuple[str, ...] = ()
    #: مكان الصف في كل مصدر، عشان القارئ يوصله بدل ما يدوّر عليه بنفسه.
    left_location: str = ""
    right_location: str = ""
    #: The file labels this row as a total, but it is not the one total row at the
    #: end, so the row stays where it is instead of being turned into a total row.
    #: It is out of the totals and out of the difference all the same: a total
    #: counted as data is counted twice.
    is_total: bool = False

    @property
    def differs(self) -> bool:
        """الرقمين موجودين والفرق مش صفر."""
        return self.status == STATUS_DIFFERS

    @property
    def where(self) -> str:
        """مكان الفرق: المصدرين اللي الصف موجود فيهم، واللي مش موجود مش مكتوب."""
        return "، ".join(
            location for location in (self.left_location, self.right_location) if location
        )


@dataclass(frozen=True)
class GapLine:
    """صف واحد وأثره في الفرق الكلي: بالموجب لو زوّد، بالسالب لو نقّص."""

    key: str
    contribution: Decimal
    status: str
    where: str
    #: اسم الصف اللي بيتقال للمستخدم. التزويج من غير مفتاح بيسمّي الصفوف بأرقام
    #: داخلية زي `sales#0`، والاسم ده مالوش معنى بره البرنامج: المحاسب عايز
    #: يعرف الفرق جاي من أنهي ملف وأنهي صف.
    label: str = ""


@dataclass(frozen=True)
class Totals:
    """إجمالي مصدرين والفرق بينهم، بعدد الصفوف اللي دخلت في كل إجمالي."""

    left: Decimal
    right: Decimal
    difference: Decimal
    rows_left: int
    rows_right: int


@dataclass(frozen=True)
class SourceComparison:
    """حصيلة مقارنة مصدرين، وحساب كل حالة."""

    left: SourceSpec
    right: SourceSpec
    rows: tuple[RowComparison, ...] = ()
    #: التحذيرات اللي مالهاش صف بعينه (عمود مش مفهوم في المصدر كله).
    notes: tuple[str, ...] = field(default=())
    #: أعمدة المحوّل مش فاهمها في كل مصدر: بتتقال مرة واحدة، مش صف صف.
    unmapped_left: tuple[str, ...] = ()
    unmapped_right: tuple[str, ...] = ()

    @property
    def counts(self) -> dict[str, int]:
        """كم صف في كل حالة."""
        found = {
            STATUS_DIFFERS: 0,
            STATUS_SAME: 0,
            STATUS_ONLY_LEFT: 0,
            STATUS_ONLY_RIGHT: 0,
            STATUS_UNREADABLE: 0,
        }
        for row in self.rows:
            if row.status == STATUS_TOTAL or row.is_total:
                continue
            found[row.status] = found.get(row.status, 0) + 1
        return found

    @property
    def compared(self) -> int:
        """عدد الصفوف اللي اتزوجت فعلًا."""
        return sum(1 for row in self.rows if row.status in (STATUS_DIFFERS, STATUS_SAME))

    @property
    def totals(self) -> Totals:
        """إجمالي كل مصدر والفرق بينهم: الرقم اللي بيتقال قبل الصفوف.

        الفرق الكلي هو إجمالي الأول ناقص إجمالي التاني، وبيساوي مجموع فروق
        الصفوف اللي اتزوجت — عشان القارئ يقدر يوصل من الرقم الكبير للصفوف.
        """
        data = [row for row in self.rows if row.status != STATUS_TOTAL and not row.is_total]
        left = sum((row.left for row in data if row.left is not None), Decimal("0"))
        right = sum((row.right for row in data if row.right is not None), Decimal("0"))
        return Totals(
            left=left,
            right=right,
            difference=left - right,
            rows_left=sum(1 for row in data if row.left is not None),
            rows_right=sum(1 for row in data if row.right is not None),
        )


def normalise_key(value: object) -> str:
    """المفتاح زي ما بيتقارن: من غير مسافات زيادة، وحروف صغيرة للاتيني."""
    text = "" if value is None else str(value)
    return " ".join(text.split()).casefold()


def _rows(connection: Any, view: str) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """اقرأ العرض كله بأسماء أعمدته، ومكان كل صف في الملف اللي جاي منه.

    المكان هو رقم الصف في الملف الأصلي: أول صف فيه عناوين الأعمدة، فالبيانات
    بتبدأ من 2. من غيره الشاشة بتقول «فيه فرق 120» وما بتقولش فين.
    """
    # اسم العرض جاي من قايمة الشاشة ومقتبس، مش نص حر من المستخدم.
    cursor = connection.execute(f"SELECT * FROM {quote_name(view)}")  # noqa: S608
    columns = [item[0] for item in cursor.description]
    rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
    # الرقم بس؛ الكلمة اللي جنبه («صف»/«صفحة») بتتكتب في `_place` مع اسم
    # المصدر، عشان الشاشة تقول «sales صف 3» مش «sales!row 3».
    locations = [str(index + 2) for index in range(len(rows))]
    return columns, rows, locations


def _place(spec: SourceSpec, number: str, *, page: bool) -> str:
    """المكان بالكلام اللي المحاسب بيقوله: «sales صف 3» · «invoice صفحة 2»."""
    unit = t(
        "shell.cross_source.place.page" if page else "shell.cross_source.place.row",
        number=number,
    )
    return f"{spec.label or spec.view} {unit}"


def _location(spec: SourceSpec, row: Mapping[str, Any], fallback: str) -> str:
    """مكان الصف: عمود المكان اللي المستخدم حدده، وإلا رقمه في العرض.

    عمود المكان في PDF بيقول الصفحة، وفي الشيت بيقول رقم الصف — والكلمة بتتبع
    نوع المصدر، عشان «صفحة» متتكتبش على صف في جدول.
    """
    if spec.location_column:
        marked = " ".join(str(row.get(spec.location_column) or "").split())
        if marked:
            # رقم صافي (صفحة ٢ في PDF): الكلمة بتتكتب معاه. قيمة جاهزة زي
            # «صفحة 7» بتتكتب زي ما هي مع اسم المصدر، من غير كلمة زيادة.
            if marked.isdigit():
                return _place(spec, marked, page=spec.kind is SourceKind.PDF)
            return f"{spec.label or spec.view} {marked}"
    return _place(spec, fallback, page=False)


def _amount(value: object) -> tuple[Decimal | None, str, bool]:
    """اقرأ المبلغ: النص بـ`parse_amount`، والرقم زي ما هو.

    الرقم اللي جاي float بيتحوّل من أقصر صيغة عشرية ليه، والصف بيقول إن ده حصل
    بدل ما يعدّي في صمت.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "", False
    if isinstance(value, bool):
        return None, str(value), False
    # float مش فلوس: بيتحوّل من أقصر صيغة عشرية ليه، والصف بيقول إن ده حصل.
    if isinstance(value, (Decimal, int, float)):
        exact = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
        return exact, "", isinstance(value, float)
    if not isinstance(value, str):
        # القيمة مش نص: نفس نتيجة النص اللي مااتقراش، من غير ما نرمي استثناء.
        return None, f"{value}", False
    try:
        return parse_amount(value).amount, "", False
    except Exception:
        return None, f"{value}", False


#: تحذيرات بتخص قراءة الحقول، مش التزويج. دي بتوصل للمستخدم حتى لما يختار
#: مفتاح: «الرقم الضريبي اتقرا بالشمارة» مش ضوضاء على التزويج، ده رقم في
#: الجدول محتاج مراجعة قبل ما يتعتمد.
_READ_WARNINGS: tuple[str, ...] = (
    "inferred_column:",
    "inferred_shape:",
    "duplicate_field:",
    "amount:",
    "float:",
    "unreadable:",
    # عملة مش معروفة في الملف: الرقم اتقري، بس مش بعملته. ده مش ضوضاء على
    # التزويج — ده رقم في الجدول المراجع محتاج يشوفه قبل ما يعتمده.
    "unknown_currency:",
    "field_not_number:",
    "label_twice:",
)


def _read_warnings(warnings: tuple[str, ...], *, everything: bool) -> tuple[str, ...]:
    """تحذيرات المحوّل اللي بتوصل للمستخدم: كلها من غير مفتاح، وقراءة الحقول بس مع مفتاح."""
    if everything:
        return warnings
    return tuple(warning for warning in warnings if warning.startswith(_READ_WARNINGS))


#: كلمات صف الإجمالي. المصدر بيكتبها في عمود مش عمود المبلغ.
_TOTAL_WORDS: tuple[str, ...] = (
    "الإجمالي",
    "الاجمالي",
    "اجمالي",
    "إجمالي",
    "المجموع",
    "مجموع",
    "الصافي",
    "total",
    "grand total",
    "sum",
)


def _total_label(spec: SourceSpec, row: Mapping[str, Any]) -> str:
    """الكلمة اللي بتقول إن الصف ده إجمالي، من أي عمود غير عمود المبلغ."""
    words = {word.casefold() for word in _TOTAL_WORDS}
    for name, value in row.items():
        if name == spec.amount_column:
            continue
        text = str(value).strip()
        if text and text.casefold() in words:
            return text
    return ""


def total_row_index(spec: SourceSpec, rows: Sequence[Mapping[str, Any]]) -> int | None:
    """فهرس صف الإجمالي، بس في الحالة الواضحة: صف واحد وآخر صف في الملف.

    إجمالي في نص الملف معناه إجماليات فرعية، وأكتر من صف إجمالي معناه إن فيه
    قراءة تانية للشيت. الحالتين دول مش واضحين: الصفوف بتفضل صفوف بيانات زي ما
    هي، والغموض بيتقال في `notes` بدل ما نتخمّن أنهي صف هو الإجمالي.
    """
    found = [index for index, row in enumerate(rows) if _total_label(spec, row)]
    if len(found) == 1 and found[0] == len(rows) - 1:
        return found[0]
    return None


def total_row_indexes(spec: SourceSpec, rows: Sequence[Mapping[str, Any]]) -> list[int]:
    """Every row the file itself labels as a total, wherever it sits.

    ``total_row_index`` answers the narrow question «is this the one total row, at
    the end?». This one answers «which rows are totals at all», which is what the
    totals and the difference need: a total row left in the data is counted twice,
    once as itself and once as the sum of the rows above it.
    """
    return [index for index, row in enumerate(rows) if _total_label(spec, row)]


def total_notes(spec: SourceSpec, rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """إجمالي الملف اللي مش في الحالة الواضحة: بيتقال، ومش بيتحسب."""
    found = [index for index, row in enumerate(rows) if _total_label(spec, row)]
    if not found:
        return []
    label = spec.label or spec.view
    if len(found) > 1:
        return [f"total:{label}={len(found)}"]
    if found[0] != len(rows) - 1:
        # رقم الصف في الملف: أول صف فيه عناوين الأعمدة.
        return [f"total_place:{label}={found[0] + 2}"]
    return []


def declared_totals(connection: Any, spec: SourceSpec) -> tuple[tuple[str, Decimal], ...]:
    """إجمالي مكتوب في صف جوه المصدر، لو الملف قاله بشكل واضح.

    بيرجّع (اسم المصدر، المبلغ) لصف الإجمالي الوحيد اللي في آخر الملف. ده
    **اقتراح** للمستخدم: الرقم اللي الشاشة كلها بتتبني عليه ما يتكتبش في الخانة
    لوحده، لأن مصدر غلط أو عمود متخمّن بيخلّي الفرق كله غلط من غير ما حد يعرف.
    """
    _columns, rows, _places = _rows(connection, spec.view)
    index = total_row_index(spec, rows)
    if index is None:
        return ()
    value, _bad, _from_float = _amount(rows[index].get(spec.amount_column))
    if value is None:
        return ()
    return ((spec.label or spec.view, value),)


def _warnings(row: Mapping[str, Any], spec: SourceSpec) -> tuple[str, ...]:
    """اللي المحوّل شافه ناقص أو غامض، مكتوب على الصف مش متشال."""
    try:
        _record, report = from_mapping(row, source=spec.stamp("row"))
    except Exception as error:  # محوّل رفض الصف: الصف بيفضل ظاهر بسببه
        return (f"unreadable:{error}",)
    return report_warnings(report)


def _unmapped(rows: Sequence[Mapping[str, Any]], spec: SourceSpec) -> tuple[str, ...]:
    """أعمدة المصدر اللي المحوّل مش عارفها، من أول صف — الشكل واحد للعرض كله."""
    if not rows:
        return ()
    try:
        _record, report = from_mapping(rows[0], source=spec.stamp("columns"))
    except Exception:  # المحوّل رفض الصف: التحذير بيطلع على الصف نفسه
        return ()
    # العمودين اللي المقارنة نفسها شغالة عليهم (المبلغ والمفتاح) مفهومين، حتى لو
    # محوّل الكيانات مش عارفهم؛ ذكرهم هنا بيوهم إن فيه حاجة مش مفهومة.
    used = {spec.amount_column, *spec.keys}
    return tuple(column for column in report.unmapped_columns if column not in used)


def _difference(left: Decimal | None, right: Decimal | None) -> Decimal | None:
    """الفرق = sales − invoice، والصف اللي في ناحية واحدة بيفرقه بمبلغه.

    900 في sales بس = +900.00، و120 في invoice بس = −120.00. من غير كده عمود
    الفرق مايجمعش على الفرق الكلي، والمحاسب يلف يدوّر على فرق مش موجود.
    """
    if left is None and right is None:
        return None
    return (left or Decimal("0")) - (right or Decimal("0"))


def _pair_by_key(
    left_rows: Sequence[Mapping[str, Any]],
    right_rows: Sequence[Mapping[str, Any]],
    left: SourceSpec,
    right: SourceSpec,
) -> tuple[list[tuple[str, Mapping[str, Any] | None, Mapping[str, Any] | None]], list[str]]:
    """زوّج على المفتاح اللي اختاره محمد، وسيب اللي مالوش قسيم ظاهر.

    المفتاح ممكن يبقى أكتر من عمود: «رقم الفاتورة» لوحده بيلخبط صفين لما نفس
    الرقم متكرر في شهرين، و«رقم الفاتورة + كود العميل» بيميّزهم.
    """
    pairs: list[tuple[str, Mapping[str, Any] | None, Mapping[str, Any] | None]] = []
    notes: list[str] = []
    right_index: dict[str, list[Mapping[str, Any]]] = {}
    for row in right_rows:
        right_index.setdefault(_pair_key(row, right.keys), []).append(row)
    used: set[int] = set()
    for row in left_rows:
        raw = _key_text(row, left.keys)
        key = _pair_key(row, left.keys)
        matches = right_index.get(key, [])
        if not matches:
            pairs.append((raw, row, None))
            continue
        partner = matches[0]
        used.add(id(partner))
        if len(matches) > 1:
            # التنبيه بيتكلم عن الصف اللي المراجع شايفه. مفتاح التزويج (`key`)
            # مطبَّع بحروف صغيرة، وبيوصل العمودين بحرف فاصل، فلو اتبنى منه
            # التنبيه الشاشة بتعرض حرف تحكم ورقم فاتورة بحروف تانية.
            notes.append(f"duplicate:{raw}")
        pairs.append((raw, row, partner))
    for row in right_rows:
        if id(row) not in used:
            pairs.append((_key_text(row, right.keys), None, row))
    return pairs, notes


def _key_text(row: Mapping[str, Any], columns: Sequence[str]) -> str:
    """المفتاح زي ما بيتكتب للمستخدم: قيم الأعمدة جنب بعض."""
    parts = []
    for column in columns:
        value = row.get(column)
        parts.append("" if value is None else str(value).strip())
    return " · ".join(parts)


def _pair_key(row: Mapping[str, Any], columns: Sequence[str]) -> str:
    """المفتاح اللي التزويج بيقارن بيه: نفس النص، مطبَّع عمود عمود."""
    return "\x1f".join(normalise_key(row.get(column)) for column in columns)


def _pair_by_engine(
    left_rows: Sequence[Mapping[str, Any]],
    right_rows: Sequence[Mapping[str, Any]],
    left: SourceSpec,
    right: SourceSpec,
    *,
    left_locations: Sequence[str],
    right_locations: Sequence[str],
) -> tuple[list[tuple[str, Mapping[str, Any] | None, Mapping[str, Any] | None]], list[str]]:
    """مفيش مفتاح: المحرك هو اللي يزوّج، وإحنا بنقرا نتيجته بس."""
    left_ids = {f"{left.view}#{index}": row for index, row in enumerate(left_rows)}
    right_ids = {f"{right.view}#{index}": row for index, row in enumerate(right_rows)}
    # مكان كل صف في الملف اللي جاي منه، بنفس الترقيم اللي الجدول بيعرضه.
    left_places = {f"{left.view}#{index}": place for index, place in enumerate(left_locations)}
    right_places = {f"{right.view}#{index}": place for index, place in enumerate(right_locations)}
    records = []
    for record_id, row in left_ids.items():
        record, _report = from_mapping(row, source=left.stamp(record_id), record_id=record_id)
        records.append(record)
    for record_id, row in right_ids.items():
        record, _report = from_mapping(row, source=right.stamp(record_id), record_id=record_id)
        records.append(record)

    def _name_of(record_id: str) -> str:
        """اسم الصف اللي بيتقال للمستخدم، مش مُعرِّف المحرك `sales#0`.

        المكان هو رقم الصف في الملف (`sales صف 3`)، زي سطر الفرق بالظبط.
        """
        if record_id in left_ids:
            return _location(left, left_ids[record_id], left_places.get(record_id, ""))
        if record_id in right_ids:
            return _location(right, right_ids[record_id], right_places.get(record_id, ""))
        return record_id

    reconciliation = MatchEngine().reconcile(records)
    pairs: list[tuple[str, Mapping[str, Any] | None, Mapping[str, Any] | None]] = []
    notes: list[str] = []
    paired_left: set[str] = set()
    paired_right: set[str] = set()
    for cluster in reconciliation.clusters:
        lefts = [item for item in cluster if item in left_ids]
        rights = [item for item in cluster if item in right_ids]
        if len(lefts) > 1 or len(rights) > 1:
            # مجموعة فيها أكتر من صف من نفس المصدر: التزويج مش واضح، وبنقولها.
            # الأسماء اللي في الملف، مش معرّفات المحرك: التنبيه ده بيوصل سطر
            # التحذير على الشاشة، و«sales#0» مش صف يدوّر عليه المحاسب.
            notes.append("cluster:" + "، ".join(_name_of(record_id) for record_id in cluster))
        for position, left_id in enumerate(lefts):
            if position < len(rights):
                right_id = rights[position]
                paired_left.add(left_id)
                paired_right.add(right_id)
                pairs.append((left_id, left_ids[left_id], right_ids[right_id]))
            else:
                paired_left.add(left_id)
                pairs.append((left_id, left_ids[left_id], None))
    for record_id, row in left_ids.items():
        if record_id not in paired_left:
            pairs.append((record_id, row, None))
    for record_id, row in right_ids.items():
        if record_id not in paired_right:
            pairs.append((record_id, None, row))
    return pairs, notes


def _status(
    left_row: Mapping[str, Any] | None,
    right_row: Mapping[str, Any] | None,
    left: Decimal | None,
    right: Decimal | None,
) -> str:
    """حالة الصف: في مصدر لوحده، متزوّج بفرق، متزوّج مطابق، أو مش مقروء."""
    if left_row is None:
        return STATUS_ONLY_RIGHT
    if right_row is None:
        return STATUS_ONLY_LEFT
    if left is None or right is None:
        return STATUS_UNREADABLE
    return STATUS_SAME if left == right else STATUS_DIFFERS


def compare_sources(
    connection: Any,
    left: SourceSpec,
    right: SourceSpec,
) -> SourceComparison:
    """قارن مصدرين صف قصاد صف، ورجّع الفروق والمطابق والموجود في ناحية واحدة."""
    if not left.amount_column or not right.amount_column:
        raise ValueError("كل مصدر محتاج عمود مبلغ")
    _left_columns, left_rows, left_locations = _rows(connection, left.view)
    _right_columns, right_rows, right_locations = _rows(connection, right.view)
    # الصفوف بتتزوّج بعد كده، فمكانها بيتسجّل قبل التزويج بمفتاح الهوية: الصفوف
    # نفسها عايشة لحد آخر الدالة، فالهوية مستقرة.
    left_at = {id(row): place for row, place in zip(left_rows, left_locations, strict=True)}
    right_at = {id(row): place for row, place in zip(right_rows, right_locations, strict=True)}
    # صف الإجمالي بيفضل في الجدول وبيتشال من التزويج: تزويجه بصف بيانات بيحسب
    # الإجمالي مرتين، والفرق بيطلع الإجمالي زائد المجموع.
    left_total = total_row_index(left, left_rows)
    right_total = total_row_index(right, right_rows)
    left_labelled = {id(left_rows[index]) for index in total_row_indexes(left, left_rows)}
    right_labelled = {id(right_rows[index]) for index in total_row_indexes(right, right_rows)}
    left_data = [row for index, row in enumerate(left_rows) if index != left_total]
    right_data = [row for index, row in enumerate(right_rows) if index != right_total]
    left_places = [place for index, place in enumerate(left_locations) if index != left_total]
    right_places = [place for index, place in enumerate(right_locations) if index != right_total]
    if left.keys and right.keys:
        pairs, notes = _pair_by_key(left_data, right_data, left, right)
    else:
        pairs, notes = _pair_by_engine(
            left_data,
            right_data,
            left,
            right,
            left_locations=left_places,
            right_locations=right_places,
        )
    notes.extend(total_notes(left, left_rows))
    notes.extend(total_notes(right, right_rows))

    # تحذيرات المحوّل بتخص التزويج، فبتتحسب بس لما المحرك هو اللي بيزوّج. لما
    # فيه مفتاح، المحوّل مش شغّال، وسحب تحذيراته بيدفن الفرق الحقيقي في ضوضاء.
    with_adapters = not (left.keys and right.keys)
    rows: list[RowComparison] = []
    for key, left_row, right_row in pairs:
        left_value, left_bad, left_float = (
            _amount(left_row.get(left.amount_column)) if left_row is not None else (None, "", False)
        )
        right_value, right_bad, right_float = (
            _amount(right_row.get(right.amount_column))
            if right_row is not None
            else (None, "", False)
        )
        left_warnings: list[str] = []
        right_warnings: list[str] = []
        if left_row is not None:
            left_warnings.extend(
                _read_warnings(_warnings(left_row, left), everything=with_adapters)
            )
        if right_row is not None:
            right_warnings.extend(
                _read_warnings(_warnings(right_row, right), everything=with_adapters)
            )
        if left_bad:
            left_warnings.append(f"amount:{left.amount_column}={left_bad}")
        if right_bad:
            right_warnings.append(f"amount:{right.amount_column}={right_bad}")
        if left_float:
            left_warnings.append(f"float:{left.amount_column}")
        if right_float:
            right_warnings.append(f"float:{right.amount_column}")
        warnings = [*left_warnings, *right_warnings]
        difference = _difference(left_value, right_value)
        rows.append(
            RowComparison(
                key=key,
                status=_status(left_row, right_row, left_value, right_value),
                left=left_value,
                right=right_value,
                difference=difference,
                warnings=tuple(dict.fromkeys(warnings)),
                left_warnings=tuple(dict.fromkeys(left_warnings)),
                right_warnings=tuple(dict.fromkeys(right_warnings)),
                left_location=(
                    _location(left, left_row, left_at.get(id(left_row), ""))
                    if left_row is not None
                    else ""
                ),
                right_location=(
                    _location(right, right_row, right_at.get(id(right_row), ""))
                    if right_row is not None
                    else ""
                ),
                is_total=(
                    (left_row is not None and id(left_row) in left_labelled)
                    or (right_row is not None and id(right_row) in right_labelled)
                ),
            )
        )
    # كل صف إجمالي بيرجع للجدول زي ما الملف كتبه، بعد ما خرج من كل حساب: من
    # التزويج ومن الإجمالي ومن الفرق ومن سطور الفروق. الرسالة بتقول «مش محسوب في
    # الفرق»، ولازم تبقى صح في الحالة الغامضة كمان، مش في الواضحة بس.
    if left_total is not None:
        rows.append(
            _total_comparison(left, left_rows[left_total], left_locations[left_total], side="left")
        )
    if right_total is not None:
        rows.append(
            _total_comparison(
                right, right_rows[right_total], right_locations[right_total], side="right"
            )
        )
    # الفروق الأول، وبعدها اللي في ناحية واحدة، وبعدها المطابق: الشاشة بتفتح
    # على اللي محتاج شغل، مش على اللي خلص. وإجمالي الملف آخر الجدول.
    order = {
        STATUS_DIFFERS: 0,
        STATUS_UNREADABLE: 1,
        STATUS_ONLY_LEFT: 2,
        STATUS_ONLY_RIGHT: 3,
        STATUS_SAME: 4,
        STATUS_TOTAL: 5,
    }
    rows.sort(key=lambda row: (order.get(row.status, 9), row.key))
    return SourceComparison(
        left=left,
        right=right,
        rows=tuple(rows),
        notes=tuple(dict.fromkeys(notes)),
        unmapped_left=_unmapped(left_rows, left),
        unmapped_right=_unmapped(right_rows, right),
    )


def _total_comparison(
    spec: SourceSpec, row: Mapping[str, Any], place: str, *, side: str
) -> RowComparison:
    """صف الإجمالي كما هو في الملف: ظاهر باسمه، ومالوش فرق ولا تزويج."""
    value, _bad, _from_float = _amount(row.get(spec.amount_column))
    location = _location(spec, row, place)
    return RowComparison(
        key=_total_label(spec, row) or (spec.label or spec.view),
        status=STATUS_TOTAL,
        left=value if side == "left" else None,
        right=value if side == "right" else None,
        left_location=location if side == "left" else "",
        right_location=location if side == "right" else "",
    )


def gap_lines(comparison: SourceComparison) -> tuple[GapLine, ...]:
    """الصفوف اللي بتكوّن الفرق الكلي، الأكبر أثرًا الأول.

    مجموع الأثر بيساوي الفرق الكلي بالظبط: الصف اللي في ناحية واحدة بيزوّد
    بمبلغه أو ينقّص بمبلغه، والصف المتزوج بيفرقه. الصف اللي مبلغه مش مقروء
    أثرُه صفر — بيظهر في الجدول بتحذيره، ومش بيتحسب في رقم مش مقروء.
    """
    lines: list[GapLine] = []
    for row in comparison.rows:
        if row.status == STATUS_TOTAL or row.is_total:
            # الإجمالي مش صف بيفسّر الفرق: هو الرقم اللي الفرق بيتقاس عليه، وحتى
            # لو فضل في مكانه في الجدول ما بيدخلش حساب.
            continue
        if row.difference is not None:
            contribution = row.difference
        elif row.left is not None:
            contribution = row.left
        elif row.right is not None:
            contribution = -row.right
        else:
            continue
        if contribution == 0:
            continue
        lines.append(
            GapLine(
                key=row.key,
                contribution=contribution,
                status=row.status,
                where=row.where,
                label=row_label(comparison, row),
            )
        )
    lines.sort(key=lambda line: (-abs(line.contribution), line.key))
    return tuple(lines)


def _internal_key(comparison: SourceComparison, key: str) -> bool:
    """المفتاح id عمله البرنامج: اسم العرض + «#» + رقم الصف.

    `_pair_by_engine` بيسمّي الصفوف كده لما مفيش مفتاح يزوّج بيه، و`adapters`
    بيكتب نفس الشكل في `record_id`. الشكل ده هو اللي بيتسرّب للشاشة.
    """
    for spec in (comparison.left, comparison.right):
        for prefix in (f"{spec.view}#", f"{spec.kind.value}:{spec.view}#"):
            if key.startswith(prefix) and key[len(prefix) :].isdigit():
                return True
    return False


def row_label(comparison: SourceComparison, row: RowComparison) -> str:
    """اسم الصف للمستخدم: مفتاحه لو مقروء، وإلا مكانه في الملف.

    «sales#0» مش كلام حد. المكان اللي بيتقال بدله هو اللي المستخدم عارفه: اسم
    الملف ورقم الصف («sales صف 3»)، والاسم ده هو اللي بيفسّر الفرق.
    """
    if _internal_key(comparison, row.key):
        return row.where or row.key
    return row.key


def summary_counts(comparison: SourceComparison) -> Iterable[tuple[str, int]]:
    """الحالات بعددها، للعرض في سطر واحد فوق الجدول."""
    return comparison.counts.items()
