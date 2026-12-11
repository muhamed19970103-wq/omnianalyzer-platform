"""The chrome the two delivered screens share, painted from the design tokens.

Both new screens sit in the same shell the design draws: a 30-pixel title bar,
a project bar that says which screen and which project, a tab strip, the navy
side bar on the right and the status strip at the bottom. The rules for those
parts are generated here from ``b_theme.tokens()`` so the two screens share one
source of sizes and colours and a mode switch repaints them without a rebuild.

Nothing in this module decides what a screen shows: it draws the frame and
hands the middle column to whoever builds it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from omni.ui import b_theme
from omni.ui.widgets.icons import Icon

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    "APP_TITLE",
    "VERSION",
    "Card",
    "Chip",
    "IconTile",
    "NavEntry",
    "ProjectBar",
    "SectionTabs",
    "SideNav",
    "StatusStrip",
    "StepsBar",
    "TitleBar",
    "ToggleSwitch",
    "ToneBanner",
    "chrome_qss",
    "metrics",
]

#: The product name the title bar carries, as the design spells it.
APP_TITLE = "OmniAnalyzer"
#: The version every screen's status strip repeats.
VERSION = "2.0.3"


@dataclass(frozen=True)
class NavEntry:
    """One destination in the side bar: its key, its label and its count."""

    key: str
    label: str
    icon: str
    badge: int | None = None


#: The seven destinations the design puts in the side bar, with their counts.
NAV_ENTRIES: tuple[NavEntry, ...] = (
    NavEntry("home", "الرئيسية", "home"),
    NavEntry("tables", "الجداول والتحليل", "table", 4),
    NavEntry("sources", "المصادر والاتصال", "database", 5),
    NavEntry("import", "الاستيراد", "upload"),
    NavEntry("quality", "الفحص والضمان", "shield-check", 37),
    NavEntry("review", "المراجعة — مصر", "receipt"),
    NavEntry("reports", "التقارير", "chart"),
)

#: The licence destination, which only the licence screen carries.
LICENSE_NAV = NavEntry("license", "الترخيص والدعم", "shield", 2)

#: The account groups the side bar lists under its tree, with their counts.
ACCOUNT_ROWS: tuple[tuple[str, int], ...] = (
    ("الاصول", 58),
    ("أصول متداولة", 41),
    ("أصول ثابتة", 17),
    ("الخصوم", 34),
    ("حقوق الملكية", 9),
    ("الايرادات", 22),
    ("المصروفات", 25),
)

#: The name and role the design puts in the side bar's footer.
USER_NAME = "محمد حسين شعيد"
USER_ROLE = "محاسب قانوني"
USER_INITIALS = "م.ش"


def metrics() -> dict[str, int]:
    """Every size these parts use, read from the token file in one place."""
    tokens = b_theme.tokens()
    sizes = tokens["metrics"]
    space = tokens["space"]

    def flat(name: str, fallback: int) -> int:
        """A metric by its flat token name, or the nested value while it is absent."""
        return int(sizes.get(name, fallback))

    card_header = flat("card_header_h", int(sizes["card_header_height"]))
    return {
        "titlebar": int(sizes["titlebar_height"]),
        "project": int(sizes["project_bar_height"]),
        "steps": int(sizes["steps_bar_height"]),
        "tabs": flat("section_tabs_h", card_header + int(space["2"])),
        "card_header": card_header,
        "control": card_header + int(space["0_5"]),
        "card_footer": int(sizes["card_footer_height"]),
        "status": int(sizes["status_bar_height"]),
        "sidebar": int(sizes["sidebar_width"]),
        "row": flat("table_row_h", int(sizes["table"]["row_height"])),
        "row_chip": flat("row_with_chip_h", 33),
        "table_header": flat("table_header_h", int(sizes["table"]["header_height"])),
        "icon": int(sizes["icon"]["md"]),
        "icon_tile": int(sizes["icon"]["lg"]) + int(space["0_5"]),
        "pad": int(space["2_5"]),
        "gap": int(space["2_5"]),
        "tight": int(space["1"]),
        "snug": int(space["1_5"]),
        "wide": int(space["3_5"]),
        "radius": int(tokens["radius"]["xl"]),
        "radius_sm": int(tokens["radius"]["lg"]),
        "border": int(sizes["border_width"]),
        "badge_radius": int(sizes["badge"]["radius"]),
        "badge_pad": int(sizes["badge"]["padding_x"]),
    }


def _font(size_key: str, weight: int | None = None) -> str:
    """A ``font-size``/``font-weight`` pair from the token typography scale."""
    sizes = b_theme.tokens()["typography"]["size_px"]
    rule = f"font-size: {sizes[size_key]}px;"
    if weight is not None:
        rule += f" font-weight: {weight};"
    return rule


def chrome_qss(mode: str) -> str:
    """The rules for this module's own object names, built from the tokens.

    The design sheet styles the widgets the designer named. The strips this
    build assembles (the project bar, the tab strip, the status strip and the
    banner tones) have no rule there, so they are generated here from the same
    token file rather than written by hand inside a widget.
    """
    colours = b_theme.tokens()["color"][mode]
    space = b_theme.tokens()["space"]
    z = metrics()

    def px(step: str) -> str:
        """One spacing step of the token file, as a stylesheet spells it."""
        return f"{int(space[step])}px"

    return f"""
