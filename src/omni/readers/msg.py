"""Outlook .msg reader built on the raw OLE container.

A .msg file is a compound file: properties live in streams named
``__substg1.0_<propid><proptype>`` and each attachment lives in its own
substorage. Nothing here depends on a Windows library.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import olefile

from omni.readers.ooxml import ReaderError

MAX_DEPTH = 3
CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
CFB_MAGIC_SIZE = 8
FILETIME_SIZE = 8

PROP_SUBJECT = "0037"
PROP_BODY = "1000"
PROP_RTF = "1009"
PROP_SENDER_NAME = "0C1A"
PROP_SENDER_EMAIL = "0C1F"
PROP_SENDER_SMTP = "5D01"
PROP_DISPLAY_TO = "0E04"
PROP_SUBMIT_TIME = "0039"
PROP_CLASS = "001A"
ATTACH_FILENAME = "3707"
ATTACH_DATA = "3701"
ATTACH_MIME = "370E"

STREAM_TYPES = ("001F", "001E", "0102", "0003", "0040")


@dataclass(slots=True)
class MsgAttachment:
    """One attachment, with any messages nested inside it."""

    filename: str
    size: int
    content_type: str | None
    sha256: str
    nested: list[MsgMessage] = field(default_factory=list)


@dataclass(slots=True)
class MsgMessage:
    """The fields of a .msg file that matter to the analyzer."""

    subject: str
    body_text: str
    sender_name: str | None
    sender_email: str | None
    recipients: list[str]
    submitted_at: str | None
    message_class: str | None
    attachments: list[MsgAttachment]
    has_rtf_body: bool = False

    def walk(self) -> list[MsgMessage]:
        """Walk."""
        found = [self]
        for attachment in self.attachments:
            for nested in attachment.nested:
                found.extend(nested.walk())
        return found


def _streams(ole: Any) -> set[str]:
    """Streams."""
    return {"/".join(parts) for parts in ole.listdir()}


def _raw(ole: Any, streams: set[str], directory: str, propid: str) -> bytes | None:
    """Raw."""
    for suffix in STREAM_TYPES:
        name = f"{directory}{propid}{suffix}" if directory else f"__substg1.0_{propid}{suffix}"
        if name in streams:
            with ole.openstream(name) as stream:
                return bytes(stream.read())
    return None


def _text(ole: Any, streams: set[str], propid: str, directory: str = "") -> str | None:
    """Text."""
    for suffix, encoding in (("001F", "utf-16-le"), ("001E", "cp1252")):
        name = f"{directory}{propid}{suffix}" if directory else f"__substg1.0_{propid}{suffix}"
        if name in streams:
            with ole.openstream(name) as stream:
                data = bytes(stream.read())
            return data.decode(encoding, errors="replace").rstrip("\x00").strip()
    return None


def _binary(ole: Any, streams: set[str], propid: str, directory: str) -> bytes | None:
    """Binary."""
    name = f"{directory}{propid}0102"
    if name in streams:
        with ole.openstream(name) as stream:
            return bytes(stream.read())
    return None


def _integer(ole: Any, streams: set[str], propid: str, directory: str) -> int | None:
    """Integer."""
    name = f"{directory}{propid}0003"
    if name in streams:
        with ole.openstream(name) as stream:
            return int.from_bytes(bytes(stream.read(4)), "little")
    return None


def _filetime(ole: Any, streams: set[str], propid: str) -> str | None:
    """Read a FILETIME property as an ISO timestamp in UTC."""
    name = f"__substg1.0_{propid}0040"
    if name not in streams:
        return None
    with ole.openstream(name) as stream:
        raw = stream.read(FILETIME_SIZE)
    if len(raw) < FILETIME_SIZE:
        return None
    ticks = int.from_bytes(raw, "little")
    if ticks == 0:
        return None
    epoch = datetime(1601, 1, 1, tzinfo=UTC)
    moment = epoch + timedelta(microseconds=ticks / 10)
    return moment.isoformat()


def _read_message(ole: Any, depth: int, budget: list[int]) -> MsgMessage:
    """Read message."""
    streams = _streams(ole)
    budget[0] -= 1
    if budget[0] < 0:
        raise ReaderError(
            "the message contains more parts than the reader accepts",
            code="OMNI-RDR-071",
            context={"limit": 200},
        )
    attachments: list[MsgAttachment] = []
    storages = {name.split("/")[0] for name in streams if name.startswith("__attach_version1.0_#")}
    for storage in sorted(storages):
        directory = f"{storage}/__substg1.0_"
        filename = _text(ole, streams, ATTACH_FILENAME, directory) or "(unnamed)"
        data = _binary(ole, streams, ATTACH_DATA, directory) or b""
        size = _integer(ole, streams, ATTACH_DATA, directory) or len(data)
        mime = _text(ole, streams, ATTACH_MIME, directory)
        nested: list[MsgMessage] = []
        is_nested = (
            data[:CFB_MAGIC_SIZE] == CFB_MAGIC
            and filename.lower().endswith(".msg")
            and depth < MAX_DEPTH
        )
        if is_nested:
            nested = [_read_message(olefile.OleFileIO(io.BytesIO(data)), depth + 1, budget)]
        attachments.append(
            MsgAttachment(
                filename=filename,
                size=size,
                content_type=mime,
                sha256=hashlib.sha256(data).hexdigest(),
                nested=nested,
            )
        )
    return MsgMessage(
        subject=_text(ole, streams, PROP_SUBJECT) or "",
        body_text=_text(ole, streams, PROP_BODY) or "",
        sender_name=_text(ole, streams, PROP_SENDER_NAME),
        sender_email=(
            _text(ole, streams, PROP_SENDER_SMTP) or _text(ole, streams, PROP_SENDER_EMAIL)
        ),
        recipients=[
            part.strip()
            for part in (_text(ole, streams, PROP_DISPLAY_TO) or "").replace(";", ",").split(",")
            if part.strip()
        ],
        submitted_at=_filetime(ole, streams, PROP_SUBMIT_TIME),
        message_class=_text(ole, streams, PROP_CLASS),
        attachments=attachments,
        has_rtf_body=any(name.startswith(f"__substg1.0_{PROP_RTF}") for name in streams),
    )


def read_msg(path: Path) -> MsgMessage:
    """Read a .msg file, following .msg attachments inside it."""
    if not path.exists():
        raise ReaderError(
            "the message file does not exist", code="OMNI-RDR-070", context={"path": str(path)}
        )
    if path.read_bytes()[:CFB_MAGIC_SIZE] != CFB_MAGIC:
        raise ReaderError(
            "the file is not an OLE compound file, so it is not a .msg file",
            code="OMNI-RDR-072",
            context={"path": str(path)},
        )
    try:
        ole = olefile.OleFileIO(str(path))
    except Exception as exc:  # a broken container is reported, not raised raw
        raise ReaderError(
            "the .msg container could not be opened",
            code="OMNI-RDR-073",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc
    try:
        return _read_message(ole, 0, [200])
    finally:
        ole.close()
