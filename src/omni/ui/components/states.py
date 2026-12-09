"""Empty states that teach, and skeletons that say work is coming."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button


class EmptyState(TokenWidget):
    """A title, a hint that says what to do next, and one action."""

    def __init__(
        self,
        title: str,
        hint: str,
        action_text: str = "",
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the title, the hint and the optional action."""
        super().__init__(theme_name, parent)
        self.setObjectName("emptyState")
        self.title = QLabel(title, self)
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint = QLabel(hint, self)
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.action = Button(action_text, kind="primary", parent=self) if action_text else None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["lg"],
            self.tokens.space["lg"],
            self.tokens.space["lg"],
            self.tokens.space["lg"],
        )
        layout.setSpacing(self.tokens.space["sm"])
        # One block, centred in whatever room the page gives it: the three parts
        # used to be spread across a tall row, so the title, the hint and the
        # button read as three unrelated things floating in white space.
        for part in (self.title, self.hint):
            part.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addStretch(1)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        if self.action is not None:
            layout.addWidget(self.action, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)


_SHORT_EVERY = 3


class Skeleton(TokenWidget):
    """Grey bars standing in for a list that is still loading."""

    def __init__(
        self,
        rows: int = 3,
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build one bar per row, the last of each three shorter."""
        super().__init__(theme_name, parent)
        self.setObjectName("skeleton")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.tokens.space["sm"])
        self.bars: list[QFrame] = []
        for index in range(max(1, rows)):
            bar = QFrame(self)
            bar.setObjectName("skeletonBar")
            bar.setFixedHeight(self.tokens.size["row"] // 2)
            if index % _SHORT_EVERY == _SHORT_EVERY - 1:
                bar.setFixedWidth(self.tokens.size["row"] * 6)
            layout.addWidget(bar)
            self.bars.append(bar)