QFrame#ProjectStrip {{ background: {colours["bg_canvas"]};
    border: 0; border-bottom: {z["border"]}px solid {colours["border_default"]}; }}
QFrame#ProjectStrip QLabel {{ background: transparent; }}
QFrame#ProjectStrip QPushButton {{ min-height: {z["control"] - 10}px;
    max-height: {z["control"] - 10}px; padding: {px("1")} {px("4")} {px("px")}; }}
QFrame#SearchField {{ background: {colours["bg_surface"]};
    border: {z["border"]}px solid {colours["border_default"]}; border-radius: {z["radius_sm"]}px; }}
QFrame#SearchField QLineEdit {{ background: transparent; border: 0; padding: 0;
    {_font("sm")} color: {colours["text_primary"]}; }}
QFrame#SearchField QLineEdit::placeholder {{ color: {colours["text_faint"]}; }}
QLabel#SearchHint {{ background: {colours["bg_canvas"]};
    border: {z["border"]}px solid {colours["border_subtle"]}; border-radius: {z["radius_sm"] - 4}px;
    color: {colours["text_faint"]}; {_font("xs", 700)} padding: 0 {px("1")} {px("px")}; }}
QLabel#ProjectTitle {{ {_font("md", 700)} color: {colours["text_primary"]}; }}
QLabel#ProjectSub {{ {_font("sm")} color: {colours["text_secondary"]}; }}
QFrame#StepsStrip {{ background: {colours["bg_surface"]};
    border: 0; border-bottom: {z["border"]}px solid {colours["border_default"]}; }}
QLabel#StepsNote {{ {_font("xs")} color: {colours["text_faint"]}; }}
QLabel#StepsCurrent {{ {_font("xs", 700)} color: {colours["text_on_accent"]};
    background: {colours["accent_primary"]}; border-radius: {z["radius_sm"]}px;
    padding: {px("0_5")} {px("2")}; }}
QLabel#StepsTodo {{ {_font("xs")} color: {colours["text_secondary"]};
    padding: {px("0_5")} {px("1_5")}; }}
QFrame#TabStrip {{ background: {colours["bg_surface"]};
    border: 0; border-bottom: {z["border"]}px solid {colours["border_default"]}; }}
QPushButton#TabButton {{ background: transparent; border: 0;
    border-bottom: {px("0_5")} solid transparent; color: {colours["text_secondary"]};
    padding: 0 {px("2_5")}; {_font("caption")} }}
QPushButton#TabButton:hover {{ color: {colours["text_primary"]}; }}
QPushButton#TabButton:checked {{ color: {colours["accent_primary"]};
    border-bottom: {px("0_5")} solid {colours["accent_primary"]}; {_font("caption", 700)} }}
QLabel#StripChip {{ border: {px("px")} solid {colours["border_default"]};
    border-radius: {px("2_5")};
    color: {colours["text_secondary"]}; {_font("xs")} padding: {px("px")} {px("2")};
    background: transparent; }}
QFrame#CardHeader {{ background: {colours["bg_canvas"]}; border: 0;
    border-bottom: {z["border"]}px solid {colours["border_default"]};
    border-top-left-radius: {z["radius"]}px; border-top-right-radius: {z["radius"]}px; }}
QFrame#CardHeader QLabel {{ background: transparent; }}
QLabel#CardMeta {{ {_font("xs")} color: {colours["text_faint"]}; }}
QLabel#FieldLabel {{ {_font("xs", 700)} color: {colours["text_secondary"]}; }}
QLabel#Faint {{ {_font("xs")} color: {colours["text_faint"]}; }}
QLabel#Value {{ {_font("sm", 700)} color: {colours["text_primary"]}; }}
QLabel#Mono {{ font-family: "Tajawal", monospace; {_font("sm", 700)}
    color: {colours["text_primary"]}; }}
QLabel#ToneText {{ {_font("xs", 700)} }}
QLabel#ToneText[state="ok"] {{ color: {colours["success"]}; }}
QLabel#ToneText[state="warn"] {{ color: {colours["warning"]}; }}
QLabel#ToneText[state="bad"] {{ color: {colours["danger"]}; }}
QLabel#ToneText[state="idle"] {{ color: {colours["text_secondary"]}; }}
QLabel#ToneDot {{ border-radius: {px("1")}; min-width: {px("2")}; max-width: {px("2")};
    min-height: {px("2")}; max-height: {px("2")}; }}
