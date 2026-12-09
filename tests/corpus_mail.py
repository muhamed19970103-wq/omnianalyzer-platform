"""Generate mail samples: a message with a file, a nested message, and a zip of mail."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from omni.readers.mail import write_eml


def build_mail(root: Path) -> dict[str, Path]:
    """Write the mail samples and return their paths."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)

    inner = root / "inner.eml"
    write_eml(
        inner,
        subject="Inner: credit note",
        body="The credit note is attached.",
        attachments={"credit.pdf": b"%PDF-1.4 inner credit note"},
    )

    zipped = root / "bundle.zip"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("third.eml", (root / "inner.eml").read_bytes())
    zipped.write_bytes(buffer.getvalue())

    outer = root / "outer.eml"
    write_eml(
        outer,
        subject="Invoice 20260042",
        body="Please find the invoice, the credit note and the bundle.",
        attachments={
            "invoice.pdf": b"%PDF-1.4 invoice 410.40",
            "inner.eml": inner.read_bytes(),
            "bundle.zip": zipped.read_bytes(),
        },
    )
    return {"outer": outer, "inner": inner, "zip": zipped}


def build_deep_chain(root: Path, depth: int = 6) -> Path:
    """A message that nests one message per level, past the reader's limit."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    current = root / "level0.eml"
    write_eml(current, subject="level 0", body="bottom")
    for level in range(1, depth + 1):
        next_path = root / f"level{level}.eml"
        write_eml(
            next_path,
            subject=f"level {level}",
            body=f"level {level} body",
            attachments={f"level{level - 1}.eml": current.read_bytes()},
        )
        current = next_path
    return current
