"""Line icons drawn from the tokens, because the bundled font has no symbol set.

The design draws a handful of thin outline marks: a house, a table, a database,
an upload arrow, a shield, a receipt, a chart, a lock, a check, a clock, a
download arrow, a pencil, an eye, a file, a plus and a refresh arrow. Cairo has
none of them, so each is drawn here with ``QPainter`` from the mode's own token
colour instead of being a character that would come out as an empty box.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from omni.ui import b_theme

__all__ = ["ICON_NAMES", "Icon"]

#: Every mark this module can draw.
ICON_NAMES: tuple[str, ...] = (
    "home",
    "table",
    "database",
    "upload",
    "download",
    "shield",
    "receipt",
    "chart",
    "lock",
    "check",
    "clock",
    "pencil",
    "eye",
    "file",
    "plus",
    "refresh",
    "shield-check",
    "dot",
)

#: The stroke width of every mark, in pixels before the size scale.
_STROKE = 1.4


class Icon(QWidget):
    """One outline mark, painted in a token colour at any square size."""

    def __init__(
        self,
        name: str,
        role: str = "text_secondary",
        size: int = 16,
        parent: QWidget | None = None,
    ) -> None:
        """Draw ``name`` in the token ``role`` colour, at ``size`` pixels square."""
        super().__init__(parent)
        self.name = name if name in ICON_NAMES else "dot"
        self.role = role
        self._mode = "light"
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_theme(self, mode: str) -> None:
        """Repaint the mark in another mode's colour."""
        self._mode = mode
        self.update()

    def set_role(self, role: str) -> str:
        """Point the mark at another token colour and hand the role back."""
        self.role = role
        self.update()
        return role

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        """Draw the mark inside the widget's square."""
        del event
        colours = b_theme.tokens()["color"][self._mode]
        colour = QColor(str(colours.get(self.role, colours["text_secondary"])))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(colour)
        pen.setWidthF(_STROKE)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        side = min(self.width(), self.height())
        painter.translate((self.width() - side) / 2, (self.height() - side) / 2)
        painter.scale(side / 16.0, side / 16.0)
        _draw(painter, self.name, colour)
        painter.end()


def _draw(painter: QPainter, name: str, colour: QColor) -> None:  # noqa: PLR0912, PLR0915 - one branch per glyph
    """Dispatch one mark, all of them drawn on a 16 by 16 grid."""
    if name == "home":
        painter.drawPolyline([QPointF(2, 7), QPointF(8, 2), QPointF(14, 7)])
        painter.drawPolyline([QPointF(4, 6.5), QPointF(4, 14), QPointF(12, 14), QPointF(12, 6.5)])
    elif name == "table":
        painter.drawRect(QRectF(2, 3, 12, 10))
        painter.drawLine(QPointF(2, 6.5), QPointF(14, 6.5))
        painter.drawLine(QPointF(6.5, 6.5), QPointF(6.5, 13))
    elif name == "database":
        painter.drawEllipse(QRectF(3, 2, 10, 3.4))
        painter.drawLine(QPointF(3, 3.6), QPointF(3, 12.4))
        painter.drawLine(QPointF(13, 3.6), QPointF(13, 12.4))
        painter.drawArc(QRectF(3, 10.6, 10, 3.4), 180 * 16, 180 * 16)
        painter.drawArc(QRectF(3, 6.6, 10, 3.4), 180 * 16, 180 * 16)
    elif name == "upload":
        painter.drawLine(QPointF(8, 12), QPointF(8, 3))
        painter.drawPolyline([QPointF(4.5, 6.5), QPointF(8, 3), QPointF(11.5, 6.5)])
        painter.drawPolyline([QPointF(3, 11), QPointF(3, 13.5), QPointF(13, 13.5), QPointF(13, 11)])
    elif name == "download":
        painter.drawLine(QPointF(8, 3), QPointF(8, 11))
        painter.drawPolyline([QPointF(4.5, 7.5), QPointF(8, 11), QPointF(11.5, 7.5)])
        painter.drawPolyline([QPointF(3, 11), QPointF(3, 13.5), QPointF(13, 13.5), QPointF(13, 11)])
    elif name in {"shield", "shield-check"}:
        painter.drawPolygon(
            [
                QPointF(8, 2),
                QPointF(13, 4),
                QPointF(13, 8),
                QPointF(8, 14),
                QPointF(3, 8),
                QPointF(3, 4),
            ]
        )
        if name == "shield-check":
            painter.drawPolyline([QPointF(5.6, 8), QPointF(7.3, 9.8), QPointF(10.6, 6.2)])
    elif name == "receipt":
        painter.drawPolyline(
            [
                QPointF(4, 2),
                QPointF(12, 2),
                QPointF(12, 14),
                QPointF(10, 12.5),
                QPointF(8, 14),
                QPointF(6, 12.5),
                QPointF(4, 14),
                QPointF(4, 2),
            ]
        )
        painter.drawLine(QPointF(6, 6), QPointF(10, 6))
        painter.drawLine(QPointF(6, 9), QPointF(10, 9))
    elif name == "chart":
        painter.drawLine(QPointF(2.5, 13.5), QPointF(13.5, 13.5))
        painter.drawLine(QPointF(5, 13), QPointF(5, 9))
        painter.drawLine(QPointF(8, 13), QPointF(8, 5.5))
        painter.drawLine(QPointF(11, 13), QPointF(11, 7.5))
    elif name == "lock":
        painter.drawRoundedRect(QRectF(4, 7, 8, 6.5), 1.4, 1.4)
        painter.drawArc(QRectF(5.5, 3, 5, 6), 0, 180 * 16)
    elif name == "check":
        painter.drawPolyline([QPointF(3, 8.5), QPointF(6.5, 12), QPointF(13, 4.5)])
    elif name == "clock":
        painter.drawEllipse(QRectF(2.5, 2.5, 11, 11))
        painter.drawPolyline([QPointF(8, 5), QPointF(8, 8.4), QPointF(10.5, 9.6)])
    elif name == "pencil":
        painter.drawPolyline(
            [
                QPointF(3, 13),
                QPointF(4, 9.6),
                QPointF(10.6, 3),
                QPointF(13, 5.4),
                QPointF(6.4, 12),
                QPointF(3, 13),
            ]
        )
    elif name == "eye":
        painter.drawArc(QRectF(2, 5, 12, 7), 0, 180 * 16)
        painter.drawArc(QRectF(2, 4, 12, 7), 180 * 16, 180 * 16)
        painter.drawEllipse(QRectF(6.6, 6.6, 2.8, 2.8))
    elif name == "file":
        painter.drawPolyline(
            [
                QPointF(4, 2.5),
                QPointF(9.5, 2.5),
                QPointF(12, 5),
                QPointF(12, 13.5),
                QPointF(4, 13.5),
                QPointF(4, 2.5),
            ]
        )
        painter.drawLine(QPointF(9.5, 2.5), QPointF(9.5, 5))
    elif name == "plus":
        painter.drawLine(QPointF(8, 3.5), QPointF(8, 12.5))
        painter.drawLine(QPointF(3.5, 8), QPointF(12.5, 8))
    elif name == "refresh":
        painter.drawArc(QRectF(3, 3, 10, 10), 40 * 16, 260 * 16)
        painter.drawPolyline([QPointF(11.4, 2.4), QPointF(12.4, 5.4), QPointF(9.4, 5.6)])
    else:
        painter.setBrush(colour)
        painter.drawEllipse(QRectF(6.5, 6.5, 3, 3))
