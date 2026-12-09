"""The filter band above a table: a search box, the chips in force, and actions.

The design puts the chips on the right, a search field with a drawn magnifier
beside them, and the band's own actions on the left. A chip that is on is filled
with the accent colour, a chip that is off is an outline, and a chip carrying a
difference is drawn in the danger tone. Each one is a real button: pressing it
turns its filter on or off and says so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from omni.ui.components import design
from omni.ui.components.labels import text as label_text
from omni.ui.components.surface import ThemedWidget, sheet_rule

__all__ = ["Chip", "FilterChip", "FilterChipBar", "search_icon"]

#: The tones a chip can carry.
CHIP_TONES: Final[tuple[str, ...]] = ("neutral", "danger")

#: How thick the drawn magnifier's stroke is, relative to its box.
_GLYPH_STROKE: Final[float] = 0.09


@dataclass(frozen=True)
class Chip:
    """One filter chip: its key, the words it shows, and whether it is on."""

    key: str
    label: str
    active: bool = False
    tone: str = "neutral"
    value: str = ""

    def __post_init__(self) -> None:
        """Refuse a tone the design does not draw a chip in."""
        if self.tone not in CHIP_TONES:
            raise ValueError(f"unknown tone {self.tone!r}; expected one of {', '.join(CHIP_TONES)}")

    @property
    def words(self) -> str:
        """The chip's label with its value beside it, as the design shows it."""
        return f"{self.label} {self.value}".strip()


def _glyph_pixmap(size: int, colour: str) -> QPixmap:
    """Draw the magnifier the search field carries, at one size and colour."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(colour))
    pen.setWidthF(max(1.0, size * _GLYPH_STROKE))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    ring = QRectF(size * 0.12, size * 0.12, size * 0.52, size * 0.52)
    painter.drawEllipse(ring)
    painter.drawLine(
        QPointF(ring.right() - size * 0.06, ring.bottom() - size * 0.06),
        QPointF(size * 0.88, size * 0.88),
    )
    painter.end()
    return pixmap


def search_icon(mode: str = "light", size: int | None = None) -> QIcon:
    """The search field's own icon, drawn from the mode's tokens."""
    side = size if size is not None else design.metric("icon_sm")
    return QIcon(_glyph_pixmap(side, design.colour("text_faint", design.check_mode(mode))))


class FilterChip(QPushButton):
    """One filter, as a button that shows whether it is on."""

    def __init__(
        self,
        chip: Chip,
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the chip and paint it from its own state."""
        super().__init__(chip.words, parent)
        self._mode = design.check_mode(mode)
        self.setObjectName("FilterChip")
        self.key = chip.key
        self.tone = chip.tone
        self.setCheckable(True)
        self.setChecked(chip.active)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("active", chip.active)
        self.setProperty("tone", chip.tone)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(chip.words)
        self.toggled.connect(self._toggled)
        self.restyle()

    @property
    def mode(self) -> str:
        """Which of the design's two modes this chip is painted in."""
        return self._mode

    @property
    def active(self) -> bool:
        """Whether the filter this chip stands for is on."""
        return self.isChecked()

    def set_active(self, active: bool) -> None:
        """Turn the filter on or off without pretending the reader clicked."""
        self.blockSignals(True)
        self.setChecked(active)
        self.blockSignals(False)
        self.setProperty("active", active)
        self.restyle()

    def set_theme(self, mode: str) -> None:
        """Repaint in another mode."""
        self._mode = design.check_mode(mode)
        self.restyle()

    def restyle(self) -> None:
        """Rebuild the chip's rules from the design's tokens."""
        mode = self._mode
        self.setStyleSheet(
            "\n".join(
                (
                    sheet_rule(
                        "QPushButton#FilterChip",
                        {
                            "background": design.colour("bg_surface", mode),
                            "color": design.colour("text_secondary", mode),
                            "border": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_default', mode)}",
                            "border-radius": f"{design.radius('chip')}px",
                            "padding": f"{design.space('0_5')}px {design.space('2')}px",
                            "font-size": f"{design.font_size('caption'):g}px",
                        },
                    ),
                    sheet_rule(
                        'QPushButton#FilterChip[active="true"]',
                        {
                            "background": design.colour("accent_primary", mode),
                            "color": design.colour("text_on_accent", mode),
                            "border-color": design.colour("accent_primary", mode),
                            "font-weight": str(design.weight("semibold")),
                        },
                    ),
                    sheet_rule(
                        'QPushButton#FilterChip[tone="danger"]',
                        {
                            "background": design.tint("danger", 0.10, mode),
                            "color": design.colour("danger", mode),
                            "border-color": design.tint("danger", 0.35, mode),
                        },
                    ),
                )
            )
        )

    def _toggled(self, active: bool) -> None:
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)


