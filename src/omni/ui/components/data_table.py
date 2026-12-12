"""The data grid the accounting screens read their numbers in.

The design's table is four bands: a header that stays put while the rows move, a
body of alternating rows with a hairline between columns, a total row pinned
under the body, and a footer that says which rows are on screen and lets the
reader move between pages. Every height here is a metric of the design's token
file, and every cell that carries a state carries it as a badge rather than as
coloured text.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Protocol, runtime_checkable

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from omni.branding.money import is_money, number_text
from omni.ui.components import design
from omni.ui.components.labels import rows_word
from omni.ui.components.labels import text as label_text
from omni.ui.components.numbers import DASH, format_amount
from omni.ui.components.status import STATES, TONES, design_state, label_of
from omni.ui.components.surface import ThemedWidget, sheet_rule

__all__ = [
    "STATUS_ROLE",
    "Column",
    "DataTable",
    "TableModel",
    "total_label",
]

#: The role a status cell answers with: the state key the badge is painted from.
STATUS_ROLE: Final[int] = int(Qt.ItemDataRole.UserRole) + 1
#: نبرة الصف نفسه: «total» لصف إجمالي الملف، وبيترسم بلون الإجمالي وخط أتخن.
ROW_TONE_ROLE: Final[int] = int(Qt.ItemDataRole.UserRole) + 2

#: The column kinds the grid can draw.
KINDS: Final[tuple[str, ...]] = ("text", "number", "status", "index")

#: أقل عرض لعمود نصي. أقل من كده الجملة بتتسحق لحد ما تبقى بلا معنى.
MIN_TEXT_COLUMN_W: Final[int] = 200

#: Where a cell's words sit.
ALIGNMENTS: Final[tuple[str, ...]] = ("start", "center", "end")

#: The widest range line the footer is sized for, so the pager does not jump.
_WIDEST_RANGE = label_text("components.table.range", first="88", last="99", rows=rows_word(1488))

#: The footer asks for a step, not a page: it does not hold the page itself.
#: أكبر ارتفاع تقبله Qt، يعني «مفيش حد».
_UNBOUNDED: Final[int] = 16777215

_STEP_PREV: Final[int] = -1
_STEP_NEXT: Final[int] = -2

#: The pages a footer offers before it stops listing them.
_PAGE_WINDOW: Final[int] = 3


def total_label() -> str:
    """The word in the total row's first cell."""
    return label_text("shell.dashboard.grand_total")


@dataclass(frozen=True)
class Column:
    """One column of the grid: what it shows, how wide, and how it reads."""

    key: str
    title: str
    width: int = 0
    kind: str = "text"
    align: str = "end"
    #: خانات العمود. ``None`` معناها «خانات العملة»: KWD تلاتة، JPY صفر،
    #: وغيرها خانتين. الخانتين المحبوسين كانوا بيوروا 1234.567 دينار
    #: «1,234.57» على الشاشة و«1,234.567» في التقرير.
    decimals: int | None = None
    #: وحدة العمود لما يكون فلوس («KWD»)، منها بتتجيب خاناته.
    unit: str = ""
    #: العمود فلوس حتى لو عنوانه اسم مصدر («sales») مش كلمة زي «المبلغ».
    money: bool = False
    #: العمود فيه كلام طويل (ملاحظة، سبب): ليه حد أدنى للعرض. عمود الأرقام
    #: أهم من نص كامل — الرقم لازم يبان، والنص هو اللي يتحمّل القص.
    prose: bool = False
    #: العمود بيقول اتجاه الرقم: `(+900.00)` زوّد، `(-100.00)` نقّص. عمود الفرق
    #: لازم يقول الاتجاه، وإلا السالب بيتقري موجب في عمود أرقام.
    signed: bool = False

    def __post_init__(self) -> None:
        """Refuse a kind or an alignment the grid does not draw."""
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind {self.kind!r}; expected one of {', '.join(KINDS)}")
        if self.align not in ALIGNMENTS:
            raise ValueError(
                f"unknown align {self.align!r}; expected one of {', '.join(ALIGNMENTS)}"
            )
        if self.kind == "status" and self.decimals is not None and self.decimals < 0:
            raise ValueError("decimals cannot be negative")


