"""The parts of the licence screen: the card, the flags, activation, updates, support.

The screen is assembled in :mod:`omni.ui.views.license`. Everything here reads
and writes one :class:`LicenseInfo` and talks to the outside world only through
callables the caller passes: how a file is activated, how an update is checked
and how a support pack is built. That keeps the screen testable without a
network, a licence server or a zip of logs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni import __version__
from omni.ui.widgets.chrome import (
    Card,
    Chip,
    ToggleSwitch,
    ToneBanner,
    metrics,
)
from omni.ui.widgets.icons import Icon

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    "EDITION_FLAGS",
    "LICENSE_INFO",
    "SUPPORT_CHANNELS",
    "ActivationCard",
    "DemoCard",
    "EditionFlagsCard",
    "LicenseCard",
    "LicenseInfo",
    "SupportCard",
    "UpdatesCard",
    "days_between",
]

#: The date the design measures the support window from.
DESIGN_TODAY = date(2026, 12, 9)

#: The licence the design shows, with its own numbers.
LICENSE_INFO = None  # filled below, after the dataclass


def days_between(start: date, end: date) -> int:
    """Whole days from ``start`` to ``end``, never negative."""
    return max(0, (end - start).days)


@dataclass
class LicenseInfo:
    """What the licence screen knows about this installation."""

    state: str = "licensed"
    edition: str = "Professional"
    licensee: str = "شركة النور للمحاسبة"
    licence_id: str = "OMNI-PRO-2025-4F7A-91C2-D3B8"
    kind: str = "دائم · 3 مقاعد"
    activated: str = "12/09/2025 · 13:04"
    seats_used: int = 2
    seats_total: int = 3
    channel: str = "مستقر (Stable)"
    support_until: date = date(2027, 9, 12)
    offline: bool = True
    trial_days_left: int = 0
    machine_fingerprint: str = "A7F3-2C91-4B8E-9D02"

    def days_left(self, today: date | None = None) -> int:
        """How many days of updates and support are left."""
        return days_between(today or DESIGN_TODAY, self.support_until)

    def state_text(self) -> str:
        """The big word on the card, in the state the licence is in."""
        return {
            "licensed": "مرخّص وفعّال",
            "trial": "تجربة",
            "expired": "الترخيص انتهى",
            "grace": "فترة سماح",
        }.get(self.state, "غير معروف")

    def state_tone(self) -> str:
        """The tone the state word is painted in."""
        return {"licensed": "ok", "trial": "trial", "expired": "expired"}.get(self.state, "trial")

    def headline(self) -> str:
        """The line under the state word."""
        if self.state == "licensed":
            return (
                f"ترخيص دائم — بدون تاريخ انتهاء · التحديثات والدعم لحد "
                f"{self.support_until:%d/%m/%Y} (باقي {self.days_left()} يوم)"
            )
        if self.state == "trial":
            return f"تجربة {self.trial_days_left} يوم — باقي {self.trial_days_left} أيام"
        if self.state == "grace":
            return "التجربة انتهت — البرنامج في وضع القراءة فقط 7 أيام"
        return f"الترخيص انتهى في {self.support_until:%d/%m/%Y} — البرنامج بيفتح للقراءة فقط"

    def seats_text(self) -> str:
        """The seats line, as the card and the status strip both say it."""
        return f"{self.seats_used} من {self.seats_total}"

    def details(self) -> list[tuple[str, str]]:
        """The six facts the card prints, in the design's order."""
        return [
            ("المُرخَّص لـ", self.licensee),
            ("معرّف الترخيص", self.licence_id),
            ("نوع الترخيص", self.kind),
            ("تاريخ التنشيط", self.activated),
            ("الأجهزة", f"{self.seats_text()} (مكتب · ليب توب)"),
            ("قناة التحديث", self.channel),
        ]


LICENSE_INFO = LicenseInfo()

#: The column of the flags table that holds this installation's own plan.
PLAN_COLUMN = 2

