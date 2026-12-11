"""Whether a newer version exists - and whether the file that says so is ours.

An update is a small manifest: the newest version, what changed, where the
archive is, and what that archive's SHA-256 is. Version 1 of that manifest was a
plain JSON file with no signature, which meant anyone who could write to the
folder or the network could tell an installation to fetch anything. Version 2
signs the payload with the vendor's Ed25519 key, and the checks run in the order
that matters: parse, match the format, look the key id up in the keys this build
trusts, and only then check the signature. The claims are read after that, so a
tampered version number never becomes a version the rest of the program sees.

Reading is all this module does. Downloading and installing live in
:mod:`omni.commercial.updater`, because a manifest that cannot be verified must
never reach a download.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlparse

from omni.commercial.signing import ALGORITHM, SigningError, sign_payload, signature_matches
from omni.licensing.keys import TrustedKeys

__all__ = [
    "MANIFEST_VERSION",
    "SIGNED_MANIFEST_VERSION",
    "UPDATE_FORMAT",
    "SignedUpdate",
    "UpdateManifest",
    "UpdateNotice",
    "UpdateStatus",
    "parse_version",
    "read_notice",
    "read_signed_manifest",
    "sign_manifest",
    "verify_signed_manifest",
]

#: The version of the unsigned notice format this module still reads.
MANIFEST_VERSION: Final = 1

#: The version of the signed manifest, which is what an update channel uses.
SIGNED_MANIFEST_VERSION: Final = 2

#: The marker that says this JSON is an update manifest and not something else.
UPDATE_FORMAT: Final = "omni-update"

#: A SHA-256 digest is 64 hexadecimal characters.
SHA256_LENGTH: Final = 64


class UpdateStatus(StrEnum):
    """Where an update check leaves the installation."""

    AVAILABLE = "available"
    CURRENT = "current"
    MISSING = "missing"
    MALFORMED = "malformed"
    UNSIGNED = "unsigned"
    UNTRUSTED_KEY = "untrusted_key"
    BAD_SIGNATURE = "bad_signature"
    INCOMPATIBLE = "incompatible"
    EXPIRED = "expired"


@dataclass(frozen=True)
class UpdateNotice:
    """What the application may tell the user about updates right now."""

    state: str  # current | available | invalid | missing
    current: str
    newest: str
    notes_ar: str
    url: str

    @property
    def available(self) -> bool:
        """Whether there is a newer version to install."""
        return self.state == "available"


def parse_version(text: str) -> tuple[int, ...] | None:
    """A dotted numeric version as numbers, or ``None`` if it is not one.

    ``0.1.0`` and ``0.2`` are comparable; ``1.0.0-beta`` is refused rather than
    guessed at, because a guess here decides whether someone is told to update.
    """
    parts = text.strip().split(".")
    if not parts or any(not part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def _notice(
    state: str, current: str, newest: str = "", notes: str = "", url: str = ""
) -> UpdateNotice:
    return UpdateNotice(state=state, current=current, newest=newest, notes_ar=notes, url=url)


def read_notice(path: Path, *, current: str) -> UpdateNotice:
    """Read the unsigned manifest and compare it with the running version.

    Kept because an installation built before the signed channel still reads the
    file it was given. It is not what the update check uses: a notice with no
    signature is an announcement, not permission to download anything.
    """
    if not path.is_file():
        return _notice("missing", current)
    try:
        body: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _notice("invalid", current)
    if not isinstance(body, dict) or body.get("manifest_version") != MANIFEST_VERSION:
        return _notice("invalid", current)
    newest = str(body.get("version", ""))
    mine, theirs = parse_version(current), parse_version(newest)
    if mine is None or theirs is None:
        return _notice("invalid", current)
    notes = str(body.get("notes_ar", ""))
    url = str(body.get("url", ""))
    if theirs > mine:
        return _notice("available", current, newest, notes, url)
    return _notice("current", current, newest, notes, url)


@dataclass(frozen=True)
class UpdateManifest:
    """The signed facts about one release."""

    version: str
    url: str
    sha256: str
    size: int
    notes_ar: str = ""
    channel: str = "stable"
    released: str = ""
    min_version: str = ""
    file_name: str = ""
    key_id: str = ""
    #: آخر يوم يُقبل فيه المانيفست (ISO). فاضي يعني بلا تاريخ انتهاء، وده سلوك كل
    #: مانيفست اتنشر قبل ما الحقل ده يتولد، فالتوقيعات القديمة بتفضل زي ما هي.
    expires: str = ""

    def to_payload(self) -> dict[str, Any]:
        """The payload exactly as it is signed, in a stable key order."""
        payload = {
            "version": self.version,
            "channel": self.channel,
            "released": self.released,
            "notes_ar": self.notes_ar,
            "url": self.url,
            "file_name": self.file_name or f"OmniAnalyzer-{self.version}.zip",
            "size": self.size,
            "sha256": self.sha256.lower(),
            "min_version": self.min_version,
        }
        if self.expires:
            # مفتاح بيتضاف بس لما يكون فيه تاريخ: مانيفست بلا تاريخ بيفضل بنفس
            # البايتات اللي اتوقّعت، فالتوقيع القديم ما بيتكسرش.
            payload["expires"] = self.expires
        return payload


@dataclass(frozen=True)
class SignedUpdate:
    """The answer to "is there a newer version, and is the file that says so ours"."""

    state: UpdateStatus
    message_ar: str
    current: str
    manifest: UpdateManifest | None = None
    key_id: str = ""

    @property
    def available(self) -> bool:
        """Whether there is a newer release this installation may install."""
        return self.state is UpdateStatus.AVAILABLE and self.manifest is not None

    @property
    def refused(self) -> bool:
        """Whether the manifest was there but could not be trusted or read."""
        return self.state in {
            UpdateStatus.MALFORMED,
            UpdateStatus.UNSIGNED,
            UpdateStatus.UNTRUSTED_KEY,
            UpdateStatus.BAD_SIGNATURE,
            UpdateStatus.INCOMPATIBLE,
        }


def _refused(state: UpdateStatus, message: str, current: str, key_id: str = "") -> SignedUpdate:
    return SignedUpdate(state=state, message_ar=message, current=current, key_id=key_id)


def _manifest_from_payload(payload: dict[str, Any], key_id: str) -> UpdateManifest | str:
    """Read a verified payload's fields, or say which one cannot be used."""
    version = str(payload.get("version", "")).strip()
    url = str(payload.get("url", "")).strip()
    digest = str(payload.get("sha256", "")).strip().lower()
    raw_size = payload.get("size")
    if parse_version(version) is None:
        return "رقم الإصدار في المانيفست مش رقمًا صحيحًا"
    if not url:
        return "المانيفست مفيهوش رابط تنزيل"
    scheme = urlparse(url).scheme.lower()
    if scheme not in {"https", "file"}:
        return f"رابط التنزيل بنظام غير مدعوم ({scheme or 'بدون'})؛ المسموح https فقط"
    if len(digest) != SHA256_LENGTH or any(char not in "0123456789abcdef" for char in digest):
        return "بصمة SHA-256 في المانيفست مش 64 خانة سداسية عشرية"
    if not isinstance(raw_size, int) or isinstance(raw_size, bool) or raw_size <= 0:
        return "حجم الملف في المانيفست مش رقم موجب"
    return UpdateManifest(
        version=version,
        url=url,
        sha256=digest,
        size=int(raw_size),
        notes_ar=str(payload.get("notes_ar", "")),
        channel=str(payload.get("channel", "stable")),
        released=str(payload.get("released", "")),
        min_version=str(payload.get("min_version", "")),
        file_name=str(payload.get("file_name", "")),
        key_id=key_id,
        expires=str(payload.get("expires", "")),
    )