def _as_number(value: Any) -> float | None:
    """A cell's value as a number, or nothing when it is not one."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    try:
        return float(str(value).replace(",", "").replace("(", "-").replace(")", ""))
    except (TypeError, ValueError, InvalidOperation):
        return None


def _sort_key(value: Any) -> tuple[int, float, str]:
    """Sort numbers as numbers and everything else as text."""
    number = _as_number(value)
    if number is not None:
        return (0, number, "")
    return (1, 0.0, "" if value is None else str(value))


def signed_amount(number: float | Decimal) -> str:
    """الرقم بإشارته: +900.00 زوّد، -100.00 نقّص، والصفر بلا إشارة.

    مفيش قوسين: البرنامج كله بقى بلا أقواس، والقوس كان بيزوّد لبس مع الإشارة.
    و`\u200e` (LEFT-TO-RIGHT MARK) قبل الإشارة: في RTL الإشارة بتروح يمين
    الرقم من غيرها، فاللي بيتطبع `100.00+` بدل `+100.00`.
    """
    # `abs()` على `Decimal` بترجع `object` للـmypy (مفيش overload ليها في typeshed)،
    # و`Decimal.copy_abs()` هي نفس العملية بالظبط: نفس النتيجة على `NaN` و`sNaN`
    # و`Infinity`، ومن غير ما ترمي. الحارس بيفضل زي ما هو، وكل فرع نوعه معروف.
    if isinstance(number, Decimal):
        magnitude: float | Decimal = number.copy_abs()
    else:
        magnitude = abs(number)
    body = format_amount(magnitude, 2)
    if body == DASH:
        # `format_amount` بتقول `—` لأي قيمة مش منتهية (NaN/sNaN/±Infinity)،
        # والإشارة مش ليها معنى على قيمة ما اتحسبتش. من غير السطر ده المقارنة
        # اللي تحت (`number > 0`) بترمي `InvalidOperation` على NaN.
        return DASH
    if set(body) <= set("0.,"):
        # فرق -0.004 بيتقرّب لخانتين فبيطلع `-0.00`: إشارة على صفر.
        return format_amount(0, 2)
    sign = "+" if number > 0 else "-"
    return f"\u200e{sign}{body}"


def _number_in(column: Column, number: float | Decimal) -> str:
    """رقم في خلية: الفلوس بخانتين، وأي وحدة تانية بقاعدة `omni.branding.money`.

    قبل كده كل عمود رقمي كان بياخد خانتين، فعمود كثافة 0.003785412 كان بيظهر
    0.00 في الجدول و0.003785 في التقرير.
    """
    if column.signed:
        return signed_amount(number)
    if column.money or is_money(column=column.title):
        # القوس اختيار صريح مش افتراضي: القاعدة العامة في البرنامج إن السالب
        # `-1,250.00`. الخلية بتطلبه صريح عشان ما تبقاش معتمدة على افتراضي
        # وحدة الصيغة، اللي بيتغيّر من باتش لباتش.
        amount = format_amount(number, column.decimals, parentheses=False, unit=column.unit)
        # الإشارة على النص نفسه: مبلغ -0.004 بيتقرّب لـ`0.00`، و`\u200e` قبل
        # صفر موجب بتخلي الخلية تبان سالبة وهي مش كده.
        return f"\u200e{amount}" if amount.startswith("-") else amount
    return number_text(number, column=column.title)


class TableModel(QAbstractTableModel):
    """The grid's data: the design's columns, and the rows the engine handed over."""

    def __init__(self, columns: Sequence[Column] = (), parent: QWidget | None = None) -> None:
        """Start empty, with the columns already known."""
        super().__init__(parent)
        self._columns: list[Column] = list(columns)
        self._rows: list[list[Any]] = []
        self._tones: list[str] = []

    @property
    def columns(self) -> list[Column]:
        """The columns in drawing order."""
        return list(self._columns)

    @property
    def rows(self) -> list[list[Any]]:
        """The rows in drawing order."""
        return [list(row) for row in self._rows]

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:  # noqa: N802
        """How many rows are on the page."""
        del parent
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:  # noqa: N802
        """How many columns the grid has."""
        del parent
        return len(self._columns)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        """One cell, as the grid asks for it."""
        if not index.isValid():
            return None
        column = self._columns[index.column()]
        value = self._rows[index.row()][index.column()]
        if role in (int(STATUS_ROLE), int(ROW_TONE_ROLE)):
            return (
                self._tone_at(index.row())
                if role == int(ROW_TONE_ROLE)
                else (value if column.kind == "status" else None)
            )
        if role == int(Qt.ItemDataRole.DisplayRole):
            return self._shown(column, value)
        if role == int(Qt.ItemDataRole.TextAlignmentRole):
            return int(self._alignment(column))
        if role == int(Qt.ItemDataRole.ToolTipRole):
            return self._shown(column, value) or None
        return None

    def _tone_at(self, row: int) -> str:
        """The row's own tone («total» today), or nothing for a data row."""
        return self._tones[row] if row < len(self._tones) else ""

    def headerData(  # noqa: N802 - the name Qt calls
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        """The column titles and the row numbers."""
        if role == int(Qt.ItemDataRole.TextAlignmentRole):
            # A title sits over its own cells: same alignment, or the header
            # reads shifted against the body it names.
            if orientation != Qt.Orientation.Horizontal:
                return None
            if not 0 <= section < len(self._columns):
                return None
            return int(self._alignment(self._columns[section]))
        if role != int(Qt.ItemDataRole.DisplayRole):
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columns[section].title
        return str(section + 1)

    def is_number_column(self, column: int) -> bool:
        """العمود رقمي؟ (للعنوان: بيلزمه نفس محاذاة الأرقام تحته)."""
        return 0 <= column < len(self._columns) and self._columns[column].kind == "number"

    def set_columns(self, columns: Sequence[Column]) -> None:
        """Replace the columns and empty the grid."""
        self.beginResetModel()
        self._columns = list(columns)
        self._rows = []
        self.endResetModel()

    def set_rows(self, rows: Sequence[Mapping[str, Any] | Sequence[Any]]) -> None:
        """Replace the rows, taking each row by column key or by position.

        A mapping row may carry ``_tone`` — «total» for the total row a file wrote
        for itself. The grid paints that row with the total wash and a heavier
        weight, because it is a number the file states, not a row of data.
        """
        self.beginResetModel()
        self._rows = [self._row_values(row) for row in rows]
        self._tones = [
            str(row.get("_tone") or "") if isinstance(row, Mapping) else "" for row in rows
        ]
        self.endResetModel()

    def _row_values(self, row: Mapping[str, Any] | Sequence[Any]) -> list[Any]:
        if isinstance(row, Mapping):
            return [row.get(column.key) for column in self._columns]
        values = list(row)
        if len(values) != len(self._columns):
            raise ValueError(f"a row of {len(values)} values for {len(self._columns)} columns")
        return values

    def _shown(self, column: Column, value: Any) -> str:
        if column.kind == "status":
            return ""
        if value is None:
            return "" if column.kind == "text" else DASH
        if isinstance(value, str) and not value.strip():
            # خلية فاضية عن قصد (الصف مش موجود في المصدر التاني) بتفضل فاضية:
            # الشرطة «—» بتتقري صفر عند بعض الناس.
            return ""
        if column.kind == "number":
            number = _as_number(value)
            if number is None:
                return DASH
            # `_as_number` بيرجّع float للترتيب؛ أما العرض فبياخد الـDecimal زي
            # ما هو، لأن `format_amount` بيتعهد يحفظ آخر قرش في المبلغ الطويل.
            return _number_in(column, value if isinstance(value, Decimal) else number)
        return str(value)

    @staticmethod
    def _alignment(column: Column) -> Qt.AlignmentFlag:
        align = Qt.AlignmentFlag.AlignVCenter
        if column.align == "center":
            return align | Qt.AlignmentFlag.AlignHCenter
        if column.align == "start":
            return align | Qt.AlignmentFlag.AlignLeading
        if column.kind == "number":
            # عمود الأرقام على اليمين: «505,000.00» و«5,005.00» نقطتهم العشرية
            # على نفس البكسل، والمحاسب يقارن المقادير رأسيًا من غير مجهود.
            return align | Qt.AlignmentFlag.AlignRight
        return align | Qt.AlignmentFlag.AlignTrailing


CUT_MARK: Final = "…"


def fit_words(words: str, width: float, advance: Callable[[str], float]) -> str:
    """أطول جزء من النص بيدخل في العرض، والقص باين عليه.

    الخانة كانت بترسم النص كامل والقص بيحصل عند حدّها من غير أي علامة، فمبلغ
    «5,000.00» كان بيطلع «00.00» — رقم غلط بثقة. دلوقتي الكلمة بتتقص كاملة
    (رقم متقطّع مش رقم)، والقص معليه علامة (…)، واللي بيفضل هو بداية الجملة:
    المعنى قبل الأرقام اللي مقطوعة من سياقها.
    """
    if advance(words) <= width:
        return words
    tokens = words.split()
    if not tokens:
        return ""
    return _head(tokens, width, advance)


def _head(tokens: list[str], width: float, advance: Callable[[str], float]) -> str:
    """أول النص لحد ما العرض يخلص، وبعلامة قص في آخره."""
    kept = 1
    while kept < len(tokens) and advance(_range_text(tokens, 0, kept)) <= width:
        kept += 1
    return _range_text(tokens, 0, kept - 1)


def _range_text(tokens: list[str], start: int, end: int) -> str:
    """كلمات من `start` لـ`end`، وعلامة قص على كل طرف مش بداية أو آخر النص."""
    parts = tokens[start : end + 1]
    if start > 0:
        parts = [CUT_MARK, *parts]
    if end < len(tokens) - 1:
        parts = [*parts, CUT_MARK]
    return " ".join(parts)


@runtime_checkable
class NumberColumns(Protocol):
    """The one thing the header needs from a model that marks numeric columns.

    `QHeaderView.model()` hands back a `QAbstractItemModel`, which has no such
    method; the two models this build puts under a header (`TableModel` and the
    grid's) each define it. A runtime check says so without a cast: a model that
    does not answer is simply not numeric, which is the same answer a missing
    attribute used to give, only this time mypy can see it.
    """

    def is_number_column(self, column: int) -> bool:
        """Whether the column at ``column`` holds numbers."""
        ...


class NumberHeader(QHeaderView):
    """رأس الجدول: عنوان العمود الرقمي على اليمين، فوق أرقامه بالظبط.

    Qt بتعكس AlignRight جوه واجهة RTL، فالعنوان كان بيقع على الشمال وأرقامه
    على اليمين، فيبان العمود كأنه عمودين. الرسم بيتحوّل لاتجاه مطلق للعنوان
    الرقمي وبس؛ ترتيب الأعمدة نفسه مش بيتغيّر.
    """

    def paintSection(self, painter: QPainter, rect: QRect, index: int) -> None:  # noqa: N802
        """العنوان الرقمي بيرسم بمحاذاة مطلقة."""
        model = self.model()
        numeric = isinstance(model, NumberColumns) and model.is_number_column(index)
        previous = painter.layoutDirection()
        if numeric:
            painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        super().paintSection(painter, rect, index)
        painter.setLayoutDirection(previous)


ELLIPSIS = "\u2026"
ELLIPSIS_TAIL = " " + ELLIPSIS

#: A figure a reader must never see cut: digits, thousands separators, decimals.
MONEY_TOKEN = re.compile(r"[\d\u0660-\u0669][\d\u0660-\u0669.,\u066B\u066C]*")


def fitted_words(
    metrics: QFontMetrics,
    text: str,
    width: float,
    measure: Callable[[str], float] | None = None,
) -> str:
    """The text as it will be drawn in a cell ``width`` wide, or elided.

    A number wider than its column was drawn clipped and nothing said so: the
    reader read `1,234,56` as the figure, and the figure on the screen was not
    the figure in the file. An ellipsis is the honest signal that the cell is
    showing part of a number, and it is what this returns.
    """
    if width <= 0 or not text:
        return text
    # `measure` هو العرض اللي النص هيترسم بيه فعلًا. الرقم بيترسم حرف في خانة،
    # فعرضه `عدد الحروف × عرض الخانة`، مش مجموع عروض الحروف في الخط — ولو
    # قِسنا بالخط هنقصّ رقم على عرض مش اللي بيترسم بيه.
    advance = measure if measure is not None else metrics.horizontalAdvance
    if advance(text) <= width:
        return text
    # الكلمات بتتشال كاملة، مش بالحرف: `elidedText` بتقصّ في نص الرقم، فـ
    # «بمبلغ 5,000.00» طلعت «بمبلغ 00.00» على شاشة ٩٠٠ بكسل — رقم غلط مقروء،
    # مش رقم ناقص باين. والرقم نفسه بياخد مكانه الأول: الكلمات حواليه بتتشال
    # عشانه، مش العكس، لأن المبلغ هو اللي القارئ جه يشوفه.
    words = text.split(" ")
    figure = next((word for word in words if MONEY_TOKEN.fullmatch(word)), "")
    tail = f" {ELLIPSIS} {figure}" if figure else ELLIPSIS_TAIL
    budget = width - advance(tail)
    kept: list[str] = []
    if budget > 0:
        for word in words:
            if figure and word == figure:
                continue
            candidate = " ".join([*kept, word])
            if advance(candidate) <= budget:
                kept.append(word)
            else:
                break
        return (" ".join(kept) + tail) if kept else tail.strip()
    if not kept:
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(width))
        # خانة أضيق من النقطة نفسها: Qt بترجّع فاضي، وساعتها الرقم بيختفي خالص.
        # نقطة بتطلع برّه الخانة ببكسلين أصدق من خانة فاضية في عمود فلوس.
        return elided or "\u2026"
    return " ".join(kept) + ELLIPSIS_TAIL


