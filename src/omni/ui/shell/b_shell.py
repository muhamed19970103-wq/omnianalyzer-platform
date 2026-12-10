"""The design-B chrome: the navy side bar, the five-step bar and the KPI strip.

These are the three fixed pieces of the layout the design describes: a 208-pixel
side bar on the right (56 pixels collapsed) with navigation, the account tree and its
"بحث في المصفح" filter; a 30-pixel step bar that says where the work is; and the
four KPI cards on the home screen. Every colour and size comes from
``omni.ui.b_theme`` tokens through object names, so a mode switch repaints them
with no code of their own.

Nothing here builds a window: the shell attaches these to the window it is given.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.ui import b_theme

__all__ = [
    "ACCOUNT_GROUPS",
    "NAV_COUNTS",
    "NAV_ICONS",
    "NAV_ITEMS",
    "STEPS",
    "KpiCard",
    "KpiStrip",
    "SideNav",
    "StepBar",
]

#: The destinations the side bar shows, with the tab each opens. A destination
#: goes in only when a screen stands behind it: a button that does nothing is
#: worse than a button that is not there. «الضرائب» and «التقارير» come back
#: when their screens do.
NAV_ITEMS: tuple[tuple[str, str], ...] = (
    ("home", t("shell.nav.home")),
    ("dashboards", t("shell.nav.dashboards")),
    ("data", t("shell.nav.data")),
    ("import", t("shell.nav.import")),
    ("quality", t("shell.nav.quality")),
    # شاشة إعدادات: قائمة الخبراء اللي بتتطبع على تسجيل الحزمة. مش تحليل،
    # فمكانها آخر القايمة مش جنب «الفحص والضمان».
    ("reviewers", t("shell.reviewers.title")),
)

#: Counts beside a destination, once something counts them. Empty until then:
#: a badge that reads 6 because the design said 6 is a figure nobody computed.
NAV_COUNTS: dict[str, int] = {}

#: The mark the design draws at the start of each destination's row.
NAV_ICONS: dict[str, str] = {
    "home": "⌂",
    "dashboards": "▦",
    "data": "▤",
    "import": "⇩",
    "quality": "✓",
    "reviewers": "✎",
}

#: The account groups the sidebar's tree lists. The counts the design drew beside
#: them (58, 41, 17 …) were figures nothing counted, so a row carries a number
#: only when a screen has really counted one.
ACCOUNT_GROUPS: tuple[str, ...] = (
    "shell.sidebar.group.assets",
    "shell.sidebar.group.current_assets",
    "shell.sidebar.group.fixed_assets",
    "shell.sidebar.group.liabilities",
    "shell.sidebar.group.equity",
    "shell.sidebar.group.revenue",
    "shell.sidebar.group.expenses",
)

#: The column names every analysis shows, from the catalog.
GENERIC_COLUMN_KEYS: dict[str, str] = {
    "id": "shell.columns.id",
    "name": "shell.columns.name",
    "amount": "shell.columns.amount",
    "code": "shell.columns.code",
    "date": "shell.columns.date",
}

#: The accounting domain pack: the names that only mean something in a ledger.
#: The platform is for any analyst, so these live in a pack the screen reads,
#: never in the screen itself.
ACCOUNTING_PACK = Path(__file__).resolve().parents[1] / "assets" / "domains" / "accounting.json"


def _accounting_columns() -> dict[str, str]:
    """The pack's column names, or none when the pack is not installed."""
    try:
        payload = json.loads(ACCOUNTING_PACK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(key): str(value) for key, value in payload.items()}


def account_name_ar(name: str) -> str:
    """The label of a column: the catalog's, the pack's, or the column's own name."""
    key = name.strip().lower()
    if key in GENERIC_COLUMN_KEYS:
        return t(GENERIC_COLUMN_KEYS[key])
    return _accounting_columns().get(key, name)