class FilterChipBar(ThemedWidget):
    """The band itself: search, chips, and the actions that go with them."""

    searchChanged = Signal(str)  # noqa: N815 - Qt signal naming
    chipToggled = Signal(str, bool)  # noqa: N815 - Qt signal naming
    columnsRequested = Signal()  # noqa: N815 - Qt signal naming
    exportRequested = Signal()  # noqa: N815 - Qt signal naming
    collapseRequested = Signal()  # noqa: N815 - Qt signal naming

    def __init__(
        self,
        chips: Sequence[Chip] = (),
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the band with the filters already in force."""
        super().__init__(mode, parent)
        self.setObjectName("FilterChipBar")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search = QLineEdit(self)
        self.search.setObjectName("FilterSearch")
        self.search.setPlaceholderText(label_text("components.filter.search"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(design.metric("table_filter_row_h"))
        self.search_action = self.search.addAction(
            search_icon(self.mode), QLineEdit.ActionPosition.LeadingPosition
        )
        self.columns = self._action("components.filter.columns")
        self.export = self._action("shell.dashboards.export")
        self.collapse = self._action("components.filter.collapse")
        self._chips: list[FilterChip] = []
        self._chips_row = QHBoxLayout()
        self._chips_row.setContentsMargins(0, 0, 0, 0)
        self._chips_row.setSpacing(design.space("1"))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(design.space("2"))
        row.addLayout(self._chips_row)
        row.addStretch(1)
        row.addWidget(self.search, 2)
        row.addWidget(self.columns)
        row.addWidget(self.export)
        row.addWidget(self.collapse)
        self.search.textChanged.connect(self.searchChanged.emit)
        self.columns.clicked.connect(self.columnsRequested.emit)
        self.export.clicked.connect(self.exportRequested.emit)
        self.collapse.clicked.connect(self.collapseRequested.emit)
        self.set_chips(chips)
        self.restyle()

    @property
    def chips(self) -> list[FilterChip]:
        """The chips in the band, in the order they were given."""
        return list(self._chips)

    @property
    def search_text(self) -> str:
        """What the reader typed in the search field."""
        return self.search.text()

    @property
    def active_keys(self) -> list[str]:
        """The keys of the filters that are on."""
        return [chip.key for chip in self._chips if chip.active]

    def chip(self, key: str) -> FilterChip:
        """One chip by its key."""
        for chip in self._chips:
            if chip.key == key:
                return chip
        raise KeyError(f"no chip {key!r}")

    def set_chips(self, chips: Sequence[Chip]) -> None:
        """Replace the chips, keeping the search field as it is."""
        for widget in self._chips:
            self._chips_row.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self._chips.clear()
        for chip in chips:
            widget = FilterChip(chip, self.mode, self)
            widget.toggled.connect(lambda active, key=chip.key: self.chipToggled.emit(key, active))
            self._chips_row.addWidget(widget)
            self._chips.append(widget)

    def set_active(self, key: str, active: bool) -> None:
        """Turn one filter on or off from the code that owns the data."""
        self.chip(key).set_active(active)

    def set_search(self, words: str) -> None:
        """Put words in the search field without a keystroke."""
        self.search.setText(words)

    def set_theme(self, mode: str) -> None:
        """Repaint the band and every chip in another mode."""
        super().set_theme(mode)
        for chip in self._chips:
            chip.set_theme(mode)
        self.restyle()

    def restyle(self) -> None:
        """Rebuild the band's rules from the design's tokens."""
        mode = self.mode
        self.search_action.setIcon(search_icon(mode))
        self.setStyleSheet(
            "\n".join(
                (
                    sheet_rule(
                        "QWidget#FilterChipBar",
                        {"background": design.colour("bg_surface", mode)},
                    ),
                    sheet_rule(
                        "QLineEdit#FilterSearch",
                        {
                            "background": design.colour("bg_surface", mode),
                            "color": design.colour("text_primary", mode),
                            "border": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_default', mode)}",
                            "border-radius": f"{design.radius('input')}px",
                            "padding": f"0 {design.space('1_5')}px",
                            "font-size": f"{design.font_size('caption'):g}px",
                        },
                    ),
                    sheet_rule(
                        "QPushButton#FilterAction",
                        {
                            "background": design.colour("bg_surface", mode),
                            "color": design.colour("text_secondary", mode),
                            "border": f"{design.metric('grid_line_w')}px solid "
                            f"{design.colour('border_default', mode)}",
                            "border-radius": f"{design.radius('button')}px",
                            "padding": f"{design.space('0_5')}px {design.space('2')}px",
                            "font-size": f"{design.font_size('caption'):g}px",
                        },
                    ),
                    sheet_rule(
                        "QPushButton#FilterAction:hover",
                        {
                            "border-color": design.colour("accent_primary", mode),
                            "color": design.colour("accent_primary", mode),
                        },
                    ),
                )
            )
        )

    def _action(self, key: str) -> QPushButton:
        button = QPushButton(label_text(key), self)
        button.setObjectName("FilterAction")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(design.metric("table_filter_row_h"))
        button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        return button
