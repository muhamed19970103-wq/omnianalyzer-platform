"""Activation: a key or a file, and nothing written unless it verifies.

Two rules are tested harder than the happy path, because they are the ones that
cost a customer a working installation if they are wrong: a refused activation
must leave the previous licence exactly as it was, and an expired licence must
still open the window (a person is never locked out of their own data) while the
features that produce something new stay shut.
"""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from commercial_packaging_support import KEY_ID, claims, signing_material
from omni.commercial.activation import (
    activate_from_file,
    activate_from_key,
    deactivate,
    decide,
    decode_key,
    encode_key,
    load_trusted_keys,
    require,
    resolve_status,
    start_trial,
)
from omni.commercial.licence import TRIAL_DAYS
from omni.commercial.state import licence_file, trial_file
from omni.licensing.gate import FeatureNotLicensedError
from omni.licensing.mint import write_licence
from omni.licensing.models import Edition, Feature

TODAY = date(2026, 12, 9)


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "state"
    root.mkdir()
    return root


def test_a_pasted_key_activates_and_is_recorded(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    key = encode_key(claims(), material.private_pem, key_id=KEY_ID)

    result = activate_from_key(key, root, material.trusted, today=TODAY)

    assert result.ok is True
    assert result.written == licence_file(root)
    assert result.status.state == "valid"
    assert result.status.holder == "شركة النيل للمقاولات"
    assert result.status.edition == "professional"
    assert result.status.expires == date(2027, 1, 1)
    assert licence_file(root).is_file()


def _reencode(document: dict) -> str:
    """Put an edited document back into the pasted-key shape, signature unchanged."""
    body = json.dumps(
        document["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    encoded = base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")
    return f"OMNI1.{document['key_id']}.{encoded}.{document['signature']}"


def test_a_key_that_was_edited_after_signing_writes_nothing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    document = decode_key(encode_key(claims(), material.private_pem, key_id=KEY_ID))
    assert document is not None
    document["payload"]["expires"] = "2099-01-01"

    result = activate_from_key(_reencode(document), root, material.trusted, today=TODAY)

    assert result.ok is False
    assert result.reason == "bad_signature"
    assert result.written is None
    assert not licence_file(root).exists()
    assert result.status.state == "missing"


def test_a_key_from_a_key_this_build_does_not_trust_writes_nothing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    key = encode_key(claims(), material.private_pem, key_id="SOMEONE-ELSE")

    result = activate_from_key(key, root, material.trusted, today=TODAY)

    assert result.ok is False
    assert result.reason == "untrusted_key"
    assert "SOMEONE-ELSE" in result.message_ar
    assert result.status.state == "missing"
    assert not licence_file(root).exists()


def test_a_key_that_is_not_a_key_says_what_a_key_looks_like(tmp_path: Path) -> None:
    root = _root(tmp_path)
    result = activate_from_key("OMNI-2026-1234", root, signing_material().trusted, today=TODAY)
    assert result.ok is False
    assert result.reason == "malformed_key"
    assert "OMNI1" in result.message_ar
    assert not licence_file(root).exists()


def test_a_licence_file_is_verified_before_it_is_installed(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    source = write_licence(
        tmp_path / "incoming.json", claims(), material.private_pem, key_id=KEY_ID
    )

    result = activate_from_file(source, root, material.trusted, today=TODAY)

    assert result.ok is True
    assert licence_file(root).read_bytes() == source.read_bytes()
    assert resolve_status(root, material.trusted, today=TODAY).state == "valid"


def test_an_expired_licence_file_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    source = write_licence(
        tmp_path / "old.json",
        claims(issued=date(2024, 1, 1), expires=date(2025, 1, 1)),
        material.private_pem,
        key_id=KEY_ID,
    )

    result = activate_from_file(source, root, material.trusted, today=TODAY)

    assert result.ok is False
    assert result.reason == "expired"
    assert "انتهى الترخيص" in result.message_ar
    assert result.status.state == "missing"
    assert not licence_file(root).exists()


def test_a_licence_file_that_cannot_be_read_says_so(tmp_path: Path) -> None:
    root = _root(tmp_path)
    result = activate_from_file(tmp_path / "absent.json", root, signing_material().trusted)
    assert result.ok is False
    assert result.reason == "unreadable"
    assert "مش مقروء" in result.message_ar


def test_an_expired_licence_keeps_the_window_open_and_shuts_the_features(
    tmp_path: Path,
) -> None:
    root = _root(tmp_path)
    material = signing_material()
    write_licence(
        licence_file(root),
        claims(issued=date(2024, 1, 1), expires=date(2025, 1, 1)),
        material.private_pem,
        key_id=KEY_ID,
    )
    status = resolve_status(root, material.trusted, today=TODAY)

    decision = decide(status)

    assert status.state == "expired"
    assert decision.open_window is True
    assert decision.quiet is False
    assert "للعرض فقط" in decision.prompt_ar
    assert Feature.REPORT in decision.blocked
    assert Feature.BATCH in decision.blocked
    assert Feature.CHART in decision.blocked


def test_a_valid_licence_needs_no_prompt_and_blocks_nothing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    activate_from_key(
        encode_key(claims(), material.private_pem, key_id=KEY_ID),
        root,
        material.trusted,
        today=TODAY,
    )

    decision = decide(resolve_status(root, material.trusted, today=TODAY))

    assert decision.quiet is True
    assert decision.prompt_ar == ""
    assert decision.blocked == ()


def test_a_trial_starts_once_and_counts_down(tmp_path: Path) -> None:
    root = _root(tmp_path)
    first = start_trial(root, today=TODAY)
    assert first.status.state == "trial"
    assert first.status.days_left == TRIAL_DAYS
    assert first.status.source == "trial"

    start_trial(root, today=TODAY + timedelta(days=20))
    later = resolve_status(root, today=TODAY + timedelta(days=20))
    assert later.days_left == TRIAL_DAYS - 20
    assert later.tone in {"info", "warning"}


def test_the_licence_wins_over_the_trial(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    start_trial(root, today=TODAY)
    activate_from_key(
        encode_key(claims(), material.private_pem, key_id=KEY_ID),
        root,
        material.trusted,
        today=TODAY,
    )

    status = resolve_status(root, material.trusted, today=TODAY)

    assert status.state == "valid"
    assert status.source == "licence"


def test_deactivating_removes_the_licence_but_keeps_the_trial_record(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    start_trial(root, today=TODAY)
    activate_from_key(
        encode_key(claims(), material.private_pem, key_id=KEY_ID),
        root,
        material.trusted,
        today=TODAY,
    )

    deactivate(root)

    assert not licence_file(root).exists()
    assert trial_file(root).exists()
    assert resolve_status(root, material.trusted, today=TODAY).state == "trial"


def test_a_feature_the_licence_does_not_grant_is_refused_with_its_words(tmp_path: Path) -> None:
    root = _root(tmp_path)
    status = start_trial(root, today=TODAY).status

    require(status, Feature.PROFILE)
    with pytest.raises(FeatureNotLicensedError) as caught:
        require(status, Feature.PLUGINS)

    assert caught.value.feature is Feature.PLUGINS
    assert caught.value.code == "OMNI-LICENCE-001"


def test_an_enterprise_licence_grants_everything(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    activate_from_key(
        encode_key(claims(edition=Edition.ENTERPRISE), material.private_pem, key_id=KEY_ID),
        root,
        material.trusted,
        today=TODAY,
    )
    status = resolve_status(root, material.trusted, today=TODAY)
    for feature in Feature:
        require(status, feature)


def test_the_badge_words_and_tones_match_the_state(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    assert resolve_status(root, material.trusted, today=TODAY).badge_text == "بدون ترخيص"

    start_trial(root, today=TODAY)
    trial = resolve_status(root, material.trusted, today=TODAY)
    assert trial.badge_text.startswith("تجريبي")
    assert trial.tone == "info"

    activate_from_key(
        encode_key(claims(), material.private_pem, key_id=KEY_ID),
        root,
        material.trusted,
        today=TODAY,
    )
    valid = resolve_status(root, material.trusted, today=TODAY)
    assert valid.badge_text == "ترخيص ساري حتى 2027-01-01"
    assert valid.tone == "success"

    expired = resolve_status(root, material.trusted, today=date(2028, 1, 1))
    assert expired.badge_text == "انتهى الترخيص"
    assert expired.tone == "danger"


def test_the_trusted_keys_are_read_from_the_folder_the_install_carries(tmp_path: Path) -> None:
    root = _root(tmp_path)
    material = signing_material()
    keys = root / "keys"
    keys.mkdir()
    (keys / f"{KEY_ID}.pub").write_text(material.public_pem.decode("utf-8"), encoding="utf-8")

    assert load_trusted_keys(root).key_ids() == (KEY_ID,)

    result = activate_from_key(
        encode_key(claims(), material.private_pem, key_id=KEY_ID), root, today=TODAY
    )
    assert result.ok is True


def test_a_build_with_no_key_folder_trusts_nothing(tmp_path: Path) -> None:
    assert load_trusted_keys(_root(tmp_path)).key_ids() == ()
