"""The indicator strip: five cards of computed numbers above every screen.

A card carries a small title, the number itself, a delta line with its arrow and
its colour, and room for a thumbnail line. Nothing on it is typed in: the card
takes whatever the engine computed, and a measure nobody computed shows a dash
rather than a zero, because a zero is a value and a dash is the absence of one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from omni.branding.money import is_money
from omni.ui.components import design
from omni.ui.components.numbers import DASH, format_amount, format_number, format_percent
from omni.ui.components.surface import ThemedFrame, ThemedWidget, sheet_rule

#: A line needs two points; one value is not a shape.
_LEAST_POINTS: Final[int] = 2

__all__ = ["Kpi", "KpiCard", "KpiStrip", "Sparkline"]

#: The arrow a delta line shows, by direction.
ARROWS: Final[dict[str, str]] = {"up": "\u25b2", "down": "\u25bc", "flat": DASH}

#: Which design colour a tone is drawn with.
TONE_ROLE: Final[dict[str, str]] = {
    "success": "success",
    "danger": "danger",
    "warning": "warning",
    "neutral": "text_faint",
    "accent": "accent_primary",
}

#: How strong the wash under a thumbnail line is.
_THUMBNAIL_WASH: Final[float] = 0.14


def direction_of(delta: float | None) -> str:
    """Which way a delta points."""
    if delta is None or delta == 0:
        return "flat"
    return "up" if delta > 0 else "down"


def tone_for(delta: float | None, tone: str | None = None) -> str:
    """The tone a delta line is painted with: its own, or its direction's."""
    if tone is not None:
        if tone not in TONE_ROLE:
            raise ValueError(f"unknown tone {tone!r}; expected one of {', '.join(TONE_ROLE)}")
        return tone
    direction = direction_of(delta)
    if direction == "flat":
        return "neutral"
    return "success" if direction == "up" else "danger"


@dataclass(frozen=True)
class Kpi:
    """One computed measure for the strip.

    ``value`` is what the engine computed; ``None`` means it was not computed,
    and the card then shows a dash. ``delta`` is a percentage, and ``tone``
    overrides the colour the sign would pick, for a measure that is going the
    right way but still needs a person.
    """

    title: str
    value: str | int | float | Decimal | None = None
    delta: float | None = None
    series: tuple[float, ...] = ()
    tone: str | None = None