#: The five steps the work moves through, in order.
STEPS: tuple[str, ...] = (
    t("shell.steps.import"),
    t("shell.steps.quality"),
    t("shell.steps.clean"),
    t("shell.steps.analyse"),
    t("shell.steps.report"),
)


def table_metrics() -> dict[str, int]:
    """The row and header heights every table in the application must use.

    The eighteen stylesheets carry no table height at all: a header drawn only
    by padding and a font comes out at about twenty pixels whatever the design
    says. A table is therefore sized here, from the token file, and never with
    a number typed at the call site.
    """
    metrics = b_theme.tokens()["metrics"]
    return {
        "header": int(metrics["table_header_h"]),
        "row": int(metrics["table_row_h"]),
        "row_with_chip": int(metrics["row_with_chip_h"]),
        "row_two_line": int(metrics["row_two_line_h"]),
        "total": int(metrics["table_total_row_h"]),
        "filter": int(metrics["table_filter_row_h"]),
    }


def apply_table_metrics(view: Any, *, chip: bool = False, two_line: bool = False) -> dict[str, int]:
    """Size one table's header and rows from the tokens: at build and on set_theme."""
    sizes = table_metrics()
    row = sizes["row_two_line"] if two_line else sizes["row_with_chip"] if chip else sizes["row"]
    header = view.horizontalHeader()
    header.setFixedHeight(sizes["header"])
    # The minimum goes first on purpose. Qt clamps a section height to the
    # header's minimum, and that minimum starts from the application font: on a
    # scaled display, or after any larger font, the token's 26 became 31 and the
    # design's geometry was gone. Setting the minimum to the token first makes
    # the token the authority, whatever the font is.
    view.verticalHeader().setMinimumSectionSize(row)
    view.verticalHeader().setDefaultSectionSize(row)
    return {"header": sizes["header"], "row": row}


