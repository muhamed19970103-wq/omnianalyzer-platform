"""The two status vocabularies the screens show, painted as one pill.

Accounting rows carry سليم / معلم / فرق / مراجع and audit findings carry
خطأ / تحذير / ملاحظة. Both are the design's badge states: a tinted background
at the strength the token file gives, the state's own colour for the word, and
the badge radius. A state nobody defined is refused rather than painted grey.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from omni.ui.components import design
from omni.ui.components.labels import text as label_text
from omni.ui.components.surface import sheet_rule

__all__ = [
    "ACCOUNTING_STATES",
    "AUDIT_STATES",
    "STATES",
    "TONES",
    "StatusBadge",
    "design_state",
    "label_of",
    "tone_of",
]

#: What a trial-balance row can say about itself.
ACCOUNTING_STATES: tuple[str, ...] = ("ok", "tagged", "diff", "review")

#: What an audit finding can be.
AUDIT_STATES: tuple[str, ...] = ("error", "warning", "note")

#: Every state a badge knows.
STATES: tuple[str, ...] = ACCOUNTING_STATES + AUDIT_STATES

#: The design's badge tone behind each state.
TONES: dict[str, str] = {
    "ok": "success",
    "tagged": "warning",
    "diff": "danger",
    "review": "info",
    "error": "danger",
    "warning": "warning",
    "note": "info",
}

#: Which of the design's badge states paints each tone.
_DESIGN_STATE: dict[str, str] = {
    "success": "ok",
    "warning": "warn",
    "danger": "danger",
    "info": "info",
}


def design_state(tone: str) -> str:
    """The design's own badge state behind one of the library's tones."""
    if tone not in _DESIGN_STATE:
        raise ValueError(f"unknown tone {tone!r}; expected one of {', '.join(_DESIGN_STATE)}")
    return _DESIGN_STATE[tone]


def _check(state: str) -> str:
    if state not in STATES:
        raise ValueError(f"unknown state {state!r}; expected one of {', '.join(STATES)}")
    return state


def tone_of(state: str) -> str:
    """The tone a state is painted with."""
    return TONES[_check(state)]


def label_of(state: str) -> str:
    """The word a state shows, from the catalog."""
    return label_text(f"components.status.{_check(state)}")


class StatusBadge(QLabel):
    """A short state word in a pill, coloured by the design's badge tokens."""

    def __init__(
        self,
        state: str,
        mode: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Paint one state; an unknown state is refused."""
        super().__init__(parent)
        self._state = _check(state)
        self._mode = design.check_mode(mode)
        self.setObjectName("StatusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setText(label_of(self._state))
        self.setAccessibleName(self.text())
        self.restyle()

    @property
    def state(self) -> str:
        """Which state this badge shows."""
        return self._state

    @property
    def tone(self) -> str:
        """Which tone that state is painted with."""
        return tone_of(self._state)

    @property
    def mode(self) -> str:
        """Which of the design's two modes this badge is painted in."""
        return self._mode

    def set_state(self, state: str) -> None:
        """Show another state, with its word and its colour."""
        self._state = _check(state)
        self.setText(label_of(self._state))
        self.setAccessibleName(self.text())
        self.restyle()

    def set_theme(self, mode: str) -> None:
        """Repaint the pill in another mode."""
        self._mode = design.check_mode(mode)
        self.restyle()

    def restyle(self) -> None:
        """Rebuild the pill from the design's badge tokens."""
        badge = design_state(self.tone)
        padding = f"{design.space('0_5')}px {design.space('1_5')}px"
        self.setStyleSheet(
            sheet_rule(
                "QLabel#StatusBadge",
                {
                    "background": design.state_fill("badge_status", badge, self._mode),
                    "color": design.state_ink("badge_status", badge, self._mode),
                    "border-radius": f"{design.radius('badge')}px",
                    "padding": padding,
                    "font-size": f"{design.font_size('caption'):g}px",
                    "font-weight": str(design.weight("semibold")),
                },
            )
        )
