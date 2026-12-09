"""The pipeline builder: a real lineage graph drawn as cards and arrows.

The cards are the nodes the engine already records, so what the reader drags
around is the same graph a report cites. Reading starts on the right: sources
sit at the right edge and each step moves left.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, NodeKind
from omni.ui.theme import Theme

__all__ = ["PipelinePanel", "PipelineScene", "PipelineView", "layer_depths"]

CARD_WIDTH = 240.0
CARD_HEIGHT = 122.0
COLUMN_GAP = 56.0
ROW_GAP = 26.0
MARGIN = 26.0
MIN_READABLE_SCALE = 0.7

KIND_LABELS: dict[NodeKind, str] = {
    NodeKind.SOURCE: "مصدر",
    NodeKind.DATASET: "مجموعة بيانات",
    NodeKind.OPERATION: "عملية",
    NodeKind.VALUE: "قيمة",
    NodeKind.RULE: "قاعدة",
    NodeKind.CHART: "رسم",
    NodeKind.REPORT: "تقرير",
    NodeKind.EXPORT: "تصدير",
}


def layer_depths(graph: LineageGraph) -> dict[str, int]:
    """How many steps each node sits from the sources."""
    nodes = {node.node_id for node in graph.nodes()}
    depth = dict.fromkeys(nodes, 0)
    for _ in range(len(nodes)):
        changed = False
        for edge in graph.edges():
            candidate = depth[edge.from_node] + 1
            if candidate > depth[edge.to_node]:
                depth[edge.to_node] = candidate
                changed = True
        if not changed:
            break
    return depth


class CardItem(QGraphicsRectItem):
    """A node card: the box and its three lines, painted together."""

    def __init__(self, node: LineageNode, rect: QRectF, theme: Theme) -> None:
        """Set the card's geometry, colours and drag behaviour."""
        super().__init__(rect)
        self.node = node
        self._theme = theme
        self.setBrush(QBrush(QColor(theme.surface)))
        self.setPen(QPen(QColor(theme.border), 1.4))
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setData(0, node.node_id)

    def paint(self, painter: Any, option: Any, widget: Any = None) -> None:
        """Draw the frame, then the label, the kind and the row count."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        super().paint(painter, option, widget)
        rect = self.rect()
        bold = QFont()
        bold.setBold(True)
        bold.setPointSize(10)
        painter.setFont(bold)
        painter.setPen(QPen(QColor(self._theme.foreground)))
        painter.drawText(
            rect.adjusted(12, 8, -12, -82),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            self.node.label,
        )
        painter.setFont(QFont())
        painter.setPen(QPen(QColor(self._theme.muted)))
        painter.drawText(
            rect.adjusted(12, 36, -12, -52),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            KIND_LABELS.get(self.node.kind, self.node.kind.value),
        )
        rows = self.node.attributes.get("rows", "")
        detail = f"{int(rows):,} صفًا" if rows.isdigit() else self.node.attributes.get("sql", "")
        painter.setPen(QPen(QColor(self._theme.accent)))
        painter.drawText(
            rect.adjusted(12, 62, -12, -12),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            detail,
        )


class PipelineScene(QGraphicsScene):
    """Cards for nodes, arrows for edges, and a click that names a node."""

    node_clicked = Signal(str)

    def __init__(self, graph: LineageGraph, theme: Theme, parent: Any = None) -> None:
        """Draw the graph once, and remember where every card landed."""
        super().__init__(parent)
        self._theme = theme
        self._graph = graph
        self.cards: dict[str, QRectF] = {}
        self._draw()

    def rebuild(self) -> None:
        """Redraw the whole graph after it changed."""
        self.clear()
        self.cards.clear()
        self._draw()

    def _draw(self) -> None:
        """Lay the cards out by depth and connect them."""
        depth = layer_depths(self._graph)
        layers: dict[int, list[LineageNode]] = {}
        for node in self._graph.nodes():
            layers.setdefault(depth[node.node_id], []).append(node)
        deepest = max(layers, default=0)
        for level, nodes in sorted(layers.items()):
            for index, node in enumerate(nodes):
                x = MARGIN + (deepest - level) * (CARD_WIDTH + COLUMN_GAP)
                y = MARGIN + index * (CARD_HEIGHT + ROW_GAP)
                self._add_card(node, QRectF(x, y, CARD_WIDTH, CARD_HEIGHT))
        for edge in self._graph.edges():
            self._add_arrow(edge.from_node, edge.to_node, edge.role.value)
        self.setSceneRect(self.itemsBoundingRect().adjusted(-20, -20, 20, 20))

    def _add_card(self, node: LineageNode, rect: QRectF) -> None:
        """One node as a titled card that paints its own text."""
        card = CardItem(node, rect, self._theme)
        self.addItem(card)
        self.cards[node.node_id] = rect

    def _add_arrow(self, from_node: str, to_node: str, role: str) -> None:
        """An arrow from one card to the next, pointing left."""
        if from_node not in self.cards or to_node not in self.cards:
            return
        start_rect = self.cards[from_node]
        end_rect = self.cards[to_node]
        start = QPointF(start_rect.left(), start_rect.center().y())
        end = QPointF(end_rect.right(), end_rect.center().y())
        path = QPainterPath(start)
        mid = (start.x() + end.x()) / 2.0
        path.cubicTo(QPointF(mid, start.y()), QPointF(mid, end.y()), end)
        arrow = QGraphicsPathItem(path)
        arrow.setPen(QPen(QColor(self._theme.muted), 1.3))
        arrow.setData(0, f"{from_node}->{to_node}:{role}")
        self.addItem(arrow)
        head = QPainterPath(end)
        head.lineTo(end.x() + 9, end.y() - 5)
        head.lineTo(end.x() + 9, end.y() + 5)
        head.closeSubpath()
        tip = QGraphicsPathItem(head)
        tip.setBrush(QBrush(QColor(self._theme.muted)))
        tip.setPen(QPen(QColor(self._theme.muted), 1.0))
        self.addItem(tip)

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """A click on a card selects that node."""
        for item in self.items(event.scenePos()):
            node_id = item.data(0)
            if isinstance(node_id, str) and "->" not in node_id:
                self.node_clicked.emit(node_id)
                break
        super().mousePressEvent(event)


class PipelineView(QGraphicsView):
    """The canvas the cards live on."""

    def __init__(self, scene: PipelineScene, parent: Any = None) -> None:
        """Attach the scene and keep the reading order."""
        super().__init__(scene, parent)
        self.setRenderHint(self.renderHints())
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setBackgroundBrush(QBrush(QColor(scene._theme.background)))
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

    def showEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Fit a small pipeline; keep a wide one at full size and scroll it."""
        super().showEvent(event)
        rect = self.scene().sceneRect()
        viewport = self.viewport().rect()
        scale = min(
            viewport.width() / max(rect.width(), 1.0),
            viewport.height() / max(rect.height(), 1.0),
        )
        if scale >= MIN_READABLE_SCALE:
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        else:
            self.resetTransform()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
            self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())