QLabel#ToneDot[state="ok"] {{ background: {colours["success"]}; }}
QLabel#ToneDot[state="warn"] {{ background: {colours["warning"]}; }}
QLabel#ToneDot[state="bad"] {{ background: {colours["danger"]}; }}
QLabel#ToneDot[state="idle"] {{ background: {colours["text_faint"]}; }}
QFrame#TestResult[state="ok"] {{ background: {colours["success_bg"]};
    border: {px("px")} solid {colours["success_border"]}; }}
QFrame#TestResult[state="bad"] {{ background: {colours["danger_bg"]};
    border: {px("px")} solid {colours["danger_border"]}; }}
QFrame#TestResult[state="warn"] {{ background: {colours["warning_bg"]};
    border: {px("px")} solid {colours["warning_border"]}; }}
QFrame#TestResult[state="busy"] {{ background: {colours["bg_canvas"]};
    border: {px("px")} solid {colours["border_default"]}; }}
QFrame#SubPanel {{ background: {colours["bg_canvas"]};
    border: {px("px")} solid {colours["border_default"]}; border-radius: {z["radius_sm"]}px; }}
QFrame#DropZone {{ background: {colours["bg_canvas"]};
    border: {px("px")} dashed {colours["border_default"]}; border-radius: {z["radius_sm"]}px; }}
QFrame#DropZone[hover="true"] {{ background: {colours["accent_soft"]};
    border: {px("px")} dashed {colours["accent_primary"]}; }}
QPushButton#Dashed {{ background: transparent; color: {colours["accent_text"]};
    border: {px("px")} dashed {colours["border_default"]}; border-radius: {z["radius_sm"]}px;
    padding: {px("1_5")} {px("2_5")}; {_font("caption", 700)} }}
QPushButton#Dashed:hover {{ background: {colours["accent_soft"]};
    border-color: {colours["accent_primary"]}; }}
QFrame#ConnCard[selected="true"] {{ background: {colours["accent_soft"]};
    border: {px("px")} solid {colours["accent_primary"]}; }}
QFrame#ConnCard:hover {{ border-color: {colours["accent_primary"]}; }}
QLabel#Badge {{ border-radius: {z["badge_radius"]}px; padding: {px("px")} {px("1_5")};
    {_font("xs", 700)} }}
QLabel#Badge[tone="ok"] {{ color: {colours["success"]}; background: {colours["success_bg"]};
    border: {px("px")} solid {colours["success_border"]}; }}
QLabel#Badge[tone="warn"] {{ color: {colours["warning"]}; background: {colours["warning_bg"]};
    border: {px("px")} solid {colours["warning_border"]}; }}
QLabel#Badge[tone="bad"] {{ color: {colours["danger"]}; background: {colours["danger_bg"]};
    border: {px("px")} solid {colours["danger_border"]}; }}
QLabel#Badge[tone="info"] {{ color: {colours["accent_text"]}; background: {colours["accent_soft"]};
    border: {px("px")} solid {colours["accent_primary"]}; }}
QLabel#Badge[tone="plain"] {{ color: {colours["text_secondary"]}; background: transparent;
    border: {px("px")} solid {colours["border_default"]}; }}
QFrame#IconTile {{ background: {colours["accent_primary"]};
    border-radius: {z["radius_sm"]}px; }}
QFrame#IconTile QLabel {{ color: {colours["text_on_accent"]}; background: transparent; }}
QFrame#StatusStrip {{ background: {colours["bg_canvas"]}; border: 0;
    border-top: {z["border"]}px solid {colours["border_default"]}; }}
QFrame#StatusStrip QLabel {{ {_font("sm")} color: {colours["text_secondary"]};
    background: transparent; }}
QLabel#StatusReady {{ color: {colours["success"]}; font-weight: 700; }}
QLabel#StatusMuted {{ color: {colours["text_faint"]}; }}
QFrame#Divider {{ background: {colours["border_subtle"]}; border: 0; }}
QWidget#TitleBar {{ background: {colours["bg_titlebar"]}; border: 0; }}
QWidget#TitleBar QLabel {{ color: {colours["text_on_titlebar"]}; }}
QWidget#TitleBar QLabel#AppTitle {{ color: {colours["text_on_titlebar"]}; font-weight: 700; }}
QLabel#TitleChip {{ color: {colours["brand_mark"]}; }}
QFrame#Sidebar QLabel#SidebarBrand {{ color: {colours["text_onDark"]};
    {_font("md", 700)} background: transparent; }}
QFrame#Sidebar QLabel#SidebarBrandSub {{ color: {colours["text_onDark_muted"]};
    {_font("xs")} background: transparent; }}
QLabel#SidebarUser {{ color: {colours["text_onDark"]}; {_font("sm", 700)}
    background: transparent; }}