def digit_pitch(metrics: QFontMetricsF) -> int:
    """عرض خانة الرقم: أوسع رقم في الخط، مقرّب لأعلى بكسل.

    الخط مش tabular (Tajawal: `1` عندها 4.109 و`0` عندها 6.062)، فلو الرقم
    اترسم بتجميع عروض الحروف، كل صف بيطلع بعرض مختلف والنقطة العشرية بتنزلق.
    الخانة الواحدة بتخلي كل رقم ياخد نفس المساحة مهما كان عرضه في الخط.
    """
    widest = max(metrics.horizontalAdvance(digit) for digit in "0123456789")
    return max(1, math.ceil(widest))


def pitch_measure(pitch: int) -> Callable[[str], float]:
    """قياس النص بالعرض اللي هيترسم بيه: حرف في خانة عرضها `pitch`."""
    return lambda text: float(len(text) * pitch)


def draw_at_pitch(
    painter: QPainter,
    rect: QRect,
    align: int,
    words: str,
    pitch: int,
    *,
    metrics: QFontMetricsF | None = None,
) -> None:
    """Draw one figure in one run, right-aligned, so its marks read as a number.

    الشكل القديم كان بيرسم كل حرف في خانة بعرض أوسع رقم، عشان النقطة العشرية
    تقع على نفس البكسل في كل صف. الخط مش tabular، فالخانة أوسع من الحرف،
    والنتيجة إن «107,897.21» كانت تطلع «107 . 897 . 21» في ٧ شاشات.

    المحاذاة لليمين بتعمل نفس الشغل من غير خانات: كل مبلغ في العمود عنده نفس
    عدد الخانات العشرية، فالنقطة العشرية بتقع على نفس المسافة من حد الخلية.
    والرسم مرة واحدة بيسيب المسافات للخط، زي أي رقم في أي برنامج.
    """
    del pitch, metrics  # kept in the signature: callers decide the alignment, not the width
    painter.drawText(rect, align, words)


