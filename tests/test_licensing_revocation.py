"""Revocation: a signed list of keys and licences that are no longer honoured.

A6 asks for a rotation and revocation mechanism plus tests that reject expired,
tampered and wrongly-signed files. The expired, tampered and wrongly-signed cases
for a licence already live in ``test_licensing``; this file adds the list that
makes a shipped public key retirable, and the rotation it enables.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from omni.licensing import (
    Edition,
    Enforcer,
    LicenceClaims,
    LicenceState,
    RevocationState,
    TrustedKeys,
    generate_keypair,
    mint,
    mint_revocation,
    read_licence_file,
    read_public_key,
    read_revocation_file,
    verify_document,
    verify_revocation,
)

TODAY = date(2026, 12, 10)
ISSUED = date(2026, 1, 1)
EXPIRES = date(2027, 1, 1)
NEXT_UPDATE = date(2026, 12, 31)


def keys_for(*key_ids: str) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Fresh keypairs for the given ids, as ``(private pems, raw public keys)``."""
    private: dict[str, bytes] = {}
    public: dict[str, bytes] = {}
    for key_id in key_ids:
        private_pem, public_pem = generate_keypair()
        private[key_id] = private_pem
        public[key_id] = read_public_key(public_pem.decode("utf-8"))
    return private, public


def licence(licence_id: str = "LIC-1") -> LicenceClaims:
    """One valid set of claims, so each test changes one thing."""
    return LicenceClaims(
        licence_id=licence_id,
        holder="شركة النيل للمقاولات",
        edition=Edition.PROFESSIONAL,
        issued=ISSUED,
        expires=EXPIRES,
    )


def list_document(
    private: dict[str, bytes],
    *,
    signer: str,
    revoked_keys: tuple[str, ...] = (),
    revoked_licences: tuple[str, ...] = (),
    issued: date = TODAY,
    next_update: date = NEXT_UPDATE,
) -> bytes:
    """A signed revocation list, minted the way the operator tool mints one."""
    return mint_revocation(
        revoked_keys=revoked_keys,
        revoked_licences=revoked_licences,
        issued=issued,
        next_update=next_update,
        private_pem=private[signer],
        key_id=signer,
    )


def test_a_signed_list_is_read_and_honoured() -> None:
    """A list signed by a trusted key names its ids and is usable."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    document = list_document(private, signer="OMNI-1", revoked_licences=("LIC-9",))
    check = verify_revocation(document, trusted, now=TODAY)
    assert check.state is RevocationState.VALID
    assert check.usable is True
    assert check.revokes_licence("LIC-9") is True
    assert check.revokes_licence("LIC-1") is False
    assert check.revocation is not None
    assert check.revocation.next_update == NEXT_UPDATE


def test_a_list_edited_after_signing_revokes_nothing() -> None:
    """Honouring an edited list would let anyone with write access revoke a customer."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    body = json.loads(list_document(private, signer="OMNI-1", revoked_licences=("LIC-9",)))
    body["payload"]["revoked_licences"] = ["LIC-9", "LIC-1"]
    check = verify_revocation(json.dumps(body), trusted, now=TODAY)
    assert check.state is RevocationState.BAD_SIGNATURE
    assert check.usable is False
    assert check.revokes_licence("LIC-1") is False


def test_a_list_signed_by_an_unknown_key_revokes_nothing() -> None:
    """A list from a key this installation does not trust is refused by name."""
    private, _public = keys_for("OMNI-1")
    trusted = TrustedKeys.of({})
    check = verify_revocation(list_document(private, signer="OMNI-1"), trusted, now=TODAY)
    assert check.state is RevocationState.UNTRUSTED_KEY
    assert check.usable is False
    assert "OMNI-1" in check.message_ar


def test_a_stale_list_still_revokes_what_it_names() -> None:
    """An old list that stopped working would be a switch an attacker could wait out."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    document = list_document(
        private,
        signer="OMNI-1",
        revoked_licences=("LIC-9",),
        issued=date(2026, 11, 1),
        next_update=date(2026, 12, 1),
    )
    check = verify_revocation(document, trusted, now=TODAY)
    assert check.state is RevocationState.STALE
    assert check.stale is True
    assert check.usable is True
    assert check.revokes_licence("LIC-9") is True


def test_a_missing_list_is_a_named_state_and_revokes_nothing(tmp_path) -> None:
    """No list on the machine means no revocation, stated rather than assumed."""
    _private, public = keys_for("OMNI-1")
    check = read_revocation_file(tmp_path / "absent.json", TrustedKeys.of(public), now=TODAY)
    assert check.state is RevocationState.MISSING
    assert check.usable is False
    assert check.revokes_key("OMNI-1") is False


def test_a_file_that_is_not_a_list_is_refused() -> None:
    """A licence document is not a revocation list, and saying so is the answer."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    check = verify_revocation(mint(licence(), private["OMNI-1"], key_id="OMNI-1"), trusted)
    assert check.state is RevocationState.MALFORMED


def test_a_list_cannot_expire_before_it_was_issued() -> None:
    """Two dates that contradict each other are refused at minting time."""
    private, _public = keys_for("OMNI-1")
    with pytest.raises(ValueError, match="التحديث"):
        list_document(private, signer="OMNI-1", next_update=date(2025, 12, 31))