class Sparkline(QWidget):
    """The thumbnail line in a card: a shape, drawn from the mode's tokens."""

    def __init__(
        self,
        series: Sequence[float] = (),
        tone: str = "success",
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Draw one series in one tone."""
        super().__init__(parent)
        self._mode = design.check_mode(mode)
        self._tone = tone
        self._series: tuple[float, ...] = tuple(series)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(design.metric("row_two_line_h"))

    @property
    def series(self) -> tuple[float, ...]:
        """The values the line is drawn through."""
        return self._series

    @property
    def tone(self) -> str:
        """Which colour the line is drawn in."""
        return self._tone

    @property
    def mode(self) -> str:
        """Which of the design's two modes this line is painted in."""
        return self._mode

    def set_series(self, series: Sequence[float]) -> None:
        """Draw another series."""
        self._series = tuple(float(value) for value in series)
        self.update()

    def set_tone(self, tone: str) -> None:
        """Draw the line in another tone."""
        if tone not in TONE_ROLE:
            raise ValueError(f"unknown tone {tone!r}; expected one of {', '.join(TONE_ROLE)}")
        self._tone = tone
        self.update()

    def set_theme(self, mode: str) -> None:
        """Repaint the line in another mode."""
        self._mode = design.check_mode(mode)
        self.update()

    def points(self) -> list[QPointF]:
        """Where the series lands inside this widget, low value at the bottom."""
        count = len(self._series)
        if count < _LEAST_POINTS:
            return []
        lowest = min(self._series)
        highest = max(self._series)
        span = highest - lowest or 1.0
        width = float(self.width())
        height = float(self.height())
        step = width / (count - 1)
        return [
            QPointF(index * step, height - (value - lowest) / span * height)
            for index, value in enumerate(self._series)
        ]

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - the name Qt calls
        """Draw the line, and a soft wash under it."""
        del event
        points = self.points()
        if not points:
            return
        role = TONE_ROLE[self._tone]
        line = QColor(design.colour(role, self._mode))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        wash = QPainterPath(path)
        wash.lineTo(QPointF(points[-1].x(), float(self.height())))
        wash.lineTo(QPointF(points[0].x(), float(self.height())))
        wash.closeSubpath()
        gradient = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        top = QColor(design.colour(role, self._mode))
        top.setAlphaF(_THUMBNAIL_WASH)
        clear = QColor(top)
        clear.setAlphaF(0.0)
        gradient.setColorAt(0.0, top)
        gradient.setColorAt(1.0, clear)
        painter.fillPath(wash, gradient)
        pen = QPen(line)
        pen.setWidthF(max(1.0, float(design.metric("grid_line_w"))))
        painter.setPen(pen)
        painter.drawPath(path)
        painter.end()


class KpiCard(ThemedFrame):
    """One measure: a small title, the number, a delta line, and a thumbnail."""

    def __init__(  # noqa: PLR0917 - the card's fields in the design's order
        self,
        title: str,
        value: str | int | float | Decimal | None = None,
        delta: float | None = None,
        series: Sequence[float] = (),
        tone: str | None = None,
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the card with whatever was computed for it."""
        super().__init__(mode, parent)
        self.setObjectName("KpiCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFixedHeight(design.metric("kpi_card_h"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.title = QLabel(title, self)
        self.title.setObjectName("KpiTitle")
        self.value = QLabel(self)
        self.value.setObjectName("KpiValue")
        self.delta = QLabel(self)
        self.delta.setObjectName("KpiDelta")
        self.spark = Sparkline(series, tone_for(delta, tone), mode, self)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        for label in (self.title, self.value, self.delta):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            column.addWidget(label)
        row = QHBoxLayout(self)
        vertical, horizontal = design.content_pad()
        row.setContentsMargins(horizontal, vertical, horizontal, vertical)
        row.setSpacing(design.space("2_5"))
        row.addLayout(column, 5)
        row.addWidget(self.spark, 3)
        self.set_value(value, delta, tone)
        self.restyle()

    @property
    def value_text(self) -> str:
        """The number as the card shows it."""
        return self.value.text()

    @property
    def delta_text(self) -> str:
        """The delta line as the card shows it."""
        return self.delta.text()

    @property
    def direction(self) -> str:
        """Which way the delta line points."""
        return str(self.delta.property("direction"))

    @property
    def tone(self) -> str:
        """Which tone the delta line is painted with."""
        return str(self.delta.property("tone"))

    @property
    def is_empty(self) -> bool:
        """True when no value was computed, so the card shows a dash."""
        return self.value.property("empty") is True

    def set_value(
        self,
        value: str | int | float | Decimal | None,
        delta: float | None = None,
        tone: str | None = None,
    ) -> None:
        """Show another computed value and its delta."""
        empty = value is None
        self.value.setText(self._shown(value))
        self.value.setProperty("empty", empty)
        self.value.setAccessibleName(self.value.text())
        direction = direction_of(delta)
        self.delta.setText(
            DASH if delta is None else f"{ARROWS[direction]} {format_percent(delta)}"
        )
        self.delta.setProperty("direction", direction)
        self.delta.setProperty("tone", tone_for(delta, tone))
        self.delta.setProperty("empty", delta is None)
        self.spark.set_tone(tone_for(delta, tone))
        for widget in (self.value, self.delta):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.restyle()

    def _shown(self, value: str | int | float | Decimal | None) -> str:
        """The words a value turns into, a dash for a value nobody computed."""
        if value is None:
            return DASH
        if isinstance(value, str):
            return value
        # البطاقة ممكن تعرض مبلغ: القاعدة واحدة في البرنامج، الوحدة أو
        # اسم العمود هو اللي بيقول فلوس ولا لأ، مش شكل الرقم. مبلغ في
        # بطاقة بيتكتب بخانتين، ورقم عادي بيتكتب بخاناته هو بس.
        if is_money("", self.title.text()):
            return format_amount(value)
        return format_number(value)

    def set_series(self, series: Sequence[float]) -> None:
        """Draw another thumbnail line."""
        self.spark.set_series(series)

    def set_theme(self, mode: str) -> None:
        """Repaint the card and its line in another mode."""
        super().set_theme(mode)
        self.spark.set_theme(mode)

    def restyle(self) -> None:
        """Rebuild the card's rules from the design's tokens."""
        mode = self.mode
        rules = [
            sheet_rule(
                "QFrame#KpiCard",
                {
                    "background": design.colour("bg_surface", mode),
                    "border": f"{design.metric('grid_line_w')}px solid "
                    f"{design.colour('border_subtle', mode)}",
                    "border-radius": f"{design.radius('card')}px",
                },
            ),
            sheet_rule(
                "QLabel#KpiTitle",
                {
                    "color": design.colour("text_secondary", mode),
                    "font-size": f"{design.font_size('caption'):g}px",
                    "font-weight": str(design.weight("regular")),
                    "background": "transparent",
                },
            ),
            sheet_rule(
                "QLabel#KpiValue",
                {
                    "color": design.colour("text_primary", mode),
                    "font-size": f"{design.font_size('kpi'):g}px",
                    "font-weight": str(design.weight("bold")),
                    "background": "transparent",
                },
            ),
            sheet_rule(
                "QLabel#KpiDelta",
                {
                    "font-size": f"{design.font_size('xs'):g}px",
                    "font-weight": str(design.weight("semibold")),
                    "color": design.colour("text_faint", mode),
                    "background": "transparent",
                },
            ),
        ]
        for tone, role in TONE_ROLE.items():
            rules.append(
                sheet_rule(
                    f'QLabel#KpiDelta[tone="{tone}"]',
                    {"color": design.colour(role, mode)},
                )
            )
        self.setStyleSheet("\n".join(rules))


#: عدد خانات كارت المؤشر في الصف حسب الكتالوج (الحد الأقصى المسموح).
_STRIP_SLOTS = 5


class KpiStrip(ThemedWidget):
    """The band of indicator cards that sits above every screen."""

    def __init__(
        self,
        cards: Sequence[Kpi] = (),
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build one card per measure, in the order given."""
        super().__init__(mode, parent)
        self.setObjectName("KpiStrip")
        self.setFixedHeight(design.metric("kpi_strip_h"))
        self._cards: list[KpiCard] = []
        self._layout = QHBoxLayout(self)
        vertical, horizontal = design.content_pad()
        self._layout.setContentsMargins(horizontal, vertical, horizontal, vertical)
        self._layout.setSpacing(design.metric("kpi_card_gap"))
        self.set_cards(cards)

    @property
    def cards(self) -> list[KpiCard]:
        """The cards in the strip, right to left as the design reads."""
        return list(self._cards)

    def card(self, index: int) -> KpiCard:
        """One card by position."""
        return self._cards[index]

    def set_cards(self, cards: Sequence[Kpi]) -> None:
        """Replace every card in the strip."""
        for widget in self._cards:
            self._layout.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self._cards.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item is not None and item.spacerItem() is not None:
                del item
        # عرض الكارت في الكتالوج = (مساحة المحتوى − 40) ÷ 5، فالكارت مايتمدّدش
        # لما يبقى لوحده: خمس خانات في الصف، والخانات الفاضية بتفضل خلفية الشريط
        # مش كارت عريض فاضي.
        for _ in range(max(0, _STRIP_SLOTS - len(cards))):
            self._layout.addStretch(1)
        for measure in cards:
            widget = KpiCard(
                measure.title,
                measure.value,
                measure.delta,
                measure.series,
                measure.tone,
                self.mode,
                self,
            )
            self._layout.addWidget(widget, 1)
            self._cards.append(widget)

    def set_theme(self, mode: str) -> None:
        """Repaint every card in another mode."""
        super().set_theme(mode)
        for widget in self._cards:
            widget.set_theme(mode)
