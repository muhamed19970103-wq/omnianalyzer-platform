"""Whether the assistant is on, and what happens when it is not.

The assistant is off unless a person turns it on. That is not a formality: the
module reads sentences and proposes operations on the user's data, so a build
that quietly plans steps on a machine where nobody asked for it is a surprise,
and surprises in a tool an auditor relies on are defects. ``enabled`` therefore
defaults to ``False`` and every entry point asks :func:`require_enabled` first.
"""

from __future__ import annotations

from dataclasses import dataclass

from omni.core.exceptions import OmniError

__all__ = ["AssistantDisabledError", "AssistantSettings", "require_enabled"]


class AssistantDisabledError(OmniError):
    """Raised when the assistant is asked to plan while it is switched off."""

    def __init__(self) -> None:
        """Say what to do about it, in Arabic, with the error code."""
        super().__init__(
            "المساعد المحلي متوقف. شغّله من الإعدادات (AssistantSettings(enabled=True)) "
            "قبل ما تطلب منه تحويل أمر إلى خطوات.",
            code="OMNI-ASSIST-001",
            context={"enabled": False},
        )


@dataclass(frozen=True, slots=True)
class AssistantSettings:
    """The assistant's switch, and nothing else it does not need yet."""

    enabled: bool = False


def require_enabled(settings: AssistantSettings | None) -> AssistantSettings:
    """Return the settings, or refuse when the assistant is off.

    ``None`` means the caller passed nothing, which is treated as the default:
    switched off. Defaulting to "on because nobody said otherwise" is exactly
    the behaviour this module exists to prevent.
    """
    resolved = settings or AssistantSettings()
    if not resolved.enabled:
        raise AssistantDisabledError()
    return resolved
