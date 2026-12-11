"""شاشة كشف البنك: الأرقام اللي المراجع بيدور عليها فوق، والحركات تحت.

المراجع ما بيدورش على قايمة، بيدور على: كام بند في الكشف ملهوش مقابل، وكام بند
في الدفاتر ملهوش مقابل، والفرق كام. الأربع أرقام دول فوق، والجدول تحت.

وفيه حالة خطيرة الشاشة لازم تقولها بالصريح: الرصيد مش متطابق. `p19` كان بيوري
كشف مضروب على إنه مطابق؛ هنا العكس — الفرق بيتعرض بكام، ولو الملف مفيهوش رصيد
ختامي الشاشة بتقول «مفيش رصيد للمقارنة» بدل ما تسكت ويبقى شكلها تمام.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.branding.money import number_text
from omni.fiscal.bank import (
    BookLine,
    Reconciliation,
    parse_book_rows,
    parse_statement_rows,
    reconcile,
)
from omni.fiscal.money import as_decimal
from omni.imports.statement import STATEMENT_COLUMNS, STATEMENT_FIELDS, read_statement_table
from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable
from omni.ui.components.kpi import Kpi, KpiStrip
from omni.ui.components.labels import rows_word

#: الأعمدة اللي بتتعرض في جدول الكشف، بترتيبها، بمفاتيح الكتالوج وبس.
#: المدين والدائن منفصلين — طريقة المراجعين.
_SHOWN: tuple[str, ...] = (
    "shell.bank.columns.date",
    "shell.bank.columns.reference",
    "shell.bank.columns.debit",
    "shell.bank.columns.credit",
    "shell.bank.columns.description",
    "shell.bank.columns.balance",
)

#: الأعمدة اللي بتتحسب فلوس: نفس مفاتيح `_SHOWN`، فمفيش مفتاح مكتوب مرتين.
_MONEY = frozenset(
    {
        "shell.bank.columns.debit",
        "shell.bank.columns.credit",
        "shell.bank.columns.balance",
    }
)


class BankScreen(TokenWidget):
    """كشف بنك كجدول، ومطابقة مع الدفاتر المفتوحة، وأرقام الفرق فوق."""

    #: عدد البنود اللي ملهاش مقابل بعد كل مطابقة.
    reconcile_finished = Signal(int)

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """شاشة فاضية تقول تفتح كشف، لحد ما `open_statement` تتنده."""
        super().__init__(theme_name, parent)
        self.setObjectName("bankScreen")
        self._rows: list[tuple[Any, ...]] = []
        self._format = ""
        self._book: list[BookLine] = []
        self._book_balance: Decimal | None = None
        self._line_count: int | None = None
        self._result: Reconciliation | None = None

        self._card = Card(t("shell.bank.title"), theme_name, self, stretch=False)
        self._summary = QLabel(t("shell.bank.empty"), self._card)
        self._summary.setObjectName("CardSub")
        self._card.body.addWidget(self._summary, 0)
        self._summary.setWordWrap(True)

        self._open = Button(t("shell.bank.open"), "primary", parent=self._card)
        self._open.clicked.connect(self.choose_statement)
        self._run = Button(t("shell.bank.reconcile"), "secondary", parent=self._card)
        self._run.setEnabled(False)
        self._run.clicked.connect(self.run_reconcile)
        tools = QWidget(self._card)
        row = QHBoxLayout(tools)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(self.tokens.space["sm"])
        row.addWidget(self._open)
        row.addWidget(self._run)
        row.addStretch(1)
        self._card.body.addWidget(tools, 0)
        # سطر الحالة أهم سطر في الشاشة، فبياخد صف لوحده تحت الزراير بدل ما
        # يتزنق جانبهم ويلفّ على سطرين.
        self._status_label = QLabel("", self._card)
        self._status_label.setObjectName("CardSub")
        self._status_label.setWordWrap(True)
        self._card.body.addWidget(self._status_label, 0)

        self._stats = KpiStrip(self._stat_cards(), mode=theme_name, parent=self._card)
        self._card.body.addWidget(self._stats, 0)

        self._table = DataTable(
            columns=[
                Column(
                    key,
                    t(key),
                    kind="number" if key in _MONEY else "text",
                    align="end" if key in _MONEY else "start",
                )
                for key in _SHOWN
            ],
            mode=theme_name,
            page_size=25,
            parent=self._card,
        )
        self._table.setObjectName("BankStatementTable")
        self._card.body.addWidget(self._table, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
        )
        layout.addWidget(self._card)

    # ------------------------------------------------------------------ المدخل

    def choose_statement(self) -> None:
        """اختار ملف كشف من القرص، واعرضه."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            t("shell.bank.open"),
            "",
            "*.ofx *.qfx *.mt940 *.sta *.camt *.xml",
        )
        if chosen:
            self.open_statement(Path(chosen))

    def open_statement(self, path: Path) -> bool:
        """اقرا كشف من مسار. الرفض بيتقال على الشاشة، والجدول بيفضل فاضي."""
        try:
            fmt, rows = read_statement_table(path)
        except Exception as error:  # الرفض من القارئ رسالة للمستخدم، مش انهيار
            self._rows = []
            self._line_count = None
            self._format = ""
            self._result = None
            self._table.set_rows([])
            self._set_stats()
            self._summary.setText(t("shell.bank.refused", reason=str(error)))
            self._status_label.setText("")
            self._run.setEnabled(bool(self._book))
            return False
        self._rows = list(rows)
        self._format = fmt
        self._result = None
        self._table.set_rows([self._shown(row) for row in self._rows])
        self._summary.setText(t("shell.bank.loaded", format=fmt, rows=rows_word(len(self._rows))))
        self._line_count = len(self._rows)
        self._status_label.setText("")
        self._set_stats()
        self._run.setEnabled(bool(self._book))
        return True

    def set_book_rows(
        self, rows: list[dict[str, Any]], *, balance: Decimal | str | None = None
    ) -> None:
        """حدّد صفوف الدفاتر اللي هيتطابق عليها الكشف، ورصيد الدفاتر لو معروف.

        `balance` هو رصيد الحساب في الدفاتر (بما فيه الافتتاحي). من غيره بنجمع
        الحركات، والفرق ساعتها بيقيس الحركة مش الرصيد — وده بيبان في الشاشة
        لأن الرقم بيتحسب من اللي اتدفع.
        """
        self._book = parse_book_rows(rows)
        self._book_balance = (
            as_decimal(balance, field="book balance") if balance is not None else None
        )
        self._run.setEnabled(bool(self._book) and bool(self._rows))
        if not self._book:
            self._status_label.setText(t("shell.bank.no_book"))

    # ---------------------------------------------------------------- المطابقة

    def run_reconcile(self) -> Reconciliation | None:
        """طابق الكشف مع الدفاتر، واملأ الأرقام والحالة."""
        if not self._rows or not self._book:
            self._status_label.setText(t("shell.bank.no_book"))
            return None
        movements, balances = parse_statement_rows(self._statement_rows())
        closing = next((item.balance for item in balances if item.kind == "closing"), None)
        book_balance = (
            self._book_balance
            if self._book_balance is not None
            else sum((line.signed for line in self._book), Decimal("0"))
        )
        result = reconcile(
            movements,
            self._book,
            book_balance=book_balance,
            balances=balances,
        )
        self._result = result
        self._set_stats(result=result)
        self._status_label.setText(self._status(result, closing))
        self.reconcile_finished.emit(len(result.statement_only))
        return result

    def _status(self, result: Reconciliation, closing: Decimal | None) -> str:
        """الحالة بكلمة واحدة واضحة: مطابق، ولا مش مطابق بالفرق، ولا مفيش رصيد."""
        if closing is None or result.closing is None:
            return t("shell.bank.status.no_balance")
        if result.difference == Decimal("0"):
            return t("shell.bank.status.matched")
        return t("shell.bank.status.mismatch", difference=_money(result.difference))

    # ------------------------------------------------------------------ مساعد

    def _shown(self, row: tuple[Any, ...]) -> list[Any]:
        """الصف بالأعمدة المعروضة بس، بنفس ترتيبها."""
        index = {name: position for position, name in enumerate(STATEMENT_COLUMNS)}
        return [row[index[STATEMENT_FIELDS[_field(key)]]] for key in _SHOWN]

    def _statement_rows(self) -> list[dict[str, Any]]:
        """الصفوف بمفاتيح `fiscal.bank` يفهمها."""
        return [dict(zip(STATEMENT_COLUMNS, row, strict=True)) for row in self._rows]

    def result(self) -> Reconciliation | None:
        """آخر مطابقة اتعملت."""
        return self._result

    def summary_text(self) -> str:
        """سطر الحالة: مطابق، مش مطابق بالفرق، أو مفيش رصيد للمقارنة."""
        return self._status_label.text()

    def info_text(self) -> str:
        """السطر اللي فوق: اسم الملف وصيغته وعدد صفوفه، أو سبب الرفض."""
        return self._summary.text()

    def _stat_cards(
        self, *, lines: int | None = None, result: Reconciliation | None = None
    ) -> list[Kpi]:
        """الأربع أرقام اللي المراجع بيدور عليها، بترتيب القراءة."""
        dash = "—"
        count = self._line_count if lines is None else lines
        return [
            Kpi(t("shell.bank.stat.lines"), dash if count is None else str(count)),
            Kpi(
                t("shell.bank.stat.statement_only"),
                dash if result is None else str(len(result.statement_only)),
            ),
            Kpi(
                t("shell.bank.stat.book_only"),
                dash if result is None else str(len(result.book_only)),
            ),
            Kpi(
                t("shell.bank.stat.difference"),
                dash if result is None or result.closing is None else _money(result.difference),
            ),
        ]

    def _set_stats(self, *, lines: int | None = None, result: Reconciliation | None = None) -> None:
        """حدّث الأربع أرقام من غير ما تعيد بناء الشريط."""
        self._stats.set_cards(self._stat_cards(lines=lines, result=result))

    def stat_texts(self) -> list[str]:
        """نصوص الأربع أرقام، للاختبار وللصورة."""
        return [card.value_text for card in self._stats.cards]


def _field(key: str) -> str:
    """اسم الحقل من مفتاح الكتالوج: آخر جزء من `shell.bank.columns.debit`."""
    return key.rsplit(".", 1)[-1]


def _money(value: Decimal) -> str:
    """رقم بفاصلتين وعلامة السالب قدامه، بنفس صيغة باقي الشاشة."""
    return number_text(value, column="balance")
