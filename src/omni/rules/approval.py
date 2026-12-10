"""Whether a rule has been signed off, and the words a screen shows when it has not.

A rule that no qualified professional has reviewed still produces a number, and
that number is not an approved one. The state is worked out once, here, from the
reviewer name, and it travels on the rule outcome and on the pack summary, so a
report, a screen and an export print the same word instead of each deciding for
itself whether to mention it.

``reviewed_by`` is null by default and stays null until a named person signs. A
name made of spaces is not a signature: it is treated as absence, and the rule
schema refuses it outright.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:  # pragma: no cover - typing only, no runtime dependency
    from omni.rules.models import Rule, RulePack

__all__ = [
    "APPROVAL_LANGS",
    "NOT_APPROVED_AR",
    "NOT_APPROVED_EN",
    "ApprovalState",
    "approval_flag",
    "approval_of",
    "resolved_reviewer",
    "resolved_version",
]

#: The words a result carries when the rule behind it has no reviewer.
NOT_APPROVED_AR: Final[str] = "غير معتمد — القاعدة لم تُراجع"
NOT_APPROVED_EN: Final[str] = "not approved — rule not reviewed"

#: The two languages the product writes in. A third one is refused, not guessed.
APPROVAL_LANGS: Final[frozenset[str]] = frozenset({"ar", "en"})


class ApprovalState(StrEnum):
    """Whether the rule behind a result carries a named reviewer."""

    REVIEWED = "reviewed"
    UNREVIEWED = "unreviewed"


def approval_of(reviewed_by: str | None) -> ApprovalState:
    """The state for a reviewer name, or for its absence.

    A name that is empty or only spaces counts as absence: the field was filled
    in, the rule was not signed.
    """
    if reviewed_by is None or not reviewed_by.strip():
        return ApprovalState.UNREVIEWED
    return ApprovalState.REVIEWED


def approval_flag(state: ApprovalState, *, lang: str = "ar") -> str:
    """The words a screen or a report prints, or ``""`` when the rule is approved.

    Raises:
        ValueError: ``lang`` is neither ``ar`` nor ``en``.
    """
    if lang not in APPROVAL_LANGS:
        raise ValueError(f"lang must be one of {sorted(APPROVAL_LANGS)}, not {lang!r}")
    if state is ApprovalState.REVIEWED:
        return ""
    return NOT_APPROVED_AR if lang == "ar" else NOT_APPROVED_EN


def resolved_reviewer(rule: Rule, pack: RulePack) -> str | None:
    """The reviewer that covers ``rule``: its own, else the pack's.

    A pack signed off as a whole signs off the rules it shipped with, so a rule
    that names nobody inherits the pack's reviewer. A rule that names its own
    reviewer keeps it, because a narrower signature is the more specific fact.
    """
    return rule.reviewed_by if rule.reviewed_by is not None else pack.reviewed_by


def resolved_version(rule: Rule, pack: RulePack) -> str:
    """The version that covers ``rule``: its own, else the pack's version."""
    return rule.version if rule.version is not None else pack.version