QLabel#SidebarRole {{ color: {colours["text_onDark_muted"]}; {_font("xs")}
    background: transparent; }}
QLabel#SidebarAccount {{ color: {colours["text_sidebar_tree"]}; {_font("xs")}
    background: transparent; padding: {px("0_5")} {px("2_5")}; }}
QLabel#SidebarAccount[active="true"] {{ color: {colours["text_onDark"]};
    background: {colours["nav_selected"]}; }}
QLabel#SidebarAccountCount {{ color: {colours["text_sidebar_muted"]}; {_font("xs")}
    background: transparent; }}
QLabel#DetailLabel {{ {_font("xs")} color: {colours["text_faint"]}; }}
QLabel#DetailValue {{ {_font("sm", 700)} color: {colours["text_primary"]}; }}
QLabel#RowValue {{ {_font("sm")} color: {colours["text_primary"]}; }}
QTableWidget#FlagsTable::item {{ padding: 0 {px("1_5")}; }}
QTableWidget#SchemaTable, QTableWidget#AttemptLogTable {{ {_font("xs")} }}
QTableWidget#FlagsTable::item[plan="true"] {{ background: {colours["accent_soft"]}; }}
QTableWidget#FlagsTable QHeaderView::section[plan="true"] {{
    background: {colours["table_pinned_header_bg"]}; color: {colours["accent_text"]}; }}
QPushButton#LinkButton {{ background: transparent; border: 0; padding: 0;
    color: {colours["accent_text"]}; {_font("sm", 700)} }}
QPushButton#LinkButton:hover {{ color: {colours["accent_hover"]}; }}
QLineEdit#InlineInput {{ {_font("sm")} }}
QComboBox#InlineCombo {{ {_font("sm")} }}
"""


class TitleBar(QWidget):
    """The 30-pixel strip at the top: the product, the screen and the buttons."""

    def __init__(self, screen_label: str, parent: QWidget | None = None) -> None:
        """Build the bar for one screen."""
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(metrics()["titlebar"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        row.setSpacing(metrics()["pad"])
        self.buttons: list[QPushButton] = []
        row.addStretch(1)
        chip = QFrame(self)
        chip.setObjectName("BrandChip")
        chip.setFixedSize(8, 8)
        row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.screen_label = QLabel(screen_label, self)
        self.screen_label.setObjectName("ScreenTitle")
        row.addWidget(self.screen_label)
        divider = QFrame(self)
        divider.setObjectName("Divider")
        divider.setFixedSize(1, 12)
        row.addWidget(divider)
        self.crumb = QLabel(f"{APP_TITLE} {VERSION} — منصة التحليل", self)
        self.crumb.setObjectName("AppTitle")
        row.addWidget(self.crumb)
        row.addStretch(1)
        for text, tip in (("✕", "إغلاق"), ("▢", "تكبير"), ("—", "تصغير")):
            button = QPushButton(text, self)
            button.setObjectName("WinBtn")
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
            self.buttons.append(button)

    def set_screen(self, label: str) -> str:
        """Point the bar at another screen and hand back the label it shows."""
        self.screen_label.setText(label)
        return label


class IconTile(QFrame):
    """The rounded square that carries a screen's mark in the project bar."""

    def __init__(self, glyph: str, parent: QWidget | None = None) -> None:
        """Draw one mark on the accent square."""
        super().__init__(parent)
        self.setObjectName("IconTile")
        size = metrics()["icon_tile"]
        self.setFixedSize(size, size)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.icon = Icon(glyph, "text_on_accent", metrics()["icon"], self)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignCenter)


class SearchField(QFrame):
    """The project bar's search box: a line edit and the key it answers to."""

    def __init__(self, placeholder: str, parent: QWidget | None = None, width: int = 212) -> None:
        """Build the box at the width the design draws it."""
        super().__init__(parent)
        self.setObjectName("SearchField")
        self.setFixedSize(width, metrics()["control"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["snug"], 0, metrics()["snug"], 0)
        row.setSpacing(metrics()["tight"])
        self.line = QLineEdit(self)
        self.line.setObjectName("SearchInput")
        self.line.setPlaceholderText(placeholder)
        self.line.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        row.addWidget(self.line, 1)
        self.hint = QLabel("F3", self)
        self.hint.setObjectName("SearchHint")
        row.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignVCenter)

    def text(self) -> str:
        """What has been typed into the box."""
        return self.line.text()

    def clear(self) -> None:
        """Empty the box."""
        self.line.clear()


