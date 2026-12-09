"""A titled surface that groups related content."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from omni.ui.components.base import TokenFrame


class Card(TokenFrame):
    """A frame with an optional title and a body layout to fill."""

    def __init__(
        self,
        title: str = "",
        theme_name: str = "light",
        parent: QWidget | None = None,
        stretch: bool = True,
    ) -> None:
        """Build an empty card with an optional title.

        `stretch` keeps the trailing spacer that pins the body to the top; a card
        whose body is a table that should fill the height passes False.
        """
        super().__init__(theme_name, parent)
        self.setObjectName("Card")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.heading = QLabel(title, self)
        self.heading.setObjectName("CardTitle")
        self.heading.setVisible(bool(title))
        self.body = QVBoxLayout()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
        )
        layout.setSpacing(self.tokens.space["sm"])
        layout.addWidget(self.heading)
        # جسم الكارت بياخد المساحة الزيادة لما الكارت نفسه مخصّص إنه يتمدد؛
        # من غير كده الجدول جواه بيقعد على ارتفاع محتواه ويسيب فراغ تحته.
        layout.addLayout(self.body, 0 if stretch else 1)
        if stretch:
            layout.addStretch(1)

    def add(self, widget: QWidget) -> QWidget:
        """Put one widget in the card body and hand it back."""
        self.body.addWidget(widget)
        return widget
