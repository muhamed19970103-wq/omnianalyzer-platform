"""شاشة مقارنة مصدرين: نفس الرقم من إكسل ومن PDF، والفرق بينهم.

الشاشة بتقرأ من نفس الاتصال اللي الشبكة بتقرأ منه، فمفيش ملف بيتفتح مرتين ولا
نسخة تانية من البيانات. اختيار المفتاح اختياري: لو محمد حدده، التزويج عليه؛
لو سيبه، المحرك (`MatchEngine`) هو اللي يزوّج بقواعده.

تلات حالات لازم تبان، وكل واحدة معناها مختلف في المراجعة:
- متزوّج وفيه فرق: الرقمين موجودين والفرق مش صفر.
- متزوّج والفرق صفر: مطابق.
- موجود في مصدر ومش موجود في التاني: أخطر واحدة، وبتطلع في الجدول مش بتتشال.
والصف اللي فيه حقل ناقص أو عمود مش مفهوم بيطلع بتحذيره جنبه، مش بيتشال.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.analysis.cross_source.amounts import parse_amount
from omni.analysis.cross_source.compare import (
    STATUS_DIFFERS,
    STATUS_ONLY_LEFT,
    STATUS_ONLY_RIGHT,
    STATUS_SAME,
    STATUS_UNREADABLE,
    SourceComparison,
    SourceSpec,
    compare_sources,
    gap_lines,
)
from omni.analysis.cross_source.linked import (
    FIELD_ORDER,
    LINK_DIFFERS,
    LINK_NEEDS_REVIEW,
    LINK_ONLY_ONE,
    LINK_SAME,
    LinkedReconciliation,
    LinkedSource,
    link_sources,
)
from omni.analysis.cross_source.places import PAGE_COLUMNS
from omni.analysis.cross_source.records import SourceKind
from omni.branding.catalog import t
from omni.branding.counts import arabic_digits, count_of
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable
from omni.ui.components.fields import Field, SelectField
from omni.ui.components.numbers import format_amount

logger = logging.getLogger(__name__)

__all__ = ["CrossSourceScreen"]

#: أسماء الحقول اللي المحوّل بيسمّيها، بالكلمة اللي القارئ بيفهمها.
_FIELD_WORDS: Final[dict[str, str]] = {
    "name": "shell.cross_source.field.name",
    "tax_id": "shell.cross_source.field.tax_id",
    "phone": "shell.cross_source.field.phone",
    "email": "shell.cross_source.field.email",
    "address": "shell.cross_source.field.address",
    "amount": "shell.cross_source.field.amount",
}

#: علامة «مفيش مفتاح» في قايمة المفتاح، بتتقارن بالنص اللي القارئ شايفه.
_NO_KEY: Final[str] = t("shell.cross_source.no_key")

#: عنصر «— اختر —»: بيدي الكومبو اسم يتقري من أول لحظة، ومش عمود حقيقي.
_PICK: Final[str] = t("shell.cross_source.pick_one")

#: وضع الشاشة: سجل واحد لكل كيان، أو مقارنة مصدرين زي الأول.
_MODE_LINKED: Final[str] = "linked"
_MODE_COMPARE: Final[str] = "compare"

#: أسماء أعمدة المكان جاية من محرك المقارنة: أسماء أعمدة في ملف المستخدم، مش
#: نص واجهة، فمش بتتكتب هنا.
_PAGE_COLUMNS: Final[tuple[str, ...]] = PAGE_COLUMNS

#: أقل ارتفاع يفضل للجدول الأساسي. 72 بيسيب سطرين ظاهرين على 1366×785 مع
#: كل الخانات والسطور التانية؛ الشبكة بتكبر لوحدها لما النافذة تكبر.
_MIN_TABLE_HEIGHT: Final[int] = 72

#: أقل عدد صفوف كاملة بتعرضها لوحة التفاصيل قبل السكرول.
_DETAIL_ROWS: Final[int] = 2

#: أقصى نصيب لوحة التفاصيل من المساحة: الجدول الأساسي بيفضل هو الأكبر.
_DETAIL_SHARE: Final[float] = 0.45

#: عرض اختيار «الوضع»: على قد «مقارنة مصدرين» مش بعرض الكارت.
_MODE_WIDTH: Final[int] = 240

#: العدد اللي العربية بتاخد معاه صيغة المثنى.
_DUAL: Final[int] = 2

#: عرض خانة في سطر المقارنة: ٨ خانات و«قارن» بيدخلوا في كارت 829 بكسل.
_COMPARE_FIELD_WIDTH: Final[int] = 84

#: المسافة بين خانات سطر المقارنة.
_FIELD_SPACING: Final[int] = 6

#: عرض خانة «المعلن قصاد الدفتر».
_DECLARED_WIDTH: Final[int] = 220

#: كام صف من اللي بيكوّنوا الفرق يتكتبوا بالاسم.
_GAP_SHOWN: Final[int] = 3

#: أقصى عدد مصادر على الشاشة الواحدة، عشان القايمة ما تبقاش سكريول بلا آخر.
_MAX_LINKED_SOURCES: Final[int] = 4


def _readable(name: str, number: int) -> str:
    """اسم المصدر في ترويسة العمود: الاسم اللي المستخدم شايفه، مش ترقيم من عندنا.

    «الجدول 1» و«الجدول 2» أسامي بتاعتنا: المحاسب عارف مصدره اسمه `sales` أو
    `invoice`، والترويسة لازم تقول نفس الاسم عشان يعرف هو بيبص على أنهي ملف.
    الترقيم بيفضل بس لما الاسم فاضي، ووقتها «المصدر الأول» و«المصدر الثاني».
    """
    text = str(name).strip()
    if text:
        return text
    return t(
        "shell.cross_source.columns.source_first"
        if number == 1
        else "shell.cross_source.columns.source_second"
    )


class _LinkedDetail(QTableWidget):
    """لوحة تفاصيل الصف المختار: كل قيمة في سطر، ومصدرها ومكانها جنبها.

    جدول من غير ترقيم صفحات ولا صف مجاميع: اللوحة دي بتعرض صف واحد بس، وفوتر
    الترقيم بياخد مساحة الجدول الأساسي من غير فايدة.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """أربع خلايا ثابتة: الحقل، القيمة، المصدر، مكان القراءة."""
        super().__init__(0, 4, parent)
        self.setObjectName("DataGrid")
        self.setHorizontalHeaderLabels(
            [
                t("shell.cross_source.linked.columns.field"),
                t("shell.cross_source.linked.columns.value"),
                t("shell.cross_source.linked.columns.source"),
                t("shell.cross_source.linked.columns.place"),
            ]
        )
        self.verticalHeader().setVisible(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWordWrap(False)
        self.setShowGrid(False)
        self.setAlternatingRowColors(False)
        # السكرول ظاهر دايمًا: اللوحة أطول من المساحة اللي واخداها، ومن غير
        # السكرول آخر صف بيبان مقصوص ومحدش يعرف إن فيه باقي.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        for index, width in enumerate((120, 300, 150, 130)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(index, width)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt's own name
        """ارتفاع مطلوب ثابت: الجدول الأساسي هو اللي ياخد المساحة الزيادة."""
        return QSize(super().sizeHint().width(), 150)

    @property
    def rows(self) -> list[list[str]]:
        """الخلايا زي ما هي معروضة، صف في قايمة."""
        out: list[list[str]] = []
        for row in range(self.rowCount()):
            cells: list[str] = []
            for column in range(4):
                item = self.item(row, column)
                cells.append(item.text() if item is not None else "")
            out.append(cells)
        return out

    def set_rows(self, rows: Sequence[dict[str, Any]]) -> None:
        """املا اللوحة بالقيم اللي جاية من الصف المختار."""
        self.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, key in enumerate(("field", "value", "source", "place")):
                item = QTableWidgetItem(str(row.get(key, "")))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.setItem(index, column, item)


class CrossSourceScreen(QWidget):
    """شاشتين مصدر جنب بعض، وجدول الفروق بينهم."""

    def __init__(  # noqa: PLR0915 - one screen, built once
        self, theme_name: str = "light", parent: Any = None
    ) -> None:
        """ابدأ بشاشة فاضية تقول إنها محتاجة جدولًا مفتوحًا."""
        super().__init__(parent)
        self.setObjectName("crossSourceScreen")
        self._theme_name = theme_name
        self._connection: Any = None
        self._open_view = ""
        self._comparison: SourceComparison | None = None
        self._last_error: BaseException | None = None

        self._card = Card(
            t("shell.cross_source.title"), theme_name, self, stretch=False, header=True
        )
        self._summary = QLabel(t("shell.cross_source.empty"), self._card)
        self._summary.setObjectName("CardSub")

        # الكومبو بيفتح بعنصر «— اختر —» مش فاضي: كومبو فاضي مالوش اسم يتقري،
        # ومحمد بيفتح الشاشة ويلاقي خانات بلا معنى.
        self._left = SelectField(t("shell.cross_source.left"), [_PICK], theme_name, self._card)
        self._right = SelectField(t("shell.cross_source.right"), [_PICK], theme_name, self._card)
        self._left_amount = SelectField(
            t("shell.cross_source.amount"), [_PICK], theme_name, self._card
        )
        self._right_amount = SelectField(
            t("shell.cross_source.amount"), [_PICK], theme_name, self._card
        )
        self._left_key = SelectField(t("shell.cross_source.key"), [_PICK], theme_name, self._card)
        self._right_key = SelectField(t("shell.cross_source.key"), [_PICK], theme_name, self._card)
        # مفتاح تاني اختياري: رقم الفاتورة لوحده بيتكرر (نفس الرقم في شهرين)،
        # و«الفاتورة + العميل» بيميّز الصف. من غيره الصف التاني بيتقرا مكرر.
        self._left_key2 = SelectField(
            t("shell.cross_source.key_second"), [_PICK], theme_name, self._card
        )
        self._right_key2 = SelectField(
            t("shell.cross_source.key_second"), [_PICK], theme_name, self._card
        )
        # اسم كل كومبو بيقول ناحيته: «المصدر الأول: عمود المبلغ» مش «عمود المبلغ»
        # مرتين، عشان قارئ الشاشة يفرّق بينهم.
        for side, field in (
            ("left", self._left),
            ("left", self._left_amount),
            ("left", self._left_key),
            ("left", self._left_key2),
            ("right", self._right),
            ("right", self._right_amount),
            ("right", self._right_key),
            ("right", self._right_key2),
        ):
            label = field.label.text()
            field.combo.setAccessibleName(
                t(
                    "shell.cross_source.field_name",
                    side=t(f"shell.cross_source.{side}"),
                    label=label,
                )
            )

        self._run = Button(t("shell.cross_source.run"), "primary", parent=self._card)
        self._run.clicked.connect(self.compare)

        self._table = DataTable(
            columns=self._table_columns(
                t("shell.cross_source.columns.left"),
                t("shell.cross_source.columns.right"),
                t("shell.cross_source.columns.key"),
            ),
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
        )

        first_row = QHBoxLayout()
        first_row.setSpacing(_FIELD_SPACING)
        # تلات مجموعات لكل مصدر: المصدر، المبلغ، والمفاتيح (خانتين تحت عنوان
        # واحد). العنوان بكلمة واحدة، فمافيش ليب يلف سطرين وياخد 29 بكسل.
        for source, amount, key, second in (
            (self._left, self._left_amount, self._left_key, self._left_key2),
            (self._right, self._right_amount, self._right_key, self._right_key2),
        ):
            for field in (source, amount):
                field.setMaximumWidth(_COMPARE_FIELD_WIDTH)
            first_row.addWidget(source)
            first_row.addWidget(amount)
            first_row.addWidget(self._keys_group(key, second))
        first_row.addWidget(self._run)
        controls = QVBoxLayout()
        controls.setSpacing(8)
        controls.addLayout(first_row)
        # مسار المقارنة القديم بيفضل شغال ورا مفتاح تبديل: اللي اتشال من الشاشة
        # ما بيتشالش من المنتج، ومحمد يقدر يرجع له في أي وقت.
        self._compare_controls = QWidget(self._card)
        self._compare_controls.setLayout(controls)

        self._mode = SelectField(
            t("shell.cross_source.mode"),
            [t("shell.cross_source.mode.linked"), t("shell.cross_source.mode.compare")],
            theme_name,
            self._card,
        )
        self._mode.combo.currentIndexChanged.connect(self._mode_changed)

        self._linked_rows: list[tuple[QWidget, SelectField, SelectField, SelectField]] = []
        self._linked_controls = QWidget(self._card)
        self._linked_layout = QVBoxLayout(self._linked_controls)
        self._linked_layout.setContentsMargins(0, 0, 0, 0)
        self._linked_layout.setSpacing(6)
        for _index in range(2):
            self._add_linked_source()
        self._add_source = Button(
            t("shell.cross_source.add_source"), "secondary", parent=self._card
        )
        self._add_source.clicked.connect(lambda _checked=False: self._add_linked_source())
        self._linked_run = Button(t("shell.cross_source.link"), "primary", parent=self._card)
        self._linked_run.clicked.connect(self.link)
        self._linked_summary = QLabel("", self._card)
        self._linked_summary.setObjectName("CardSub")
        self._linked_table = DataTable(
            columns=self._linked_columns(()),
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
        )
        self._linked_table.setMinimumHeight(100)
        # التفاصيل في جدول صغير مرتّب (حقل، قيمة، مصدر، مكان) مش نص في لابل:
        # سطر فيه عربي ولاتيني وأرقام بيتفرقع لما يتكتب في لابل واحد، والقيمة
        # بتبعد عن اسم الحقل، واللي بيقرا ما بيعرفش قيمة مين دي.
        # السطر اللي فوق اللوحة بيقول القاعدة قبل ما المستخدم يختار صف، وبعدها
        # بيقول الكيان اللي اتختار وحالته.
        self._linked_detail_head = QLabel(t("shell.cross_source.linked.note"), self._card)
        self._linked_detail_head.setObjectName("CardSub")
        self._linked_detail_head.setWordWrap(True)
        self._linked_detail = _LinkedDetail(self._card)
        self._linked_detail.setMinimumHeight(110)
        self._linked: LinkedReconciliation | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._card)
        body = QVBoxLayout()
        body.setSpacing(6)
        # «الوضع» اختيار من اتنين: مربع بعرض الكارت كله كان بيتقري حقل فاضي
        # كبير، والاختيار نفسه بيتقري في آخره. العرض على قد المحتوى.
        # مش أضيق من أطول اختيار في اللغة الحالية، عشان النص مايتقصّش.
        self._mode.setMinimumWidth(self._mode.sizeHint().width())
        self._mode.setMaximumWidth(max(_MODE_WIDTH, self._mode.sizeHint().width()))
        # «المعلن قصاد الدفتر» جنب «الوضع» في نفس السطر: الفراغ الأفقي اللي في
        # الشاشة بيتشغل، ومافيش سطر جديد بياكل من الجدول.
        self._declared = Field(
            t("shell.cross_source.declared"),
            t("shell.cross_source.declared_hint"),
            theme_name,
            self._card,
        )
        self._declared.setMaximumWidth(_DECLARED_WIDTH)
        self._declared.edit.textChanged.connect(self._update_declared)
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.addWidget(self._mode)
        mode_row.addStretch(1)
        mode_row.addWidget(self._declared)
        body.addLayout(mode_row)
        body.addWidget(self._linked_controls)
        linked_buttons = QHBoxLayout()
        linked_buttons.setSpacing(12)
        linked_buttons.addWidget(self._add_source)
        linked_buttons.addWidget(self._linked_run)
        linked_buttons.addStretch(1)
        body.addLayout(linked_buttons)
        body.addWidget(self._linked_summary)
        # الجدول واللوحة في سبليتر: المساحة بتتقسم بينهم، والمستخدم بيشد الفاصل
        # لو عايز يشوف تفاصيل أوسع. قبل كده اللوحة كانت بتطلع من تحت النافذة
        # على 1366، وآخر حقل فيها كان مش ممكن توصله.
        detail_box = QWidget(self._card)
        detail_layout = QVBoxLayout(detail_box)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(4)
        detail_layout.addWidget(self._linked_detail_head)
        detail_layout.addWidget(self._linked_detail, 1)
        self._linked_split = QSplitter(Qt.Orientation.Vertical, self._card)
        self._linked_split.setChildrenCollapsible(False)
        self._linked_split.setHandleWidth(8)
        self._linked_split.addWidget(self._linked_table)
        self._linked_split.addWidget(detail_box)
        self._linked_split.setStretchFactor(0, 3)
        self._linked_split.setStretchFactor(1, 2)
        self._linked_split.setSizes([190, 155])
        body.addWidget(self._linked_split, 1)
        body.addWidget(self._compare_controls)
        body.addWidget(self._summary)
        # الأعمدة اللي المحوّل مش فاهمها: سطر واحد لكل مصدر، مش تحذير على كل صف.
        self._unmapped = QLabel("", self._card)
        self._unmapped.setObjectName("CardSub")
        self._unmapped.hide()
        body.addWidget(self._unmapped)
        # الفرق الكلي الأول، وبعده الصفوف اللي بتكوّنه: المحاسب بيبدأ من الرقم
        # اللي بيسأله عنه، مش من أول صف في الجدول.
        # «المعلن قصاد الدفتر»: المحاسب عنده رقم معلن (إقرار) ورقم من الدفتر،
        # وأول حاجة بيسألها هي الفرق. الخانة والسطر في نفس الصف مع الإجماليات:
        # سطر لوحدها كان بياكل 50 بكسل من الجدول.
        declared_row = QHBoxLayout()
        declared_row.setSpacing(12)
        self._declared_line = QLabel("", self._card)
        self._declared_line.setObjectName("CardSub")
        self._declared_line.hide()
        self._totals = QLabel("", self._card)
        self._totals.setObjectName("CardTitle")
        self._totals.hide()
        declared_row.addWidget(self._totals, 1)
        declared_row.addWidget(self._declared_line, 1)
        body.addLayout(declared_row)
        # الصفوف اللي بتكوّن الفرق: أكبر تلاتة، والباقي بعدد.
        self._gap = QLabel("", self._card)
        self._gap.setObjectName("CardSub")
        self._gap.hide()
        body.addWidget(self._gap)
        body.addWidget(self._table, 1)
        # اتجاه الفرق لازم يتقال: «الفرق» لوحده مش بيقول مين ناقص مين.
        self._note = QLabel(t("shell.cross_source.note"), self._card)
        self._note.setObjectName("CardSub")
        self._note.hide()
        body.addWidget(self._note)
        # المحتوى جوه جسم الكارت مش في لايوت الكارت نفسه: جسم الكارت فاضي وله
        # سترتش، فحط المحتوى جنبه بيخلي نص المساحة الزيادة تروح لصندوق فاضي.
        self._card.body.addLayout(body, 1)

        self._left.combo.currentTextChanged.connect(self._fill_columns)
        self._right.combo.currentTextChanged.connect(self._fill_columns)
        for field in (
            self._left_amount,
            self._right_amount,
            self._left_key,
            self._right_key,
            self._left_key2,
            self._right_key2,
        ):
            field.combo.currentTextChanged.connect(self._update_run)
        self._update_run()
        self.set_mode(_MODE_LINKED)

    # ------------------------------------------------------------------ المصادر

    def showEvent(self, event: Any) -> None:  # noqa: N802
        """الشاشة بتاخد الاتصال المفتوح كل مرة تتفتح، مش مرة واحدة."""
        super().showEvent(event)
        self._ensure_connection()

    def _ensure_connection(self) -> None:
        """لو محدش باعت الاتصال، خُده من الشبكة اللي في النافذة."""
        if self._connection is not None:
            return
        grid = getattr(self.window(), "grid", None)
        model = grid.model() if grid is not None else None
        if model is not None:
            self.set_connection(model.connection, model.source)

    def set_connection(self, connection: Any, view: str = "") -> None:
        """خُد الاتصال المفتوح، واملأ قايمة المصادر بأسماء العروض."""
        self._connection = connection
        self._open_view = view
        names = self._views(connection)
        for field in (self._left, self._right):
            current = field.combo.currentText()
            field.combo.blockSignals(True)
            field.combo.clear()
            field.combo.addItems([_PICK, *names])
            field.combo.blockSignals(False)
            if current in names:
                field.combo.setCurrentText(current)
            elif names:
                field.combo.setCurrentText(names[0])
        if len(names) > 1:
            self._right.combo.setCurrentText(names[1] if names[0] == self._open_view else names[0])
        # المصادر بتاعت السجل المترابط بتاخد نفس القايمة: كل صف مصدر بيبدأ بعرض
        # مختلف، عشان محمد يلاقي الشاشة مليانة مش فاضية.
        for index, (box, view_field, _amount, _key) in enumerate(self._linked_rows):
            current = view_field.combo.currentText()
            view_field.combo.blockSignals(True)
            view_field.combo.clear()
            view_field.combo.addItems([_PICK, *names])
            view_field.combo.blockSignals(False)
            if current in names:
                view_field.combo.setCurrentText(current)
            elif index < len(names):
                view_field.combo.setCurrentText(names[index])
            self._fill_linked(box)
        self._fill_columns()

    def _views(self, connection: Any) -> list[str]:
        """أسماء الجداول والعروض اللي في الاتصال."""
        if connection is None:
            return []
        try:
            rows = connection.execute("SHOW TABLES").fetchall()
        except Exception:
            return []
        return [str(row[0]) for row in rows]

    def _columns(self, view: str) -> list[str]:
        """أعمدة عرض واحد، مع «مفيش مفتاح» في أول قايمة المفتاح."""
        if self._connection is None or not view:
            return []
        try:
            described = self._connection.execute(f'DESCRIBE "{view}"').fetchall()
            return [str(row[0]) for row in described]
        except Exception:
            return []

    def _fill_columns(self, *_args: Any) -> None:
        """املأ قوايم الأعمدة لما المصدر يتغيّر."""
        pairs = (
            (self._left, self._left_amount, self._left_key, self._left_key2),
            (self._right, self._right_amount, self._right_key, self._right_key2),
        )
        for view_field, amount_field, key_field, second_key in pairs:
            self._fill_one(view_field, amount_field, key_field, second_key)
        self._update_run()

    def _fill_one(
        self,
        view_field: SelectField,
        amount_field: SelectField,
        key_field: SelectField,
        second_key: SelectField,
    ) -> None:
        """قايمة المبلغ وقوايم المفاتيح لعرض واحد."""
        view = view_field.combo.currentText()
        names = self._columns("" if view == _PICK else view)
        for field, options, default in (
            (amount_field, [_PICK, *names], names[-1] if names else _PICK),
            (key_field, [_PICK, _NO_KEY, *names], _NO_KEY if names else _PICK),
            (second_key, [_PICK, _NO_KEY, *names], _NO_KEY if names else _PICK),
        ):
            current = field.combo.currentText()
            field.combo.clear()
            field.combo.addItems(options)
            field.combo.setCurrentText(current if current in options else default)

    # ------------------------------------------------------------------ المقارنة

    def _spec(
        self,
        view_field: SelectField,
        amount_field: SelectField,
        key_field: SelectField,
        second_key: SelectField | None = None,
    ) -> SourceSpec:
        """حوّل اختيارات الشاشة لمصدر واحد، بمفتاح واحد أو مفتاحين."""
        view = view_field.combo.currentText()
        amount = amount_field.combo.currentText()
        keys = [field.combo.currentText() for field in (key_field, second_key) if field is not None]
        keys = [key for key in keys if key not in (_PICK, _NO_KEY, "")]
        return SourceSpec(
            label="" if view == _PICK else view,
            view="" if view == _PICK else view,
            amount_column="" if amount == _PICK else amount,
            key_column=keys[0] if len(keys) == 1 else "",
            key_columns=tuple(keys) if len(keys) > 1 else (),
            kind=SourceKind.DATABASE,
        )

    def _keys_group(self, *fields: SelectField) -> QWidget:
        """عنوان واحد «المفاتيح» فوق خانتين: المفتاح الأساسي والتاني جنبه.

        «مفتاح ٢» غامضة: مفتاح تاني لمين؟ الخانتين تحت عنوان واحد بيقولوا نفسهم
        إن المفتاح مركّب، والليبل القصير بيرجّع سطر المقارنة لسطر واحد.
        """
        box = QWidget(self._card)
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        head = QLabel(t("shell.cross_source.keys"), box)
        head.setObjectName("fieldLabel")
        column.addWidget(head)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for field in fields:
            field.label.hide()
            field.setMaximumWidth(_COMPARE_FIELD_WIDTH)
            row.addWidget(field)
        column.addLayout(row)
        return box

    def _ready(self) -> bool:
        """هل الاختيارات حقيقية؟ «— اختر —» مش اختيار، فالزرار بيقفل عليها."""
        chosen = (
            self._left.combo.currentText(),
            self._right.combo.currentText(),
            self._left_amount.combo.currentText(),
            self._right_amount.combo.currentText(),
        )
        return all(value and value != _PICK for value in chosen)

    def _update_run(self, *_args: Any) -> None:
        """زرار «قارن» بيتفتح لما يبقى فيه مصدرين وعمودين مبالغ حقيقيين."""
        self._run.setEnabled(self._ready())

    def compare(self) -> SourceComparison | None:
        """قارن المصدرين اللي على الشاشة، واملأ الجدول."""
        self._ensure_connection()
        if self._connection is None:
            self._summary.setText(t("shell.cross_source.empty"))
            return None
        left = self._spec(self._left, self._left_amount, self._left_key, self._left_key2)
        right = self._spec(self._right, self._right_amount, self._right_key, self._right_key2)
        if not left.view or not right.view or not left.amount_column or not right.amount_column:
            self._summary.setText(t("shell.cross_source.pick"))
            return None
        try:
            comparison = compare_sources(self._connection, left, right)
        except Exception as error:
            # فشل صامت في أداة تحليل = نتيجة كاذبة: جدول فاضي بيتقرا «مفيش فروق».
            # الاستثناء بيتسجل في اللوج وبيتحتفظ بيه، والشاشة بتقول إن المقارنة فشلت.
            self._last_error = error
            logger.exception("cross-source comparison failed: %s vs %s", left.label, right.label)
            self._summary.setText(t("shell.cross_source.failed", reason=str(error)))
            self._table.set_rows([])
            self._unmapped.hide()
            return None
        self._comparison = comparison
        self._last_error = None
        self._summary.setText(self._summary_text(comparison))
        self._show_unmapped(comparison)
        # العناوين بأسماء المصادر المختارة: «المصدر الأول» مش بيقول لمحمد هو
        # بيبص على أنهي ملف.
        self._table.set_columns(
            self._table_columns(
                _readable(left.label, 1),
                _readable(right.label, 2),
                " + ".join(left.keys) or t("shell.cross_source.columns.key"),
                warnings=any(row.warnings for row in comparison.rows),
            )
        )
        self._table.set_rows(self._rows(comparison))
        self._show_totals(comparison)
        self._update_declared()
        self._note.show()
        return comparison

    def comparison(self) -> SourceComparison | None:
        """آخر مقارنة اتعملت، للاختبارات وللتصدير بعدين."""
        return self._comparison

    def last_error(self) -> BaseException | None:
        """الاستثناء اللي منع آخر مقارنة، لو فيه — عشان الفشل ما يبقاش صامت."""
        return self._last_error

    # -------------------------------------------------------- السجل المترابط

    def _add_linked_source(self) -> None:
        """زوّد مصدرًا للتجميع: عرض، وعمود مبلغ، وعمود مفتاح اختياري."""
        if len(self._linked_rows) >= _MAX_LINKED_SOURCES:
            return
        len(self._linked_rows) + 1
        box = QWidget(self._linked_controls)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        view = SelectField(t("shell.cross_source.new_source"), [_PICK], self._theme_name, box)
        amount = SelectField(t("shell.cross_source.amount"), [_PICK], self._theme_name, box)
        key = SelectField(t("shell.cross_source.key"), [_PICK, _NO_KEY], self._theme_name, box)
        for field in (view, amount, key):
            # العنوان جنب الكومبو مش فوقه: تلات مصادر × سطرين بياكلوا مساحة
            # الجدول اللي المستخدم جاي عشانه.
            stacked = field.layout()
            if isinstance(stacked, QBoxLayout):
                stacked.setDirection(QBoxLayout.Direction.RightToLeft)
            row.addWidget(field)
        # عنوان الصندوق اسم المصدر اللي جواه، مش رقم ترتيبه: القارئ بيدوّر على
        # «أنهي ملف»، والرقم مش بيقوله. الأوبجكت نيم بيفرّق العنوان عن باقي
        # عناوين الحقول في فحص الأرقام، وشكله زي أي عنوان حقل.
        view.label.setObjectName("SourceCaption")
        view.combo.currentTextChanged.connect(lambda *_args, target=box: self._fill_linked(target))
        view.combo.currentTextChanged.connect(
            lambda *_args, target=box: self._name_linked_source(target)
        )
        self._linked_layout.addWidget(box)
        # المصدر الجديد بياخد قايمة العروض على طول: كومبو فيه «— اختر —» بس
        # بيخلي محمد يفتح صف مصدر ما يقدرش يختار فيه حاجة.
        names = self._views(self._connection)
        view.combo.addItems(names)
        used = {field.combo.currentText() for _b, field, _a, _k in self._linked_rows}
        fresh = next((name for name in names if name not in used), names[0] if names else "")
        if fresh:
            view.combo.setCurrentText(fresh)
        self._linked_rows.append((box, view, amount, key))
        self._fill_linked(box)
        self._name_linked_source(box)

    def _name_linked_source(self, box: QWidget) -> None:
        """عنوان الصندوق واسم كل كومبو جواه: اسم المصدر المختار."""
        for position, (target, view, amount, key) in enumerate(self._linked_rows, start=1):
            if target is not box:
                continue
            chosen = view.combo.currentText().strip()
            caption = (
                _readable(chosen, position)
                if chosen and chosen != _PICK
                else t("shell.cross_source.new_source")
            )
            view.label.setText(caption)
            view.combo.setAccessibleName(caption)
            for field in (amount, key):
                field.combo.setAccessibleName(
                    t("shell.cross_source.field_name", side=caption, label=field.label.text())
                )
            return

    def _fill_linked(self, box: QWidget) -> None:
        """قوايم المبلغ والمفتاح لمصدر واحد من قايمة المصادر."""
        for target, view, amount, key in self._linked_rows:
            if target is not box:
                continue
            view_name = view.combo.currentText()
            names = self._columns("" if view_name == _PICK else view_name)
            for field, options, default in (
                (amount, [_PICK, *names], names[-1] if names else _PICK),
                (key, [_PICK, _NO_KEY, *names], _NO_KEY if names else _PICK),
            ):
                current = field.combo.currentText()
                field.combo.blockSignals(True)
                field.combo.clear()
                field.combo.addItems(options)
                field.combo.setCurrentText(current if current in options else default)
                field.combo.blockSignals(False)
            return

    def _location_column(self, view: str) -> str:
        """العمود اللي بيقول مكان الصف الأصلي، لو العرض فيه واحد."""
        for name in self._columns(view):
            if str(name).strip().lower() in {item.lower() for item in _PAGE_COLUMNS}:
                return str(name)
        return ""

    def _kind_of(self, name: str) -> SourceKind:
        """نوع المصدر من اسم العرض: ملف PDF ولا شيت ولا جدول قاعدة بيانات."""
        suffix = Path(str(name)).suffix.lower()
        if suffix == ".pdf":
            return SourceKind.PDF
        if suffix in {".xlsx", ".xlsm", ".xlsb", ".xls", ".ods", ".csv", ".tsv"}:
            return SourceKind.EXCEL
        return SourceKind.DATABASE

    def _linked_specs(self) -> list[LinkedSource]:
        """المصادر اللي على الشاشة كمواصفات للمحرك."""
        specs: list[LinkedSource] = []
        for _box, view, amount, key in self._linked_rows:
            name = view.combo.currentText()
            if not name or name == _PICK:
                continue
            amount_name = amount.combo.currentText()
            key_name = key.combo.currentText()
            specs.append(
                LinkedSource(
                    label=name,
                    view=name,
                    amount_column="" if amount_name == _PICK else amount_name,
                    key_column="" if key_name in (_PICK, _NO_KEY) else key_name,
                    kind=self._kind_of(name),
                    location_column=self._location_column(name),
                )
            )
        return specs

    def set_mode(self, mode: str) -> None:
        """بدّل بين السجل المترابط والمقارنة القديمة، من غير ما يتشال حاجة."""
        linked = mode != _MODE_COMPARE
        self._mode.combo.blockSignals(True)
        self._mode.combo.setCurrentIndex(0 if linked else 1)
        self._mode.combo.blockSignals(False)
        self._linked_controls.setVisible(linked)
        self._add_source.setVisible(linked)
        self._linked_run.setVisible(linked)
        self._linked_summary.setVisible(linked)
        self._linked_split.setVisible(linked)
        self._compare_controls.setVisible(not linked)
        self._summary.setVisible(not linked)
        self._table.setVisible(not linked)
        self._unmapped.setVisible(not linked and bool(self._unmapped.text()))
        self._note.setVisible(not linked and self._comparison is not None)

    def mode(self) -> str:
        """الوضع الحالي: ``linked`` أو ``compare``."""
        return _MODE_COMPARE if self._mode.combo.currentIndex() == 1 else _MODE_LINKED

    def _mode_changed(self, *_args: Any) -> None:
        """المستخدم بدّل الوضع من القايمة."""
        self.set_mode(self.mode())

    def _linked_fields(self, linked: LinkedReconciliation) -> list[str]:
        """الحقول اللي ظهرت في النتيجة، بالترتيب المعروف الأول."""
        present = {item.field for row in linked.rows for item in row.values}
        ordered = [field for field in FIELD_ORDER if field in present]
        return ordered + sorted(present - set(ordered))

    def _field_label(self, field: str) -> str:
        """اسم الحقل بالعربي اللي القارئ فاهمه، وغير المعروف زي ما هو."""
        key = _FIELD_WORDS.get(field)
        return t(key) if key else field

    def _linked_columns(self, fields: Sequence[str]) -> list[Column]:
        """أعمدة السجل: الحالة، الفرق، وبعدها عمود لكل حقل."""
        # الحالة والفرق أعمدة قصيرة بعرض ثابت، والحقول بتتوزع على الباقي: عرض
        # ثابت للكل بيسيب سكريول أفقي على شاشة 1366 ويقطع عمود المبلغ.
        columns = [
            Column(
                "state",
                t("shell.cross_source.columns.state"),
                kind="text",
                align="start",
                width=110,
            ),
            Column(
                "difference",
                t("shell.cross_source.columns.difference"),
                kind="number",
                width=110,
            ),
        ]
        columns.extend(
            Column(field, self._field_label(field), kind="text", align="start") for field in fields
        )
        return columns

    def _linked_cell(self, row: Any, field: str) -> str:
        """قيمة واحدة ومصدرها في الخلية، والباقي عدد في اللوحة.

        خلية فيها تلات قيم ومصادرهم بتفيض على العمود اللي جنبها، واللي بيقراها
        بيشوف نص مقطوع. فالخلية بتقول القيمة الأولى ومصدرها و«+N»، والتفاصيل
        كلها في لوحة تحت الجدول، والتعارض معلّم بـ≠.
        """
        values = row.values_of(field)
        if not values:
            return "—"
        first = values[0]
        if len(values) > 1:
            # قيمة واحدة وعدد الباقي: المصادر التلاتة كلها في اللوحة تحت الجدول،
            # وسردهم في الخلية بيفيض على العمود اللي جنبه.
            text = f"{first.value}{t('shell.cross_source.linked.more', count=str(len(values) - 1))}"
        else:
            text = f"{first.value} ({first.source} {first.location})"
        if field in row.conflicts:
            return f"{t('shell.cross_source.linked.conflict')} {text}"
        return text

    def _linked_detail_head_text(self, row: Any) -> str:
        """سطر واحد فوق لوحة التفاصيل: مين الكيان وإيه حالته."""
        return t(
            "shell.cross_source.linked.detail_head",
            entity=row.entity_id,
            state=t(f"shell.cross_source.linked.state.{row.state}"),
        )

    def _linked_detail_rows(self, row: Any, fields: Sequence[str]) -> list[dict[str, Any]]:
        """كل قيمة في الصف بمصدرها في سطر لوحده، والاختلاف معلّم على الحقل."""
        rows: list[dict[str, Any]] = []
        for field in fields:
            values = row.values_of(field)
            if not values:
                continue
            mark = f"{t('shell.cross_source.linked.conflict')} " if field in row.conflicts else ""
            label = f"{mark}{self._field_label(field)}"
            for item in values:
                rows.append(
                    {
                        "field": label,
                        "value": item.value,
                        "source": item.source,
                        "place": item.location,
                    }
                )
        return rows

    def _linked_row_changed(self, current: Any, _previous: Any = None) -> None:
        """الصف المختار: تفاصيله كلها في اللوحة تحت الجدول."""
        if self._linked is None or not current.isValid():
            return
        index = int(current.row())
        if not 0 <= index < len(self._linked.rows):
            return
        fields = self._linked_fields(self._linked)
        row = self._linked.rows[index]
        self._linked_detail_head.setText(self._linked_detail_head_text(row))
        self._linked_detail.set_rows(self._linked_detail_rows(row, fields))

    def _linked_rows_data(
        self, linked: LinkedReconciliation, fields: Sequence[str]
    ) -> list[dict[str, Any]]:
        """صف لكل كيان، وكل خلية فيها القيمة ومصدرها."""
        rows: list[dict[str, Any]] = []
        for row in linked.rows:
            cells: dict[str, Any] = {
                "state": t(f"shell.cross_source.linked.state.{row.state}"),
                "difference": "" if row.difference is None else str(row.difference),
            }
            for field in fields:
                cells[field] = self._linked_cell(row, field)
            rows.append(cells)
        return rows

    def _linked_summary_text(self, linked: LinkedReconciliation) -> str:
        """سطر واحد بيقول كام كيان وكام مصدر وكام واحد محتاج مراجعة."""
        counts = linked.counts
        return t(
            "shell.cross_source.linked.summary",
            entities=count_of(linked.entities, "shell.cross_source.entities_word"),
            sources=count_of(len(linked.sources), "shell.cross_source.sources_word"),
            same=count_of(counts.get(LINK_SAME, 0), "shell.cross_source.rows"),
            differs=count_of(counts.get(LINK_DIFFERS, 0), "shell.cross_source.rows"),
            only=count_of(counts.get(LINK_ONLY_ONE, 0), "shell.cross_source.rows"),
            review=count_of(counts.get(LINK_NEEDS_REVIEW, 0), "shell.cross_source.rows"),
        )

    def link(self) -> LinkedReconciliation | None:
        """جمّع المصادر اللي على الشاشة في صف واحد لكل كيان."""
        self._ensure_connection()
        if self._connection is None:
            self._linked_summary.setText(t("shell.cross_source.empty"))
            return None
        specs = self._linked_specs()
        if not specs:
            self._linked_summary.setText(t("shell.cross_source.pick"))
            return None
        try:
            linked = link_sources(self._connection, specs)
        except Exception as error:
            # فشل صامت هنا معناه «مفيش كيانات»، وهي نتيجة كاذبة. الاستثناء بيتسجل
            # وبيتحتفظ بيه، والشاشة بتقول إن التجميع فشل.
            self._last_error = error
            logger.exception("cross-source linking failed: %s", [spec.view for spec in specs])
            self._linked_summary.setText(t("shell.cross_source.failed", reason=str(error)))
            self._linked_table.set_rows([])
            self._linked_detail_head.setText(t("shell.cross_source.linked.note"))
            self._linked_detail.set_rows([])
            return None
        self._last_error = None
        self._linked = linked
        fields = self._linked_fields(linked)
        self._linked_table.set_columns(self._linked_columns(fields))
        self._linked_table.set_rows(self._linked_rows_data(linked, fields))
        self._linked_summary.setText(self._linked_summary_text(linked))
        self._linked_split.setSizes([190, 155])
        if not getattr(self, "_linked_wired", False):
            self._linked_table.view.selectionModel().currentRowChanged.connect(
                self._linked_row_changed
            )
            self._linked_wired = True
        # بعد ما الصفوف تتظبط، خلّي ارتفاع اللوحة على قد صفوف كاملة.
        QTimer.singleShot(0, self._fit_linked_panes)
        if linked.rows:
            self._linked_table.view.selectRow(0)
            self._linked_detail_head.setText(self._linked_detail_head_text(linked.rows[0]))
            self._linked_detail.set_rows(self._linked_detail_rows(linked.rows[0], fields))
        else:
            self._linked_detail_head.setText(t("shell.cross_source.linked.note"))
            self._linked_detail.set_rows([])
        return linked

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt's own name
        """أي تغيير في مقاس الشاشة بيعيد ضبط نصيب اللوحة."""
        super().resizeEvent(event)
        if self._linked_split.isVisibleTo(self):
            QTimer.singleShot(0, self._fit_linked_panes)

    def _fit_linked_panes(self) -> None:
        """نصيب الجدول واللوحة: صفوف كاملة في اللوحة، والباقي للجدول.

        لو اللوحة خلصت في نص صف، آخر صف بيبان مقصوص ومحمد مش عارف إن تحته
        باقي. فبنحسب اللوحة على قد صفوف كاملة (تلاتة على الأقل)، والجدول بياخد
        اللي فاضل.
        """
        table = self._linked_table
        detail = self._linked_detail
        if not table.isVisibleTo(self) or not detail.isVisibleTo(self):
            return
        row = detail.rowHeight(0)
        total = self._linked_split.height() - self._linked_split.handleWidth()
        if row <= 0 or total <= 0:
            return
        # ارتفاع الصندوق كله (سطر العنوان + اللوحة) ناقص اللي بيتعرض فعلًا.
        box = detail.parentWidget() or detail
        chrome = box.height() - detail.viewport().height()
        # الحد الأدنى للوحة على قد صفوف كاملة، وإلا السبليتر بيرجّعها لنص صف.
        detail.setMinimumHeight(row * _DETAIL_ROWS)
        fit = (total - _MIN_TABLE_HEIGHT - chrome) // row
        cap = (int(total * _DETAIL_SHARE) - chrome) // row
        rows = max(_DETAIL_ROWS, min(fit, cap))
        want = chrome + rows * row
        table_height = total - want
        if table_height < _MIN_TABLE_HEIGHT:
            return
        self._linked_split.setSizes([table_height, want])

    def linked(self) -> LinkedReconciliation | None:
        """آخر تجميع اتعمل، للاختبارات وللتصدير بعدين."""
        return self._linked

    def _summary_text(self, comparison: SourceComparison) -> str:
        """سطر واحد بجملة محاسب عن حالات الصفوف.

        الجملة القديمة كانت بتفتح بـ«اتزوج ٣» — كلمة مش بتاعة المحاسب — وبتقول
        «صفين» بدل «متطابقين» في محل الصفة. الحالات اللي عددها صفر مش بتتكتب:
        «٠ مش مقروء» بتضيف كلمة من غير معلومة.
        """
        counts = comparison.counts
        only = counts.get(STATUS_ONLY_LEFT, 0) + counts.get(STATUS_ONLY_RIGHT, 0)
        total = comparison.compared + only + counts.get(STATUS_UNREADABLE, 0)
        parts: list[str] = []
        for count, key in (
            (counts.get(STATUS_DIFFERS, 0), "differs"),
            (counts.get(STATUS_SAME, 0), "same"),
            (only, "only"),
            (counts.get(STATUS_UNREADABLE, 0), "unreadable"),
        ):
            if not count:
                continue
            dual = count == _DUAL
            word = t(
                f"shell.cross_source.summary.{key}_two"
                if dual
                else f"shell.cross_source.summary.{key}"
            )
            parts.append(f"{arabic_digits(count)} {word}")
        # الجملة بتبدأ بكلمة عربية، مش برقم: الجملة اللي بتبدأ بـ«٥» بتترسم من
        # الشمال فيقلب ترتيبها (علامة RLM وحدها مش كفاية في Qt)، فالمحاسب بيقرا
        # «في مصدر واحد» الأول و«٥ صفوف» الأخير.
        return t(
            "shell.cross_source.summary.head",
            rows=count_of(total, "shell.cross_source.rows_head"),
            parts=t("shell.cross_source.list_separator").join(parts)
            if parts
            else t("shell.cross_source.summary.clean"),
        )

    def _totals_text(self, comparison: SourceComparison) -> str:
        """الفرق الكلي وإجمالي كل مصدر في سطر واحد، بالأرقام بتنسيق واحد."""
        totals = comparison.totals
        return t(
            "shell.cross_source.totals",
            left=_money(totals.left),
            right=_money(totals.right),
            difference=_money(totals.difference),
        )

    def _show_totals(self, comparison: SourceComparison) -> None:
        """اكتب سطر الإجماليات، وخلّيه مختفي لو مفيش أرقام تتجمع."""
        if not comparison.rows:
            self._totals.hide()
            return
        # السطر فوق الجدول وبس: صف مجاميع مثبّت تحت الجدول بياكل صف من اللي
        # بيتعرض، فالفوتر يقول «١ إلى ٤ من ٥» والصف الخامس موجود تحت.
        self._totals.setText(self._totals_text(comparison))
        self._totals.show()

    def _declared_amount(self) -> Decimal | None:
        """المبلغ اللي المستخدم كتبه، أو None لو الخانة فاضية أو مش رقم."""
        text = self._declared.text.strip()
        if not text:
            return None
        try:
            return parse_amount(text).amount
        except Exception:
            return None

    def _update_declared(self, *_args: Any) -> None:
        """اكتب الفرق بين المعلن وإجمالي المصدر الأول، والصفوف اللي بتفسّره."""
        comparison = self._comparison
        declared = self._declared_amount()
        if comparison is None or declared is None:
            self._declared_line.hide()
            self._gap.hide()
            if comparison is not None and self._declared.text.strip():
                self._declared.set_error(t("shell.cross_source.declared_unreadable"))
            else:
                self._declared.set_error("")
            return
        self._declared.set_error("")
        totals = comparison.totals
        difference = declared - totals.left
        self._declared_line.setText(
            t(
                "shell.cross_source.declared_line",
                declared=_money(declared),
                source=_readable(comparison.left.label, 1),
                ledger=_money(totals.left),
                difference=_money(difference),
            )
        )
        self._declared_line.show()
        self._show_gap(comparison)

    def _show_gap(self, comparison: SourceComparison) -> None:
        """أكبر تلات صفوف بتكوّن الفرق، والباقي بعدد — الفرق جاي منين."""
        lines = gap_lines(comparison)
        if not lines:
            self._gap.hide()
            return
        shown = [
            t(
                "shell.cross_source.gap_line",
                row=line.key,
                amount=_signed(line.contribution),
            )
            for line in lines[:_GAP_SHOWN]
        ]
        text = t("shell.cross_source.gap_head", lines=" · ".join(shown))
        if len(lines) > _GAP_SHOWN:
            text = f"{text} {t('shell.cross_source.gap_more', count=str(len(lines) - _GAP_SHOWN))}"
        self._gap.setText(text)
        self._gap.show()

    def _show_unmapped(self, comparison: SourceComparison) -> None:
        """اكتب سطر الأعمدة المش مفهومة، وخلّيه مختفي لو مفيش حاجة تتقال."""
        lines = self._unmapped_lines(comparison)
        self._unmapped.setText("\n".join(lines))
        self._unmapped.setVisible(bool(lines))

    def _unmapped_lines(self, comparison: SourceComparison) -> list[str]:
        """الأعمدة الغريبة لكل مصدر في سطر واحد: العدد والاسم، مش كود."""
        lines: list[str] = []
        for side, columns in (
            (t("shell.cross_source.left"), comparison.unmapped_left),
            (t("shell.cross_source.right"), comparison.unmapped_right),
        ):
            if not columns:
                continue
            lines.append(
                t(
                    "shell.cross_source.unmapped",
                    count=count_of(len(columns), "shell.cross_source.columns_word"),
                    side=side,
                    columns=" · ".join(columns),
                )
            )
        return lines

    def _table_columns(
        self, left: str, right: str, key: str, *, warnings: bool = True
    ) -> list[Column]:
        """أعمدة الجدول: الصف، حالته، المصدرين، الفرق، والتحذير لما يبقى فيه تحذير.

        عمود فاضي في كل الصفوف بياخد 320 بكسل من عرض الأرقام ومش بيقول حاجة،
        فبيتشال لما مفيش ولا صف عليه تحذير.
        """
        columns = [
            Column("key", key, kind="text", align="start"),
            Column("state", t("shell.cross_source.columns.state"), kind="text", align="start"),
            # عنوان العمود بقى اسم المصدر، فمش بيقول إنه فلوس: العمود نفسه بيقول.
            Column("left", left, kind="number", money=True),
            Column("right", right, kind="number", money=True),
            Column(
                "difference",
                t("shell.cross_source.columns.difference"),
                kind="number",
                money=True,
            ),
            Column(
                "where",
                t("shell.cross_source.columns.where"),
                kind="text",
                align="start",
                width=220,
            ),
        ]
        if warnings:
            columns.append(
                Column(
                    "warning",
                    t("shell.cross_source.columns.warning"),
                    kind="text",
                    align="start",
                    width=320,
                )
            )
        return columns

    def _warning_words(self, warnings: tuple[str, ...]) -> str:
        """التحذيرات بجملة عربية، مش أكواد: القارئ مش هيقرا `missing:name`.

        المحوّل بيبعت الكود ومعه جملة إنجليزي بعد ` | ` كـfallback. الشاشة
        عربية: الجملة دي بتتشال قبل أي حاجة، والكود الغريب بيطلع بجملة عربية
        بتسمّي الكود — نص إنجليزي جوه شاشة عربية بيسيب المحاسب مش فاهم تحذير
        على رقم هو معتمد عليه.
        """
        words: list[str] = []
        for warning in warnings:
            code, _, _fallback = warning.partition(" | ")
            kind, _, detail = code.partition(":")
            if kind == "inferred_column":
                column, _, field = detail.partition("=")
                words.append(
                    t(
                        "shell.cross_source.warn.inferred_column",
                        column=column,
                        field=self._field_words(field),
                    )
                )
            elif kind == "inferred_shape":
                field, _, rest = detail.partition("=")
                value, _, line = rest.partition("@")
                words.append(
                    t(
                        "shell.cross_source.warn.inferred_shape",
                        field=self._field_words(field),
                        value=value,
                        line=line,
                    )
                )
            elif kind == "duplicate_field":
                field, _, pair = detail.partition("=")
                first, _, second = pair.partition(",")
                words.append(
                    t(
                        "shell.cross_source.warn.duplicate_field",
                        field=self._field_words(field),
                        first=first,
                        second=second,
                    )
                )
            elif kind == "missing":
                words.append(
                    t(
                        "shell.cross_source.warn.missing",
                        fields=self._field_words(detail),
                    )
                )
            elif kind == "unmapped":
                words.append(t("shell.cross_source.warn.unmapped", columns=detail))
            elif kind == "amount":
                column, _, value = detail.partition("=")
                words.append(t("shell.cross_source.warn.amount", column=column, value=value))
            elif kind == "float":
                words.append(t("shell.cross_source.warn.float", column=detail))
            elif kind == "unreadable":
                words.append(t("shell.cross_source.warn.unreadable", reason=detail))
            elif kind in ("duplicate", "cluster"):
                words.append(t("shell.cross_source.warn.pairing", pair=detail))
            else:
                # كود مش معروف للشاشة: بنعرض النص الخام اللي المحوّل بعته بدل
                # ما نخفيه، ونسجّله عشان يبان إن فيه كود لسه من غير ترجمة.
                logger.warning("cross-source warning has no Arabic wording: %s", warning)
                words.append(_fallback or code)
        return " · ".join(dict.fromkeys(words))

    def _field_words(self, fields: str) -> str:
        """أسماء الحقول اللي المحوّل بيعرفها بالعربي، وغيرها زي ما هو."""
        return ", ".join(
            t(_FIELD_WORDS[name]) if name in _FIELD_WORDS else name
            for name in fields.split(",")
            if name
        )

    def _state_word(self, status: str, comparison: SourceComparison) -> str:
        """كلمة الحالة اللي تظهر في الجدول.

        الصف اللي في ناحية واحدة بيقول اسم ناحيته: «sales بس» — الترويسة بقت
        باسم المصدر، فـ«في الأول بس» بتسيب القارئ يدوّر مين «الأول».
        """
        if status == STATUS_ONLY_LEFT:
            return t(
                "shell.cross_source.state.only_one",
                source=_readable(comparison.left.label, 1),
            )
        if status == STATUS_ONLY_RIGHT:
            return t(
                "shell.cross_source.state.only_one",
                source=_readable(comparison.right.label, 2),
            )
        return {
            STATUS_DIFFERS: t("shell.cross_source.state.differs"),
            STATUS_SAME: t("shell.cross_source.state.same"),
            STATUS_UNREADABLE: t("shell.cross_source.state.unreadable"),
        }.get(status, status)

    def _rows(self, comparison: SourceComparison) -> list[dict[str, Any]]:
        """صفوف الجدول: القيمة من كل مصدر، والفرق، والتحذير."""
        rows: list[dict[str, Any]] = []
        for row in comparison.rows:
            rows.append(
                {
                    "key": row.key,
                    "state": self._state_word(row.status, comparison),
                    "left": "" if row.left is None else _money(row.left),
                    "right": "" if row.right is None else _money(row.right),
                    "difference": "" if row.difference is None else _money(row.difference),
                    "where": row.where,
                    "warning": self._warning_words(row.warnings),
                }
            )
        return rows


def _signed(value: Decimal) -> str:
    """مبلغ بإشارته: +500.00 زوّد الفرق، (120.00) نقّصه.

    السالب بيتكتب بين قوسين زي العمود بالظبط: نفس الرقم بشكلين على نفس الشاشة
    بيخلّي المحاسب يدوّر على رقمين. الموجب بس هو اللي بياخد `+`، عشان يبان
    إنه بيزوّد الفرق.
    """
    text = _money(value)
    return f"+{text}" if value > 0 else text


def _money(value: Decimal) -> str:
    """الرقم بتنسيق واحد في كل صف: فاصلة آلاف ومنزلتين دايمًا.

    «2500.5» جنب «400.00» بيخلّي العين تقارن أرقام مش على نفس الشكل، والمحاسب
    بيقارن أرقام. الشاشة بتكتب 2,500.50 · 400.00 · 410.40.

    وبتنادي نفس دالة خلية الجدول (`format_amount`) بدل ما تكتب الصيغة بنفسها:
    الصيغة في مكان واحد، فالسالب ما يطلعش `(120.00)` في العمود و`-120.00` في
    السطر تحته.
    """
    return format_amount(value, 2)