class Chip(QLabel):
    """A short word in a rounded box, in one of the design's four tones."""

    def __init__(self, text: str, tone: str = "info", parent: QWidget | None = None) -> None:
        """Show one chip; ``tone`` is ok, warn, bad, info or plain."""
        super().__init__(text, parent)
        self.setObjectName("Badge")
        self.setProperty("tone", tone)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_source(self, expression: str) -> str:
        """اسم الحساب اللي جاب الرقم اللي على الشريحة، وبيتقرا في تدقيق الأرقام.

        الشريحة بتقول رقم؛ والتدقيق بيسأل مين حسبه. الحساب بيتكتب هنا كتعبير
        (`len(rows)`) مش كنص: رقم مكتوب بالإيد مالوش تعبير، فبيفضل أحمر.
        """
        self.setProperty("numberSource", expression)
        return expression

    def source(self) -> str:
        """الحساب المعلن لرقم الشريحة، أو نص فاضي لو محدش أعلن."""
        return str(self.property("numberSource") or "")

    def set_tone(self, tone: str) -> str:
        """Repaint the chip in another tone and hand the tone back."""
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)
        return tone


class ProjectBar(QFrame):
    """The bar under the title: which screen, which project, and its state."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        glyph: str,
        parent: QWidget | None = None,
    ) -> None:
        """Build the bar with the title block on the right and an empty left row."""
        super().__init__(parent)
        self.setObjectName("ProjectStrip")
        self.setFixedHeight(metrics()["project"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        row.setSpacing(metrics()["snug"])
        self.left = QHBoxLayout()
        self.left.setContentsMargins(0, 0, 0, 0)
        self.left.setSpacing(metrics()["snug"])
        self.tile = IconTile(glyph, self)
        row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignVCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        self.title = QLabel(title, self)
        self.title.setObjectName("ProjectTitle")
        self.subtitle = QLabel(subtitle, self)
        self.subtitle.setObjectName("ProjectSub")
        names.addWidget(self.title, 0, Qt.AlignmentFlag.AlignRight)
        names.addWidget(self.subtitle, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(names)
        self.chips: list[Chip] = []
        self.chip_row = QHBoxLayout()
        self.chip_row.setContentsMargins(0, 0, 0, 0)
        self.chip_row.setSpacing(metrics()["tight"])
        row.addLayout(self.chip_row)
        row.addStretch(1)
        row.addLayout(self.left)

    def add_chip(self, text: str, tone: str, *, source: str | None = None) -> Chip:
        """Put one chip beside the title and hand it back."""
        chip = Chip(text, tone, self)
        # الأوبجكت نيم بيفرّق شرائح الشريط عن أي Badge تاني: اللي جواها عدد
        # صفوف وأعمدة الجدول المفتوح، وفحص الأرقام بيسجّلها بالاسم ده.
        chip.setObjectName("ProjectChip")
        if source:
            chip.set_source(source)
        self.chip_row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.chips.append(chip)
        return chip

    def add_left(self, widget: QWidget) -> QWidget:
        """Put a widget on the bar's left end and hand it back."""
        self.left.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def set_subtitle(self, text: str) -> str:
        """Change the line under the title and hand it back."""
        self.subtitle.setText(text)
        return text


