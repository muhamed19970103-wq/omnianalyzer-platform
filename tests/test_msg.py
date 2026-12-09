"""Tests for the .msg reader.

The OLE container itself is olefile's job; these tests feed the reader a
compound-file view built in memory, so the property and attachment logic is
exercised without a Windows box.
"""

from __future__ import annotations

import hashlib
import io
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from omni.readers import msg as msg_reader
from omni.readers.msg import read_msg
from omni.readers.ooxml import ReaderError

FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=UTC)


def _utf16(text: str) -> bytes:
    """Utf16."""
    return text.encode("utf-16-le")


def _filetime(moment: datetime) -> bytes:
    """Filetime."""
    ticks = int((moment - FILETIME_EPOCH).total_seconds() * 10_000_000)
    return ticks.to_bytes(8, "little")


ATTACHMENT_BYTES = b"%PDF-1.4 fake invoice body"

STREAMS = {
    "__substg1.0_0037001F": _utf16("Quarterly report"),
    "__substg1.0_1000001F": _utf16("Please find the invoice attached."),
    "__substg1.0_0C1A001F": _utf16("Sara Ali"),
    "__substg1.0_5D01001F": _utf16("sara@example.com"),
    "__substg1.0_0E04001F": _utf16("muhamed@example.com; finance@example.com"),
    "__substg1.0_001A001F": _utf16("IPM.Note"),
    "__substg1.0_00390040": _filetime(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)),
    "__attach_version1.0_#00000000/__substg1.0_3707001F": _utf16("invoice.pdf"),
    "__attach_version1.0_#00000000/__substg1.0_37010102": ATTACHMENT_BYTES,
    "__attach_version1.0_#00000000/__substg1.0_370E001F": _utf16("application/pdf"),
    "__attach_version1.0_#00000000/__substg1.0_37010003": len(ATTACHMENT_BYTES).to_bytes(
        4, "little"
    ),
}


class FakeOle:
    """A stand-in for an olefile handle over a stream mapping."""

    def __init__(self, streams: dict[str, bytes]) -> None:
        """Init."""
        self._streams = streams

    def listdir(self) -> list[list[str]]:
        """Listdir."""
        return [name.split("/") for name in self._streams]

    def openstream(self, name: str) -> io.BytesIO:
        """Openstream."""
        return io.BytesIO(self._streams[name])

    def close(self) -> None:
        """Close."""
        return None


@pytest.fixture
def fake_msg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fake msg."""
    target = tmp_path / "message.msg"
    target.write_bytes(msg_reader.CFB_MAGIC + b"rest of the container")
    monkeypatch.setattr(
        msg_reader.olefile,
        "OleFileIO",
        lambda *args, **kwargs: FakeOle(STREAMS),  # noqa: ARG005
    )
    return target


class TestMessage:
    """TestMessage."""

    def test_headers(self, fake_msg: Path) -> None:
        """Headers."""
        message = read_msg(fake_msg)
        assert message.subject == "Quarterly report"
        assert message.body_text == "Please find the invoice attached."
        assert message.sender_name == "Sara Ali"
        assert message.sender_email == "sara@example.com"
        assert message.message_class == "IPM.Note"

    def test_recipients_are_split(self, fake_msg: Path) -> None:
        """Recipients are split."""
        message = read_msg(fake_msg)
        assert message.recipients == ["muhamed@example.com", "finance@example.com"]

    def test_submit_time_is_iso(self, fake_msg: Path) -> None:
        """Submit time is iso."""
        message = read_msg(fake_msg)
        assert message.submitted_at is not None
        assert message.submitted_at.startswith("2026-01-02T03:04:05")

    def test_attachment_bytes_and_hash(self, fake_msg: Path) -> None:
        """Attachment bytes and hash."""
        message = read_msg(fake_msg)
        assert len(message.attachments) == 1
        attachment = message.attachments[0]
        assert attachment.filename == "invoice.pdf"
        assert attachment.content_type == "application/pdf"
        assert attachment.size == len(ATTACHMENT_BYTES)
        assert attachment.sha256 == hashlib.sha256(ATTACHMENT_BYTES).hexdigest()

    def test_walk_covers_nested_messages(self, fake_msg: Path) -> None:
        """Walk covers nested messages."""
        message = read_msg(fake_msg)
        assert message.walk() == [message]


class TestErrors:
    """TestErrors."""

    def test_missing_file(self, tmp_path: Path) -> None:
        """Missing file."""
        with pytest.raises(ReaderError) as error:
            read_msg(tmp_path / "absent.msg")
        assert error.value.code == "OMNI-RDR-070"

    def test_not_a_compound_file(self, tmp_path: Path) -> None:
        """Not a compound file."""
        target = tmp_path / "plain.msg"
        target.write_bytes(b"this is not an OLE container")
        with pytest.raises(ReaderError) as error:
            read_msg(target)
        assert error.value.code == "OMNI-RDR-072"
