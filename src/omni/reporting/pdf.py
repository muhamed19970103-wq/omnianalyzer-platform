"""PDF export through the same document the reader would open in Word.

Arabic shaping and bidirectional reordering are a text-layout job, so the PDF
is produced by converting the Word export with LibreOffice rather than by
drawing glyphs here. The converter is run headless with a private profile, and
its output is checked before the path is returned.

Both the profile and the intermediate document live in that private folder and
are removed when the export is done: the reader asked for a PDF, so a PDF is
what lands beside their files.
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

#: How long one conversion may take before it is given up on.
CONVERSION_TIMEOUT_SECONDS = 300


def to_pdf(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a PDF, or refuse with the reason."""
    converter = shutil.which("soffice") or shutil.which("libreoffice")
    if converter is None:
        raise ReportError("soffice is not installed; PDF export has no converter")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix=PROFILE_PREFIX))
    try:
        # The Word document is written inside the private folder, not beside the
        # PDF: a reader who asked for report.pdf should not find report.docx there
        # too, and the copy that was converted is the copy that is removed.
        docx = to_docx(report, profile / f"{target.stem}.docx", lang=lang)
        command = [
            converter,
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            str(profile),
            str(docx),
        ]
        done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            command,
            capture_output=True,
            text=True,
            timeout=CONVERSION_TIMEOUT_SECONDS,
            check=False,
        )
        produced = profile / (docx.stem + ".pdf")
        if done.returncode != 0 or not produced.exists():
            raise ReportError(f"PDF conversion failed: {done.stderr.strip()[:400]}")
        if produced.stat().st_size == 0:
            raise ReportError("PDF conversion produced an empty file")
        shutil.move(str(produced), str(target))
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return target
