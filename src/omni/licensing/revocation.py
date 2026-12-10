"""The list of keys and licences that are no longer honoured, and how it is read.

A public key that ships with the product is a promise with no expiry of its own:
if the private half is lost or stolen, every licence ever signed with it stays
valid for as long as its dates say. Rotation alone cannot answer that, because
rotation adds a new key and leaves the old one trusted. The answer is a second
signed document - a revocation list - naming the key ids and licence ids that
must be refused, signed by a key this installation already trusts.

Two properties matter more than the format:

* a list whose signature does not verify revokes nothing, because honouring an
  unsigned list would let anyone who can write a file revoke a paying customer;
* a list that is past its ``next_update`` is still honoured and reported as stale,
  because an old list that stops working is a switch an attacker can wait out.

Nothing here mints anything at build time: the private key stays with whoever
sells licences, and the signing run is described in ``docs/plugin-security.md``.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from omni.licensing.keys import TrustedKeys
from omni.licensing.verify import canonical

#: The marker that says this JSON is a revocation list and not a licence.
REVOCATION_FORMAT = "omni-revocation"
#: Bumped when the document's shape changes, so an old file is refused by name.
REVOCATION_VERSION = 1


class RevocationState(StrEnum):
    """Where a revocation list leaves this installation."""

    VALID = "valid"
    STALE = "stale"
    MISSING = "missing"
    MALFORMED = "malformed"
    UNTRUSTED_KEY = "untrusted_key"
    BAD_SIGNATURE = "bad_signature"


@dataclass(frozen=True, slots=True)
class RevocationList:
    """The ids that must be refused, and the day the list was meant to be replaced."""

    issued: date
    next_update: date
    revoked_keys: frozenset[str] = frozenset()
    revoked_licences: frozenset[str] = frozenset()
    key_id: str = ""

    def revokes_key(self, key_id: str) -> bool:
        """Whether this list refuses a signing key."""
        return bool(key_id) and key_id in self.revoked_keys

    def revokes_licence(self, licence_id: str) -> bool:
        """Whether this list refuses one licence."""
        return bool(licence_id) and licence_id in self.revoked_licences

    def is_stale(self, today: date) -> bool:
        """Whether the list is past the day it was meant to be replaced."""
        return today > self.next_update

    def to_dict(self) -> dict[str, Any]:
        """The list as plain data, in the shape the signed payload uses."""
        return {
            "issued": self.issued.isoformat(),
            "next_update": self.next_update.isoformat(),
            "revoked_keys": sorted(self.revoked_keys),
            "revoked_licences": sorted(self.revoked_licences),
        }


@dataclass(frozen=True, slots=True)
class RevocationCheck:
    """A revocation list as this installation read it, with the reason when not."""

    state: RevocationState
    message_ar: str
    revocation: RevocationList | None = None
    key_id: str = ""

    @property
    def usable(self) -> bool:
        """Whether the signature verified, so the list's revocations are honoured.

        A stale list is usable on purpose: refusing to honour it would make the
        revocations lapse simply by waiting.
        """
        return self.state in {RevocationState.VALID, RevocationState.STALE}

    @property
    def stale(self) -> bool:
        """Whether the list is past its ``next_update`` day."""
        return self.state is RevocationState.STALE

    def revokes_key(self, key_id: str) -> bool:
        """Whether a trusted key is refused by this list."""
        return self.usable and self.revocation is not None and self.revocation.revokes_key(key_id)

    def revokes_licence(self, licence_id: str) -> bool:
        """Whether one licence is refused by this list."""
        return (
            self.usable
            and self.revocation is not None
            and self.revocation.revokes_licence(licence_id)
        )


def _malformed(reason: str, key_id: str = "") -> RevocationCheck:
    return RevocationCheck(
        state=RevocationState.MALFORMED,
        message_ar=f"قائمة الإلغاء مش سليمة ({reason})؛ اطلب نسخة جديدة من اللي بيصدر الترخيص.",
        key_id=key_id,
    )


def _strings(payload: dict[str, Any], name: str) -> frozenset[str] | RevocationCheck:
    """Read a list of ids, refusing anything that is not a list of names."""
    raw = payload.get(name, [])
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        return _malformed(f"{name} مش قائمة أسماء")
    return frozenset(item.strip() for item in raw if item.strip())


def _list_from(payload: dict[str, Any], key_id: str) -> RevocationList | RevocationCheck:
    """Read the signed payload into a list, or say what is wrong with it."""
    keys = _strings(payload, "revoked_keys")
    if isinstance(keys, RevocationCheck):
        return keys
    licences = _strings(payload, "revoked_licences")
    if isinstance(licences, RevocationCheck):
        return licences
    try:
        issued = date.fromisoformat(str(payload["issued"]))
        next_update = date.fromisoformat(str(payload["next_update"]))
    except (KeyError, ValueError):
        return _malformed("تاريخ الإصدار أو تاريخ التحديث مش مقروء")
    if next_update < issued:
        return _malformed("تاريخ التحديث قبل تاريخ الإصدار")
    return RevocationList(
        revoked_keys=keys,
        revoked_licences=licences,
        issued=issued,
        next_update=next_update,
        key_id=key_id,
    )


def _today() -> date:
    """The machine's own calendar day, which is what a shipped build compares to."""
    stamp = time.localtime()
    return date(stamp.tm_year, stamp.tm_mon, stamp.tm_mday)


