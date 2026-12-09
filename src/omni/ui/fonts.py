"""The bundled IBM Plex families, registered with Qt before the first window.

Both families ship inside the package under ``omni/ui/fonts`` and carry the
SIL Open Font License 1.1 (see ``OFL-plex-sans.txt`` and
``OFL-plex-sans-arabic.txt`` beside the binaries, and
``docs/sources/fonts-ibm-plex.md``). Latin comes from IBM Plex Sans, Arabic
from IBM Plex Sans Arabic, so digits stay Latin and right-to-left runs keep
their own letterforms.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFontDatabase, QGuiApplication

__all__ = ["FAMILIES", "FONT_DIR", "font_files", "register_fonts", "registered_families"]

FONT_DIR = Path(__file__).with_name("fonts")

#: The family names the interface asks for, by script.
FAMILIES: dict[str, str] = {"latin": "IBM Plex Sans", "arabic": "IBM Plex Sans Arabic"}

_registered: list[str] = []


def font_files() -> list[Path]:
    """Every bundled font file, in a stable order."""
    return sorted(FONT_DIR.glob("*.ttf"))


def register_fonts() -> list[str]:
    """Load the bundled files into Qt once and return the family names it saw."""
    if QGuiApplication.instance() is None:  # Qt registers fonts per application
        return []
    if _registered:
        return list(_registered)
    families: list[str] = []
    for path in font_files():
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        for family in QFontDatabase.applicationFontFamilies(font_id):
            if family not in families:
                families.append(family)
    _registered[:] = families
    return list(_registered)


def registered_families() -> dict[str, str]:
    """Which of the bundled families Qt can actually render, by script."""
    available = set(register_fonts())
    return {script: name for script, name in FAMILIES.items() if name in available}