class SideNav(QFrame):
    """The right-hand bar: navigation, the account tree and the user."""

    navigate = Signal(str)
    account_filter = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:  # noqa: PLR0915 - one bar
        """Build the bar with its six destinations and the account tree."""
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setFixedWidth(int(b_theme.tokens()["metrics"]["sidebar_width"]))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        brand = QLabel("OmniAnalyzer", self)
        brand.setObjectName("BrandMark")
        layout.addWidget(brand)

        self.buttons: dict[str, QPushButton] = {}
        self.badges: dict[str, QLabel] = {}
        for key, label in NAV_ITEMS:
            button = QPushButton(label, self)
            button.setObjectName("NavLink")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, name=key: self.navigate.emit(name))
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            icon = QLabel(NAV_ICONS.get(key, ""), self)
            icon.setObjectName("NavIcon")
            icon.setFixedWidth(16)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(button, 1)
            if key in NAV_COUNTS:
                badge = QLabel(str(NAV_COUNTS[key]), self)
                badge.setObjectName("SidebarBadge")
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setFixedHeight(16)
                badge.setMinimumWidth(20)
                row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
                self.badges[key] = badge
            layout.addLayout(row)
            self.buttons[key] = button
        self.select("home")

        tree_title = QLabel(t("shell.sidebar.account_tree"), self)
        tree_title.setObjectName("SidebarGroup")
        layout.addWidget(tree_title)

        self.account_search = QLineEdit(self)
        self.account_search.setObjectName("SearchBox")
        self.account_search.setPlaceholderText("⌕ " + t("shell.sidebar.account_search"))
        self.account_search.setClearButtonEnabled(True)
        self.account_search.textChanged.connect(self.account_filter.emit)
        layout.addWidget(self.account_search)

        self.accounts = QTreeWidget(self)
        self.accounts.setObjectName("AccountTree")
        self.accounts.setColumnCount(2)
        self.accounts.setHeaderHidden(True)
        self.accounts.setColumnWidth(1, 34)
        self.accounts.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.accounts.setRootIsDecorated(False)
        layout.addWidget(self.accounts, 1)

        layout.addStretch(1)
        card = QWidget(self)
        card.setObjectName("UserCard")
        card_row = QHBoxLayout(card)
        card_row.setContentsMargins(12, 6, 12, 8)
        card_row.setSpacing(8)
        self.avatar = QLabel(t("shell.sidebar.user_initials"), card)
        self.avatar.setObjectName("SidebarAvatar")
        self.avatar.setFixedSize(28, 28)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        self.user = QLabel(t("shell.sidebar.user_name"), card)
        self.user.setObjectName("UserName")
        self.user_role = QLabel(t("shell.sidebar.user_role"), card)
        self.user_role.setObjectName("UserRole")
        names.addWidget(self.user)
        names.addWidget(self.user_role)
        card_row.addWidget(self.avatar)
        card_row.addLayout(names, 1)
        layout.addWidget(card)

        self.collapse_button = QPushButton("«", self)
        self.collapse_button.setObjectName("navCollapse")
        self.collapse_button.setToolTip(t("shell.sidebar.collapse"))
        self.collapse_button.clicked.connect(self.toggle_collapsed)
        # The design has no collapse chevron; the button stays for the keyboard
        # path and for callers that ask for it, but it is not drawn.
        self.collapse_button.setVisible(False)
        layout.addWidget(self.collapse_button)

        self._collapsed = False

    def select(self, key: str) -> None:
        """Show one destination as the current one."""
        for name, button in self.buttons.items():
            button.setChecked(name == key)

    def current(self) -> str:
        """The destination whose button is checked."""
        for name, button in self.buttons.items():
            if button.isChecked():
                return name
        return ""

    def set_accounts(self, accounts: list[str]) -> int:
        """Fill the account tree and hand back how many rows it holds."""
        self.accounts.clear()
        for name in accounts:
            self.accounts.addTopLevelItem(QTreeWidgetItem([account_name_ar(name)]))
        self._all_accounts = list(accounts)
        return self.accounts.topLevelItemCount()

    def set_account_rows(self, rows: list[tuple[str, int | None]]) -> int:
        """Fill the tree with a name and a count per row; hand back the count.

        A row whose number nobody counted keeps its second column empty: the
        design's own 58 and 41 read as counts of the reader's accounts.
        """
        self.accounts.clear()
        for name, count in rows:
            label = t(name) if "." in name else account_name_ar(name)
            item = QTreeWidgetItem([label, "" if count is None else f"{count}"])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.accounts.addTopLevelItem(item)
        self._all_rows = list(rows)
        return self.accounts.topLevelItemCount()

    def filter_accounts(self, text: str) -> int:
        """Keep only the accounts whose name holds the text; hand back the count."""
        needle = text.strip()
        self.accounts.clear()
        shown = 0
        for name in getattr(self, "_all_accounts", []):
            if not needle or needle in name or needle in account_name_ar(name):
                self.accounts.addTopLevelItem(QTreeWidgetItem([account_name_ar(name)]))
                shown += 1
        return shown

    def toggle_collapsed(self) -> bool:
        """Shrink the bar to its icons and back, as the design's edge button does."""
        self._collapsed = not self._collapsed
        metrics = b_theme.tokens()["metrics"]
        width = metrics["sidebar_collapsed_width"] if self._collapsed else metrics["sidebar_width"]
        self.setFixedWidth(int(width))
        for name, button in self.buttons.items():
            label = dict(NAV_ITEMS)[name]
            button.setText("" if self._collapsed else label)
        self.collapse_button.setText("»" if self._collapsed else "«")
        self.accounts.setVisible(not self._collapsed)
        self.account_search.setVisible(not self._collapsed)
        return self._collapsed


