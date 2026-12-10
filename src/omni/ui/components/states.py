"""Empty states that teach, and skeletons that say work is coming."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button
from omni.ui.widgets.icons import Icon

#: ضلع مربع الأيقونة في الحالة الفاضية، من MERGE-SPEC (بند A4).
ICON_BOX: int = 44


class EmptyState(TokenWidget):
    """A title, a hint that says what to do next, and one action."""

    def __init__(  # noqa: PLR0917 - one state widget, built from its parts in order
        self,
        title: str,
        hint: str,
        action_text: str = "",
        theme_name: str = "light",
        parent: QWidget | None = None,
        glyph: str = "",
        hints: Sequence[tuple[str, str]] = (),
    ) -> None:
        """Build the title, the hint and the optional action.

        ``glyph`` puts the design's dashed icon square above the title, and
        ``hints`` adds the keyboard shortcuts as chips under it: the empty state
        is supposed to teach the next step, and a shortcut nobody sees is a
        shortcut nobody uses.
        """
        super().__init__(theme_name, parent)
        self.setObjectName("emptyState")
        self.icon_box = QFrame(self)
        self.icon_box.setObjectName("emptyIconBox")
        self.icon_box.setFixedSize(ICON_BOX, ICON_BOX)
        box = QVBoxLayout(self.icon_box)
        box.setContentsMargins(0, 0, 0, 0)
        self.icon = Icon(glyph or "table", "text_faint", ICON_BOX // 2, self.icon_box)
        box.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignCenter)
        self.icon_box.setVisible(bool(glyph))
        self.title = QLabel(title, self)
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint = QLabel(hint, self)
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.action = Button(action_text, kind="primary", parent=self) if action_text else None
        self.hint_chips: list[tuple[QLabel, QLabel]] = []
        chips = QWidget(self)
        chips_row = QHBoxLayout(chips)
        chips_row.setContentsMargins(0, 0, 0, 0)
        chips_row.setSpacing(self.tokens.space["sm"])
        chips_row.addStretch(1)
        for keys, label in hints:
            chip = QLabel(keys, chips)
            chip.setObjectName("keyHint")
            chip.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            note = QLabel(label, chips)
            note.setObjectName("muted")
            chips_row.addWidget(chip)
            chips_row.addWidget(note)
            chips_row.addSpacing(self.tokens.space["md"])
            self.hint_chips.append((chip, note))
        chips_row.addStretch(1)
        chips.setVisible(bool(self.hint_chips))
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
        for part in (self.icon_box, self.title, self.hint, chips):
            part.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addStretch(1)
        layout.addWidget(self.icon_box, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        if self.action is not None:
            layout.addWidget(self.action, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(chips)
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
