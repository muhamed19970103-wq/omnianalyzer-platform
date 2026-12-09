"""Trial and licence state, read from one signed file on this machine.

The product is sold offline: a customer receives a licence file, and the
application reads it without a network call. The signature here is a local
HMAC that catches a hand-edited file, and it is deliberately not presented as
protection - anyone who reads this source can mint a licence. What it buys is an
honest answer to "where does this installation stand": trial with N days left,
active until a date, expired, or a file that does not add up.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

__all__ = [
    "TRIAL_DAYS",
    "Licence",
    "LicenceState",
    "read_licence",
    "write_licence",
    "write_trial",
]

#: How long a new installation may be used before a licence is needed.
TRIAL_DAYS = 30

#: Bumped when the file's shape changes, so an old file is refused by name
#: instead of being read as if it meant something.
LICENCE_VERSION = 1

#: A local placeholder, not a secret. See the module docstring.
_SIGNING_KEY = b"omnianalyzer-local-licence-v1"


class LicenceState(StrEnum):
    """Where this installation stands."""

    TRIAL = "trial"
    ACTIVE = "active"
    EXPIRED = "expired"
    INVALID = "invalid"
    MISSING = "missing"


@dataclass(frozen=True)
class Licence:
    """What the application is allowed to say about itself right now."""

    state: LicenceState
    days_left: int | None
    holder: str
    serial: str
    message_ar: str

    @property
    def usable(self) -> bool:
        """Whether the application may run in full."""
        return self.state in {LicenceState.TRIAL, LicenceState.ACTIVE}


def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _signature(payload: dict[str, Any]) -> str:
    return hmac.new(_SIGNING_KEY, _canonical(payload), hashlib.sha256).hexdigest()


def _write(path: Path, payload: dict[str, Any]) -> None:
    signed = dict(payload, version=LICENCE_VERSION)
    body = dict(signed, signature=_signature(signed))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_trial(path: Path, *, started: date) -> None:
    """Record the day the trial began. Writing it twice keeps the first day."""
    if path.exists():
        return
    _write(path, {"kind": "trial", "started": started.isoformat()})


def write_licence(path: Path, *, holder: str, serial: str, expires: date) -> None:
    """Write the licence a customer would have received."""
    _write(
        path,
        {"kind": "licence", "holder": holder, "serial": serial, "expires": expires.isoformat()},
    )


def _missing() -> Licence:
    return Licence(
        state=LicenceState.MISSING,
        days_left=None,
        holder="",
        serial="",
        message_ar="لا يوجد ملف ترخيص على هذا الجهاز؛ شغّل النسخة التجريبية أو أضف ترخيصك.",
    )


def _invalid(reason: str) -> Licence:
    return Licence(
        state=LicenceState.INVALID,
        days_left=None,
        holder="",
        serial="",
        message_ar=f"ملف الترخيص غير صالح ({reason})؛ تواصل معنا لاستلام نسخة سليمة.",
    )


def _load(path: Path) -> dict[str, Any] | Licence:
    """The signed body of the file, or the reason it cannot be trusted."""
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _invalid("الملف غير قابل للقراءة")
    if not isinstance(body, dict):
        return _invalid("بنية غير معروفة")
    if body.get("version") != LICENCE_VERSION:
        return _invalid("نسخة قديمة")
    signature = body.pop("signature", None)
    if not isinstance(signature, str) or not hmac.compare_digest(signature, _signature(body)):
        return _invalid("التوقيع لا يطابق المحتوى")
    return body


def _from_trial(body: dict[str, Any], today: date) -> Licence:
    try:
        started = date.fromisoformat(str(body["started"]))
    except (KeyError, ValueError):
        return _invalid("تاريخ بداية غير مقروء")
    # A clock moved backwards must not hand out a fresh trial.
    left = TRIAL_DAYS - max((today - started).days, 0)
    if left <= 0:
        return Licence(
            state=LicenceState.EXPIRED,
            days_left=0,
            holder="",
            serial="",
            message_ar=f"انتهت النسخة التجريبية ({TRIAL_DAYS} يومًا)؛ أضف ترخيصك لمتابعة العمل.",
        )
    return Licence(
        state=LicenceState.TRIAL,
        days_left=left,
        holder="",
        serial="",
        message_ar=f"نسخة تجريبية: باقٍ {left} يومًا من {TRIAL_DAYS}.",
    )


def _from_licence(body: dict[str, Any], today: date) -> Licence:
    try:
        expires = date.fromisoformat(str(body["expires"]))
    except (KeyError, ValueError):
        return _invalid("تاريخ انتهاء غير مقروء")
    holder = str(body.get("holder", ""))
    serial = str(body.get("serial", ""))
    if today > expires:
        return Licence(
            state=LicenceState.EXPIRED,
            days_left=0,
            holder=holder,
            serial=serial,
            message_ar=f"انتهى الترخيص في {expires.isoformat()}؛ جدّده لمتابعة العمل.",
        )
    return Licence(
        state=LicenceState.ACTIVE,
        days_left=(expires - today).days,
        holder=holder,
        serial=serial,
        message_ar=f"ترخيص سارٍ حتى {expires.isoformat()}.",
    )


def read_licence(path: Path, *, today: date) -> Licence:
    """Read the file and say where the installation stands on ``today``."""
    if not path.exists():
        return _missing()
    body = _load(path)
    if isinstance(body, Licence):
        return body
    if body.get("kind") == "trial":
        return _from_trial(body, today)
    if body.get("kind") == "licence":
        return _from_licence(body, today)
    return _invalid("نوع غير معروف")
