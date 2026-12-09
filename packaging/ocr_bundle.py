"""Whether this build can carry the OCR engine, and what is missing if it cannot.

An installer that ships without the engine advertises a feature it cannot
deliver, and the user finds out at the moment they need it. The build stops
instead, and says what to do. The decision lives here so a test can hold it; the
spec only acts on it.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["ALLOW_ENV", "REQUIRED_TESSDATA", "VENDOR_FOLDER", "problems"]

#: Where the engine and its language data are expected before a build.
VENDOR_FOLDER = Path("vendor") / "tesseract"

#: The languages the program asks for, plus the script detector Tesseract needs
#: before it can choose between them. A folder with the binary and no ``ara`` is
#: the failure this guards: OCR would answer, and answer in English only.
REQUIRED_TESSDATA = ("ara.traineddata", "eng.traineddata", "osd.traineddata")

#: Set to ``1`` to build without OCR on purpose, for a build that is not an
#: installer. The build then prints what it is missing instead of stopping.
ALLOW_ENV = "OMNI_ALLOW_NO_OCR"

_BINARIES = ("tesseract.exe", "tesseract")


def problems(root: Path) -> list[str]:
    """Everything that would make this build ship a broken OCR, in plain words."""
    folder = root / VENDOR_FOLDER
    if not folder.is_dir():
        return [f"{VENDOR_FOLDER} is missing"]
    found: list[str] = []
    if not any((folder / name).is_file() for name in _BINARIES):
        found.append(f"{VENDOR_FOLDER} has no tesseract.exe")
    found.extend(
        f"{VENDOR_FOLDER}/tessdata/{name} is missing"
        for name in REQUIRED_TESSDATA
        if not (folder / "tessdata" / name).is_file()
    )
    return found
