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
from decimal import Decimal
from typing import Any, Final

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from omni.analysis.cross_source.compare import (
    STATUS_DIFFERS,
    STATUS_ONLY_LEFT,
    STATUS_ONLY_RIGHT,
    STATUS_SAME,
    STATUS_UNREADABLE,
    SourceComparison,
    SourceSpec,
    compare_sources,
)
from omni.analysis.cross_source.records import SourceKind
from omni.branding.catalog import t
from omni.branding.counts import count_of
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable
from omni.ui.components.fields import SelectField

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


def _readable(name: str, number: int) -> str:
    """اسم مصدر يقراه المستخدم: اسم الملف لو المصدر ملف، وإلا «الجدول N».

    اسم الجدول الخام في الاستعلام («src»، «sales») مش اسم بيقول حاجة، ومينفعش
    يظهر في ترويسة القارئ بيبص عليها.
    """
    text = str(name).strip()
    if text and "." in text.rsplit("/", 1)[-1]:
        return text
    return t("shell.cross_source.columns.table", number=str(number))


class CrossSourceScreen(QWidget):
    """شاشتين مصدر جنب بعض، وجدول الفروق بينهم."""

    def __init__(self, theme_name: str = "light", parent: Any = None) -> None:
        """ابدأ بشاشة فاضية تقول إنها محتاجة جدولًا مفتوحًا."""
        super().__init__(parent)
        self.setObjectName("crossSourceScreen")
        self._theme_name = theme_name
        self._connection: Any = None
        self._open_view = ""
        self._comparison: SourceComparison | None = None
        self._last_error: BaseException | None = None

        self._card = Card(t("shell.cross_source.title"), theme_name, self, stretch=False)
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
        # اسم كل كومبو بيقول ناحيته: «المصدر الأول: عمود المبلغ» مش «عمود المبلغ»
        # مرتين، عشان قارئ الشاشة يفرّق بينهم.
        for side, field in (
            ("left", self._left),
            ("left", self._left_amount),
            ("left", self._left_key),
            ("right", self._right),
            ("right", self._right_amount),
            ("right", self._right_key),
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

        controls = QHBoxLayout()
        controls.setSpacing(12)
        for field in (self._left, self._left_amount, self._left_key):
            controls.addWidget(field)
        for field in (self._right, self._right_amount, self._right_key):
            controls.addWidget(field)
        controls.addWidget(self._run)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._card)
        body = QVBoxLayout()
        body.setSpacing(8)
        body.addLayout(controls)
        body.addWidget(self._summary)
        # الأعمدة اللي المحوّل مش فاهمها: سطر واحد لكل مصدر، مش تحذير على كل صف.
        self._unmapped = QLabel("", self._card)
        self._unmapped.setObjectName("CardSub")
        self._unmapped.hide()
        body.addWidget(self._unmapped)
        body.addWidget(self._table, 1)
        # اتجاه الفرق لازم يتقال: «الفرق» لوحده مش بيقول مين ناقص مين.
        self._note = QLabel(t("shell.cross_source.note"), self._card)
        self._note.setObjectName("CardSub")
        self._note.hide()
        body.addWidget(self._note)
        layout = self._card.layout()
        layout.addLayout(body, 1)

        self._left.combo.currentTextChanged.connect(self._fill_columns)
        self._right.combo.currentTextChanged.connect(self._fill_columns)
        for field in (
            self._left_amount,
            self._right_amount,
            self._left_key,
            self._right_key,
        ):
            field.combo.currentTextChanged.connect(self._update_run)
        self._update_run()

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
            (self._left, self._left_amount, self._left_key),
            (self._right, self._right_amount, self._right_key),
        )
        for view_field, amount_field, key_field in pairs:
            self._fill_one(view_field, amount_field, key_field)
        self._update_run()

    def _fill_one(
        self, view_field: SelectField, amount_field: SelectField, key_field: SelectField
    ) -> None:
        """قايمة المبلغ وقايمة المفتاح لعرض واحد."""
        view = view_field.combo.currentText()
        names = self._columns("" if view == _PICK else view)
        for field, options, default in (
            (amount_field, [_PICK, *names], names[-1] if names else _PICK),
            (key_field, [_PICK, _NO_KEY, *names], _NO_KEY if names else _PICK),
        ):
            current = field.combo.currentText()
            field.combo.clear()
            field.combo.addItems(options)
            field.combo.setCurrentText(current if current in options else default)

    # ------------------------------------------------------------------ المقارنة

    def _spec(
        self, view_field: SelectField, amount_field: SelectField, key_field: SelectField
    ) -> SourceSpec:
        """حوّل اختيارات الشاشة لمصدر واحد."""
        view = view_field.combo.currentText()
        key = key_field.combo.currentText()
        amount = amount_field.combo.currentText()
        return SourceSpec(
            label="" if view == _PICK else view,
            view="" if view == _PICK else view,
            amount_column="" if amount == _PICK else amount,
            key_column="" if key in (_PICK, _NO_KEY) else key,
            kind=SourceKind.DATABASE,
        )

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
        left = self._spec(self._left, self._left_amount, self._left_key)
        right = self._spec(self._right, self._right_amount, self._right_key)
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
                left.key_column or t("shell.cross_source.columns.key"),
            )
        )
        self._table.set_rows(self._rows(comparison))
        self._note.show()
        return comparison

    def comparison(self) -> SourceComparison | None:
        """آخر مقارنة اتعملت، للاختبارات وللتصدير بعدين."""
        return self._comparison

    def last_error(self) -> BaseException | None:
        """الاستثناء اللي منع آخر مقارنة، لو فيه — عشان الفشل ما يبقاش صامت."""
        return self._last_error

    def _summary_text(self, comparison: SourceComparison) -> str:
        """سطر واحد بيقول كام صف في كل حالة، من غير ما يخفي حاجة."""
        counts = comparison.counts
        return t(
            "shell.cross_source.summary",
            compared=count_of(comparison.compared, "shell.cross_source.rows"),
            differs=count_of(counts.get(STATUS_DIFFERS, 0), "shell.cross_source.rows"),
            same=count_of(counts.get(STATUS_SAME, 0), "shell.cross_source.rows"),
            only=count_of(
                counts.get(STATUS_ONLY_LEFT, 0) + counts.get(STATUS_ONLY_RIGHT, 0),
                "shell.cross_source.rows",
            ),
            unreadable=count_of(counts.get(STATUS_UNREADABLE, 0), "shell.cross_source.rows"),
        )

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

    def _table_columns(self, left: str, right: str, key: str) -> list[Column]:
        """أعمدة الجدول: الصف، حالته، المصدرين، الفرق، والتحذير."""
        return [
            Column("key", key, kind="text", align="start"),
            Column("state", t("shell.cross_source.columns.state"), kind="text", align="start"),
            Column("left", left, kind="number"),
            Column("right", right, kind="number"),
            Column("difference", t("shell.cross_source.columns.difference"), kind="number"),
            Column(
                "warning",
                t("shell.cross_source.columns.warning"),
                kind="text",
                align="start",
                width=320,
            ),
        ]

    def _warning_words(self, warnings: tuple[str, ...]) -> str:
        """التحذيرات بجملة عربية، مش أكواد: القارئ مش هيقرا `missing:name`."""
        words: list[str] = []
        for warning in warnings:
            kind, _, detail = warning.partition(":")
            if kind == "missing":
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
                words.append(t("shell.cross_source.warn.pairing", key=detail))
            else:
                words.append(detail or warning)
        return " · ".join(dict.fromkeys(words))

    def _field_words(self, fields: str) -> str:
        """أسماء الحقول اللي المحوّل بيعرفها بالعربي، وغيرها زي ما هو."""
        return ", ".join(
            t(_FIELD_WORDS[name]) if name in _FIELD_WORDS else name
            for name in fields.split(",")
            if name
        )

    def _state_word(self, status: str) -> str:
        """كلمة الحالة اللي تظهر في الجدول."""
        return {
            STATUS_DIFFERS: t("shell.cross_source.state.differs"),
            STATUS_SAME: t("shell.cross_source.state.same"),
            STATUS_ONLY_LEFT: t("shell.cross_source.state.only_left"),
            STATUS_ONLY_RIGHT: t("shell.cross_source.state.only_right"),
            STATUS_UNREADABLE: t("shell.cross_source.state.unreadable"),
        }.get(status, status)

    def _rows(self, comparison: SourceComparison) -> list[dict[str, Any]]:
        """صفوف الجدول: القيمة من كل مصدر، والفرق، والتحذير."""
        rows: list[dict[str, Any]] = []
        for row in comparison.rows:
            rows.append(
                {
                    "key": row.key,
                    "state": self._state_word(row.status),
                    "left": "" if row.left is None else _money(row.left),
                    "right": "" if row.right is None else _money(row.right),
                    "difference": "" if row.difference is None else _money(row.difference),
                    "warning": self._warning_words(row.warnings),
                }
            )
        return rows


def _money(value: Decimal) -> str:
    """الرقم زي ما بيتكتب في الشاشة: من غير أصفار زيادة."""
    tidy = value.normalize()
    if tidy == tidy.to_integral_value():
        return f"{tidy:.0f}"
    return format(tidy, "f")