class PipelinePanel(QWidget):
    """The builder and the panel that explains the selected step."""

    def __init__(self, graph: LineageGraph, theme: Theme, parent: Any = None) -> None:
        """Build the view and the details panel around one graph."""
        super().__init__(parent)
        self._graph = graph
        self._theme = theme
        self.scene = PipelineScene(graph, theme, self)
        self.view = PipelineView(self.scene, self)
        self.headline = QLabel("اختر خطوة من المسار لعرض تعريفها ومصدرها.", self)
        self.headline.setObjectName("headline")
        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(150)
        layout = QVBoxLayout(self)
        layout.addWidget(self.headline)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.details)
        self.current_node_id: str | None = None
        self.status_message = ""
        self.add_step_button = QPushButton("إضافة خطوة", self)
        self.add_step_button.clicked.connect(lambda: self.add_step("خطوة جديدة"))
        layout.addWidget(self.add_step_button)
        self.scene.node_clicked.connect(self.select_node)

    def add_step(self, label: str) -> str:
        """Add one transform step under the selected step and redraw."""
        parent_id = self.current_node_id
        if parent_id is None and self._graph.nodes():
            parent_id = self._graph.nodes()[0].node_id
        node_id = f"ui-step-{self._graph.node_count + 1}"
        node = LineageNode(
            node_id=node_id,
            kind=NodeKind.OPERATION,
            label=label,
            created_at=dt.datetime.now(dt.UTC),
            engine_version="omni-0.1",
        )
        self._graph.add_node(node)
        if parent_id is not None:
            self._graph.add_edge(
                LineageEdge(
                    edge_id=f"{parent_id}->{node_id}",
                    from_node=parent_id,
                    to_node=node_id,
                    role=EdgeRole.INPUT,
                )
            )
        self.scene.rebuild()
        self.select_node(node_id)
        self.status_message = f"أُضيفت خطوة: {label}"
        return node_id

    def path_to(self, node_id: str) -> list[str]:
        """The chain from a source down to this node, source first."""
        chain = [node_id]
        current = node_id
        while True:
            parents = [edge.from_node for edge in self._graph.edges() if edge.to_node == current]
            if not parents:
                break
            current = parents[0]
            chain.append(current)
        return list(reversed(chain))

    def select_node(self, node_id: str) -> None:
        """Fill the panel with one node's definition and its trace."""
        node = self._graph.node(node_id)
        self.current_node_id = node_id
        self.headline.setText(f"{node.label} — {KIND_LABELS.get(node.kind, node.kind.value)}")
        lines = [
            f"المعرّف: {node.node_id}",
            f"النوع: {node.kind.value}",
            f"البصمة: {node.content_hash or '—'}",
            f"المحرك: {node.engine_version}",
        ]
        lines += [f"{key}: {value}" for key, value in sorted(node.attributes.items())]
        labels = [self._graph.node(item).label for item in self.path_to(node_id)]
        lines.append(f"المسار: {' ← '.join(labels)}")
        self.details.setPlainText("\n".join(lines))
