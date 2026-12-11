"""The review queue: everything in the table that needs a person's eye.

The screen used to call only for a null or blank cell. A محاسب opens «المراجعة»
to see what needs a decision, and an empty cell is the smallest part of that: an
entry that was never posted, a date outside the period, an amount far above the
rest, and a row that looks like another row are all things the data itself
shows. Each item carries the reason it is there, and nothing here guesses a
confidence or a corrected value.

A reason with no evidence in the table is not offered: «قيد غير مرحّل» needs a
status column, «تاريخ خارج الفترة» needs a date column and a period, and a
duplicate needs the three values it repeats.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from typing import Any, Final

from omni.dataset.temporal import looks_temporal
from omni.format.numbers import number_text

REVIEW_SCAN_ROWS: Final = 200

#: سجّل بندًا في الطابور؛ يرجّع True لما الطابور يمتدّ لحدّه.
Adder = Callable[[int, str, str, str], bool]

#: أقل عدد قيم يبقى المتوسط عليها معنى؛ أقل من كده مفيش «شاذ».
OUTLIER_MIN_VALUES: Final = 4

#: كم ضعفًا للمتوسط يجعل المبلغ شاذًا. رقم معلن على الشاشة، لا سر في الكود.
OUTLIER_MULTIPLE: Final = 2.0

MISSING: Final = "قيمة ناقصة"
EMPTY_TEXT: Final = "نص فارغ"

#: أكواد الأسباب، بالترتيب الذي تُعرض به.
UNPOSTED: Final = "unposted"
MISSING_CODE: Final = "missing"
OUT_OF_PERIOD: Final = "out_of_period"
OUTLIER: Final = "outlier"
DUPLICATE: Final = "duplicate"

REASONS: Final[tuple[str, ...]] = (UNPOSTED, MISSING_CODE, OUT_OF_PERIOD, OUTLIER, DUPLICATE)

#: أسماء أعمدة الحالة كما تطلع من أودو ومن ملفات المحاسبين.
STATUS_NAMES: Final = (
    "state",
    "status",
    "posted",
    "الحالة",
    "حالة",
    "حالة القيد",
    "الترحيل",
    "مرحّل",
)

#: ما يعني «مترحّل» في عمود الحالة.
POSTED_WORDS: Final = ("posted", "done", "مرحّل", "مرحل", "مقيد", "مُرحّل")

#: أسماء أعمدة التاريخ.
#: عدد الصفوف اللي بتتفحص قبل ما نقول إن العمود تاريخ.
TEMPORAL_SAMPLE_ROWS: Final = 50

DATE_NAMES: Final = ("date", "التاريخ", "تاريخ", "تاريخ القيد", "تاريخ الترحيل")

#: أسماء أعمدة المبلغ والحساب، للشواذ والتكرار.
AMOUNT_NAMES: Final = (
    "amount",
    "value",
    "total",
    "debit",
    "credit",
    "المبلغ",
    "مبلغ",
    "القيمة",
    "مدين",
    "دائن",
    "الرصيد",
)
ACCOUNT_NAMES: Final = ("account", "code", "الحساب", "كود الحساب", "اسم الحساب", "البيان")


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """بند واحد في الطابور: الصف، العمود، كود السبب، والجملة التي تُقرأ."""

    row: int
    column: str
    code: str
    why: str


@dataclass(frozen=True, slots=True)
class OutlierRule:
    """حد الشذوذ كما يُعرض: المتوسط، والحد، والمعامل."""

    column: str
    mean: float
    limit: float
    multiple: float


def _labels(model: Any) -> list[tuple[int, str]]:
    """(رقم العمود، اسمه) لكل عمود بيانات، بلا عمود الترقيم."""
    found: list[tuple[int, str]] = []
    for column in range(model.columnCount()):
        if model.is_row_number(column):
            continue
        found.append((column, str(model.column_label(column))))
    return found


def _find(labels: Sequence[tuple[int, str]], names: Iterable[str]) -> int | None:
    """أول عمود اسمه يطابق أحد الأسماء المعروفة، وإلا لا شيء."""
    wanted = {name.strip().lower() for name in names}
    for column, label in labels:
        if label.strip().lower() in wanted:
            return column
    return None


def _as_number(value: Any) -> float | None:
    """الرقم من خلية، أو لا شيء لو مش رقم."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "").replace("٬", "")
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def _as_date(value: Any) -> date | None:
    """التاريخ من خلية نصية أو تاريخ، أو لا شيء."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                # خلية معروضة على الشاشة مالهاش منطقة زمنية، والتاريخ وحده هو المطلوب.
                return datetime.strptime(text[:10], pattern).date()  # noqa: DTZ007
            except ValueError:
                continue
    return None


def _row_value(model: Any, row: int, column: int) -> Any:
    """قيمة خلية واحدة، بلا استثناء لو الصف مش مقروء."""
    try:
        return model.raw_value(row, column)
    except Exception:  # صف مش مقروء مش سبب لوقف الطابور
        return None


def outlier_rules(model: Any, multiple: float = OUTLIER_MULTIPLE) -> list[OutlierRule]:
    """حد الشذوذ لكل عمود مبلغ، محسوبًا من البيانات المعروضة نفسها."""
    labels = _labels(model)
    rows = min(model.rowCount(), REVIEW_SCAN_ROWS)
    rules: list[OutlierRule] = []
    for column, label in labels:
        values = [
            number
            for number in (_as_number(_row_value(model, row, column)) for row in range(rows))
            if number is not None
        ]
        if len(values) < OUTLIER_MIN_VALUES:
            continue
        mean = sum(abs(value) for value in values) / len(values)
        if mean <= 0:
            continue
        if label.strip().lower() not in {name.lower() for name in AMOUNT_NAMES}:
            continue
        rules.append(OutlierRule(column=label, mean=mean, limit=mean * multiple, multiple=multiple))
    return rules


def review_queue(
    model: Any,
    *,
    period: tuple[date, date] | None = None,
    multiple: float = OUTLIER_MULTIPLE,
    limit: int = 40,
) -> list[ReviewItem]:
    """كل بند محتاج عين بشر، بسببه، من البيانات المعروضة وحدها.

    الأسباب بتتقرا بترتيب ثابت (مش مرحّل، ناقص، خارج الفترة، شاذ، مكرر) وكل سبب
    في دالته: الترتيب هو اللي المستخدم بيشوفه، فمكانه هنا مرة واحدة.
    """
    if model is None:
        return []
    labels = _labels(model)
    rows = min(model.rowCount(), REVIEW_SCAN_ROWS)
    rules = {rule.column: rule for rule in outlier_rules(model, multiple)}
    found: list[ReviewItem] = []

    def add(row: int, column: str, code: str, why: str) -> bool:
        """سجّل بند، وارجع True لو الطابور امتلى."""
        found.append(ReviewItem(row=row, column=column, code=code, why=why))
        return len(found) >= limit

    scans = (
        partial(_unposted, model, rows, labels, _find(labels, STATUS_NAMES), add),
        partial(_missing, model, rows, labels, add),
        partial(
            _out_of_period,
            model,
            rows,
            labels,
            date_column=_date_column(model, rows, labels),
            period=period,
            add=add,
        ),
        partial(_outliers, model, rows, rules, labels, add),
        partial(_duplicates, model, rows, labels, add),
    )
    for scan in scans:
        if scan():
            break
    return found


def _unposted(
    model: Any,
    rows: int,
    labels: Sequence[tuple[int, str]],
    status: int | None,
    add: Adder,
) -> bool:
    """قيد حالته مش «مرحّل»: يحتاج عمود حالة معروفًا، وإلا البند مش معروض أصلًا."""
    if status is None:
        return False
    for row in range(rows):
        value = _row_value(model, row, status)
        text = str(value).strip().lower() if value is not None else ""
        if (
            text
            and not any(word in text for word in POSTED_WORDS)
            and add(row, dict(labels)[status], UNPOSTED, f"غير مرحّل: الحالة «{value}»")
        ):
            return True
    return False


def _missing(model: Any, rows: int, labels: Sequence[tuple[int, str]], add: Adder) -> bool:
    """خلية ناقصة أو نص فارغ."""
    for row in range(rows):
        for column, label in labels:
            value = _row_value(model, row, column)
            if value is None:
                if add(row, label, MISSING_CODE, MISSING):
                    return True
            elif (
                isinstance(value, str)
                and not value.strip()
                and add(row, label, MISSING_CODE, EMPTY_TEXT)
            ):
                return True
    return False


def _date_column(model: Any, rows: int, labels: Sequence[tuple[int, str]]) -> int | None:
    """العمود اللي فيه التاريخ: بالاسم كتلميح، وإلا بالقيم.

    الاسم لوحده كان بيخلّي عمود «تاريخ الفاتورة» — أشهر اسم في شغل مكتب
    محاسبة — يتعدّى، ففحص «خارج الفترة» يفضل ساكت والناس تفتكره عدّى.
    """
    named = _find(labels, DATE_NAMES)
    if named is not None:
        return named
    for column, _label in labels:
        sample = (_row_value(model, row, column) for row in range(min(rows, TEMPORAL_SAMPLE_ROWS)))
        if looks_temporal(sample):
            return column
    return None


def _out_of_period(
    model: Any,
    rows: int,
    labels: Sequence[tuple[int, str]],
    *,
    date_column: int | None,
    period: tuple[date, date] | None,
    add: Adder,
) -> bool:
    """تاريخ خارج الفترة: يحتاج عمود تاريخ وفترة معلنة."""
    if date_column is None or period is None:
        return False
    start, end = period
    label = dict(labels)[date_column]
    for row in range(rows):
        value = _as_date(_row_value(model, row, date_column))
        if value is None or start <= value <= end:
            continue
        why = f"خارج الفترة: {value.isoformat()} بين {start.isoformat()} و{end.isoformat()}"
        if add(row, label, OUT_OF_PERIOD, why):
            return True
    return False


def _outliers(
    model: Any,
    rows: int,
    rules: dict[str, OutlierRule],
    labels: Sequence[tuple[int, str]],
    add: Adder,
) -> bool:
    """مبلغ شاذ: ضعف المتوسط أو أكثر، والحد مكتوب على الشاشة."""
    for rule in rules.values():
        column = next(number for number, label in labels if label == rule.column)
        for row in range(rows):
            value = _as_number(_row_value(model, row, column))
            if value is None or abs(value) < rule.limit:
                continue
            why = (
                f"مبلغ شاذ: {number_text(abs(value), 'money')}"
                f" والحد {number_text(rule.limit, 'money')}"
            )
            if add(row, rule.column, OUTLIER, why):
                return True
    return False


def _duplicates(model: Any, rows: int, labels: Sequence[tuple[int, str]], add: Adder) -> bool:
    """تكرار محتمل: نفس المبلغ ونفس الحساب ونفس التاريخ في صفين.

    البند ده مش محتاج حد شذوذ ولا عدد قيم: صفين متطابقين حقيقتان مهما كان عدد
    الصفوف.
    """
    amount = _find(labels, AMOUNT_NAMES)
    account = _find(labels, ACCOUNT_NAMES)
    date_column = _find(labels, DATE_NAMES)
    if amount is None or account is None or date_column is None:
        return False
    label = dict(labels)[amount]
    seen: dict[tuple[Any, Any, Any], int] = {}
    for row in range(rows):
        key = (
            _as_number(_row_value(model, row, amount)),
            str(_row_value(model, row, account) or "").strip(),
            _as_date(_row_value(model, row, date_column)),
        )
        if key[0] is None:
            continue
        if key in seen:
            if add(row, label, DUPLICATE, f"تكرار محتمل: نفس الصف {seen[key] + 1}"):
                return True
        else:
            seen[key] = row
    return False


def find_review_items(model: Any, limit: int = 40) -> list[tuple[int, str, str]]:
    """الصف، العمود، والسبب — للشاشات التي تقرأ ثلاثية واحدة."""
    return [(item.row, item.column, item.why) for item in review_queue(model, limit=limit)]
