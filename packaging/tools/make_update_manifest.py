#!/usr/bin/env python3
# ruff: noqa: T201 - this is a command-line tool; printing is its output
r"""Sign (or check) the manifest that tells installations an update exists.

This is the vendor's tool, not the customer's. It runs where the private signing
key lives - offline, on the release machine - and it writes the small JSON file
that the product downloads and verifies.

    # one-time: a keypair, kept offline
    python packaging/tools/make_update_manifest.py keygen --key-id OMNI-2026 --out keys

    # for each release
    python packaging/tools/make_update_manifest.py sign ^
        --archive dist\\OmniAnalyzer-0.2.0.zip ^
        --version 0.2.0 --url https://downloads.example/OmniAnalyzer-0.2.0.zip ^
        --notes "إصلاح الطباعة" --key-id OMNI-2026 --private-key keys\\OMNI-2026.private.pem ^
        --out dist\\update.json

    # what a customer's machine does, here on purpose so it can be checked
    python packaging/tools/make_update_manifest.py verify dist\\update.json ^
        --keys keys --current 0.1.0

Exit codes: 0 success, 1 refusal (the manifest did not verify), 2 bad usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from omni.commercial.signing import sign_payload
from omni.commercial.updates import (
    SIGNED_MANIFEST_VERSION,
    UPDATE_FORMAT,
    UpdateManifest,
    read_signed_manifest,
    sign_manifest,
)
from omni.licensing.keys import TrustedKeys
from omni.licensing.mint import generate_keypair


def _sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest(), path.stat().st_size


def command_keygen(args: argparse.Namespace) -> int:
    """Write a keypair: the public half ships, the private half never leaves."""
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    private_pem, public_pem = generate_keypair()
    private_path = folder / f"{args.key_id}.private.pem"
    public_path = folder / f"{args.key_id}.pub"
    if private_path.exists() and not args.force:
        print(f"{private_path} exists; refusing to overwrite a signing key without --force")
        return 2
    private_path.write_bytes(private_pem)
    public_path.write_bytes(public_pem)
    print(f"private: {private_path}  (keep offline, never commit, never ship)")
    print(f"public : {public_path}  (goes into the installation as <key_id>.pub)")
    return 0


def command_sign(args: argparse.Namespace) -> int:
    """Write the signed manifest for one release."""
    archive = Path(args.archive)
    if not archive.is_file():
        print(f"no archive at {archive}")
        return 2
    digest, size = _sha256(archive)
    if args.sha256 and args.sha256.lower() != digest:
        print(f"--sha256 does not match the file ({digest})")
        return 2
    manifest = UpdateManifest(
        version=args.version,
        url=args.url,
        sha256=digest,
        size=size,
        notes_ar=args.notes,
        channel=args.channel,
        released=args.released,
        min_version=args.min_version,
        file_name=args.file_name or archive.name,
    )
    private_pem = Path(args.private_key).read_bytes()
    document = sign_manifest(manifest, private_pem, key_id=args.key_id)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest: {target}")
    print(f"version : {manifest.version}  size: {size}  sha256: {digest}")
    print("verify it before publishing:")
    print(
        f"  python {Path(__file__).name} verify {target} --keys <keys folder> --current <installed>"
    )
    return 0


def command_verify(args: argparse.Namespace) -> int:
    """Check a manifest the way an installed copy would."""
    trusted = TrustedKeys.from_directory(args.keys)
    checked = read_signed_manifest(Path(args.manifest), trusted, current=args.current)
    print(
        json.dumps(
            {
                "state": checked.state.value,
                "available": checked.available,
                "current": checked.current,
                "key_id": checked.key_id,
                "message": checked.message_ar,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if checked.available else 1


def build_parser() -> argparse.ArgumentParser:
    """The three commands, with the flags each one needs."""
    parser = argparse.ArgumentParser(description="Sign and check OmniAnalyzer update manifests.")
    sub = parser.add_subparsers(dest="command", required=True)

    keygen = sub.add_parser("keygen", help="make a signing keypair")
    keygen.add_argument("--key-id", required=True)
    keygen.add_argument("--out", default="keys")
    keygen.add_argument("--force", action="store_true")
    keygen.set_defaults(func=command_keygen)

    sign = sub.add_parser("sign", help="write the signed manifest for one release")
    sign.add_argument("--archive", required=True)
    sign.add_argument("--version", required=True)
    sign.add_argument("--url", required=True)
    sign.add_argument("--notes", default="")
    sign.add_argument("--min-version", default="")
    sign.add_argument("--channel", default="stable")
    sign.add_argument("--released", default="")
    sign.add_argument("--file-name", default="")
    sign.add_argument("--sha256", default="", help="check the file against a known digest")
    sign.add_argument("--key-id", required=True)
    sign.add_argument("--private-key", required=True)
    sign.add_argument("--out", default="update.json")
    sign.set_defaults(func=command_sign)

    verify = sub.add_parser("verify", help="check a manifest as an installation would")
    verify.add_argument("manifest")
    verify.add_argument("--keys", required=True, help="folder of *.pub files")
    verify.add_argument("--current", required=True, help="the version installed now")
    verify.set_defaults(func=command_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command and return its exit code."""
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())


# Kept importable for the tests: the two names a caller of this tool may want.
__all__ = ["SIGNED_MANIFEST_VERSION", "UPDATE_FORMAT", "sign_payload"]