#: The seven rows of the edition flags table: feature and what each edition has.
EDITION_FLAGS: tuple[tuple[str, bool, bool, bool], ...] = (
    ("استيراد Excel / CSV / PDF", True, True, True),
    ("اتصال قواعد بيانات SQL + Pushdown", True, True, True),
    ("المسار والنسب وسجل العمليات", False, True, True),
    ("حزم المراجعة والضرائب", False, True, True),
    ("تعدد المستخدمين (3 مقاعد)", False, True, True),
    ("API / تشغيل مجدول", False, True, True),
    ("White-label (اسم وشعار ولون)", False, False, True),
)

#: The three editions the flags table compares, in the design's order.
EDITIONS = ("الأساسية", "Professional · خطتك", "Enterprise")

#: The support channels the card lists: what it is, its value and its action.
SUPPORT_CHANNELS: tuple[tuple[str, str, str], ...] = (
    ("بريد", "support@omnianalyzer.com", "✉"),
    ("دليل الاستخدام", "عربي · PDF", "▤"),
    ("حالة الخدمة", "كل الأنظمة تعمل", "✓"),
)


class LicenseCard(QFrame):
    """The licence itself: its state, its six facts and its two actions."""

    move_requested = Signal()
    show_file_requested = Signal()

    def __init__(self, info: LicenseInfo = LICENSE_INFO, parent: QWidget | None = None) -> None:
        """Build the card for one licence."""
        super().__init__(parent)
        self.setObjectName("LicenseCard")
        self.info = info
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        head = QFrame(self)
        head.setObjectName("CardHeader")
        head.setFixedHeight(metrics()["card_header"])
        head_row = QHBoxLayout(head)
        head_row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        head_row.setSpacing(metrics()["tight"])
        self.manage = QPushButton("إدارة الترخيص", head)
        self.manage.setObjectName("Ghost")
        head_row.addWidget(self.manage)
        head_row.addStretch(1)
        head_row.addWidget(Icon("shield-check", "accent_text", metrics()["icon"], head))
        title = QLabel("ترخيص OmniAnalyzer — موقع رقميًا — التحقق محلي", head)
        title.setObjectName("CardTitle")
        head_row.addWidget(title)
        column.addWidget(head)
        body = QWidget(self)
        body_column = QVBoxLayout(body)
        body_column.setContentsMargins(
            metrics()["pad"], metrics()["pad"], metrics()["pad"], metrics()["pad"]
        )
        body_column.setSpacing(metrics()["snug"])
        body_column.addLayout(self._state_row(body))
        body_column.addLayout(self._details(body))
        body_column.addLayout(self._actions(body))
        column.addWidget(body, 1)

    def _state_row(self, parent: QWidget) -> QHBoxLayout:
        """The big state word, its line, the edition chips and the check mark."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["snug"])
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        self.state = QLabel(self.info.state_text(), parent)
        self.state.setObjectName("LicenseState")
        self.state.setProperty("state", self.info.state_tone())
        self.headline = QLabel(self.info.headline(), parent)
        self.headline.setObjectName("Faint")
        names.addWidget(self.state, 0, Qt.AlignmentFlag.AlignRight)
        names.addWidget(self.headline, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(names, 1)
        self.edition = Chip(self.info.edition, "info", parent)
        row.addWidget(self.edition, 0, Qt.AlignmentFlag.AlignVCenter)
        self.offline = Chip("أوفلاين" if self.info.offline else "أونلاين", "plain", parent)
        row.addWidget(self.offline, 0, Qt.AlignmentFlag.AlignVCenter)
        self.mark = QFrame(parent)
        self.mark.setObjectName("OkMark")
        self.mark.setFixedSize(28, 28)
        mark_row = QVBoxLayout(self.mark)
        mark_row.setContentsMargins(0, 0, 0, 0)
        mark_row.addWidget(Icon("check", "success", 16, self.mark), 0, Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _details(self, parent: QWidget) -> QGridLayout:
        """The six facts, two rows of three, each label above its value."""
        grid = QGridLayout()
        grid.setContentsMargins(0, metrics()["snug"], 0, metrics()["snug"])
        grid.setHorizontalSpacing(metrics()["pad"])
        grid.setVerticalSpacing(metrics()["tight"])
        self.values: dict[str, QLabel] = {}
        for index, (label, value) in enumerate(self.info.details()):
            cell = QVBoxLayout()
            cell.setContentsMargins(0, 0, 0, 0)
            cell.setSpacing(0)
            caption = QLabel(label, parent)
            caption.setObjectName("DetailLabel")
            caption.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            shown = QLabel(value, parent)
            shown.setObjectName("DetailValue")
            shown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if label == "معرّف الترخيص":
                shown.setObjectName("Mono")
            cell.addWidget(caption)
            cell.addWidget(shown)
            grid.addLayout(cell, index // 3, index % 3)
            self.values[label] = shown
        return grid

    def _actions(self, parent: QWidget) -> QHBoxLayout:
        """The two actions and the note about the seat they free."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["tight"])
        self.move = QPushButton("نقل لجهاز آخر", parent)
        self.move.clicked.connect(lambda _checked=False: self.move_requested.emit())
        self.show_file = QPushButton("عرض ملف الترخيص", parent)
        self.show_file.clicked.connect(lambda _checked=False: self.show_file_requested.emit())
        row.addWidget(self.move)
        row.addWidget(self.show_file)
        note = QLabel("إلغاء التنشيط على هذا الجهاز بيخلي مقعد واحد يبقى متاح.", parent)
        note.setObjectName("Faint")
        row.addWidget(note, 1)
        return row

    def set_info(self, info: LicenseInfo) -> LicenseInfo:
        """Show another licence and hand it back."""
        self.info = info
        self.state.setText(info.state_text())
        self.state.setProperty("state", info.state_tone())
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.headline.setText(info.headline())
        self.edition.setText(info.edition)
        self.offline.setText("أوفلاين" if info.offline else "أونلاين")
        for label, value in info.details():
            if label in self.values:
                self.values[label].setText(value)
        return info


