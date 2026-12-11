"""شاشة قفل الشهر: الإهلاك والاستحقاقات في مكان واحد، من الملفات اللي المستورد جابها.

المحاسب بيفتح البرنامج ويشوف، مش بيكتب أوامر. الشاشة دي بتقرأ سجل الأصول وملف
المصاريف/الاستحقاقات بـ`omni.ingest`، وبتنادي `check_depreciation` و
`check_accruals`، وبتعرض الفروق بس — الأصل أو المستند، والقاعدة، والمحسوب،
والمسجّل، والفرق.

الشغلين دول شهر واحد: إهلاك الفترة واستحقاقات آخر الشهر. عشان كده هما كارتين
جنب بعض، مش شاشتين يلف بينهم.

الرقم اللي مش متأكد منه ما بيتكتبش: ملف ناقص عمود لازم بتطلع رسالته وكوده على
الشاشة، والجدول بيفضل فاضي بدل ما يعرض «تمام» وهو مش تمام.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QLabel, QVBoxLayout

from omni.assurance.accruals import (
    AccrualReport,
    accruals_from_table,
    check_accruals,
    expenses_from_table,
    looks_like_accruals,
    looks_like_expenses,
)
from omni.assurance.depreciation import (
    DepreciationReport,
    check_depreciation,
    register_from_table,
)
from omni.assurance.signoff import SignoffError, is_reviewed
from omni.branding.catalog import t
from omni.core.exceptions import OmniError
from omni.ingest import ingest
from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable

__all__ = ["MonthEndScreen"]


class MonthEndScreen(TokenWidget):
    """الإهلاك والاستحقاقات جنب بعض، كل واحد بكارت وجدول من نظام التصميم."""

    #: مجموع الملاحظات بعد كل فحص، حتى تُحدَّث بطاقات الأرقام في الشِل.
    scan_finished = Signal(int)

    def __init__(self, theme_name: str = "light", parent: Any = None) -> None:
        """شاشتين فاضيتين تقولان إنهما مستنيتين ملف، ثم تُملآن بـ`load_*`."""
        super().__init__(theme_name, parent)
        self.setObjectName("monthEndScreen")
        self._depreciation: DepreciationReport | None = None
        self._accruals: AccrualReport | None = None

        self._assets_card = Card(
            t("shell.depreciation.title"), theme_name, self, stretch=False, header=True
        )
        self._assets_summary = QLabel(t("shell.depreciation.empty"), self._assets_card)
        self._assets_summary.setObjectName("CardSub")
        self._assets_open = Button(
            t("shell.depreciation.open"), "primary", parent=self._assets_card
        )
        self._assets_open.clicked.connect(self.choose_assets)
        self._assets_card.add_header_widget(self._assets_open)
        self._assets_table = DataTable(
            columns=[
                Column("index", "", kind="index", align="center"),
                Column("asset", t("shell.depreciation.columns.asset"), kind="text", align="start"),
                Column("rule", t("shell.depreciation.columns.rule"), kind="text", align="start"),
                Column(
                    "expected", t("shell.depreciation.columns.expected"), kind="number", align="end"
                ),
                Column(
                    "booked", t("shell.depreciation.columns.booked"), kind="number", align="end"
                ),
                Column(
                    "difference",
                    t("shell.depreciation.columns.difference"),
                    kind="number",
                    align="end",
                ),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._assets_card,
        )
        self._assets_signoff = QLabel("", self._assets_card)
        self._assets_signoff.setObjectName("CardSub")
        self._assets_signoff.setWordWrap(True)
        self._assets_card.body.addWidget(self._assets_summary, 0)
        self._assets_card.body.addWidget(self._assets_signoff, 0)
        self._assets_card.body.addWidget(self._assets_table, 1)

        self._accruals_card = Card(
            t("shell.accruals.title"), theme_name, self, stretch=False, header=True
        )
        self._accruals_summary = QLabel(t("shell.accruals.empty"), self._accruals_card)
        self._accruals_summary.setObjectName("CardSub")
        self._accruals_open = Button(
            t("shell.accruals.open"), "primary", parent=self._accruals_card
        )
        self._accruals_open.clicked.connect(self.choose_accruals)
        self._accruals_card.add_header_widget(self._accruals_open)
        self._accruals_table = DataTable(
            columns=[
                Column("index", "", kind="index", align="center"),
                Column(
                    "reference", t("shell.accruals.columns.reference"), kind="text", align="start"
                ),
                Column("account", t("shell.accruals.columns.account"), kind="text", align="start"),
                Column("period", t("shell.accruals.columns.period"), kind="text", align="center"),
                Column("rule", t("shell.accruals.columns.rule"), kind="text", align="start"),
                Column(
                    "expected", t("shell.accruals.columns.expected"), kind="number", align="end"
                ),
                Column("actual", t("shell.accruals.columns.actual"), kind="number", align="end"),
                Column(
                    "difference",
                    t("shell.accruals.columns.difference"),
                    kind="number",
                    align="end",
                ),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._accruals_card,
        )
        self._accruals_signoff = QLabel("", self._accruals_card)
        self._accruals_signoff.setObjectName("CardSub")
        self._accruals_signoff.setWordWrap(True)
        self._accruals_card.body.addWidget(self._accruals_summary, 0)
        self._accruals_card.body.addWidget(self._accruals_signoff, 0)
        self._accruals_card.body.addWidget(self._accruals_table, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._assets_card, 3)
        layout.addWidget(self._accruals_card, 2)
        self.show_signoff_notes()

    # --------------------------------------------------------------- sign-off

    def show_signoff_notes(self) -> None:
        """سطر هادي جنب الأرقام لما قواعد الحزمة لسه ما اتراجعتش من خبير.

        المصدر سجل `docs/signoff` بتاع كل حزمة (`omni.assurance.signoff`)، مش
        علامة على الحزمة نفسها: الأرقام دي بتتحسب في الكود، والسجل هو اللي
        بيقول مين راجعه.
        """
        self._set_signoff(self._assets_signoff, "audit-depreciation")
        self._set_signoff(self._accruals_signoff, "audit-accruals")

    def _set_signoff(self, label: QLabel, pack_id: str) -> None:
        """السطر بيظهر لما التسجيل يقول «غير مراجَع»، وبيختفي أول ما حد يوقّع."""
        try:
            reviewed = is_reviewed(pack_id)
        except SignoffError:
            reviewed = False  # تسجيل مش مقروء = مش مثبت، فالسطر يفضل
        label.setText("" if reviewed else t("shell.signoff.unreviewed"))
        label.setVisible(not reviewed)

    # ------------------------------------------------------------------ reading

    def choose_assets(self) -> None:
        """اسأل عن ملف سجل الأصول، وافحصه لو اختار."""
        path = self._ask(t("shell.depreciation.open"))
        if path is not None:
            self.load_assets(path)

    def choose_accruals(self) -> None:
        """اسأل عن ملف المصاريف والاستحقاقات، وافحصه لو اختار."""
        path = self._ask(t("shell.accruals.open"))
        if path is not None:
            self.load_accruals(path)

    def _show_error(self, error: OmniError, *, assets: bool = False) -> None:
        """اكتب سبب الرفض على الكارت اللي جربه، وسيّب جدوله فاضي."""
        label = self._assets_summary if assets else self._accruals_summary
        table = self._assets_table if assets else self._accruals_table
        label.setText(f"{error.message} — {error.code}")
        table.set_rows([])
        self.scan_finished.emit(self._finding_count())

    def _ask(self, title: str) -> Path | None:
        path, _filter = QFileDialog.getOpenFileName(self, title, "", " *.xlsx *.xlsm *.csv")
        return Path(path) if path else None

    def load_assets(self, path: Path, period_end: date | None = None) -> DepreciationReport | None:
        """اقرأ سجل الأصول من `path` واعرض فروق الإهلاك حتى `period_end`."""
        try:
            result = ingest(path)
            [table] = result.tables
            assets = register_from_table(table.table)
        except OmniError as error:
            self._show_error(error, assets=True)
            return None
        report = check_depreciation(assets, period_end=period_end or self._today())
        self.set_depreciation(report, source=path.name)
        return report

    def load_accruals(self, path: Path, period_end: date | None = None) -> AccrualReport | None:
        """اقرأ المصاريف والاستحقاقات من `path` واعرض الملاحظات."""
        del period_end  # الفترات مكتوبة في الملف نفسه، مش محسوبة من تاريخ
        try:
            result = ingest(path)
            expenses: list[Any] = []
            accruals: list[Any] = []
            for table in result.tables:
                if looks_like_accruals(table.table):
                    accruals.extend(accruals_from_table(table.table))
                elif looks_like_expenses(table.table):
                    expenses.extend(expenses_from_table(table.table))
            if not expenses and not accruals:
                self._show_error(
                    OmniError(
                        "the file holds no expense list and no accrual register",
                        code="OMNI-ASS-015",
                        context={"sheets": [table.sheet for table in result.tables]},
                    )
                )
                return None
        except OmniError as error:
            self._show_error(error)
            return None
        report = check_accruals(expenses, accruals)
        self.set_accruals(report, source=path.name)
        return report

    # ----------------------------------------------------------------- display

    def set_depreciation(self, report: DepreciationReport, *, source: str = "") -> None:
        """اعرض تقرير إهلاك جاهزًا — نفس المسار اللي `load_assets` بيستخدمه."""
        self._depreciation = report
        self._assets_table.set_rows(
            [
                {
                    "index": position,
                    "asset": finding.asset_id,
                    "rule": finding.title_ar,
                    "expected": "" if finding.expected is None else f"{finding.expected:,.2f}",
                    "booked": "" if finding.booked is None else f"{finding.booked:,.2f}",
                    "difference": (
                        "" if finding.difference is None else f"{finding.difference:,.2f}"
                    ),
                }
                for position, finding in enumerate(report.findings, start=1)
            ]
        )
        self._assets_summary.setToolTip(source)
        if report.clean:
            self._assets_summary.setText(t("shell.depreciation.clean", assets=report.checked))
        else:
            self._assets_summary.setText(
                t(
                    "shell.depreciation.summary",
                    assets=report.checked,
                    findings=len(report.findings),
                    total=f"{report.total_difference:,.2f}",
                )
            )
        self.scan_finished.emit(self._finding_count())

    def set_accruals(self, report: AccrualReport, *, source: str = "") -> None:
        """اعرض تقرير استحقاقات جاهزًا — نفس المسار اللي `load_accruals` بيستخدمه."""
        self._accruals = report
        self._accruals_table.set_rows(
            [
                {
                    "index": position,
                    "reference": finding.reference,
                    "account": finding.account,
                    "period": finding.period,
                    "rule": finding.title_ar,
                    "expected": "" if finding.expected is None else f"{finding.expected:,.2f}",
                    "actual": "" if finding.actual is None else f"{finding.actual:,.2f}",
                    "difference": (
                        "" if finding.difference is None else f"{finding.difference:,.2f}"
                    ),
                }
                for position, finding in enumerate(report.findings, start=1)
            ]
        )
        self._accruals_summary.setToolTip(source)
        if report.clean:
            self._accruals_summary.setText(
                t(
                    "shell.accruals.clean",
                    expenses=report.expenses_checked,
                    accruals=report.accruals_checked,
                )
            )
        else:
            self._accruals_summary.setText(
                t(
                    "shell.accruals.summary",
                    findings=len(report.findings),
                    missing=f"{report.missing_total:,.2f}",
                    unreversed=f"{report.unreversed_total:,.2f}",
                    mismatch=f"{report.mismatch_total:,.2f}",
                )
            )
        self.scan_finished.emit(self._finding_count())

    def _finding_count(self) -> int:
        return len(self._depreciation.findings if self._depreciation else ()) + len(
            self._accruals.findings if self._accruals else ()
        )

    @staticmethod
    def _today() -> date:
        return datetime.now(UTC).date()

    @property
    def depreciation(self) -> DepreciationReport | None:
        """آخر تقرير إهلاك اتعرض، أو `None` قبل أول فحص."""
        return self._depreciation

    @property
    def accruals(self) -> AccrualReport | None:
        """آخر تقرير استحقاقات اتعرض، أو `None` قبل أول فحص."""
        return self._accruals