def test_a_revoked_key_refuses_the_licences_it_signed() -> None:
    """The point of the list: a leaked signing key stops working without a new format."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    document = mint(licence(), private["OMNI-1"], key_id="OMNI-1")
    assert verify_document(document, trusted, now=TODAY).state is LicenceState.VALID
    revocation = verify_revocation(
        list_document(private, signer="OMNI-1", revoked_keys=("OMNI-1",)), trusted, now=TODAY
    )
    check = verify_document(document, trusted, now=TODAY, revocation=revocation)
    assert check.state is LicenceState.REVOKED
    assert check.usable is False
    assert "OMNI-1" in check.message_ar


def test_a_revoked_licence_is_refused_whatever_its_dates_say() -> None:
    """Revocation outranks a valid signature and an expiry still in the future."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    document = mint(licence("LIC-7"), private["OMNI-1"], key_id="OMNI-1")
    revocation = verify_revocation(
        list_document(private, signer="OMNI-1", revoked_licences=("LIC-7",)), trusted, now=TODAY
    )
    check = verify_document(document, trusted, now=TODAY, revocation=revocation)
    assert check.state is LicenceState.REVOKED
    assert check.claims is not None
    assert check.claims.licence_id == "LIC-7"


def test_a_list_that_names_other_ids_leaves_this_licence_alone() -> None:
    """A revocation list is not a policy about everything; it names ids."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    document = mint(licence("LIC-7"), private["OMNI-1"], key_id="OMNI-1")
    revocation = verify_revocation(
        list_document(private, signer="OMNI-1", revoked_licences=("LIC-OTHER",)),
        trusted,
        now=TODAY,
    )
    assert verify_document(document, trusted, now=TODAY, revocation=revocation).state is (
        LicenceState.VALID
    )


def test_rotation_adds_a_key_without_breaking_the_old_one() -> None:
    """A rotation is a second trusted key; the old one keeps working until revoked."""
    private, public = keys_for("OMNI-2026", "OMNI-2027")
    trusted = TrustedKeys.of(public)
    old = mint(licence("LIC-OLD"), private["OMNI-2026"], key_id="OMNI-2026")
    new = mint(licence("LIC-NEW"), private["OMNI-2027"], key_id="OMNI-2027")
    assert verify_document(old, trusted, now=TODAY).state is LicenceState.VALID
    assert verify_document(new, trusted, now=TODAY).state is LicenceState.VALID
    assert trusted.key_ids() == ("OMNI-2026", "OMNI-2027")


def test_a_rotation_plus_a_revocation_retires_the_old_key() -> None:
    """The two mechanisms together: new key signs, old key is refused, nobody is locked out."""
    private, public = keys_for("OMNI-2026", "OMNI-2027")
    trusted = TrustedKeys.of(public)
    old = mint(licence("LIC-OLD"), private["OMNI-2026"], key_id="OMNI-2026")
    new = mint(licence("LIC-NEW"), private["OMNI-2027"], key_id="OMNI-2027")
    revocation = verify_revocation(
        list_document(private, signer="OMNI-2027", revoked_keys=("OMNI-2026",)),
        trusted,
        now=TODAY,
    )
    assert verify_document(old, trusted, now=TODAY, revocation=revocation).state is (
        LicenceState.REVOKED
    )
    assert verify_document(new, trusted, now=TODAY, revocation=revocation).state is (
        LicenceState.VALID
    )


def test_an_unsigned_list_cannot_revoke_by_being_placed_in_the_keys_folder(tmp_path) -> None:
    """The list is read from a path, and the path alone gives it no authority."""
    _private, public = keys_for("OMNI-1")
    path = tmp_path / "revoked.json"
    path.write_text(
        json.dumps(
            {
                "format": "omni-revocation",
                "version": 1,
                "key_id": "OMNI-1",
                "payload": {
                    "issued": TODAY.isoformat(),
                    "next_update": NEXT_UPDATE.isoformat(),
                    "revoked_keys": ["OMNI-1"],
                    "revoked_licences": [],
                },
                "signature": "AAAA",
            }
        ),
        encoding="utf-8",
    )
    check = read_revocation_file(path, TrustedKeys.of(public), now=TODAY)
    assert check.state is RevocationState.BAD_SIGNATURE
    assert check.usable is False


def test_the_enforcer_takes_a_revocation_list(tmp_path) -> None:
    """The gate a caller already uses is the place the list is applied."""
    private, public = keys_for("OMNI-1")
    trusted = TrustedKeys.of(public)
    licence_path = tmp_path / "licence.json"
    licence_path.write_bytes(mint(licence("LIC-7"), private["OMNI-1"], key_id="OMNI-1"))
    revocation = verify_revocation(
        list_document(private, signer="OMNI-1", revoked_licences=("LIC-7",)), trusted, now=TODAY
    )
    enforcer = Enforcer.from_file(licence_path, trusted, now=TODAY, revocation=revocation)
    assert enforcer.valid is False
    assert enforcer.check.state is LicenceState.REVOKED
    assert read_licence_file(licence_path, trusted, now=TODAY).state is LicenceState.VALID