def _colour(role: str, mode: str = "light") -> QColor:
    """One token colour as a QColor, for a table item that paints its own text."""
    from omni.ui import b_theme  # noqa: PLC0415 - keeps the import graph flat

    return QColor(str(b_theme.tokens()["color"][mode][role]))


class EditionFlagsCard(Card):
    """Which features this edition opens, beside the two it does not."""

    compare_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the card with the flags table inside."""
        super().__init__("أعلام الإصدارات اللي مفتوحة في خطتك", "", "chart", parent)
        self.mode = "light"
        self.compare = QPushButton("مقارنة الإصدارات", self.header)
        self.compare.setObjectName("Ghost")
        self.compare.clicked.connect(lambda _checked=False: self.compare_requested.emit())
        self.add_header_widget(self.compare)
        self.table = QTableWidget(0, 4, self)
        self.table.setObjectName("FlagsTable")
        self.table.setHorizontalHeaderLabels(["الميزة", *EDITIONS])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setMinimumSectionSize(metrics()["row"])
        self.table.verticalHeader().setDefaultSectionSize(metrics()["row"])
        self.table.horizontalHeader().setFixedHeight(metrics()["table_header"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setShowGrid(False)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, 96)
        self.body_layout.addWidget(self.table, 1)
        self.load()

    def load(self, rows: Iterable[tuple[str, bool, bool, bool]] = EDITION_FLAGS) -> int:
        """Fill the table and hand back how many features it lists."""
        items = list(rows)
        self.table.setRowCount(len(items))
        for row, (feature, basic, pro, enterprise) in enumerate(items):
            name = QTableWidgetItem(feature)
            self.table.setItem(row, 0, name)
            for column, allowed in enumerate((basic, pro, enterprise), start=1):
                cell = QTableWidgetItem("✓" if allowed else "—")
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setForeground(_colour("success" if allowed else "text_faint", self.mode))
                if column == PLAN_COLUMN:
                    cell.setData(Qt.ItemDataRole.UserRole, "plan")
                    cell.setToolTip("خطتك")
                self.table.setItem(row, column, cell)
        header = self.table.horizontalHeader()
        for column in (1, 2, 3):
            header.setProperty("plan", "true" if column == PLAN_COLUMN else "false")
        return len(items)

    def set_theme(self, mode: str) -> None:
        """Repaint the marks with the token colours of ``mode``."""
        self.mode = mode
        self.load()

    def plan_column(self) -> int:
        """The index of the column that is this installation's own plan."""
        return 2


