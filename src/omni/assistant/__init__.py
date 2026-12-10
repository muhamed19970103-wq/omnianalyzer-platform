"""The optional local assistant: a command becomes steps, and a person approves them.

Off unless switched on, fully offline, and with no path from here to an executed
operation. ``plan`` is the whole surface: it reads one Arabic or English sentence
and returns a :class:`CommandPlan` whose steps are the same ``(name, params)``
pairs the operation log stores, so the review a person gives is a review of what
would run. Nothing in this package opens a socket, reads a file or calls the
pipeline engine; the tests that come with it hold that line.
"""

from __future__ import annotations

from omni.assistant.commands import (
    CommandNotUnderstoodError,
    CommandPlan,
    Intent,
    PlannedStep,
    plan,
    supported_commands,
)
from omni.assistant.settings import AssistantDisabledError, AssistantSettings, require_enabled

__all__ = [
    "AssistantDisabledError",
    "AssistantSettings",
    "CommandNotUnderstoodError",
    "CommandPlan",
    "Intent",
    "PlannedStep",
    "plan",
    "require_enabled",
    "supported_commands",
]
