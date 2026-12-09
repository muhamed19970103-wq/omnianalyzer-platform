"""Prepare a self-contained Tesseract data directory for Arabic + English OCR.

The system Tesseract ships only ``eng``. This script builds ``~/tessdata`` with
``ara`` and ``eng`` plus the output configs (``tsv``, ``hocr``) that live next to
the language files, and prints what it did. It downloads one file from the
official tesseract-ocr repository and copies the rest from the local install.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ARA_URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/ara.traineddata"


def system_tessdata() -> Path | None:
    """Locate the tessdata directory of the installed Tesseract."""
    for pattern in ("/usr/share/tesseract-ocr/*/tessdata", "/usr/share/tessdata"):
        for match in sorted(Path("/").glob(pattern.lstrip("/"))):
            if match.is_dir():
                return match
    return None


def main() -> int:
    """Build the directory and report the result as JSON."""
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "tessdata"
    target.mkdir(parents=True, exist_ok=True)
    actions: list[str] = []
    system = system_tessdata()
    if system is None:
        print(json.dumps({"ok": False, "error": "tesseract data directory not found"}))
        return 1
    for name in ("eng.traineddata", "osd.traineddata", "pdf.ttf"):
        source = system / name
        if source.exists() and not (target / name).exists():
            shutil.copy2(source, target / name)
            actions.append(f"copied {name}")
    for directory in ("configs", "tessconfigs"):
        source = system / directory
        if source.is_dir() and not (target / directory).exists():
            shutil.copytree(source, target / directory)
            actions.append(f"copied {directory}/")
    arabic = target / "ara.traineddata"
    if not arabic.exists():
        urllib.request.urlretrieve(ARA_URL, arabic)
        actions.append(f"downloaded ara.traineddata ({arabic.stat().st_size} bytes)")
    completed = subprocess.run(
        ["tesseract", "--list-langs"],
        capture_output=True,
        text=True,
        env={"TESSDATA_PREFIX": str(target), "PATH": "/usr/bin:/bin"},
        check=False,
    )
    languages = [
        line.strip()
        for line in completed.stdout.splitlines()
        if line.strip() and " " not in line.strip() and not line.strip().endswith(":")
    ]
    print(
        json.dumps(
            {
                "ok": "ara" in languages and "eng" in languages,
                "tessdata": str(target),
                "languages": languages,
                "actions": actions,
            },
            ensure_ascii=False,
        )
    )
    return 0 if "ara" in languages else 1


if __name__ == "__main__":
    raise SystemExit(main())