class CellDelegate(QStyledItemDelegate):
    """Paints a cell: its wash, its column rule, its number or its state badge."""

    def __init__(
        self, model: TableModel, mode: str = "light", parent: QWidget | None = None
    ) -> None:
        """Paint cells for one model and one mode."""
        super().__init__(parent)
        self._model = model
        self._mode = design.check_mode(mode)
        self._tabular = QFont()
        self._tabular.setFeature(QFont.Tag("tnum"), 1)
        # عرض خانة الرقم للسطر اللي بيترسم دلوقتي، أو None لخانة نص.
        self._figure_pitch: int | None = None

    @property
    def mode(self) -> str:
        """Which of the design's two modes these cells are painted in."""
        return self._mode

    def set_theme(self, mode: str) -> None:
        """Repaint in another mode."""
        self._mode = design.check_mode(mode)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Draw one cell from the design's tokens."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        column = self._model.columns[index.column()]
        rect = QRectF(option.rect)
        self._paint_wash(painter, option, index, rect)
        self._paint_rule(painter, rect)
        if column.kind == "status":
            self._paint_badge(painter, rect, index.data(int(STATUS_ROLE)))
        else:
            self._paint_words(painter, column, index, rect)
        painter.restore()

    def _paint_wash(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
        rect: QRectF,
    ) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            fill = design.colour("bg_selected", self._mode)
        elif index.data(int(ROW_TONE_ROLE)) == "total":
            fill = design.colour("table_total_row_bg", self._mode)
        elif index.row() % 2:
            fill = design.colour("bg_row_alt", self._mode)
        else:
            fill = design.colour("bg_surface", self._mode)
        painter.fillRect(rect, QColor(fill))

    def _paint_rule(self, painter: QPainter, rect: QRectF) -> None:
        pen = QPen(QColor(design.colour("border_grid", self._mode)))
        pen.setWidth(design.metric("grid_line_w"))
        painter.setPen(pen)
        painter.drawLine(rect.bottomLeft(), rect.topLeft())

    def _paint_badge(self, painter: QPainter, rect: QRectF, state: Any) -> None:
        if state not in STATES:
            return
        badge = design_state(TONES[str(state)])
        fill = design.state_fill_parts("badge_status", badge, self._mode)
        ink = design.state_ink("badge_status", badge, self._mode)
        words = label_of(str(state))
        font = QFont(painter.font())
        font.setPixelSize(int(design.font_size("caption")))
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(words) + design.space("1_5") * 2
        height = metrics.height()
        left = rect.center().x() - width / 2
        top = rect.center().y() - height / 2
        pill = QRectF(left, top, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*fill))
        painter.drawRoundedRect(pill, design.radius("badge"), design.radius("badge"))
        painter.setPen(QPen(QColor(ink)))
        painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), words)

    def shown_text(
        self,
        index: QModelIndex | QPersistentModelIndex,
        width: float,
        font: QFont | None = None,
    ) -> str:
        """النص اللي هيترسم فعلًا في الخانة بالعرض ده، بعد القص اللي باين عليه."""
        words = str(index.data(int(Qt.ItemDataRole.DisplayRole)) or "")
        if not words:
            return ""
        return fit_words(words, width, QFontMetricsF(self._text_font(font)).horizontalAdvance)

    def _text_font(self, font: QFont | None) -> QFont:
        """الخط اللي بنقيس بيه: اللي بيترسم بيه، وإلا خط العنصر، وإلا خط التطبيق.

        `parent()` بترجع `QObject | None`، والرسم الأول ممكن يحصل قبل ما يكون
        للعنصر أب — الحالتين دول كانوا هيرموا استثناء وقت الرسم.
        """
        if font is not None:
            return QFont(font)
        parent = self.parent()
        if isinstance(parent, QWidget):
            return QFont(parent.font())
        return QFont(QApplication.font())

    def _paint_words(
        self,
        painter: QPainter,
        column: Column,
        index: QModelIndex | QPersistentModelIndex,
        rect: QRectF,
    ) -> None:
        words = index.data(int(Qt.ItemDataRole.DisplayRole)) or ""
        if not words:
            return
        font = QFont(painter.font())
        font.setPixelSize(int(design.font_size("base")))
        if column.kind == "number":
            font.setFeature(QFont.Tag("tnum"), 1)
        if index.data(int(ROW_TONE_ROLE)) == "total":
            # خط أتخن: الصف ده رقم الملف نفسه، مش صف بيتحسب مع الصفوف.
            font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QPen(QColor(design.colour("text_primary", self._mode))))
        padding = design.metric("table_cell_padding_x")
        # الخانة بتتقصّ على بكسل صحيح قبل الرسم: أصل النص لو وقع على كسر بكسل،
        # الحرف الأخير بيتوزّع على عمودين بدرجات رمادية، فآخر حبر في الرقم
        # بيطلع ٨٥٣ مرة و٨٥٤ مرة على ويندوز — والعمود بيتقري مايل وهو مش مايل.
        inner = rect.adjusted(padding, 0.0, -padding, 0.0).toAlignedRect()
        align = int(self._model.data(index, int(Qt.ItemDataRole.TextAlignmentRole)))
        # Qt بتعكس AlignLeft/AlignRight جوه واجهة RTL، فالرقم كان بيطلع على
        # الشمال مهما طلبنا. محاذاة الأرقام مطلقة: اليمين على الشاشة. والكلمات
        # نفسها من `fitted_words`: الرقم ما بيتقصش في نصه، والنص بيتقص.
        previous_direction = painter.layoutDirection()
        pitch: int | None = None
        if column.kind == "number":
            painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            pitch = digit_pitch(QFontMetricsF(font))
        shown = fitted_words(
            QFontMetrics(font),
            str(words),
            inner.width(),
            pitch_measure(pitch) if pitch is not None else None,
        )
        self._figure_pitch = pitch
        try:
            self._draw_words(painter, QRectF(inner), align, shown)
        finally:
            self._figure_pitch = None
        painter.setLayoutDirection(previous_direction)

    def _draw_words(self, painter: QPainter, rect: QRectF, align: int, words: str) -> None:
        """Put one cell's words on the painter.

        الرسم على مستطيل صحيح (`QRect`) مش كسري: `drawText` على `QRectF` بتجمع
        عروض الحروف كسور، وأصل النص بيتحسب `right - advance`، فكل صف بيبدأ من
        كسر مختلف وآخر حبر في الرقم بيقع على بكسل مختلف (٨٥٣ مرة و٨٥٤ مرة على
        ويندوز). على `QRect` العرض كله أعداد صحيحة، فآخر حبر في الرقم اللي
        بيساوي صف تاني بيقع على نفس البكسل.
        """
        box = rect.toAlignedRect()
        if self._figure_pitch is None:
            painter.drawText(box, align, words)
            return
        draw_at_pitch(
            painter, box, align, words, self._figure_pitch, metrics=QFontMetricsF(painter.font())
        )