def _envelope(document: bytes | str) -> tuple[dict[str, Any] | None, RevocationCheck | None]:
    """Read the bytes into a body, or say why they are not a revocation list."""
    try:
        text = document.decode("utf-8") if isinstance(document, bytes) else document
        body = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return None, _malformed("الملف مش JSON مقروء")
    if not isinstance(body, dict):
        return None, _malformed("بنية غير معروفة")
    key_id = str(body.get("key_id", ""))
    if body.get("format") != REVOCATION_FORMAT:
        return None, _malformed("مش قائمة إلغاء OmniAnalyzer", key_id)
    if body.get("version") != REVOCATION_VERSION:
        return None, _malformed(f"نسخة {body.get('version')} غير مدعومة", key_id)
    if not isinstance(body.get("payload"), dict) or not isinstance(body.get("signature"), str):
        return None, _malformed("المحتوى أو التوقيع ناقص", key_id)
    return body, None


def _signature_refusal(body: dict[str, Any], trusted: TrustedKeys) -> RevocationCheck | None:
    """The refusal when the list's own signature does not verify, or ``None``."""
    key_id = str(body.get("key_id", ""))
    raw_key = trusted.key(key_id)
    if raw_key is None:
        return RevocationCheck(
            state=RevocationState.UNTRUSTED_KEY,
            message_ar=(
                f"قائمة الإلغاء موقّعة بمفتاح مش موثوق على الجهاز ده "
                f"({key_id or 'بدون رقم مفتاح'})؛ مش هتتطبق. حدّث مجلد المفاتيح الموثوقة."
            ),
            key_id=key_id,
        )
    try:
        raw_signature = base64.b64decode(str(body.get("signature", "")), validate=True)
    except (binascii.Error, ValueError):
        return _malformed("التوقيع مش base64 صالح", key_id)
    payload = body.get("payload")
    if not isinstance(payload, dict):
        return _malformed("المحتوى ناقص", key_id)
    try:
        Ed25519PublicKey.from_public_bytes(raw_key).verify(raw_signature, canonical(payload))
    except InvalidSignature:
        return RevocationCheck(
            state=RevocationState.BAD_SIGNATURE,
            message_ar=(
                "توقيع قائمة الإلغاء مش مطابق لمحتواها؛ الملف اتعدّل بعد ما اتوقّع، فمش هيتطبق."
            ),
            key_id=key_id,
        )
    return None


def verify_revocation(
    document: bytes | str, trusted: TrustedKeys, *, now: date | None = None
) -> RevocationCheck:
    """Verify a revocation list and say whether its revocations can be honoured.

    The order is the same as the licence's: read the bytes, match the format and
    version, look the key id up in the trusted set, verify the signature over the
    canonical payload, and only then read the ids.
    """
    today = now or _today()
    body, refusal = _envelope(document)
    if body is None:
        return refusal or _malformed("بنية غير معروفة")
    refusal = _signature_refusal(body, trusted)
    if refusal is not None:
        return refusal
    key_id = str(body.get("key_id", ""))
    found = _list_from(body["payload"], key_id)
    if isinstance(found, RevocationCheck):
        return found
    if found.is_stale(today):
        return RevocationCheck(
            state=RevocationState.STALE,
            message_ar=(
                f"قائمة الإلغاء المفروض تتجدد في {found.next_update.isoformat()} والنهارده "
                f"{today.isoformat()}؛ الإلغاءات اللي فيها لسه بتتطبق، والقائمة محتاجة تحديث."
            ),
            revocation=found,
            key_id=key_id,
        )
    return RevocationCheck(
        state=RevocationState.VALID,
        message_ar=(
            f"قائمة إلغاء سارية: {len(found.revoked_keys)} مفتاح و"
            f"{len(found.revoked_licences)} ترخيص ملغى، صالحة لحد "
            f"{found.next_update.isoformat()}."
        ),
        revocation=found,
        key_id=key_id,
    )


def read_revocation_file(
    path: str | Path, trusted: TrustedKeys, *, now: date | None = None
) -> RevocationCheck:
    """Verify the revocation list at ``path``; a file that is not there is a state."""
    target = Path(path)
    if not target.is_file():
        return RevocationCheck(
            state=RevocationState.MISSING,
            message_ar=f"مفيش قائمة إلغاء في {target}؛ كل التراخيص الموثوقة بتتطبق.",
        )
    try:
        document = target.read_bytes()
    except OSError as error:
        return _malformed(f"الملف مش مقروء: {error.strerror or error}")
    return verify_revocation(document, trusted, now=now)


def mint_revocation(
    *,
    revoked_keys: Iterable[str],
    revoked_licences: Iterable[str],
    issued: date,
    next_update: date,
    private_pem: bytes,
    key_id: str,
) -> bytes:
    """Sign a revocation list. Needs the private key, so it never runs in a build.

    This function lives in the package for the same reason :func:`omni.licensing.mint.mint`
    does: the tests mint their own lists with their own throwaway keys, and the
    signing run that produces the real one is a separate job holding the secret.
    """
    if not key_id.strip():
        raise ValueError("قائمة الإلغاء لازم تحدد رقم المفتاح اللي وقّعها")
    if next_update < issued:
        raise ValueError("تاريخ التحديث قبل تاريخ الإصدار")
    private = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise TypeError("المفتاح الخاص مش Ed25519")
    payload = RevocationList(
        revoked_keys=frozenset(name.strip() for name in revoked_keys if name.strip()),
        revoked_licences=frozenset(name.strip() for name in revoked_licences if name.strip()),
        issued=issued,
        next_update=next_update,
    ).to_dict()
    document = {
        "format": REVOCATION_FORMAT,
        "version": REVOCATION_VERSION,
        "key_id": key_id,
        "algorithm": "ed25519",
        "payload": payload,
        "signature": base64.b64encode(private.sign(canonical(payload))).decode("ascii"),
    }
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