class StepsBar(QFrame):
    """The five steps of the work, with the current one in the accent pill."""

    STEPS = ("استيراد", "فحص الجودة", "تنظيف", "تحليل", "تقرير")

    def __init__(self, current: int = 0, parent: QWidget | None = None) -> None:
        """Build the strip with one label per step."""
        super().__init__(parent)
        self.setObjectName("StepsStrip")
        self.setFixedHeight(metrics()["steps"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        row.setSpacing(metrics()["snug"])
        self.labels: list[QLabel] = []
        for index, name in enumerate(self.STEPS):
            label = QLabel(f"{index + 1}. {name}", self)
            label.setObjectName("StepsCurrent" if index == current else "StepsTodo")
            row.addWidget(label)
            self.labels.append(label)
            if index < len(self.STEPS) - 1:
                arrow = QLabel("—", self)
                arrow.setObjectName("StepsNote")
                row.addWidget(arrow)
        row.addStretch(1)
        self.note = QLabel("مصدر مباشر — بدون نسخ", self)
        self.note.setObjectName("StepsNote")
        row.addWidget(self.note)
        self._current = current

    def current(self) -> int:
        """Which step is marked now."""
        return self._current

    def set_current(self, index: int) -> int:
        """Mark one step as current and hand its index back."""
        self._current = max(0, min(index, len(self.labels) - 1))
        for position, label in enumerate(self.labels):
            label.setObjectName("StepsCurrent" if position == self._current else "StepsTodo")
            label.style().unpolish(label)
            label.style().polish(label)
        return self._current


class SectionTabs(QFrame):
    """The section's tabs, with the design's two chips on the left end."""

    def __init__(
        self, tabs: Iterable[str], current: int = 0, parent: QWidget | None = None
    ) -> None:
        """Build one button per tab and check the current one."""
        super().__init__(parent)
        self.setObjectName("TabStrip")
        self.setFixedHeight(metrics()["tabs"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        row.setSpacing(metrics()["tight"])
        self.buttons: list[QPushButton] = []
        for index, name in enumerate(tabs):
            button = QPushButton(name, self)
            button.setObjectName("TabButton")
            button.setCheckable(True)
            button.setChecked(index == current)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, at=index: self.select(at))
            row.addWidget(button)
            self.buttons.append(button)
        row.addStretch(1)
        self.chips: list[QLabel] = []
        self.chip_row = QHBoxLayout()
        self.chip_row.setContentsMargins(0, 0, 0, 0)
        self.chip_row.setSpacing(metrics()["tight"])
        row.addLayout(self.chip_row)
        self._current = current

    def add_chip(self, text: str) -> QLabel:
        """Put one outlined chip at the left end and hand it back."""
        chip = QLabel(text, self)
        chip.setObjectName("StripChip")
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip_row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.chips.append(chip)
        return chip

    def select(self, index: int) -> int:
        """Show one tab as current and hand its index back."""
        self._current = max(0, min(index, len(self.buttons) - 1))
        for position, button in enumerate(self.buttons):
            button.setChecked(position == self._current)
        return self._current

    def current(self) -> int:
        """Which tab is checked now."""
        return self._current


class ToggleSwitch(QCheckBox):
    """A pill switch, drawn from the tokens because a stylesheet has no thumb."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        """Start on or off, sized to the design's switch."""
        super().__init__(parent)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(QSize(28, 16))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt's name
        """The switch's one size, whatever its text."""
        return QSize(28, 16)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Draw the track and the knob in the mode's own colours."""
        del event
        mode = str(self.property("theme_mode") or "light")
        colours = b_theme.tokens()["color"][mode]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()
        height = self.height()
        radius = height / 2
        track = colours["accent_primary"] if self.isChecked() else colours["border_default"]
        if not self.isEnabled():
            track = colours["disabled_border"]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(track))
        painter.drawRoundedRect(0, 0, width, height, radius, radius)
        knob = height - 4
        left = width - knob - 2 if self.isChecked() else 2
        painter.setBrush(QColor(colours["bg_surface"]))
        painter.drawEllipse(left, 2, knob, knob)

    def set_theme(self, mode: str) -> None:
        """Remember the mode the switch paints itself in."""
        self.setProperty("theme_mode", mode)
        self.update()


class ToneBanner(QFrame):
    """One line that says how the last action went, with room for its buttons."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Start neutral, with a state dot, a title and a detail."""
        super().__init__(parent)
        self.setObjectName("TestResult")
        self.setProperty("state", "busy")
        row = QHBoxLayout(self)
        row.setContentsMargins(
            metrics()["pad"], metrics()["tight"], metrics()["pad"], metrics()["tight"]
        )
        row.setSpacing(metrics()["snug"])
        self.left = QHBoxLayout()
        self.left.setContentsMargins(0, 0, 0, 0)
        self.left.setSpacing(metrics()["snug"])
        row.addLayout(self.left)
        self.detail = QLabel("", self)
        self.detail.setObjectName("Faint")
        self.detail.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        row.addWidget(self.detail)
        row.addStretch(1)
        self.dot = QLabel("", self)
        self.dot.setObjectName("ToneDot")
        row.addWidget(self.dot)
        self.title = QLabel("", self)
        self.title.setObjectName("ToneText")
        self.title.setWordWrap(False)
        row.addWidget(self.title)
        self.action_row = QHBoxLayout()
        self.action_row.setContentsMargins(0, 0, 0, 0)
        self.action_row.setSpacing(metrics()["tight"])
        row.addLayout(self.action_row)

    def set_message(self, state: str, title: str, detail: str = "") -> str:
        """Show one state's line and hand the state back."""
        self.setProperty("state", state)
        self.dot.setProperty("state", state)
        self.title.setProperty("state", state)
        self.title.setText(title)
        self.detail.setText(detail)
        self.dot.setVisible(state != "busy")
        for widget in (self, self.dot, self.title):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        return state

    def add_action(self, button: QWidget) -> QWidget:
        """Put a button at the banner's left end and hand it back."""
        self.action_row.addWidget(button)
        return button

    def clear_actions(self) -> int:
        """Remove every button from the banner and hand back how many went."""
        removed = 0
        while self.action_row.count():
            item = self.action_row.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
                removed += 1
        return removed


class Card(QFrame):
    """A panel with the design's header row and a body the caller fills."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        glyph: str = "",
        parent: QWidget | None = None,
    ) -> None:
        """Build the card, its header and an empty body."""
        super().__init__(parent)
        self.setObjectName("Card")
        self.setFrameShape(QFrame.Shape.NoFrame)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.header = QFrame(self)
        self.header.setObjectName("CardHeader")
        self.header.setFixedHeight(metrics()["card_header"])
        head = QHBoxLayout(self.header)
        head.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        head.setSpacing(metrics()["tight"])
        self.head_left = QHBoxLayout()
        self.head_left.setContentsMargins(0, 0, 0, 0)
        self.head_left.setSpacing(metrics()["tight"])
        head.addLayout(self.head_left)
        self.meta = QLabel(subtitle, self.header)
        self.meta.setObjectName("CardMeta")
        head.addWidget(self.meta)
        head.addStretch(1)
        self.icon = Icon(glyph or "table", "accent_text", metrics()["icon"], self.header)
        head.addWidget(self.icon)
        self.title = QLabel(title, self.header)
        self.title.setObjectName("CardTitle")
        head.addWidget(self.title)
        column.addWidget(self.header)
        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(
            metrics()["pad"], metrics()["pad"], metrics()["pad"], metrics()["pad"]
        )
        self.body_layout.setSpacing(metrics()["snug"])
        column.addWidget(self.body, 1)

    def add_header_widget(self, widget: QWidget) -> QWidget:
        """Put a control on the header's left end and hand it back."""
        self.head_left.addWidget(widget)
        return widget

    def set_meta(self, text: str) -> str:
        """Change the quiet line in the header and hand it back."""
        self.meta.setText(text)
        return text


class SideNav(QFrame):
    """The navy bar: brand, destinations, the account tree and the user."""

    navigate = Signal(str)
    account_selected = Signal(str)

    def __init__(
        self,
        entries: Iterable[NavEntry] = NAV_ENTRIES,
        active: str = "",
        accounts: Iterable[tuple[str, int]] = ACCOUNT_ROWS,
        parent: QWidget | None = None,
    ) -> None:
        """Build the bar with one button per destination."""
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setFixedWidth(metrics()["sidebar"])
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._brand())
        self.buttons: dict[str, QPushButton] = {}
        self.badges: dict[str, QLabel] = {}
        self.nav_labels: dict[str, QLabel] = {}
        self.nav_icons: dict[str, Icon] = {}
        nav = QVBoxLayout()
        nav.setContentsMargins(metrics()["tight"], metrics()["tight"], metrics()["tight"], 0)
        nav.setSpacing(0)
        for entry in entries:
            nav.addWidget(self._nav_row(entry))
        column.addLayout(nav)
        group = QLabel("شجرة الحسابات", self)
        group.setObjectName("SidebarGroup")
        group.setContentsMargins(metrics()["pad"], metrics()["pad"], metrics()["pad"], 0)
        column.addWidget(group)
        self.accounts: dict[str, QLabel] = {}
        tree = QVBoxLayout()
        tree.setContentsMargins(metrics()["tight"], 0, metrics()["tight"], 0)
        tree.setSpacing(0)
        for name, count in accounts:
            tree.addLayout(self._account_row(name, count))
        column.addLayout(tree)
        column.addStretch(1)
        column.addWidget(self._user())
        self.select(active)

    def _brand(self) -> QWidget:
        """The product mark and the avatar, above the destinations."""
        block = QWidget(self)
        block.setObjectName("SidebarBrand")
        row = QHBoxLayout(block)
        row.setContentsMargins(
            metrics()["pad"], metrics()["pad"], metrics()["pad"], metrics()["pad"]
        )
        row.setSpacing(metrics()["tight"])
        avatar = QLabel("OA", block)
        avatar.setObjectName("SidebarAvatar")
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        brand = QLabel(APP_TITLE, block)
        brand.setObjectName("SidebarBrand")
        sub = QLabel("تحليل بيانات المراجعة", block)
        sub.setObjectName("SidebarBrandSub")
        names.addWidget(brand, 0, Qt.AlignmentFlag.AlignRight)
        names.addWidget(sub, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(names, 1)
        row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        return block

    def _nav_row(self, entry: NavEntry) -> QWidget:
        """One destination: its name, its mark and its count, on one clickable row."""
        button = QPushButton(self)
        button.setObjectName("NavLink")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(metrics()["card_header"] - metrics()["tight"])
        button.clicked.connect(lambda _checked=False, key=entry.key: self.navigate.emit(key))
        inner = QHBoxLayout(button)
        inner.setContentsMargins(metrics()["tight"], 0, metrics()["tight"], 0)
        inner.setSpacing(metrics()["tight"])
        label = QLabel(entry.label, button)
        label.setObjectName("NavText")
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        inner.addWidget(label, 1)
        icon = Icon(entry.icon, "icon_sidebar", 14, button)
        inner.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        inner.addStretch(1)
        if entry.badge is not None:
            badge = QLabel(str(entry.badge), button)
            badge.setObjectName("SidebarBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(16, 16)
            inner.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
            self.badges[entry.key] = badge
        self.buttons[entry.key] = button
        self.nav_labels[entry.key] = label
        self.nav_icons[entry.key] = icon
        return button

    def _account_row(self, name: str, count: int) -> QHBoxLayout:
        """One account group with its count."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["tight"])
        label = QLabel(name, self)
        label.setObjectName("SidebarAccount")
        label.setCursor(Qt.CursorShape.PointingHandCursor)

        def pick_account(_event: object, key: str = name) -> None:
            self.account_selected.emit(key)

        label.mousePressEvent = pick_account  # type: ignore[method-assign]
        row.addWidget(label, 1)
        number = QLabel(str(count), self)
        number.setObjectName("SidebarAccountCount")
        number.setFixedWidth(18)
        number.setAlignment(Qt.AlignmentFlag.AlignLeft)
        row.addWidget(number, 0)
        self.accounts[name] = label
        return row

    def _user(self) -> QWidget:
        """The person at the bottom of the bar."""
        block = QWidget(self)
        row = QHBoxLayout(block)
        row.setContentsMargins(
            metrics()["pad"], metrics()["tight"], metrics()["pad"], metrics()["pad"]
        )
        row.setSpacing(metrics()["tight"])
        avatar = QLabel(USER_INITIALS, block)
        avatar.setObjectName("SidebarAvatar")
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        name = QLabel(USER_NAME, block)
        name.setObjectName("SidebarUser")
        role = QLabel(USER_ROLE, block)
        role.setObjectName("SidebarRole")
        names.addWidget(name, 0, Qt.AlignmentFlag.AlignRight)
        names.addWidget(role, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(names, 1)
        row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        return block

    def select(self, key: str) -> str:
        """Show one destination as the current one and hand its key back."""
        colours = b_theme.tokens()["color"][str(self.property("theme_mode") or "light")]
        for name, button in self.buttons.items():
            chosen = name == key
            button.setChecked(chosen)
            label = self.nav_labels.get(name)
            if label is not None:
                label.setStyleSheet(
                    "background: transparent; color: %s;"
                    % (colours["text_onDark"] if chosen else colours["nav_item"])
                )
            icon = self.nav_icons.get(name)
            if icon is not None:
                icon.set_role("text_onDark" if chosen else "icon_sidebar")
        return key

    def set_theme(self, mode: str) -> None:
        """Repaint the bar's own colours for another mode."""
        self.setProperty("theme_mode", mode)
        for icon in self.nav_icons.values():
            icon.set_theme(mode)
        self.select(self.current())

    def current(self) -> str:
        """The destination whose button is checked."""
        for name, button in self.buttons.items():
            if button.isChecked():
                return name
        return ""

    def set_active_account(self, name: str) -> str:
        """Highlight one account group and hand its name back."""
        for key, label in self.accounts.items():
            label.setProperty("active", "true" if key == name else "false")
            label.style().unpolish(label)
            label.style().polish(label)
        return name


class StatusStrip(QFrame):
    """The last row: the machine's state, the dataset and the licence."""

    def __init__(self, facts: Iterable[str], parent: QWidget | None = None) -> None:
        """Build the strip with a ready dot and one label per fact."""
        super().__init__(parent)
        self.setObjectName("StatusStrip")
        self.setFixedHeight(metrics()["status"])
        row = QHBoxLayout(self)
        row.setContentsMargins(metrics()["pad"], 0, metrics()["pad"], 0)
        row.setSpacing(metrics()["wide"])
        self.dot = QLabel("", self)
        self.dot.setObjectName("ToneDot")
        self.dot.setProperty("state", "ok")
        row.addWidget(self.dot)
        self.ready = QLabel("جاهز", self)
        self.ready.setObjectName("StatusReady")
        row.addWidget(self.ready)
        self.facts: list[QLabel] = []
        for text in facts:
            label = QLabel(text, self)
            label.setObjectName("StatusMuted")
            row.addWidget(label)
            self.facts.append(label)
        row.addStretch(1)
        self.about = QLabel(f"v{VERSION}", self)
        self.about.setObjectName("StatusMuted")
        row.addWidget(self.about)
        for text in ("WCAG AA", "RTL"):
            tag = QLabel(text, self)
            tag.setObjectName("StatusMuted")
            row.addWidget(tag)

    def set_ready(self, text: str = "جاهز") -> str:
        """Say what the machine is doing and hand the text back."""
        self.ready.setText(text)
        return text

    def set_facts(self, facts: Iterable[str]) -> int:
        """Replace the facts on the right and hand back how many are shown."""
        items = list(facts)
        for label, text in zip(self.facts, items, strict=False):
            label.setText(text)
        for label in self.facts[len(items) :]:
            label.setText("")
        return len(items)


def apply_mode(widget: QWidget, mode: str) -> None:
    """Repaint a widget tree's switches for one mode."""
    for child in widget.findChildren(QCheckBox):
        setter = getattr(child, "set_theme", None)
        if callable(setter):
            setter(mode)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