class StepBar(QFrame):
    """The five steps of the work, with the current one marked."""

    step_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build one label per step and the progress bar beside them."""
        super().__init__(parent)
        self.setObjectName("StepsBar")
        self.setFixedHeight(int(b_theme.tokens()["metrics"]["steps_bar_height"]))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)
        self.labels: list[QLabel] = []
        for index, name in enumerate(STEPS):
            label = QLabel(f"{index + 1}. {name}", self)
            label.setObjectName("StepLabel")
            layout.addWidget(label)
            self.labels.append(label)
            if index < len(STEPS) - 1:
                arrow = QLabel("←", self)
                arrow.setObjectName("stepArrow")
                layout.addWidget(arrow)
        layout.addStretch(1)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("StepProgress")
        self.progress.setRange(0, len(STEPS))
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(120)
        # The design has no progress strip; the widget stays for set_step(), but
        # it is not drawn, and the steps themselves carry the state.
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        self.set_step(0)

    def set_step(self, index: int) -> int:
        """Mark one step as the current one and hand back the index."""
        index = max(0, min(index, len(STEPS) - 1))
        for position, label in enumerate(self.labels):
            state = "done" if position < index else ("current" if position == index else "todo")
            label.setProperty("state", state)
            label.style().unpolish(label)
            label.style().polish(label)
        self.progress.setValue(index + 1)
        self._step = index
        return index

    def current(self) -> int:
        """Which step is marked now."""
        return int(getattr(self, "_step", 0))


class KpiCard(QFrame):
    """One KPI: a label, a value and the change against the previous period."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        """A card that starts empty and is filled by ``set_value``."""
        super().__init__(parent)
        self.setObjectName("KpiCard")
        # The design's card shadow; a stylesheet cannot draw one.
        effect = b_theme.shadow("card")
        if effect is not None:
            # The card keeps the effect: a temporary one is collected and the
            # widget drops it the moment the constructor returns.
            self.card_shadow = effect
            self.setGraphicsEffect(effect)
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(2)
        self.title = QLabel(title, self)
        self.title.setObjectName("KpiLabel")
        self.value = QLabel("—", self)
        self.value.setObjectName("KpiValue")
        self.value.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.delta = QLabel("", self)
        self.delta.setObjectName("KpiDeltaNeutral")
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.delta)

    def set_value(self, value: str, delta: str = "", direction: str = "flat") -> None:
        """Show a value and its change; ``direction`` is up, down or flat."""
        self.value.setText(value)
        self.delta.setText(delta)
        self.delta.setProperty("direction", direction)
        self.delta.setObjectName(
            {"up": "KpiDeltaUp", "down": "KpiDeltaDown"}.get(direction, "KpiDeltaNeutral")
        )
        self.delta.style().unpolish(self.delta)
        self.delta.style().polish(self.delta)


class KpiStrip(QWidget):
    """The four KPI cards of the home screen, in the design's order."""

    TITLES: tuple[str, ...] = (
        t("shell.kpi.rows_loaded"),
        t("shell.kpi.entries_posted"),
        t("shell.kpi.quality_notes"),
        t("shell.kpi.elapsed"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        """Four empty cards, ready for ``set_values``."""
        super().__init__(parent)
        self.setObjectName("kpiStrip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.cards: list[KpiCard] = []
        for title in self.TITLES:
            card = KpiCard(title, self)
            layout.addWidget(card, 1)
            self.cards.append(card)

    def set_values(self, values: list[tuple[str, str, str]]) -> int:
        """Fill the four cards and hand back how many were written."""
        written = 0
        for card, (value, delta, direction) in zip(self.cards, values, strict=False):
            card.set_value(value, delta, direction)
            written += 1
        return written

    def texts(self) -> list[str]:
        """What each card currently shows, for a test or a screenshot check."""
        return [card.value.text() for card in self.cards]


def describe_tokens() -> dict[str, Any]:
    """The sizes these parts read, so a test can check them against the tokens."""
    metrics = b_theme.tokens()["metrics"]
    return {
        "sidebar_width": metrics["sidebar_width"],
        "sidebar_collapsed_width": metrics["sidebar_collapsed_width"],
        "steps_bar_height": metrics["steps_bar_height"],
        "kpi_strip_height": metrics["kpi_strip_height"],
        "row_height": metrics["table"]["row_height"],
    }
