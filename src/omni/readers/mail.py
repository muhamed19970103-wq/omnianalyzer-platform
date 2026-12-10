"""Read mail files: headers, body, attachments, and the mail inside the mail.

An `.eml` is an RFC 822 message and the standard library parses it. The part that
matters for extraction is recursion: an attached message (`message/rfc822`) is a
whole message of its own, and a zip attachment can hold more of them. This module
follows both, with a depth limit and a part budget so a mail bomb cannot take the
pipeline down.
"""

from __future__ import annotations

import base64
import hashlib
import io
import quopri
import zipfile
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from typing import Any, cast

from omni.core.exceptions import OmniError
from omni.readers import isolate
from omni.readers.bounds import expansion_problem

MAX_DEPTH = 4
MAX_PARTS = 200


class MailError(OmniError):
    """Raised when a mail file cannot be read or recursion hits a limit."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RDR-030", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class Attachment:
    """One attachment: what it is called, what it is, and what is inside it."""

    filename: str
    content_type: str
    size: int
    sha256: str
    nested: tuple[MailMessage, ...] = ()
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "filename": self.filename,
            "content_type": self.content_type,
            "size": self.size,
            "sha256": self.sha256,
            "nested": [message.to_dict() for message in self.nested],
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class MailMessage:
    """One message, with its headers, body and attachments."""

    subject: str = ""
    sender: str = ""
    recipients: tuple[str, ...] = ()
    cc: tuple[str, ...] = ()
    date: str = ""
    body_text: str = ""
    attachments: tuple[Attachment, ...] = ()
    depth: int = 0
    source_sha256: str = ""

    @property
    def attachment_count(self) -> int:
        """Direct attachments, not counting nested mail."""
        return len(self.attachments)

    def walk(self) -> list[MailMessage]:
        """This message and every message nested inside it, depth first."""
        found = [self]
        for attachment in self.attachments:
            for nested in attachment.nested:
                found.extend(nested.walk())
        return found

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "subject": self.subject,
            "sender": self.sender,
            "recipients": list(self.recipients),
            "cc": list(self.cc),
            "date": self.date,
            "body_text": self.body_text,
            "attachments": [attachment.to_dict() for attachment in self.attachments],
            "depth": self.depth,
            "source_sha256": self.source_sha256,
        }


@dataclass(slots=True)
class _Budget:
    """How much recursion is still allowed."""

    parts: int = 0
    limit: int = MAX_PARTS

    def spend(self) -> None:
        """Count one part, and refuse when the budget is gone."""
        self.parts += 1
        if self.parts > self.limit:
            raise MailError(
                "the message has more parts than this reader will open",
                code="OMNI-RDR-031",
                context={"parts": self.parts, "limit": self.limit},
            )


def _decode(payload: bytes) -> str:
    """Decode."""
    for encoding in ("utf-8", "cp1256", "latin-1"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace")


def _body_text(message: EmailMessage) -> str:
    """The plain-text body, falling back to the HTML part with tags stripped."""
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and part.get_filename() is None:
                raw = part.get_payload(decode=True)
                if isinstance(raw, bytes):
                    return _decode(raw).strip()
        for part in message.walk():
            if part.get_content_type() == "text/html" and part.get_filename() is None:
                raw = part.get_payload(decode=True)
                if isinstance(raw, bytes):
                    return _strip_html(_decode(raw)).strip()
        return ""
    raw_payload = message.get_payload(decode=True)
    if not isinstance(raw_payload, bytes):
        plain = message.get_payload()
        return plain.strip() if isinstance(plain, str) else ""
    text = _decode(raw_payload)
    if message.get_content_type() == "text/html":
        return _strip_html(text).strip()
    return text.strip()


def _strip_html(text: str) -> str:
    """Drop tags and collapse whitespace, without pulling in a parser."""
    result: list[str] = []
    inside = False
    for character in text:
        if character == "<":
            inside = True
        elif character == ">":
            inside = False
        elif not inside:
            result.append(character)
    return " ".join("".join(result).split())


def _nested_messages(
    payload: bytes, filename: str, content_type: str, depth: int, budget: _Budget
) -> tuple[tuple[MailMessage, ...], str]:
    """Messages hidden inside an attachment, and a note saying what was done."""
    if depth >= MAX_DEPTH:
        return (), f"recursion stopped at depth {MAX_DEPTH}"
    if content_type == "message/rfc822" or filename.lower().endswith(".eml"):
        budget.spend()
        return (_parse_eml_bytes(payload, depth + 1, budget),), ""
    is_zip = filename.lower().endswith(".zip") or content_type in {
        "application/zip",
        "application/x-zip-compressed",
    }
    if is_zip:
        nested: list[MailMessage] = []
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                for name in archive.namelist():
                    if not name.lower().endswith(".eml"):
                        continue
                    # The zip records the expanded size, so a member that is a
                    # bomb is refused before a byte of it is decompressed: a
                    # 56 KB mail holding a 40 MB member used to peak at 486 MB.
                    problem = expansion_problem(archive.getinfo(name))
                    if problem is not None:
                        # The note is the second half of the pair and it is a string:
                        # a stray comma here made it a one-item tuple, so the reader
                        # handed the caller ``('...',)`` where a sentence was promised.
                        return (), f"a member of the zip attachment is refused: {problem}"
                    budget.spend()
                    nested.append(_parse_eml_bytes(archive.read(name), depth + 1, budget))
        except zipfile.BadZipFile:
            return (), "the zip attachment could not be opened"
        return tuple(nested), "" if nested else "the zip attachment held no mail"
    return (), ""


def _parse_eml_bytes(payload: bytes, depth: int, budget: _Budget) -> MailMessage:
    """Parse one message from bytes, following its attachments."""
    budget.spend()
    try:
        message = BytesParser(policy=policy.default).parsebytes(payload)
    except Exception as exc:
        raise MailError(
            "the message could not be parsed",
            code="OMNI-RDR-032",
            context={"depth": depth, "reason": f"{type(exc).__name__}: {exc}"[:160]},
        ) from exc
    attachments: list[Attachment] = []
    for part in message.iter_attachments():
        budget.spend()
        filename = part.get_filename() or ""
        content_type = part.get_content_type()
        data: bytes = b""
        if part.get_content_maintype() == "message":
            # An attached message has no decodable payload: its payload is the
            # parsed message itself, so it is serialised back to bytes.
            attached = part.get_payload()
            first = attached[0] if isinstance(attached, list) and attached else None
            data = first.as_bytes() if isinstance(first, EmailMessage) else b""
            # The inner message comes back with the part's own transfer encoding
            # still on it, so it is decoded before it is parsed as a message.
            encoding = str(part.get("Content-Transfer-Encoding", "")).lower()
            if encoding == "base64":
                data = base64.b64decode(data, validate=False)
            elif encoding == "quoted-printable":
                data = quopri.decodestring(data)
        else:
            payload_bytes = part.get_payload(decode=True)
            data = payload_bytes if isinstance(payload_bytes, bytes) else b""
        nested, note = _nested_messages(data, filename, content_type, depth, budget)
        attachments.append(
            Attachment(
                filename=filename,
                content_type=content_type,
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                nested=nested,
                note=note,
            )
        )
    return MailMessage(
        subject=str(message.get("Subject", "") or ""),
        sender=str(message.get("From", "") or ""),
        recipients=tuple(str(value) for value in message.get_all("To", []) or []),
        cc=tuple(str(value) for value in message.get_all("Cc", []) or []),
        date=str(message.get("Date", "") or ""),
        body_text=_body_text(message),
        attachments=tuple(attachments),
        depth=depth,
        source_sha256=hashlib.sha256(payload).hexdigest(),
    )


def read_eml(path: Path) -> MailMessage:
    """Read one `.eml` file in a child process, so a bomb stops there."""
    try:
        return cast("MailMessage", isolate.run("read_eml", (Path(path),)))
    except isolate.IsolationError as error:
        raise MailError(
            f"the mail reader stopped without a result: {error}",
            code="OMNI-RDR-036",
            context={"path": str(path)},
        ) from error


def _read_eml_inline(path: Path) -> MailMessage:
    """Read one `.eml` file, following the mail inside its attachments."""
    path = Path(path)
    if not path.exists():
        raise MailError(
            "the mail file does not exist", code="OMNI-RDR-033", context={"path": str(path)}
        )
    if path.suffix.lower() not in {".eml", ".msg"}:
        raise MailError(
            "this reader handles .eml files",
            code="OMNI-RDR-034",
            context={"path": str(path), "suffix": path.suffix},
        )
    if path.suffix.lower() == ".msg":
        raise MailError(
            "Outlook .msg files are read by the msg reader, not this one",
            code="OMNI-RDR-035",
            context={"path": str(path)},
        )
    return _parse_eml_bytes(path.read_bytes(), 0, _Budget())


def write_eml(
    path: Path, *, subject: str, body: str, attachments: dict[str, bytes] | None = None
) -> None:
    """Write a simple message; used by the corpus generator and the tests."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = "sender@example.test"
    message["To"] = "recipient@example.test"
    message["Date"] = "Tue, 08 Dec 2026 05:00:00 +0200"
    message.set_content(body)
    for filename, payload in (attachments or {}).items():
        maintype, _, subtype = ("application", "", "octet-stream")
        guessed = filename.rsplit(".", 1)[-1].lower()
        if guessed == "eml":
            maintype, subtype = "message", "rfc822"
        elif guessed == "zip":
            maintype, subtype = "application", "zip"
        elif guessed == "pdf":
            maintype, subtype = "application", "pdf"
        message.add_attachment(payload, maintype=maintype, subtype=subtype, filename=filename)
    Path(path).write_bytes(message.as_bytes())
