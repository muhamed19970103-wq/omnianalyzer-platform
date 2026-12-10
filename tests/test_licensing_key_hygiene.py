"""No signing key in the tree, and only the signing side ever asks for one.

A6 says no signing or licence key lives in the repository and the application
embeds only a public key for verification. A test is the only way that stays true
after the next person adds a convenience: the private half is what turns a
verification scheme into a way to mint licences for anyone who reads the source.
"""

from __future__ import annotations

import re
from pathlib import Path

from omni.licensing import TrustedKeys, generate_keypair, read_public_key

ROOT = Path(__file__).resolve().parents[1]

#: The markers a private key is written with, across the formats the toolchain
#: uses. Assembled from two halves so this file does not match its own scan.
_HEAD = "-----BEGIN "
_TAIL = " PRIVATE KEY-----"
PRIVATE_MARKERS = tuple(
    _HEAD + shape + _TAIL for shape in ("", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED ")
)

#: Text files are the ones a key could be pasted into; a PDF or an image is not.
TEXT_SUFFIXES = frozenset(
    {
        ".py",
        ".md",
        ".json",
        ".txt",
        ".toml",
        ".yml",
        ".yaml",
        ".cfg",
        ".ini",
        ".pem",
        ".key",
        ".pub",
    }
)

#: The vendor-side modules that sign, and only them: minting a licence, minting a
#: revocation list, and signing an update manifest. Everything else verifies.
SIGNING_MODULES = frozenset({"mint.py", "revocation.py", "signing.py"})


def text_files() -> list[Path]:
    """Every text file in the tree that a key could be pasted into."""
    return sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_file()
        and path.suffix.lower() in TEXT_SUFFIXES
        and ".git" not in path.parts
        and "__pycache__" not in path.parts
    )


def test_no_private_key_is_committed() -> None:
    """A private key anywhere in the tree fails the build, including in docs."""
    found = []
    for path in text_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:  # an unreadable file is not a key
            continue
        for marker in PRIVATE_MARKERS:
            if marker in text:
                found.append(f"{path.relative_to(ROOT)} holds {marker}")
    assert not found, "private key material in the repository: " + "; ".join(found)


def test_every_shipped_public_key_parses() -> None:
    """A ``.pub`` file that is not a usable key would fail at the customer, not here."""
    for path in sorted(ROOT.rglob("*.pub")):
        if ".git" in path.parts:
            continue
        raw = read_public_key(path.read_text(encoding="utf-8"))
        assert len(raw) == 32, path


def test_only_the_signing_side_reads_a_private_key() -> None:
    """The application verifies; it never loads a private key to do it."""
    readers = sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src").rglob("*.py")
        if "load_pem_private_key" in path.read_text(encoding="utf-8")
    )
    assert {Path(name).name for name in readers} == SIGNING_MODULES, readers


def test_the_trusted_key_folder_holds_no_private_material() -> None:
    """The folder that ships with the product is public keys only, or absent."""
    folder = ROOT / "src" / "omni" / "commercial" / "trusted_keys"
    if not folder.is_dir():
        return
    for path in folder.iterdir():
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not re.search(r"PRIVATE KEY", text), path


def test_a_trusted_set_reads_a_folder_of_public_keys(tmp_path: Path) -> None:
    """The documented rotation shape: one file per key id, nothing else needed."""
    _private, public_pem = generate_keypair()
    (tmp_path / "OMNI-2026.pub").write_text(public_pem.decode("utf-8"), encoding="utf-8")
    trusted = TrustedKeys.from_directory(tmp_path)
    assert trusted.key_ids() == ("OMNI-2026",)
    assert trusted.key("OMNI-2026") is not None