class UpdatesCard(Card):
    """The running version, the signed manifest's answer and the two buttons."""

    check_requested = Signal()
    install_requested = Signal()
    remind_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the card with no update banner until one is known."""
        super().__init__("التحديثات", f"النسخة {__version__}", "download", parent)
        self.meta.setObjectName("CardMeta")
        self.check = QPushButton("فحص", self.header)
        self.check.setObjectName("Ghost")
        self.check.clicked.connect(lambda _checked=False: self.check_requested.emit())
        self.add_header_widget(self.check)
        # No check has run yet: saying "today at 13:20" was a time nothing measured.
        self.last_check = QLabel("لم يُفحص بعد", self)
        self.last_check.setObjectName("Faint")
        self.body_layout.addWidget(self.last_check, 0, Qt.AlignmentFlag.AlignRight)
        self.banner = QFrame(self)
        self.banner.setObjectName("UpdateBanner")
        banner_row = QHBoxLayout(self.banner)
        banner_row.setContentsMargins(
            metrics()["pad"], metrics()["tight"], metrics()["pad"], metrics()["tight"]
        )
        banner_row.setSpacing(metrics()["snug"])
        self.install = QPushButton("حمّل وثبّت", self.banner)
        self.install.setProperty("kind", "primary")
        self.install.clicked.connect(lambda _checked=False: self.install_requested.emit())
        self.remind = QPushButton("ذكّرني بعد أسبوع", self.banner)
        self.remind.clicked.connect(lambda _checked=False: self.remind_requested.emit())
        banner_row.addWidget(self.install)
        banner_row.addWidget(self.remind)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        # Empty until a signed manifest names a release: a version typed here was
        # an offer to install something that does not exist.
        self.title = QLabel("", self.banner)
        self.title.setObjectName("UpdateTitle")
        self.line_one = QLabel("", self.banner)
        self.line_two = QLabel("", self.banner)
        for label in (self.title, self.line_one, self.line_two):
            label.setAlignment(Qt.AlignmentFlag.AlignRight)
        texts.addWidget(self.title)
        texts.addWidget(self.line_one)
        texts.addWidget(self.line_two)
        banner_row.addLayout(texts, 1)
        banner_row.addWidget(Icon("download", "warning", metrics()["icon"], self.banner))
        self.body_layout.addWidget(self.banner)
        self.banner.setVisible(False)
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(metrics()["tight"])
        self.details = QPushButton("تفاصيل الإصدار", self)
        self.details.setObjectName("Ghost")
        footer.addWidget(self.details)
        note = QLabel(
            "التحديث موقّع — البرنامج بيتحقق من SHA-256 والتوقيع قبل التثبيت. "
            "والتنزيل بيحصل على نسخة قابلة للرجوع.",
            self,
        )
        note.setObjectName("Faint")
        note.setWordWrap(True)
        footer.addWidget(note, 1)
        self.body_layout.addLayout(footer)
        self.body_layout.addStretch(1)

    def show_update(self, version: str, size_mb: int, lines: Iterable[str]) -> str:
        """Show the new release in the banner and hand back its version."""
        items = list(lines)
        self.title.setText(f"إصدار جديد {version} متاح — {size_mb} ميجا")
        self.line_one.setText(items[0] if items else "")
        self.line_two.setText(items[1] if len(items) > 1 else "")
        self.banner.setVisible(True)
        self.install.setVisible(True)
        return version

    def show_state(self, state: str, message: str = "") -> str:
        """Show one of the update states: available, current, offline or refused."""
        self.banner.setVisible(state != "current")
        if state == "current":
            self.title.setText(message or "إنت على أحدث إصدار")
            self.line_one.setText("")
            self.line_two.setText("")
            self.install.setVisible(False)
            return state
        self.install.setVisible(state == "available")
        self.title.setText(message or "حالة التحديث غير معروفة")
        if state == "offline":
            self.line_one.setText("تعذّر فحص التحديثات — هنجرب تاني بكرة")
            self.line_two.setText("")
        return state

    def set_last_check(self, text: str) -> str:
        """Say when the manifest was last read and hand the text back."""
        self.last_check.setText(text)
        return text


class ActivationCard(Card):
    """The three steps that turn a signed file into an active licence."""

    file_chosen = Signal(str)
    copy_requested = Signal()

    def __init__(self, info: LicenseInfo = LICENSE_INFO, parent: QWidget | None = None) -> None:
        """Build the card with the fingerprint, the steps and the drop zone."""
        super().__init__("التنشيط", "", "shield", parent)
        self.info = info
        steps = QVBoxLayout()
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(metrics()["snug"])
        steps.addLayout(self._fingerprint())
        for number, text in (
            (2, "ابعت البصمة واستلم ملف الترخيص من الموزّد"),
            (3, "استورد الملف هنا — التحقق بيحصل محليًا"),
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(metrics()["tight"])
            label = QLabel(text, self)
            label.setObjectName("RowValue")
            row.addWidget(label, 1)
            row.addWidget(self._step_dot(number))
            steps.addLayout(row)
        self.body_layout.addLayout(steps)
        self.drop = QFrame(self)
        self.drop.setObjectName("DropZone")
        self.drop.setMinimumHeight(metrics()["row"] * 3)
        drop_column = QVBoxLayout(self.drop)
        drop_column.setContentsMargins(
            metrics()["pad"], metrics()["tight"], metrics()["pad"], metrics()["tight"]
        )
        drop_column.setSpacing(0)
        self.drop_title = QPushButton("اسحب omni-license-2025.lic هنا", self.drop)
        self.drop_title.setObjectName("LinkButton")
        self.drop_title.clicked.connect(lambda _checked=False: self.pick_file())
        self.drop_hint = QLabel("أو اضغط لاختيار ملف — الصيغة .lic أو .json", self.drop)
        self.drop_hint.setObjectName("Faint")
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_title.setCursor(Qt.CursorShape.PointingHandCursor)
        drop_column.addWidget(self.drop_title, 0, Qt.AlignmentFlag.AlignCenter)
        drop_column.addWidget(self.drop_hint, 0, Qt.AlignmentFlag.AlignCenter)
        self.body_layout.addWidget(self.drop)
        self.note = QLabel(
            "التنشيط الأوفلاين بيشتغل في شبكة مغلقة. الملف موقّع والبرنامج بيتحقق منه "
            "محليًا — مفيش أي بيانات بتتبعت للسيرفر.",
            self,
        )
        self.note.setObjectName("Faint")
        self.note.setWordWrap(True)
        self.body_layout.addWidget(self.note)
        self.banner = ToneBanner(self)
        self.banner.setVisible(False)
        self.body_layout.addWidget(self.banner)
        self.body_layout.addStretch(1)
        self.setAcceptDrops(True)
        self._chosen: str = ""

    def _step_dot(self, number: int) -> QLabel:
        """One numbered circle of the three steps."""
        dot = QLabel(str(number), self)
        dot.setObjectName("StepDot")
        dot.setProperty("state", "active" if number == 1 else "todo")
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setFixedSize(18, 18)
        return dot

    def _fingerprint(self) -> QHBoxLayout:
        """Step one: the machine's fingerprint and the button that copies it."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["tight"])
        self.fingerprint = QLabel(self.info.machine_fingerprint, self)
        self.fingerprint.setObjectName("Mono")
        self.fingerprint.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        row.addWidget(self.fingerprint, 1)
        self.copy = QPushButton("انسخ", self)
        self.copy.setObjectName("Ghost")
        self.copy.clicked.connect(lambda _checked=False: self.copy_requested.emit())
        row.addWidget(self.copy)
        row.addWidget(self._step_dot(1))
        return row

    def pick_file(self) -> str:
        """Ask for a licence file and hand back the path that was chosen."""
        from PySide6.QtWidgets import QFileDialog  # noqa: PLC0415 - only on a click

        chosen, _filter = QFileDialog.getOpenFileName(
            self, "اختر ملف الترخيص", "", "ملف ترخيص (*.lic *.json)"
        )
        if chosen:
            self.file_chosen.emit(chosen)
        return chosen

    def dragEnterEvent(self, event: Any) -> None:  # noqa: N802 - Qt's event
        """Accept a file dragged onto the zone."""
        if event.mimeData().hasUrls():
            self.drop.setProperty("hover", "true")
            self.drop.style().unpolish(self.drop)
            self.drop.style().polish(self.drop)
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:  # noqa: N802 - Qt's event
        """Take the first dropped file and hand it to the screen."""
        self.drop.setProperty("hover", "false")
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path:
                self._chosen = path
                self.drop_title.setText(Path(path).name)
                self.file_chosen.emit(path)
                event.acceptProposedAction()
                return

    def chosen_file(self) -> str:
        """The last file dropped or picked on this card."""
        return self._chosen

    def show_result(self, state: str, title: str, detail: str = "") -> str:
        """Say how the activation ended, in the banner's own colours."""
        self.banner.setVisible(True)
        return self.banner.set_message(state, title, detail)

    def show_idle(self) -> str:
        """Put the banner away again."""
        self.banner.setVisible(False)
        return "idle"


