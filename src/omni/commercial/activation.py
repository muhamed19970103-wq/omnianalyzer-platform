"""Turning "where does this installation stand" into one answer the screen can draw.

Three things arrive here and leave as one :class:`LicenceStatus`: a signed licence
file (verified by :mod:`omni.licensing`), an activation key (the same signed
document in one line, so a customer can paste it), and the trial record. The
interface never reads a file itself and never decides what an expired licence
means; it asks this module, and draws the words it gets back.

The rule the whole module follows: **nothing is written unless it verified**. A
pasted key that does not check out leaves the previous state exactly as it was,
because a failed activation must never be able to make a working installation
stop working.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Final

from omni.commercial.licence import TRIAL_DAYS, read_licence, write_trial
from omni.commercial.licence import LicenceState as TrialState
from omni.commercial.signing import sign_payload
from omni.commercial.state import (
    ensure_dir,
    licence_file,
    state_root,
    today_local,
    trial_file,
)
from omni.core.exceptions import OmniError
from omni.licensing.editions import EDITION_FEATURES
from omni.licensing.gate import FeatureNotLicensedError
from omni.licensing.keys import TrustedKeys
from omni.licensing.models import Edition, Feature, LicenceCheck, LicenceClaims, LicenceState
from omni.licensing.verify import FORMAT, FORMAT_VERSION, read_licence_file, verify_document

__all__ = [
    "KEY_PREFIX",
    "ActivationResult",
    "ExpiryDecision",
    "LicenceStatus",
    "activate_from_file",
    "activate_from_key",
    "deactivate",
    "decide",
    "decode_key",
    "encode_key",
    "load_trusted_keys",
    "require",
    "resolve_status",
    "start_trial",
    "trusted_key_count",
]

#: The first field of a pasted activation key. It says which format follows, so a
#: key from a future scheme is refused by name instead of parsed as nonsense.
KEY_PREFIX: Final = "OMNI1"

#: Where the shipped public keys live, when the installation carries its own.
KEYS_FOLDER: Final = "keys"

#: Set this to read the trusted keys from somewhere else (a shared drive, a test).
KEYS_ENV: Final = "OMNI_LICENSING_KEYS"

#: How many dot-separated fields a pasted key has: prefix, key id, payload, signature.
KEY_FIELDS: Final = 4

#: Days left at which a running trial is worth a warning colour rather than a calm one.
TRIAL_WARNING_DAYS: Final = 7


class ActivationError(OmniError):
    """Raised when a key cannot be read at all; a refusal is a result, not this."""

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        """Carry the reason under the licensing code."""
        super().__init__(message, code="OMNI-LICENCE-002", context=context)


@dataclass(frozen=True)
class LicenceStatus:
    """Everything the interface needs to say where this installation stands."""

    state: str
    message_ar: str
    holder: str = ""
    edition: str = ""
    expires: date | None = None
    days_left: int | None = None
    source: str = "none"  # licence | trial | none
    key_id: str = ""
    features: frozenset[Feature] = field(default_factory=frozenset)

    @property
    def usable(self) -> bool:
        """Whether the installation may be used today."""
        return self.state in {"valid", "trial"}

    @property
    def expired(self) -> bool:
        """Whether a licence or trial ran out, as opposed to never being there."""
        return self.state == "expired"

    @property
    def needs_activation(self) -> bool:
        """Whether the screen should offer activation rather than stay quiet."""
        return self.state in {
            "missing",
            "expired",
            "not_yet_valid",
            "untrusted_key",
            "bad_signature",
            "malformed",
        }

    @property
    def badge_text(self) -> str:
        """The short label the status bar shows."""
        if self.state == "valid":
            until = self.expires.isoformat() if self.expires else ""
            return f"ترخيص ساري حتى {until}" if until else "ترخيص ساري"
        if self.state == "trial":
            return f"تجريبي: باقٍ {self.days_left if self.days_left is not None else 0} يومًا"
        if self.state == "expired":
            return "انتهى الترخيص"
        if self.state == "missing":
            return "بدون ترخيص"
        if self.state == "not_yet_valid":
            return "الترخيص لم يبدأ بعد"
        return "ترخيص غير صالح"

    @property
    def tone(self) -> str:
        """Which design-system tone the badge is painted with."""
        if self.state == "valid":
            return "success"
        if self.state == "trial":
            near = self.days_left is not None and self.days_left <= TRIAL_WARNING_DAYS
            return "warning" if near else "info"
        if self.state == "missing":
            return "warning"
        return "danger"

    def to_dict(self) -> dict[str, Any]:
        """The status as plain data, for a log line or a support bundle."""
        return {
            "state": self.state,
            "message_ar": self.message_ar,
            "holder": self.holder,
            "edition": self.edition,
            "expires": self.expires.isoformat() if self.expires else None,
            "days_left": self.days_left,
            "source": self.source,
            "key_id": self.key_id,
            "features": sorted(feature.value for feature in self.features),
        }


@dataclass(frozen=True)
class ActivationResult:
    """What happened when someone tried to activate.

    ``status`` is where the *installation* stands afterwards, which is what the
    badge must show; ``reason`` is where the *attempt* stood. A key refused for
    its signature leaves the installation exactly where it was, and those are two
    different facts: the badge must not claim a licence it does not have.
    """

    status: LicenceStatus
    message_ar: str
    written: Path | None = None
    reason: str = ""

    @property
    def ok(self) -> bool:
        """Whether the installation is now licensed by the thing that was given."""
        return self.written is not None and self.status.state == "valid"


@dataclass(frozen=True)
class ExpiryDecision:
    """What the program does about a licence that is not usable.

    ``open_window`` is separate from ``blocked`` on purpose: an expired licence
    still lets someone open their own project and look at it - locking a person
    out of their own data is not a sales tactic - while every feature that
    produces something new stays shut until it is renewed.
    """

    open_window: bool
    prompt_ar: str
    blocked: tuple[Feature, ...]

    @property
    def quiet(self) -> bool:
        """Whether nothing needs to be said or stopped."""
        return self.open_window and not self.prompt_ar and not self.blocked


BUILTIN_KEYS = Path(__file__).resolve().parent / "trusted_keys"


def trusted_key_count() -> int:
    """How many public keys this build carries, zero when it carries none."""
    if not BUILTIN_KEYS.is_dir():
        return 0
    return sum(1 for item in BUILTIN_KEYS.iterdir() if item.is_file())


def load_trusted_keys(root: Path | None = None) -> TrustedKeys:
    """The public keys this installation trusts.

    Keys shipped inside the program (``trusted_keys`` next to this module) win:
    when the build carries any, a file in the state folder or the environment
    cannot add to them or replace them, so editing user-writable state never
    changes who may sign a licence or an update. Only a build that carries no
    key falls back to the environment or the state folder, which is the honest
    state before the vendor's public key has been placed in the build.
    """
    if BUILTIN_KEYS.is_dir() and any(BUILTIN_KEYS.iterdir()):
        return TrustedKeys.from_directory(BUILTIN_KEYS)
    chosen = os.environ.get(KEYS_ENV)
    folder = Path(chosen) if chosen else (root or state_root()) / KEYS_FOLDER
    if not folder.is_dir():
        return TrustedKeys.empty()
    return TrustedKeys.from_directory(folder)


def _claims_status(check: LicenceCheck, *, today: date, source: str = "licence") -> LicenceStatus:
    claims: LicenceClaims | None = check.claims
    days_left = (claims.expires - today).days if claims else None
    # An expired licence grants nothing, whatever edition it names: the edition
    # is a floor while the licence is in date, not a standing permission.
    granted = check.features if check.usable else frozenset()
    return LicenceStatus(
        state=check.state.value,
        message_ar=check.message_ar,
        holder=claims.holder if claims else "",
        edition=claims.edition.value if claims else "",
        expires=claims.expires if claims else None,
        days_left=days_left,
        source=source,
        key_id=check.key_id,
        features=granted,
    )


def resolve_status(
    root: Path | None = None, trusted: TrustedKeys | None = None, *, today: date | None = None
) -> LicenceStatus:
    """Where this installation stands: its licence, else its trial, else nothing."""
    moment = today or today_local()
    keys = trusted if trusted is not None else load_trusted_keys(root)
    signed = licence_file(root)
    if signed.is_file():
        return _claims_status(read_licence_file(signed, keys, now=moment), today=moment)
    trial = read_licence(trial_file(root), today=moment)
    if trial.state is TrialState.TRIAL:
        return LicenceStatus(
            state="trial",
            message_ar=trial.message_ar,
            days_left=trial.days_left,
            source="trial",
            features=EDITION_FEATURES[Edition.TRIAL],
        )
    if trial.state is TrialState.EXPIRED:
        return LicenceStatus(
            state="expired", message_ar=trial.message_ar, days_left=0, source="trial"
        )
    if trial.state is TrialState.INVALID:
        return LicenceStatus(state="malformed", message_ar=trial.message_ar)
    return LicenceStatus(
        state="missing",
        message_ar=(
            "مفيش ترخيص على الجهاز ده. فعّل بمفتاح أو ملف ترخيص، أو ابدأ النسخة التجريبية "
            f"({TRIAL_DAYS} يومًا)."
        ),
    )


def _write_document(root: Path | None, document: bytes) -> Path:
    target = licence_file(root)
    ensure_dir(target.parent)
    target.write_bytes(document)
    return target


def _activation_from_check(
    check: LicenceCheck,
    root: Path | None,
    trusted: TrustedKeys,
    document: bytes,
    *,
    today: date,
) -> ActivationResult:
    if not check.usable:
        return ActivationResult(
            status=resolve_status(root, trusted, today=today),
            message_ar=check.message_ar,
            reason=check.state.value,
        )
    written = _write_document(root, document)
    return ActivationResult(
        status=resolve_status(root, trusted, today=today),
        message_ar=check.message_ar,
        written=written,
        reason=check.state.value,
    )


def activate_from_file(
    source: Path | str,
    root: Path | None = None,
    trusted: TrustedKeys | None = None,
    *,
    today: date | None = None,
) -> ActivationResult:
    """Install a licence file, but only after its signature verifies."""
    moment = today or today_local()
    path = Path(source)
    try:
        document = path.read_bytes()
    except OSError as error:
        return ActivationResult(
            status=resolve_status(root, trusted, today=moment),
            message_ar=f"ملف الترخيص مش مقروء: {error.strerror or error}.",
            reason="unreadable",
        )
    keys = trusted if trusted is not None else load_trusted_keys(root)
    check = verify_document(document, keys, now=moment)
    return _activation_from_check(check, root, keys, document, today=moment)


def encode_key(claims: LicenceClaims, private_pem: bytes | str, *, key_id: str) -> str:
    """The licence as one pasteable line, for a customer who has no file to hand.

    It is the same signed payload as the file, not a weaker scheme: the key id,
    the canonical payload bytes and the Ed25519 signature, each base64url encoded.
    """
    if not key_id.strip():
        raise ActivationError("مفتاح التفعيل لازم يحدد رقم المفتاح اللي وقّعه")
    payload = claims.to_dict()
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    signature = sign_payload(payload, private_pem)
    encoded = base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")
    return f"{KEY_PREFIX}.{key_id}.{encoded}.{signature}"


def decode_key(text: str) -> dict[str, Any] | None:
    """Read a pasted key back into the licence document it carries, or ``None``."""
    fields = text.strip().split(".")
    if len(fields) != KEY_FIELDS or fields[0] != KEY_PREFIX:
        return None
    _, key_id, encoded, signature = fields
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "key_id": key_id,
        "algorithm": "ed25519",
        "payload": payload,
        "signature": signature,
    }


def activate_from_key(
    text: str,
    root: Path | None = None,
    trusted: TrustedKeys | None = None,
    *,
    today: date | None = None,
) -> ActivationResult:
    """Activate from a pasted key, writing nothing unless it verifies."""
    moment = today or today_local()
    document = decode_key(text)
    if document is None:
        return ActivationResult(
            status=resolve_status(root, trusted, today=moment),
            message_ar=(
                "المفتاح مش مقروء: لازم يبدأ بـ"
                f" {KEY_PREFIX} ويتكون من أربع أجزاء بينهم نقطة. انسخه كامل من رسالة الترخيص."
            ),
            reason="malformed_key",
        )
    keys = trusted if trusted is not None else load_trusted_keys(root)
    raw = json.dumps(document, ensure_ascii=False).encode("utf-8")
    check = verify_document(raw, keys, now=moment)
    return _activation_from_check(check, root, keys, raw, today=moment)


def start_trial(root: Path | None = None, *, today: date | None = None) -> ActivationResult:
    """Record the first day of the trial and report the days left."""
    moment = today or today_local()
    write_trial(trial_file(root), started=moment)
    status = resolve_status(root, today=moment)
    return ActivationResult(status=status, message_ar=status.message_ar)


def deactivate(root: Path | None = None) -> None:
    """Forget the licence on this machine; the trial record is left alone."""
    try:
        licence_file(root).unlink()
    except FileNotFoundError:
        return


def decide(status: LicenceStatus) -> ExpiryDecision:
    """What to do about a status: stay quiet, or say what happened and shut what must."""
    if status.state in {"valid", "trial"}:
        return ExpiryDecision(open_window=True, prompt_ar="", blocked=())
    blocked = tuple(sorted((f for f in Feature if f not in status.features), key=lambda f: f.value))
    if status.state == "expired":
        prompt = (
            f"{status.message_ar} البرنامج هيفتح للعرض فقط: البيانات والرسوم اللي عندك "
            "بتتفتح زي ما هي، والحفظ والتصدير والتقارير والتشغيل المجدول مقفولين لحد التجديد."
        )
        return ExpiryDecision(open_window=True, prompt_ar=prompt, blocked=blocked)
    prompt = f"{status.message_ar} البرنامج هيفتح للعرض فقط لحد ما الترخيص يتظبط."
    return ExpiryDecision(open_window=True, prompt_ar=prompt, blocked=blocked)


def require(status: LicenceStatus, feature: Feature) -> None:
    """Refuse a feature this licence does not grant, in the licence's own words.

    The call sites are the ones already listed in the integration document; this
    is the same refusal :class:`omni.licensing.Enforcer` raises, built from the
    status the interface is already showing, so the message on screen and the
    message in the exception cannot disagree.
    """
    if feature in status.features:
        return
    state = {
        "valid": LicenceState.VALID,
        "trial": LicenceState.VALID,
        "expired": LicenceState.EXPIRED,
        "missing": LicenceState.MISSING,
    }.get(status.state, LicenceState.MALFORMED)
    raise FeatureNotLicensedError(
        feature,
        LicenceCheck(state=state, message_ar=status.message_ar, key_id=status.key_id),
    )
