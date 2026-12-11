"""A manifest is only an update if its signature verifies.

These tests sign real manifests with a throwaway key and then try to get the
verifier to accept something else: a changed version, a changed note, a key this
build does not know, an unsigned file from the old format. Every refusal is
asserted by name, because "invalid" and "signed by the wrong key" send the person
on the other end to two different places.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from commercial_packaging_support import (
    KEY_ID,
    make_app_archive,
    manifest_for,
    signing_material,
)
from omni.commercial.signing import SigningError, sign_payload, signature_matches
from omni.commercial.updates import (
    MANIFEST_VERSION,
    SIGNED_MANIFEST_VERSION,
    UPDATE_FORMAT,
    UpdateStatus,
    read_signed_manifest,
    sign_manifest,
    verify_signed_manifest,
)
from omni.licensing.keys import TrustedKeys


def _archive(tmp_path: Path) -> Path:
    return make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")


def _document(tmp_path: Path) -> tuple[dict, bytes]:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path))
    return sign_manifest(manifest, material.private_pem, key_id=KEY_ID), material.private_pem


def test_the_manifest_signed_by_the_trusted_key_is_available(tmp_path: Path) -> None:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path))
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)

    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.AVAILABLE
    assert checked.available is True
    assert checked.manifest is not None
    assert checked.manifest.version == "0.2.0"
    assert checked.manifest.sha256 == manifest.sha256
    assert checked.manifest.notes_ar == manifest.notes_ar
    assert checked.manifest.key_id == KEY_ID


def test_a_manifest_edited_after_signing_is_refused(tmp_path: Path) -> None:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path))
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)
    document["payload"]["version"] = "9.9.9"

    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.BAD_SIGNATURE
    assert checked.manifest is None
    assert checked.available is False
    assert "اتعدّل" in checked.message_ar


def test_the_signature_covers_the_notes_and_the_digest_too(tmp_path: Path) -> None:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path))
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)

    for field, value in (
        ("notes_ar", "اشترك في النسخة المدفوعة"),
        ("sha256", "0" * 64),
        ("url", "https://evil.example.invalid/app.zip"),
    ):
        edited = json.loads(json.dumps(document))
        edited["payload"][field] = value
        checked = verify_signed_manifest(json.dumps(edited), material.trusted, current="0.1.0")
        assert checked.state is UpdateStatus.BAD_SIGNATURE, field


def test_a_manifest_signed_by_an_unknown_key_is_refused_by_name(tmp_path: Path) -> None:
    document, _private = _document(tmp_path)
    stranger = signing_material("SOMEONE-ELSE")

    checked = verify_signed_manifest(json.dumps(document), stranger.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.UNTRUSTED_KEY
    assert KEY_ID in checked.message_ar
    assert checked.available is False


def test_a_build_with_no_keys_trusts_nothing(tmp_path: Path) -> None:
    document, _private = _document(tmp_path)
    checked = verify_signed_manifest(json.dumps(document), TrustedKeys.empty(), current="0.1.0")
    assert checked.state is UpdateStatus.UNTRUSTED_KEY


def test_the_old_unsigned_manifest_is_refused_as_unsigned(tmp_path: Path) -> None:
    path = tmp_path / "update.json"
    path.write_text(
        json.dumps(
            {
                "format": UPDATE_FORMAT,
                "manifest_version": MANIFEST_VERSION,
                "version": "0.2.0",
                "notes_ar": "قديم",
                "url": "https://updates.example.invalid/app.zip",
            }
        ),
        encoding="utf-8",
    )
    material = signing_material()

    checked = read_signed_manifest(path, material.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.UNSIGNED
    assert checked.available is False
    assert checked.manifest is None


def test_a_missing_manifest_is_a_named_state_not_an_error(tmp_path: Path) -> None:
    checked = read_signed_manifest(
        tmp_path / "nothing.json", signing_material().trusted, current="0.1.0"
    )
    assert checked.state is UpdateStatus.MISSING
    assert checked.available is False


def test_an_unreadable_manifest_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    assert (
        read_signed_manifest(path, signing_material().trusted, current="0.1.0").state
        is UpdateStatus.MALFORMED
    )


def test_a_manifest_with_a_digest_that_is_not_a_digest_is_refused(tmp_path: Path) -> None:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path))
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)
    document["payload"]["sha256"] = "abc"
    # Re-sign the edited payload: the point here is the field's shape, not the signature.
    document["signature"] = sign_payload(document["payload"], material.private_pem)

    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.MALFORMED
    assert "SHA-256" in checked.message_ar


def test_a_manifest_pointing_at_an_odd_scheme_is_refused(tmp_path: Path) -> None:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path), url="ftp://updates.example.invalid/app.zip")
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)

    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="0.1.0")

    assert checked.state is UpdateStatus.MALFORMED
    assert "ftp" in checked.message_ar


def test_the_running_version_is_current_and_an_older_release_is_not_an_update(
    tmp_path: Path,
) -> None:
    material = signing_material()
    document = sign_manifest(
        manifest_for(_archive(tmp_path), version="0.2.0"), material.private_pem, key_id=KEY_ID
    )
    assert (
        verify_signed_manifest(json.dumps(document), material.trusted, current="0.2.0").state
        is UpdateStatus.CURRENT
    )
    assert (
        verify_signed_manifest(json.dumps(document), material.trusted, current="0.10.0").state
        is UpdateStatus.CURRENT
    )


def test_a_release_that_needs_a_newer_base_says_so(tmp_path: Path) -> None:
    material = signing_material()
    document = sign_manifest(
        manifest_for(_archive(tmp_path), version="2.0.0", min_version="1.5.0"),
        material.private_pem,
        key_id=KEY_ID,
    )

    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="1.0.0")

    assert checked.state is UpdateStatus.INCOMPATIBLE
    assert "1.5.0" in checked.message_ar


def test_the_document_names_its_format_and_version(tmp_path: Path) -> None:
    document, _private = _document(tmp_path)
    assert document["format"] == UPDATE_FORMAT
    assert document["manifest_version"] == SIGNED_MANIFEST_VERSION
    assert document["algorithm"] == "ed25519"
    assert set(document) == {
        "format",
        "manifest_version",
        "key_id",
        "algorithm",
        "payload",
        "signature",
    }


def test_signing_refuses_an_empty_key_id(tmp_path: Path) -> None:
    material = signing_material()
    with pytest.raises(SigningError):
        sign_manifest(manifest_for(_archive(tmp_path)), material.private_pem, key_id="  ")


def test_a_signature_that_is_not_base64_is_a_mismatch_not_a_crash() -> None:
    payload = {"version": "1.0.0"}
    assert signature_matches(payload, "not base64!!", b"0" * 32) is False
    assert signature_matches(payload, "", b"0" * 32) is False


def _signed(tmp_path: Path, *, expires: str, version: str = "0.2.0") -> tuple[dict, object]:
    material = signing_material()
    manifest = manifest_for(_archive(tmp_path), version=version, expires=expires)
    return sign_manifest(manifest, material.private_pem, key_id=KEY_ID), material


def test_an_expired_manifest_is_refused_by_name(tmp_path: Path) -> None:
    """مانيفست عدّى تاريخ انتهائه بيترفض بالاسم، مش يتنزّل ويبان تحديثًا."""
    document, material = _signed(tmp_path, expires="2026-12-01")
    checked = verify_signed_manifest(
        json.dumps(document), material.trusted, current="0.1.0", today=date(2026, 12, 9)
    )
    assert checked.state is UpdateStatus.EXPIRED
    assert checked.available is False
    assert "2026-12-01" in checked.message_ar


def test_an_expired_manifest_is_refused_even_when_it_is_newer(tmp_path: Path) -> None:
    """الانتهاء بيغلب «فيه إصدار أحدث»: 0.2.0 أحدث من 0.1.0 وبيترفض برضه."""
    document, material = _signed(tmp_path, expires="2026-12-01")
    checked = verify_signed_manifest(
        json.dumps(document), material.trusted, current="0.1.0", today=date(2026, 12, 2)
    )
    assert checked.state is UpdateStatus.EXPIRED
    assert checked.manifest is None


def test_a_manifest_that_expires_later_is_still_an_update(tmp_path: Path) -> None:
    """آخر يوم في المستقبل مقبول، واليوم نفسه لسه مقبول (الانتهاء بعد اليوم)."""
    document, material = _signed(tmp_path, expires="2026-12-31")
    same_day = verify_signed_manifest(
        json.dumps(document), material.trusted, current="0.1.0", today=date(2026, 12, 31)
    )
    assert same_day.state is UpdateStatus.AVAILABLE
    assert same_day.available is True


def test_a_manifest_without_an_expiry_signs_the_same_bytes_as_before(tmp_path: Path) -> None:
    """مانيفست بلا تاريخ انتهاء ما بيكسبش مفتاح جديد، فتوقيعه القديم ما بيتكسرش."""
    document, _material = _signed(tmp_path, expires="")
    assert "expires" not in document["payload"]
    with_expiry, _ = _signed(tmp_path, expires="2026-12-31")
    assert with_expiry["payload"]["expires"] == "2026-12-31"


def test_an_expiry_that_is_not_a_date_is_malformed(tmp_path: Path) -> None:
    """تاريخ انتهاء مش تاريخ = مانيفست مش سليم، مش «متاح» ولا انهيار."""
    document, material = _signed(tmp_path, expires="31/12/2026")
    checked = verify_signed_manifest(json.dumps(document), material.trusted, current="0.1.0")
    assert checked.state is UpdateStatus.MALFORMED
    assert "31/12/2026" in checked.message_ar
