"""PDF export through the same document the reader would open in Word.

Arabic shaping and bidirectional reordering are a text-layout job, so the PDF
is produced by converting the Word export with LibreOffice rather than by
drawing glyphs here. The converter is run headless with a private profile, and
its output is checked before the path is returned.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from omni.reporting.model import Report, ReportError
from omni.reporting.word import to_docx

__all__ = ["to_pdf"]

PROFILE_PREFIX = "omni-libreoffice-"


def to_pdf(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a PDF, or refuse with the reason."""
    converter = shutil.which("soffice") or shutil.which("libreoffice")
    if converter is None:
        raise ReportError("soffice is not installed; PDF export has no converter")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    docx = to_docx(report, target.with_suffix(".docx"), lang=lang)
    profile = tempfile.mkdtemp(prefix=PROFILE_PREFIX)
    command = [
        converter,
        f"-env:UserInstallation=file://{profile}",
        "--headless",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        str(target.parent),
        str(docx),
    ]
    done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        command, capture_output=True, text=True, timeout=300, check=False
    )
    produced = target.parent / (docx.stem + ".pdf")
    if done.returncode != 0 or not produced.exists():
        raise ReportError(f"PDF conversion failed: {done.stderr.strip()[:400]}")
    if produced != target:
        produced.replace(target)
    if target.stat().st_size == 0:
        raise ReportError("PDF conversion produced an empty file")
    return target