class _TotalRow(QWidget):
    """The total line pinned under the body, drawn on the header's own geometry.

    The row paints its words at the columns' own positions instead of laying
    widgets out beside each other, so it lines up with the body whatever the
    column widths become and whichever way the table is mirrored.
    """

    def __init__(self, mode: str = "light", parent: QWidget | None = None) -> None:
        """Build an empty total row."""
        super().__init__(parent)
        self._mode = design.check_mode(mode)
        self.setObjectName("TableTotalRow")
        self.setFixedHeight(design.metric("table_total_row_h"))
        self._words: list[str] = []
        self._aligns: list[Qt.AlignmentFlag] = []
        self._source: Callable[[], tuple[list[int], list[int]]] | None = None
        self.hide()

    @property
    def words(self) -> list[str]:
        """The words in the total row, one per column."""
        return list(self._words)

    @property
    def mode(self) -> str:
        """Which of the design's two modes the row is painted in."""
        return self._mode

    def set_cells(
        self,
        words: Sequence[str],
        aligns: Sequence[Qt.AlignmentFlag] | None = None,
    ) -> None:
        """Show one word per column, and nothing when there is nothing to total."""
        self._words = [str(word) for word in words]
        self._aligns = list(aligns) if aligns is not None else []
        self.setVisible(bool(self._words))
        self.update()

    def set_source(self, source: Callable[[], tuple[list[int], list[int]]]) -> None:
        """Ask the table where its columns are, every time the row is painted."""
        self._source = source
        self.update()

    def cell_geometry(self) -> tuple[list[int], list[int]]:
        """Where each cell of the row starts, and how wide it is."""
        if self._source is None:
            return [], []
        return self._source()

    def set_theme(self, mode: str) -> None:
        """Repaint in another mode."""
        self._mode = design.check_mode(mode)
        self.update()

    #: عرض خانة الرقم للكلمة اللي بتترسم دلوقتي، أو None لكلمة نص.
    _figure_pitch: int | None = None

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - the name Qt calls
        """Draw the wash, the rules and the words of the total row."""
        del event
        mode = self._mode
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.fillRect(self.rect(), QColor(design.colour("table_total_row_bg", mode)))
        line = QPen(QColor(design.colour("border_grid", mode)))
        line.setWidth(design.metric("grid_line_w"))
        painter.setPen(line)
        painter.drawLine(0, 0, self.width(), 0)
        font = QFont(painter.font())
        font.setPixelSize(int(design.font_size("base")))
        font.setWeight(QFont.Weight.Bold)
        font.setFeature(QFont.Tag("tnum"), 1)
        painter.setFont(font)
        painter.setPen(QPen(QColor(design.colour("text_primary", mode))))
        padding = design.metric("table_cell_padding_x")
        positions, widths = self.cell_geometry()
        for index, (word, position, width) in enumerate(
            zip(self._words, positions, widths, strict=False)
        ):
            if not word:
                continue
            align = (
                self._aligns[index] if index < len(self._aligns) else Qt.AlignmentFlag.AlignLeading
            )
            box = QRectF(position, 0.0, width, float(self.height()))
            inner = box.adjusted(padding, 0.0, -padding, 0.0).toAlignedRect()
            pitch = digit_pitch(QFontMetricsF(font)) if MONEY_TOKEN.fullmatch(word) else None
            self._figure_pitch = pitch
            try:
                self._draw_word(
                    painter,
                    QRectF(inner),
                    int(Qt.AlignmentFlag.AlignVCenter | align),
                    fitted_words(
                        QFontMetrics(font),
                        word,
                        inner.width(),
                        pitch_measure(pitch) if pitch is not None else None,
                    ),
                )
            finally:
                self._figure_pitch = None
        painter.setPen(line)
        for position in positions[1:]:
            painter.drawLine(position, 0, position, self.height())
        painter.end()

    def _draw_word(self, painter: QPainter, box: QRectF, align: int, word: str) -> None:
        """Put one word of the total row on the painter, on a whole pixel."""
        whole = box.toAlignedRect()
        if self._figure_pitch is None:
            painter.drawText(whole, align, word)
            return
        draw_at_pitch(
            painter, whole, align, word, self._figure_pitch, metrics=QFontMetricsF(painter.font())
        )


