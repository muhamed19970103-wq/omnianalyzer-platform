#!/usr/bin/env python3
# ruff: noqa: T201 - a command-line tool; printing is its output
r"""Mint OmniAnalyzer licences from the vendor's own machine.

This is the vendor's tool. It is not part of the application, it is not shipped
in the installer, and it is the only thing in the repository that needs the
private signing key. It lives here, beside the installer scripts, for the same
reason they do: it runs on the release machine, offline, and never on a
customer's computer.

    # once: the vendor keypair. Keep the .private.pem offline, back it up, never ship it.
    python packaging/tools/vendor_keygen.py init --key-id OMNI-2026 --out keys

    # for each sale
    python packaging/tools/vendor_keygen.py mint ^
        --key-id OMNI-2026 --private-key keys\\OMNI-2026.private.pem ^
        --holder "شركة النيل للمقاولات" --edition professional ^
        --issued 2026-12-01 --expires 2027-12-01 ^
        --out licences\\nile-2027.json --key-out licences\\nile-2027.key

    # check what a file grants before sending it
    python packaging/tools/vendor_keygen.py verify --licence licences\\nile-2027.json --keys keys

The customer receives the ``.json`` file (activation screen: "ملف ترخيص") or the
one-line ``.key`` text (activation screen: "مفتاح التفعيل"). Both carry the same
signed payload; neither needs a network connection to check.

Exit codes: 0 success, 1 the licence did not verify, 2 bad usage.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from omni.commercial.activation import encode_key
from omni.licensing.keys import TrustedKeys
from omni.licensing.mint import generate_keypair, mint
from omni.licensing.models import Edition, LicenceClaims
from omni.licensing.verify import read_licence_file

PUBLIC_SUFFIX = ".pub"
PRIVATE_SUFFIX = ".private.pem"


def _day(text: str) -> date:
    """A date as the licence stores it, or a usage error a human can read."""
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise SystemExit(f"تاريخ غير مقروء: {text!r} (المطلوب YYYY-MM-DD)") from error


def _edition(text: str) -> Edition:
    try:
        return Edition(text.strip().lower())
    except ValueError as error:
        allowed = ", ".join(edition.value for edition in Edition)
        raise SystemExit(f"نسخة غير معروفة: {text!r} (المتاح: {allowed})") from error


def command_init(arguments: argparse.Namespace) -> int:
    """Create the vendor keypair that signs every licence."""
    folder = Path(arguments.out)
    folder.mkdir(parents=True, exist_ok=True)
    private_path = folder / f"{arguments.key_id}{PRIVATE_SUFFIX}"
    public_path = folder / f"{arguments.key_id}{PUBLIC_SUFFIX}"
    if private_path.exists() and not arguments.force:
        print(f"الملف موجود بالفعل: {private_path} (استخدم --force لو متأكد إنك عايز مفتاح جديد)")
        return 2
    private_pem, public_pem = generate_keypair()
    private_path.write_bytes(private_pem)
    private_path.chmod(0o600)
    public_path.write_bytes(public_pem)
    print(f"المفتاح الخاص: {private_path}")
    print("  يتقرأ من غير إنترنت، وما يتشحنش أبدًا")
    print(f"المفتاح العام: {public_path}")
    print("  ده اللي يتنسخ في مجلد مفاتيح العميل أو في متغيّر البيئة")
    print(f"رقم المفتاح: {arguments.key_id}")
    return 0


def command_mint(arguments: argparse.Namespace) -> int:
    """Sign a licence for one customer."""
    issued = _day(arguments.issued)
    expires = _day(arguments.expires)
    if expires <= issued:
        print("تاريخ الانتهاء لازم يكون بعد تاريخ الإصدار")
        return 2
    private_pem = Path(arguments.private_key).read_bytes()
    licence_id = arguments.licence_id or f"LIC-{issued:%Y%m%d}-{expires:%Y%m%d}"
    licence = LicenceClaims(
        licence_id=licence_id,
        holder=arguments.holder.strip(),
        edition=_edition(arguments.edition),
        issued=issued,
        expires=expires,
        extra_features=tuple(arguments.feature or ()),
    )
    if not licence.holder:
        print("لازم اسم الجهة صاحبة الترخيص")
        return 2
    document = mint(licence, private_pem, key_id=arguments.key_id)
    target = Path(arguments.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(document)
    print(f"ملف الترخيص: {target}")
    print(f"رقم الترخيص: {licence_id}")
    print(f"الجهة: {licence.holder} - النسخة: {licence.edition.value}")
    print(f"من {issued.isoformat()} إلى {expires.isoformat()}")
    if arguments.key_out:
        key_text = encode_key(licence, private_pem, key_id=arguments.key_id)
        key_path = Path(arguments.key_out)
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_text(key_text + os.linesep, encoding="utf-8")
        print(f"مفتاح التفعيل (سطر واحد): {key_path}")
    return 0


def command_verify(arguments: argparse.Namespace) -> int:
    """Check a licence the way a customer's machine will."""
    trusted = TrustedKeys.from_directory(arguments.keys)
    check = read_licence_file(arguments.licence, trusted)
    report = check.to_dict()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not check.usable:
        print(f"الترخيص مرفوض: {check.message_ar}", file=sys.stderr)
        return 1
    return 0