def verify_signed_manifest(  # noqa: PLR0911, PLR0912 - one refusal per reason
    document: bytes | str,
    trusted: TrustedKeys,
    *,
    current: str,
    today: date | None = None,
) -> SignedUpdate:
    """Verify a signed manifest and compare it with the running version.

    Every refusal names its own reason, because the person on the other end has
    to act differently on "the file was edited" than on "this build does not know
    the key that signed it".
    """
    try:
        text = document.decode("utf-8") if isinstance(document, bytes) else document
        body: Any = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return _refused(UpdateStatus.MALFORMED, "ملف التحديث مش JSON مقروء.", current)
    if not isinstance(body, dict):
        return _refused(UpdateStatus.MALFORMED, "بنية ملف التحديث غير معروفة.", current)
    key_id = str(body.get("key_id", ""))
    if body.get("format") != UPDATE_FORMAT:
        return _refused(
            UpdateStatus.MALFORMED, "الملف مش مانيفست تحديث OmniAnalyzer.", current, key_id
        )
    version = body.get("manifest_version")
    if version != SIGNED_MANIFEST_VERSION:
        if version == MANIFEST_VERSION:
            return _refused(
                UpdateStatus.UNSIGNED,
                "المانيفست من النسخة القديمة وغير موقّع؛ التحديثات لازم تكون موقّعة.",
                current,
                key_id,
            )
        return _refused(
            UpdateStatus.MALFORMED,
            f"نسخة المانيفست {version} غير مدعومة.",
            current,
            key_id,
        )
    payload = body.get("payload")
    signature = body.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature, str):
        return _refused(
            UpdateStatus.MALFORMED, "المحتوى أو التوقيع ناقص في ملف التحديث.", current, key_id
        )
    if str(body.get("algorithm", "")) != ALGORITHM:
        return _refused(
            UpdateStatus.MALFORMED,
            f"خوارزمية التوقيع «{body.get('algorithm', '')}» مش مدعومة؛ المتوقع {ALGORITHM}.",
            current,
            key_id,
        )
    public_key = trusted.key(key_id)
    if public_key is None:
        return _refused(
            UpdateStatus.UNTRUSTED_KEY,
            (
                f"التحديث موقّع بمفتاح مش موثوق على الجهاز ده ({key_id or 'بدون رقم مفتاح'})؛ "
                "حدّث المفاتيح الموثوقة بدل ما تنزّل ملف مش متحقق منه."
            ),
            current,
            key_id,
        )
    if not signature_matches(payload, signature, public_key):
        return _refused(
            UpdateStatus.BAD_SIGNATURE,
            (
                "توقيع ملف التحديث مش مطابق لمحتواه؛ الملف اتعدّل بعد التوقيع. "
                "التنزيل اتوقف، اطلب مانيفست أصلي."
            ),
            current,
            key_id,
        )
    manifest = _manifest_from_payload(payload, key_id)
    if isinstance(manifest, str):
        return _refused(UpdateStatus.MALFORMED, f"المانيفست مرفوض: {manifest}.", current, key_id)
    if manifest.expires:
        try:
            deadline = date.fromisoformat(manifest.expires)
        except ValueError:
            return _refused(
                UpdateStatus.MALFORMED,
                f"تاريخ انتهاء المانيفست «{manifest.expires}» مش تاريخ صحيح (YYYY-MM-DD).",
                current,
                key_id,
            )
        if deadline < (today or datetime.now(UTC).date()):
            return _refused(
                UpdateStatus.EXPIRED,
                (
                    f"المانيفست ده انتهت صلاحيته في {deadline.isoformat()}؛ "
                    "التنزيل اتوقف واطلب مانيفست جديد من الموزّع."
                ),
                current,
                key_id,
            )
    mine = parse_version(current)
    theirs = parse_version(manifest.version)
    if mine is None or theirs is None:
        return _refused(
            UpdateStatus.MALFORMED,
            f"مقارنة الإصدارات مش ممكنة ({current} مقابل {manifest.version}).",
            current,
            key_id,
        )
    if manifest.min_version and (parse_version(manifest.min_version) or ()) > mine:
        return _refused(
            UpdateStatus.INCOMPATIBLE,
            (
                f"التحديث {manifest.version} محتاج إصدار {manifest.min_version} على الأقل، "
                f"واللي عندك {current}؛ نزّل النسخة الوسيطة الأول."
            ),
            current,
            key_id,
        )
    if theirs <= mine:
        return SignedUpdate(
            state=UpdateStatus.CURRENT,
            message_ar=f"عندك آخر إصدار ({current}).",
            current=current,
            manifest=manifest,
            key_id=key_id,
        )
    return SignedUpdate(
        state=UpdateStatus.AVAILABLE,
        message_ar=f"فيه إصدار أحدث: {manifest.version} (عندك {current}).",
        current=current,
        manifest=manifest,
        key_id=key_id,
    )


