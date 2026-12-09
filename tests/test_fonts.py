"""The bundled typefaces: present, licensed, and visible to Qt."""

from __future__ import annotations

from omni.ui import fonts
from omni.ui.app import create_app


def test_six_font_files_are_bundled() -> None:
    files = fonts.font_files()
    assert len(files) == 6
    names = {path.name for path in files}
    for stem in ("IBMPlexSans-Regular", "IBMPlexSans-Medium", "IBMPlexSans-SemiBold"):
        assert f"{stem}.ttf" in names
    for stem in ("IBMPlexSansArabic-Regular", "IBMPlexSansArabic-Medium"):
        assert f"{stem}.ttf" in names
    assert "IBMPlexSansArabic-SemiBold.ttf" in names


def test_every_font_file_is_a_real_truetype_file() -> None:
    for path in fonts.font_files():
        head = path.read_bytes()[:4]
        assert head in (b"\x00\x01\x00\x00", b"true", b"ttcf"), path.name
        assert path.stat().st_size > 100_000, path.name


def test_license_files_ship_beside_the_binaries() -> None:
    texts = []
    for name in ("OFL-plex-sans.txt", "OFL-plex-sans-arabic.txt"):
        path = fonts.FONT_DIR / name
        assert path.is_file(), name
        texts.append(path.read_text(encoding="utf-8"))
    for text in texts:
        assert "SIL OPEN FONT LICENSE" in text.upper()
        assert "Version 1.1" in text


def test_qt_registers_both_families() -> None:
    create_app([])
    families = fonts.registered_families()
    assert families == {"latin": "IBM Plex Sans", "arabic": "IBM Plex Sans Arabic"}
