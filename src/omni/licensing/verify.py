"""Reading a licence file and deciding, offline, whether to trust it.

The order of the checks is the point. The bytes are parsed, the format version is
matched, the key id is looked up in the trusted set, and only then is the
signature checked against the canonical bytes of the payload. A file that names a
key this installation does not trust is refused as untrusted, not as corrupt: the
two mean different things to whoever has to fix it. The claims are read only
after the signature verifies, so a tampered expiry never becomes a date the rest
of the program sees.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from omni.licensing.editions import features_for
from omni.licensing.keys import TrustedKeys
from omni.licensing.models import Edition, LicenceCheck, LicenceClaims, LicenceState

#: The marker that says this JSON is a licence and not some other document.
FORMAT = "omni-licence"

#: Bumped when the document's shape changes, so an old file is refused by name.
FORMAT_VERSION = 1


class Revoker(Protocol):
    """Anything that can say whether a key or a licence is refused.

    The revocation list is read in :mod:`omni.licensing.revocation`, which imports
    the canonical bytes from here; taking this protocol instead of that class is
    what keeps the two modules from importing each other.
    """

    def revokes_key(self, key_id: str) -> bool:
        """Whether this list refuses a signing key."""
        ...

    def revokes_licence(self, licence_id: str) -> bool:
        """Whether this list refuses one licence."""
        ...


def canonical(payload: Mapping[str, Any]) -> bytes:
    """The exact bytes a signature covers: sorted keys, no spaces, UTF-8."""
    return json.dumps(
        dict(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _malformed(reason: str, key_id: str = "") -> LicenceCheck:
    return LicenceCheck(
        state=LicenceState.MALFORMED,
        message_ar=f"ملف الترخيص مش سليم ({reason})؛ اطلب نسخة جديدة من اللي باعك الترخيص.",
        key_id=key_id,
    )


def _claims(payload: dict[str, Any]) -> LicenceClaims | LicenceCheck:
    """Read the claims out of a verified payload, or say what is wrong with them."""
    try:
        licence_id = str(payload["licence_id"]).strip()
        holder = str(payload["holder"]).strip()
        edition = Edition(str(payload["edition"]))
        issued = date.fromisoformat(str(payload["issued"]))
        expires = date.fromisoformat(str(payload["expires"]))
    except (KeyError, ValueError):
        return _malformed("بند ناقص أو تاريخ مش مقروء")
    raw_not_before = payload.get("not_before")
    try:
        not_before = date.fromisoformat(str(raw_not_before)) if raw_not_before else None
    except ValueError:
        return _malformed("تاريخ البداية مش مقروء")
    raw_features = payload.get("features", [])
    if not isinstance(raw_features, list) or not all(
        isinstance(name, str) for name in raw_features
    ):
        return _malformed("قائمة الأعلام مش قائمة أسماء")
    if not licence_id or not holder:
        return _malformed("رقم الترخيص أو اسم صاحبه فاضي")
    if expires < issued:
        return _malformed("تاريخ الانتهاء قبل تاريخ الإصدار")
    return LicenceClaims(
        licence_id=licence_id,
        holder=holder,
        edition=edition,
        issued=issued,
        expires=expires,
        not_before=not_before,
        extra_features=tuple(raw_features),
    )


def _revoked(claims: LicenceClaims, key_id: str, revocation: Revoker | None) -> LicenceCheck | None:
    """The refusal when a revocation list names this licence or its signing key.

    A revoked licence is refused whatever its dates say: revocation is the one
    answer that outranks a valid signature and an expiry still in the future.
    """
    if revocation is None:
        return None
    by_key = revocation.revokes_key(key_id)
    if not by_key and not revocation.revokes_licence(claims.licence_id):
        return None
    what = "المفتاح اللي وقّع الترخيص" if by_key else "الترخيص نفسه"
    return LicenceCheck(
        state=LicenceState.REVOKED,
        message_ar=(
            f"{what} ملغى ({claims.licence_id} / {key_id or 'بدون رقم مفتاح'})؛ "
            "مش هيتقبل على الجهاز ده، اطلب ترخيصًا جديدًا."
        ),
        claims=claims,
        key_id=key_id,
        features=features_for(claims),
    )


def verify_document(
    document: bytes | str,
    trusted: TrustedKeys,
    *,
    now: date | None = None,
    revocation: Revoker | None = None,
) -> LicenceCheck:
    """Verify a licence document and say where the installation stands today."""
    today = now or date.today()
    try:
        text = document.decode("utf-8") if isinstance(document, bytes) else document
        body = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return _malformed("الملف مش JSON مقروء")
    if not isinstance(body, dict):
        return _malformed("بنية غير معروفة")
    key_id = str(body.get("key_id", ""))
    if body.get("format") != FORMAT:
        return _malformed("مش ملف ترخيص OmniAnalyzer", key_id)
    if body.get("version") != FORMAT_VERSION:
        return _malformed(f"نسخة {body.get('version')} غير مدعومة", key_id)
    payload = body.get("payload")
    signature = body.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature, str):
        return _malformed("المحتوى أو التوقيع ناقص", key_id)
    raw_key = trusted.key(key_id)
    if raw_key is None:
        return LicenceCheck(
            state=LicenceState.UNTRUSTED_KEY,
            message_ar=(
                f"الترخيص موقّع بمفتاح مش موثوق على الجهاز ده ({key_id or 'بدون رقم مفتاح'})؛ "
                "حدّث مجلد المفاتيح الموثوقة أو اطلب ترخيصًا موقّعًا بالمفتاح الصح."
            ),
            key_id=key_id,
        )
    try:
        raw_signature = base64.b64decode(signature, validate=True)
    except (binascii.Error, ValueError):
        return _malformed("التوقيع مش base64 صالح", key_id)
    try:
        Ed25519PublicKey.from_public_bytes(raw_key).verify(raw_signature, canonical(payload))
    except InvalidSignature:
        return LicenceCheck(
            state=LicenceState.BAD_SIGNATURE,
            message_ar=(
                "التوقيع مش مطابق للمحتوى؛ الملف اتعدّل بعد ما اتوقّع. "
                "اطلب نسخة أصلية من اللي باعك الترخيص."
            ),
            key_id=key_id,
        )
    claims = _claims(payload)
    if isinstance(claims, LicenceCheck):
        return LicenceCheck(state=claims.state, message_ar=claims.message_ar, key_id=key_id)
    features = features_for(claims)
    revoked = _revoked(claims, key_id, revocation)
    if revoked is not None:
        return revoked
    if claims.not_before is not None and today < claims.not_before:
        return LicenceCheck(
            state=LicenceState.NOT_YET_VALID,
            message_ar=(
                f"الترخيص بيبدأ في {claims.not_before.isoformat()}، والنهارده "
                f"{today.isoformat()}؛ استنى الميعاد أو راجع تاريخ الجهاز."
            ),
            claims=claims,
            key_id=key_id,
            features=features,
        )
    if today > claims.expires:
        return LicenceCheck(
            state=LicenceState.EXPIRED,
            message_ar=(
                f"انتهى الترخيص في {claims.expires.isoformat()} "
                f"({claims.holder})؛ جدّده لمتابعة العمل."
            ),
            claims=claims,
            key_id=key_id,
            features=features,
        )
    return LicenceCheck(
        state=LicenceState.VALID,
        message_ar=(
            f"ترخيص {claims.edition.value} سارٍ لـ{claims.holder} حتى {claims.expires.isoformat()}."
        ),
        claims=claims,
        key_id=key_id,
        features=features,
    )


def read_licence_file(
    path: str | Path,
    trusted: TrustedKeys,
    *,
    now: date | None = None,
    revocation: Revoker | None = None,
) -> LicenceCheck:
    """Verify the licence at ``path``; a file that is not there is a named state."""
    target = Path(path)
    if not target.is_file():
        return LicenceCheck(
            state=LicenceState.MISSING,
            message_ar=(
                f"مفيش ملف ترخيص في {target}؛ حط الترخيص اللي اتبعتلك أو شغّل النسخة التجريبية."
            ),
        )
    try:
        document = target.read_bytes()
    except OSError as error:
        return _malformed(f"الملف مش مقروء: {error.strerror or error}")
    return verify_document(document, trusted, now=now, revocation=revocation)