class SupportCard(QFrame):
    """The support bundle: build it, open its folder and reach a person."""

    build_requested = Signal()
    open_folder_requested = Signal()
    channel_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the card with the build button and the three channels."""
        super().__init__(parent)
        self.setObjectName("SupportCard")
        column = QVBoxLayout(self)
        column.setContentsMargins(
            metrics()["pad"], metrics()["pad"], metrics()["pad"], metrics()["pad"]
        )
        column.setSpacing(metrics()["tight"])
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(metrics()["tight"])
        title = QLabel("حزمة الدعم دِه خلال يوم عمل", self)
        title.setObjectName("CardTitle")
        head.addWidget(title, 1)
        head.addWidget(Icon("file", "accent_text", metrics()["icon"], self))
        column.addLayout(head)
        self.build = QPushButton("أنشئ حزمة الدعم", self)
        self.build.setProperty("kind", "primary")
        self.build.clicked.connect(lambda _checked=False: self.build_requested.emit())
        column.addWidget(self.build)
        self.note = QLabel(
            "بتجمع السجلات + إصدار المكتبات + إعدادات النظام — بدون بيانات المشاريع.", self
        )
        self.note.setObjectName("Faint")
        self.note.setWordWrap(True)
        column.addWidget(self.note)
        # No support pack has been written yet: the name and size here were a
        # pack nothing produced. The line says so until one is built.
        self.last = QLabel("لسه ما اتعملتش حزمة دعم", self)
        self.last.setObjectName("RowValue")
        column.addWidget(self.last)
        self.open_folder = QPushButton("افتح المجلد", self)
        self.open_folder.setObjectName("Ghost")
        self.open_folder.clicked.connect(lambda _checked=False: self.open_folder_requested.emit())
        column.addWidget(self.open_folder, 0, Qt.AlignmentFlag.AlignRight)
        self.rows: dict[str, QLabel] = {}
        for label, value, glyph in SUPPORT_CHANNELS:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(metrics()["tight"])
            name = QLabel(label, self)
            name.setObjectName("DetailLabel")
            shown = QLabel(value, self)
            shown.setObjectName("RowValue")
            row.addWidget(shown, 1)
            row.addWidget(name)
            row.addWidget(Icon(_channel_icon(glyph), "accent_text", 13, self))
            column.addLayout(row)
            self.rows[label] = shown
        column.addStretch(1)

    def set_building(self, building: bool) -> bool:
        """Lock the button while the pack is written and hand the state back."""
        self.build.setEnabled(not building)
        self.build.setText("بيجمع ملفات السجل…" if building else "أنشئ حزمة الدعم")
        return building

    def set_last(self, name: str, size_mb: str) -> str:
        """Show the pack that was written last and hand its name back."""
        text = f"آخر حزمة: {name} · {size_mb}"
        self.last.setText(text)
        return text

    def set_error(self, message: str) -> str:
        """Say why the pack could not be written."""
        self.note.setText(message)
        self.note.setProperty("tone", "bad")
        return message


def _channel_icon(glyph: str) -> str:
    """The mark a support channel gets, from the glyph the table carries."""
    return {"✉": "file", "▤": "table", "✓": "check"}.get(glyph, "dot")


class DemoCard(Card):
    """Demo mode: what it changes, the switch and the two things it generates."""

    toggled = Signal(bool)
    shots_requested = Signal()
    sheet_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the card with the switch off, as the design draws it."""
        super().__init__("وضع العرض التجريبي للعروض واللقطات", "", "eye", parent)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["tight"])
        self.switch = ToggleSwitch(False, self)
        self.switch.toggled.connect(self._on_toggled)
        self.state = QLabel("مقفول", self)
        self.state.setObjectName("Value")
        row.addWidget(self.state)
        row.addWidget(self.switch)
        row.addStretch(1)
        self.body_layout.addLayout(row)
        self.hint = QLabel(
            "بيخفي أسماء العملاء والأرقام الحقيقية وبيحط شارة ظاهرة في الشريط العلوي.", self
        )
        self.hint.setObjectName("Faint")
        self.hint.setWordWrap(True)
        self.body_layout.addWidget(self.hint)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(metrics()["tight"])
        self.shots = QPushButton("مولّد اللقطات", self)
        self.shots.clicked.connect(lambda _checked=False: self.shots_requested.emit())
        self.sheet = QPushButton("ورقة الميزات", self)
        self.sheet.clicked.connect(lambda _checked=False: self.sheet_requested.emit())
        buttons.addWidget(self.shots)
        buttons.addWidget(self.sheet)
        self.body_layout.addLayout(buttons)
        self.body_layout.addStretch(1)
        self.footer = QLabel(
            "آخر مولّد: 8 لقطات · 12/09 · 11:40\n"
            "ورقة الميزات: صفحة واحدة · عربي/إنجليزي\n"
            "الوضع بيمر على العرض بس — مفيش أي تغيير في البيانات المحفوظة.",
            self,
        )
        self.footer.setObjectName("Faint")
        self.footer.setWordWrap(True)
        self.body_layout.addWidget(self.footer)

    def _on_toggled(self, checked: bool) -> None:
        """Carry the switch's state to the word beside it and to the screen."""
        self.state.setText("مفعّل" if checked else "مقفول")
        self.toggled.emit(checked)

    def set_demo(self, on: bool) -> bool:
        """Turn demo mode on or off without emitting, and hand the state back."""
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        self.state.setText("مفعّل" if on else "مقفول")
        return on

    def is_demo(self) -> bool:
        """Whether demo mode is on now."""
        return self.switch.isChecked()


@dataclass
class LicenseScreenData:
    """The data one licence screen is filled with."""

    info: LicenseInfo = field(default_factory=LicenseInfo)
    flags: list[tuple[str, bool, bool, bool]] = field(default_factory=lambda: list(EDITION_FLAGS))