class _Footer(QWidget):
    """The band that says which rows are on screen and moves between pages."""

    page_requested = Signal(int)
    size_changed = Signal(int)

    def __init__(self, mode: str = "light", parent: QWidget | None = None) -> None:
        """Build the footer with its pager and its page size."""
        super().__init__(parent)
        self._mode = design.check_mode(mode)
        self.setObjectName("TableFooter")
        self.setFixedHeight(design.metric("table_footer_h"))
        self.range = QLabel(self)
        self.range.setObjectName("FooterText")
        self.range.setMinimumWidth(self.range.fontMetrics().horizontalAdvance(_WIDEST_RANGE))
        self.previous = QToolButton(self)
        self.previous.setObjectName("FooterPage")
        self.previous.setText("\u2039")
        self.previous.setToolTip(label_text("components.table.previous"))
        self.next = QToolButton(self)
        self.next.setObjectName("FooterPage")
        self.next.setText("\u203a")
        self.next.setToolTip(label_text("components.table.next"))
        self.pages: list[QToolButton] = []
        self.pages_row = QHBoxLayout()
        self.pages_row.setContentsMargins(0, 0, 0, 0)
        self.pages_row.setSpacing(design.space("0_5"))
        self.page_size = QComboBox(self)
        self.page_size.setObjectName("FooterSize")
        self.page_size.setFixedHeight(design.metric("table_footer_h") - design.space("0_5"))
        for count in (25, 50, 100):
            self.page_size.addItem(
                label_text("components.table.rows_per_page", rows=rows_word(count)), count
            )
        self.page_size.setMinimumWidth(self.page_size.sizeHint().width() + design.space("6"))
        row = QHBoxLayout(self)
        row.setContentsMargins(design.space("2_5"), 0, design.space("2_5"), 0)
        row.setSpacing(design.space("1_5"))
        row.addWidget(self.range, 1)
        row.addWidget(self.page_size)
        row.addWidget(self.previous)
        row.addLayout(self.pages_row)
        row.addWidget(self.next)
        for button in (self.previous, self.next):
            button.setFixedHeight(design.metric("table_footer_h") - design.space("0_5"))
        self.previous.clicked.connect(lambda: self.page_requested.emit(_STEP_PREV))
        self.next.clicked.connect(lambda: self.page_requested.emit(_STEP_NEXT))
        self.page_size.currentIndexChanged.connect(self._size_changed)
        self.restyle()

    @property
    def mode(self) -> str:
        """Which of the design's two modes the footer is painted in."""
        return self._mode

    def show_state(self, first: int, last: int, total: int, page: int, pages: int) -> None:
        """Say which rows are on screen and offer the pages around this one."""
        if total <= 0:
            # «عرض ٠ إلى ٠ من ٠» تحت جدول فاضي بتتقري عطل عدّاد، مش «مفيش صفوف».
            self.range.setText(label_text("components.table.empty"))
        else:
            self.range.setText(
                label_text(
                    "components.table.range",
                    first=str(first),
                    last=str(last),
                    rows=rows_word(total),
                )
            )
        self.previous.setEnabled(page > 1)
        self.next.setEnabled(page < pages)
        for button in self.pages:
            self.pages_row.removeWidget(button)
            button.setParent(None)
            button.deleteLater()
        self.pages.clear()
        for number in self._window(page, pages):
            button = QToolButton(self)
            button.setObjectName("FooterPage")
            button.setText(str(number))
            button.setProperty("current", number == page)
            button.setCheckable(True)
            button.setChecked(number == page)
            button.clicked.connect(
                lambda _checked=False, target=number: self.page_requested.emit(target)
            )
            self.pages_row.addWidget(button)
            self.pages.append(button)
        self.restyle()

    def set_theme(self, mode: str) -> None:
        """Repaint in another mode."""
        self._mode = design.check_mode(mode)
        self.restyle()

    def restyle(self) -> None:
        """Rebuild the footer's rules from the design's tokens."""
        mode = self._mode
        self.setStyleSheet(
            "\n".join(
                (
                    sheet_rule(
                        "QWidget#TableFooter",
                        {
                            "background": design.colour("bg_surface", mode),
                            "border-top": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_subtle', mode)}",
                        },
                    ),
                    sheet_rule(
                        "QLabel#FooterText",
                        {
                            "color": design.colour("text_faint", mode),
                            "font-size": f"{design.font_size('xs'):g}px",
                        },
                    ),
                    sheet_rule(
                        "QToolButton#FooterPage",
                        {
                            "color": design.colour("text_secondary", mode),
                            "background": "transparent",
                            "border": "none",
                            "font-size": f"{design.font_size('xs'):g}px",
                            "padding": f"0 {design.space('1')}px",
                            "min-width": f"{design.metric('icon_sm')}px",
                        },
                    ),
                    sheet_rule(
                        'QToolButton#FooterPage[current="true"]',
                        {
                            "background": design.colour("bg_selected", mode),
                            "color": design.colour("accent_primary", mode),
                            "border-radius": f"{design.radius('xs')}px",
                            "font-weight": str(design.weight("semibold")),
                        },
                    ),
                    sheet_rule(
                        "QComboBox#FooterSize",
                        {
                            "color": design.colour("text_secondary", mode),
                            "background": "transparent",
                            "border": "none",
                            "font-size": f"{design.font_size('xs'):g}px",
                        },
                    ),
                )
            )
        )

    def _size_changed(self, index: int) -> None:
        self.size_changed.emit(int(self.page_size.itemData(index)))

    @staticmethod
    def _window(page: int, pages: int) -> list[int]:
        """The page numbers worth showing around the page in hand."""
        if pages <= 0:
            return []
        start = max(1, min(page - _PAGE_WINDOW // 2, pages - _PAGE_WINDOW + 1))
        return list(range(start, min(pages, start + _PAGE_WINDOW - 1) + 1))


class DataTable(ThemedWidget):
    """A page of rows with the design's header, total row and footer."""

    pageChanged = Signal(int)  # noqa: N815 - Qt signal naming
    sortChanged = Signal(str, str)  # noqa: N815 - Qt signal naming
    rowActivated = Signal(int)  # noqa: N815 - Qt signal naming

    def __init__(
        self,
        columns: Sequence[Column] = (),
        rows: Sequence[Mapping[str, Any] | Sequence[Any]] = (),
        mode: str = "light",
        page_size: int = 50,
        parent: QWidget | None = None,
        *,
        label: str = "",
    ) -> None:
        """Build the grid, its total row and its footer."""
        super().__init__(mode, parent)
        self.setObjectName("DataTable")
        self._label = label
        self._page_size = max(1, page_size)
        self._page = 1
        self._data: list[Mapping[str, Any] | Sequence[Any]] = []
        self._total: dict[str, Any] | None = None
        self._sort_column = -1
        self._descending = False
        self.model = TableModel(columns, self)
        self._build_view()
        # شبكة من غير اسم: قارئ الشاشة بيقف على «جدول» وبس، ومش عارف بيانات إيه
        # اللي قدامه. الاسم بييجي من الكتالوج زي أي كلام تاني.
        if self._label:
            self.setAccessibleName(self._label)
            self.view.setAccessibleName(self._label)
        self.set_columns(columns)
        self.set_rows(rows)
        self.restyle()

    def _build_view(self) -> None:
        """Build the grid, the total row, the footer and the empty state."""
        self.view = QTableView(self)
        self.view.setObjectName("DataGrid")
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setAlternatingRowColors(False)
        self.view.setShowGrid(False)
        self.view.setWordWrap(False)
        self.view.setHorizontalHeader(NumberHeader(Qt.Orientation.Horizontal, self.view))
        self.view.verticalHeader().setFixedWidth(design.metric("col_index_w"))
        self.view.verticalHeader().setSectionsClickable(False)
        self._apply_metrics()
        header = self.view.horizontalHeader()
        header.setFixedHeight(design.metric("table_header_h"))
        header.setSectionsClickable(True)
        header.setHighlightSections(False)
        header.sectionClicked.connect(self.sort_by)
        header.sectionResized.connect(self._sync_widths)
        self.delegate = CellDelegate(self.model, self.mode, self)
        self.view.setItemDelegate(self.delegate)
        self.total = _TotalRow(self.mode, self)
        self.total.set_source(self._cell_geometry)
        self.footer = _Footer(self.mode, self)
        self.empty = QLabel(label_text("components.table.empty"), self)
        self.empty.setObjectName("TableEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.view, 1)
        body.addWidget(self.total)
        body.addWidget(self.footer)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addLayout(body, 1)
        outer.addWidget(self.empty)
        self.view.selectionModel().selectionChanged.connect(self._row_changed)
        self.footer.page_requested.connect(self._footer_page)
        self.footer.size_changed.connect(self.set_page_size)
        self.footer.page_size.blockSignals(True)
        # الصفحة اللي الطالب طلبها، مش الخانة اللي في النص: فوتر بيقول ٥٠
        # وجدول بيقسّم على ٢٥ أسوأ من رقم غلط، لأن الرقم ده اللي بيتقرا.
        chosen = self.footer.page_size.findData(self._page_size)
        self.footer.page_size.setCurrentIndex(chosen if chosen >= 0 else 1)
        self.footer.page_size.blockSignals(False)

    @property
    def columns(self) -> list[Column]:
        """The grid's columns."""
        return self.model.columns

    @property
    def rows(self) -> list[list[Any]]:
        """The rows on this page."""
        return self.model.rows

    @property
    def page(self) -> int:
        """Which page is on screen, counting from one."""
        return self._page

    @property
    def page_size(self) -> int:
        """How many rows a page holds."""
        return self._page_size

    @property
    def row_count(self) -> int:
        """How many rows the table holds in all, across its pages."""
        return len(self._data)

    @property
    def page_count(self) -> int:
        """How many pages the data makes."""
        return max(1, -(-len(self._data) // self._page_size))

    @property
    def range_text(self) -> str:
        """The footer's account of which rows are on screen."""
        return self.footer.range.text()

    @property
    def total_row_visible(self) -> bool:
        """Whether a total row is pinned under the body."""
        return self.total.isVisibleTo(self)

    @property
    def empty_visible(self) -> bool:
        """Whether the grid is saying it has nothing to show."""
        return self.empty.isVisibleTo(self)

    def set_columns(self, columns: Sequence[Column]) -> None:
        """Replace the columns and set their widths from the design."""
        self.model.set_columns(columns)
        header = self.view.horizontalHeader()
        for index, column in enumerate(columns):
            if column.width:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
                header.resizeSection(index, column.width)
            elif column.kind == "number":
                # الرقم مش محتاج ٤٠٠ بكسل: بياخد عرض محتواه، والفراغ بيروح
                # للعمود النصي بدل ما يقع في عمود الأرقام.
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.ResizeToContents)
            else:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Interactive)
        self._fit_columns()
        # العرض الحقيقي بيبان بعد ما الـlayout يستقر، مش وقت النداء ده.
        QTimer.singleShot(0, self._fit_columns)
        self._page = 1
        self._refresh()

    def _number_floor(self, column: Column) -> int:
        """أقل عرض يشيل أوسع رقم في العمود ده، مش أقل.

        العمود الرقمي اللي بياخد عرضه من الشبكة كان بينزل لـ٥٢px لما عمود
        التحذير ياخد مكانه، والرقم بيتقصّ. مبلغ مقصوص في برنامج محاسب = مبلغ
        غلط، فالأرقام ليها أرضية والتحذير هو اللي بيتقصّ.
        """
        if column.kind != "number":
            return 0
        font = QFont(self.view.font())
        font.setPixelSize(int(design.font_size("base")))
        font.setFeature(QFont.Tag("tnum"), 1)
        metrics = QFontMetrics(font)
        widest = max(
            metrics.horizontalAdvance(_number_in(column, value))
            for value in (999_999_999.99, -999_999_999.99)
        )
        return int(widest) + 2 * design.metric("table_cell_padding_x") + design.space("1_5")

    def _fit_columns(self) -> None:
        """Share the width out, but never take a column under its floor.

        عمود نصي بيتسحق لحد ما الجملة تبقى «… 5,000.00 … 0.00 …» مش كلام يتقرأ،
        ومبلغ مقصوص في برنامج محاسب = مبلغ غلط. فالأرقام ليها أرضية من أوسع رقم
        في العمود، وأعمدة النص من حد أدنى، واللي فاضل بيتوزّع عليهم. ولما
        الأعمدة متدخلش، الجدول بيتحرك أفقيًا بدل ما يسحقها.
        """
        try:
            header = self.view.horizontalHeader()
        except RuntimeError:  # pragma: no cover - the grid closed before the call ran
            return
        stretch = [
            index
            for index, column in enumerate(self.columns)
            if not column.width and not column.prose
        ]
        prose = [index for index, column in enumerate(self.columns) if column.prose]
        if not stretch and not prose:
            return
        for index in stretch:
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Interactive)
        fixed = sum(
            header.sectionSize(index) for index, column in enumerate(self.columns) if column.width
        )
        share = max(1, (self.view.viewport().width() - fixed) // max(1, len(stretch) + len(prose)))
        for index in stretch:
            floor = self._number_floor(self.columns[index])
            header.resizeSection(index, max(share, floor))
        for index in prose:
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(index, max(MIN_TEXT_COLUMN_W, share))

    def set_rows(self, rows: Sequence[Mapping[str, Any] | Sequence[Any]]) -> None:
        """Replace the data and go back to the first page."""
        self._data = list(rows)
        self._page = 1
        self._refresh()

    def set_total(self, total: Mapping[str, Any] | None) -> None:
        """Pin a total row under the body, or take it away."""
        self._total = dict(total) if total is not None else None
        self._refresh()

    def set_page_size(self, size: int) -> None:
        """Change how many rows a page holds."""
        self._page_size = max(1, int(size))
        self._page = 1
        self._refresh()

    def set_page(self, page: int) -> None:
        """Go to one page, counting from one."""
        target = min(max(1, int(page)), self.page_count)
        if target == self._page:
            return
        self._page = target
        self._refresh()
        self.pageChanged.emit(self._page)

    def sort_by(self, column: int) -> None:
        """Order by one column, turning the order over on a second click."""
        if not 0 <= column < len(self.columns):
            return
        self._descending = column == self._sort_column and not self._descending
        self._sort_column = column
        key = self.columns[column].key
        self._data.sort(
            key=lambda row: _sort_key(row.get(key) if isinstance(row, Mapping) else row[column]),
            reverse=self._descending,
        )
        header = self.view.horizontalHeader()
        header.setSortIndicatorShown(True)
        header.setSortIndicator(
            column,
            Qt.SortOrder.DescendingOrder if self._descending else Qt.SortOrder.AscendingOrder,
        )
        self._refresh()
        self.sortChanged.emit(self.columns[column].key, "desc" if self._descending else "asc")

    def set_theme(self, mode: str) -> None:
        """Repaint the grid, the total row and the footer in another mode."""
        super().set_theme(mode)
        self.delegate.set_theme(mode)
        self.total.set_theme(mode)
        self.footer.set_theme(mode)
        self.restyle()

    def restyle(self) -> None:
        """Rebuild the grid's rules from the design's tokens."""
        mode = self.mode
        header = self.view.horizontalHeader()
        header.setStyleSheet(
            "\n".join(
                (
                    sheet_rule(
                        "QHeaderView::section",
                        {
                            "background": design.colour("table_header_bg", mode),
                            "color": design.colour("text_secondary", mode),
                            "border": "none",
                            "border-left": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_grid', mode)}",
                            "border-bottom": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_default', mode)}",
                            "padding": f"0 {design.metric('table_cell_padding_x')}px",
                            "font-size": f"{design.font_size('caption'):g}px",
                            "font-weight": str(design.weight("semibold")),
                        },
                    ),
                    sheet_rule(
                        "QHeaderView::section:vertical",
                        {
                            "background": design.colour("table_pinned_bg", mode),
                            "color": design.colour("text_faint", mode),
                            "border": "none",
                            "border-left": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_grid', mode)}",
                            "border-bottom": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_grid', mode)}",
                            "font-size": f"{design.font_size('xs'):g}px",
                        },
                    ),
                )
            )
        )
        self.view.setStyleSheet(
            "\n".join(
                (
                    sheet_rule(
                        "QTableView#DataGrid",
                        {
                            "background": design.colour("bg_surface", mode),
                            "border": "none",
                            "gridline-color": design.colour("border_grid", mode),
                            "selection-background-color": design.colour("bg_selected", mode),
                            "selection-color": design.colour("text_primary", mode),
                            "font-size": f"{design.font_size('base'):g}px",
                        },
                    ),
                )
            )
        )
        self._apply_metrics()
        self.empty.setStyleSheet(
            sheet_rule(
                "QLabel#TableEmpty",
                {
                    "color": design.colour("text_faint", mode),
                    "font-size": f"{design.font_size('base'):g}px",
                    "padding": f"{design.space('6')}px",
                },
            )
        )

    def _apply_metrics(self) -> None:
        """Hold the row and header heights at the design's own measures.

        A stylesheet that reaches the header makes Qt recompute its default
        section height from the style, which is taller than the design's row, so
        the heights are pinned again every time the sheet is rebuilt.
        """
        rows = self.view.verticalHeader()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        rows.setDefaultSectionSize(design.metric("table_row_h"))
        rows.setMinimumSectionSize(design.metric("table_row_h"))
        header = self.view.horizontalHeader()
        header.setFixedHeight(design.metric("table_header_h"))
        # عنوان أطول من عموده كان بيتقص في نص الحرف من غير أي علامة: «ة جدا اللي م».
        # ElideRight بيحفظ أول العنوان (بداية الجملة في العربي) ويحط «…».
        header.setTextElideMode(Qt.TextElideMode.ElideRight)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - the name Qt calls
        """Re-share the columns, so a wider window gives the numbers their room."""
        super().resizeEvent(event)
        self._fit_columns()
        QTimer.singleShot(0, self._fit_columns)
        self._sync_widths()
        self._snap_view_height()

    def _snap_view_height(self) -> None:
        """الشبكة تاخد كل المساحة الباقية في الكارت.

        لما الصفوف أقل من المساحة، الشبكة بتتمدد وتاخد الباقي كله — قبل كده
        كان ارتفاعها بيتثبّت على عدد صحيح من الصفوف، فالمساحة الزيادة كانت
        بتقعد شريط فاضي فوق الشبكة (75px في كارت المعاينة).

        ولما الصفوف أكتر من المساحة، الارتفاع بيتقرّب لتحت لعدد صحيح من
        الصفوف، لأن الصف اللي بيتقطع نصّه عند الحدّ بيبان كعيب.

        المساحة بتتحسب من ارتفاع الجدول نفسه مش من ارتفاع الشبكة، وإلا
        الارتفاع المثبّت كان هيقيس نفسه ومش هيرجع يتمدد تاني.
        """
        rows = self.view.verticalHeader()
        row_h = rows.defaultSectionSize()
        header_h = self.view.horizontalHeader().height()
        chrome = self.footer.height()
        if self.total.isVisible():
            chrome += self.total.height()
        room = self.height() - chrome
        if row_h <= 0 or room <= header_h + row_h:
            self._free_view_height()
            return
        content = header_h + len(self.model.rows) * row_h
        if content <= room:
            # الصفوف بتدخل كلها: مفيش داعي لتثبيت الارتفاع، والشبكة تاخد الباقي.
            self._free_view_height()
            return
        target = header_h + ((room - header_h) // row_h) * row_h
        if self.view.height() != target:
            self.view.setFixedHeight(target)
        self._refresh_range()

    def _refresh_range(self) -> None:
        """حدّث أرقام التذييل لما حجم الشبكة يتغيّر."""
        first, last = self._shown_range()
        if (first, last) != getattr(self, "_range_shown", None):
            self._range_shown = (first, last)
            self.footer.show_state(first, last, len(self._data), self._page, self.page_count)

    def _free_view_height(self) -> None:
        """اترك الشبكة تتمدد لتملا الكارت."""
        if self.view.minimumHeight() or self.view.maximumHeight() != _UNBOUNDED:
            self.view.setMinimumHeight(0)
            self.view.setMaximumHeight(_UNBOUNDED)

    def _row_changed(self, *_: Any) -> None:
        """Say which row the reader picked."""
        current = self.view.currentIndex()
        if current.isValid():
            self.rowActivated.emit(current.row())

    def _footer_page(self, target: int) -> None:
        if target == -1:
            self.set_page(self._page - 1)
        elif target == _STEP_NEXT:
            self.set_page(self._page + 1)
        else:
            self.set_page(target)

    def _cell_geometry(self) -> tuple[list[int], list[int]]:
        """Where each total-row cell goes, read off the header as it stands now.

        The header reports every section in viewport coordinates, measured from
        the viewport's left edge whichever way the table is mirrored; the row
        numbers sit on the other side of the viewport, so they are the one cell
        that moves with the direction.
        """
        header = self.view.horizontalHeader()
        viewport = self.view.viewport().width()
        index_w = design.metric("col_index_w")
        positions = [header.sectionViewportPosition(index) for index in range(len(self.columns))]
        widths = [header.sectionSize(index) for index in range(len(self.columns))]
        if self.view.isRightToLeft():
            positions.insert(0, viewport)
        else:
            positions = [position + index_w for position in positions]
            positions.insert(0, 0)
        widths.insert(0, index_w)
        return positions, widths

    def _sync_widths(self, *_: Any) -> None:
        """Redraw the total row after the columns move."""
        self.total.update()

    def visible_rows(self) -> int:
        """كام صف بيدخل فعلًا في المساحة اللي الشبكة واقفة فيها."""
        row_h = self.view.verticalHeader().defaultSectionSize()
        header_h = self.view.horizontalHeader().height()
        if row_h <= 0:
            return 0
        return max(0, (self.view.height() - header_h) // row_h)

    def _shown_range(self) -> tuple[int, int]:
        """أول وآخر صف ظاهر على الشاشة.

        التذييل بيقول للمستخدم اللي شايفه قدامه مش حجم صفحة البيانات: «عرض
        1 إلى 50 من 148» وفوقه 20 صف كان بيقول رقم مش موجود على الشاشة.
        """
        if not self._data:
            return 0, 0
        first = (self._page - 1) * self._page_size + 1
        on_page = min(self._page_size, len(self._data) - (first - 1))
        shown = self.visible_rows() or on_page
        return first, first + min(on_page, shown) - 1

    def _page_rows(self) -> list[Mapping[str, Any] | Sequence[Any]]:
        start = (self._page - 1) * self._page_size
        return self._data[start : start + self._page_size]

    def _refresh(self) -> None:
        """Redraw the page, the total row and the footer from the data in hand."""
        self._page = min(max(1, self._page), self.page_count)
        rows = self._page_rows()
        self.model.set_rows(rows)
        self.empty.setVisible(not rows)
        self.view.setVisible(bool(rows))
        first, last = self._shown_range()
        self.footer.show_state(first, last, len(self._data), self._page, self.page_count)
        self._show_total()
        self._sync_widths()

    def _show_total(self) -> None:
        if self._total is None:
            self.total.set_cells([])
            return
        words: list[str] = [""]
        aligns: list[Qt.AlignmentFlag] = [Qt.AlignmentFlag.AlignHCenter]
        named = False
        for column in self.columns:
            value = self._total.get(column.key)
            aligns.append(self._total_align(column))
            if column.kind == "status":
                words.append("")
            elif value is None:
                words.append(DASH)
            elif column.kind == "number":
                number = _as_number(value)
                words.append(DASH if number is None else _number_in(column, number))
            else:
                named = named or bool(str(value).strip())
                words.append(str(value))
        if not named:
            self._name_total(words)
        self.total.set_cells(words, aligns)

    @staticmethod
    def _total_align(column: Column) -> Qt.AlignmentFlag:
        """A total cell reads the way the column above it reads."""
        if column.align == "center":
            return Qt.AlignmentFlag.AlignHCenter
        if column.align == "start":
            return Qt.AlignmentFlag.AlignLeading
        return Qt.AlignmentFlag.AlignTrailing

    def _name_total(self, words: list[str]) -> None:
        """Put the total's own word in the roomiest column that carries text."""
        text_columns = [
            (index, column) for index, column in enumerate(self.columns) if column.kind == "text"
        ]
        if not text_columns:
            return
        index, _ = max(text_columns, key=lambda pair: pair[1].width or 10**6)
        words[index + 1] = total_label()