def command_features(_arguments: argparse.Namespace) -> int:
    """What each edition grants, so a quote names the right one."""
    from omni.licensing.editions import EDITION_FEATURES  # noqa: PLC0415 - only this command needs it

    for edition, features in EDITION_FEATURES.items():
        names = ", ".join(sorted(feature.value for feature in features))
        print(f"{edition.value:14s} {names}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The three commands, with every argument a licence needs."""
    parser = argparse.ArgumentParser(
        prog="vendor_keygen",
        description="مولّد مفاتيح وتراخيص OmniAnalyzer (أداة البائع، مش جزء من التطبيق)",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="إنشاء زوج مفاتيح البائع")
    init.add_argument("--key-id", required=True, help="رقم المفتاح، مثل OMNI-2026")
    init.add_argument("--out", required=True, help="مجلد المفاتيح")
    init.add_argument("--force", action="store_true", help="الكتابة فوق مفتاح موجود")
    init.set_defaults(handler=command_init)

    mint_parser = commands.add_parser("mint", help="إصدار ترخيص موقَّع لجهة واحدة")
    mint_parser.add_argument("--key-id", required=True)
    mint_parser.add_argument("--private-key", required=True, help="ملف المفتاح الخاص")
    mint_parser.add_argument("--holder", required=True, help="اسم الجهة صاحبة الترخيص")
    mint_parser.add_argument(
        "--edition", default="professional", help="trial, standard, professional, enterprise"
    )
    mint_parser.add_argument("--issued", required=True, help="YYYY-MM-DD")
    mint_parser.add_argument("--expires", required=True, help="YYYY-MM-DD")
    mint_parser.add_argument("--feature", action="append", help="ميزة إضافية فوق النسخة (تتكرر)")
    mint_parser.add_argument("--licence-id", default="", help="رقم الترخيص (افتراضيًا من التواريخ)")
    mint_parser.add_argument("--out", required=True, help="ملف الترخيص .json")
    mint_parser.add_argument("--key-out", default="", help="ملف مفتاح التفعيل بسطر واحد")
    mint_parser.set_defaults(handler=command_mint)

    verify = commands.add_parser("verify", help="فحص ترخيص زي ما جهاز العميل بيفحصه")
    verify.add_argument("--licence", required=True)
    verify.add_argument("--keys", required=True, help="مجلد المفاتيح العامة")
    verify.set_defaults(handler=command_verify)

    features = commands.add_parser("features", help="الميزات في كل نسخة")
    features.set_defaults(handler=command_features)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command and return the exit code."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    handler = arguments.handler
    code: int = handler(arguments)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
