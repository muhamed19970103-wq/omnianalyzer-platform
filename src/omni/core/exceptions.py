"""Base exception types shared by every layer.

The full error taxonomy (codes, severities, remediation hints) is a Phase 1
deliverable in :mod:`omni.core.errors`; this module only defines the root type
so that lower layers can raise without depending on the taxonomy.
"""

from __future__ import annotations

from typing import Any


class OmniError(Exception):
    """Root of every error raised deliberately by OmniAnalyzer.

    Parameters
    ----------
    message:
        Human readable description. Must be actionable, never a bare code.
    code:
        Stable machine readable identifier, ``OMNI-<AREA>-<NNN>``.
    context:
        Structured facts about the failure (file, row, column, ...). Values must
        be JSON-serialisable so they can be written to the audit trail.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "OMNI-CORE-000",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Store the message, the stable code and the structured context."""
        super().__init__(message)
        self.message = message
        self.code = code
        self.context: dict[str, Any] = dict(context or {})

    def __str__(self) -> str:
        """Render ``[CODE] message (key=value, ...)``."""
        if not self.context:
            return f"[{self.code}] {self.message}"
        rendered = ", ".join(f"{key}={value!r}" for key, value in sorted(self.context.items()))
        return f"[{self.code}] {self.message} ({rendered})"


class OmniValueError(OmniError, ValueError):
    """Raised when a caller supplies a value that violates a contract."""