def read_signed_manifest(
    path: Path,
    trusted: TrustedKeys,
    *,
    current: str,
    today: date | None = None,
) -> SignedUpdate:
    """Verify the signed manifest at ``path``; a missing file is a named state."""
    if not path.is_file():
        return _refused(
            UpdateStatus.MISSING,
            f"مفيش ملف تحديث في {path}؛ مفيش إصدار جديد معلن.",
            current,
        )
    try:
        document = path.read_bytes()
    except OSError as error:
        return _refused(
            UpdateStatus.MALFORMED, f"ملف التحديث مش مقروء: {error.strerror or error}.", current
        )
    return verify_signed_manifest(document, trusted, current=current, today=today)


def sign_manifest(
    manifest: UpdateManifest, private_pem: bytes | str, *, key_id: str
) -> dict[str, Any]:
    """The document the vendor publishes: payload, key id and signature.

    This is what the release job writes and what an installation reads. It lives
    here, beside the verifier, so the two shapes cannot drift apart.
    """
    if not key_id.strip():
        raise SigningError("المانيفست لازم يحدد رقم المفتاح اللي وقّعه")
    payload = manifest.to_payload()
    return {
        "format": UPDATE_FORMAT,
        "manifest_version": SIGNED_MANIFEST_VERSION,
        "key_id": key_id,
        "algorithm": ALGORITHM,
        "payload": payload,
        "signature": sign_payload(payload, private_pem),
    }
