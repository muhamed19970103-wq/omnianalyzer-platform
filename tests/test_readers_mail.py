"""The mail reader: headers, body, attachments, and the mail inside the mail."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_mail import build_deep_chain, build_mail
from omni.readers.mail import MAX_DEPTH, MailError, read_eml, write_eml


@pytest.fixture(scope="module")
def samples(tmp_path_factory) -> dict[str, Path]:
    """The generated mail samples."""
    return build_mail(tmp_path_factory.mktemp("phase5-mail"))


class TestHeadersAndBody:
    """What the message itself says."""

    def test_headers(self, samples) -> None:
        """Subject, sender, recipients and date are read."""
        message = read_eml(samples["outer"])
        assert message.subject == "Invoice 20260042"
        assert "sender@example.test" in message.sender
        assert any("recipient@example.test" in value for value in message.recipients)
        assert message.date.startswith("Tue, 08 Dec 2026")

    def test_body_text(self, samples) -> None:
        """The plain-text body is read without its encoding artefacts."""
        message = read_eml(samples["outer"])
        assert "Please find the invoice" in message.body_text

    def test_source_hash(self, samples) -> None:
        """The message records the hash of the bytes it was read from."""
        import hashlib

        message = read_eml(samples["outer"])
        assert message.source_sha256 == hashlib.sha256(samples["outer"].read_bytes()).hexdigest()


class TestAttachments:
    """Files, and the mail hidden inside them."""

    def test_attachment_list(self, samples) -> None:
        """Three attachments, each with a size and a hash."""
        message = read_eml(samples["outer"])
        assert message.attachment_count == 3
        names = {attachment.filename for attachment in message.attachments}
        assert names == {"invoice.pdf", "inner.eml", "bundle.zip"}
        for attachment in message.attachments:
            assert attachment.size > 0
            assert len(attachment.sha256) == 64

    def test_nested_message_is_a_message(self, samples) -> None:
        """An attached .eml is parsed as a whole message, with its own attachment."""
        message = read_eml(samples["outer"])
        inner = next(item for item in message.attachments if item.filename == "inner.eml")
        assert len(inner.nested) == 1
        nested = inner.nested[0]
        assert nested.subject == "Inner: credit note"
        assert nested.depth == 1
        assert [item.filename for item in nested.attachments] == ["credit.pdf"]

    def test_mail_inside_a_zip(self, samples) -> None:
        """A zip attachment is opened and the mail inside it is read."""
        message = read_eml(samples["outer"])
        bundle = next(item for item in message.attachments if item.filename == "bundle.zip")
        assert len(bundle.nested) == 1
        assert bundle.nested[0].subject == "Inner: credit note"

    def test_walk_reaches_every_message(self, samples) -> None:
        """Walking the tree finds the outer message and both nested ones."""
        message = read_eml(samples["outer"])
        assert len(message.walk()) == 3


class TestLimits:
    """Recursion is bounded, and the bound is stated."""

    def test_deep_chain_stops_at_the_limit(self, tmp_path) -> None:
        """A chain deeper than the limit stops, and the note says where."""
        deepest = build_deep_chain(tmp_path / "deep", depth=MAX_DEPTH + 3)
        message = read_eml(deepest)
        notes = [
            attachment.note
            for nested in message.walk()
            for attachment in nested.attachments
            if attachment.note
        ]
        assert any("recursion stopped" in note for note in notes)

    def test_part_budget_is_enforced(self, tmp_path) -> None:
        """A message with hundreds of parts is refused, not opened."""
        target = tmp_path / "bomb.eml"
        write_eml(
            target,
            subject="many parts",
            body="body",
            attachments={f"file{index}.pdf": b"x" for index in range(260)},
        )
        with pytest.raises(MailError) as caught:
            read_eml(target)
        assert caught.value.code == "OMNI-RDR-031"


class TestErrors:
    """Typed errors for everything the reader cannot do."""

    def test_missing_file(self, tmp_path) -> None:
        """A path that does not exist is reported."""
        with pytest.raises(MailError) as caught:
            read_eml(tmp_path / "absent.eml")
        assert caught.value.code == "OMNI-RDR-033"

    def test_wrong_suffix(self, tmp_path) -> None:
        """A file that is not mail is refused with its suffix in the context."""
        target = tmp_path / "notes.txt"
        target.write_text("hello")
        with pytest.raises(MailError) as caught:
            read_eml(target)
        assert caught.value.code == "OMNI-RDR-034"

    def test_msg_is_sent_to_the_msg_reader(self, tmp_path) -> None:
        """An Outlook .msg is not silently parsed as RFC 822."""
        target = tmp_path / "message.msg"
        target.write_bytes(b"\xd0\xcf\x11\xe0 fake")
        with pytest.raises(MailError) as caught:
            read_eml(target)
        assert caught.value.code == "OMNI-RDR-035"

    def test_broken_message_parses_to_an_empty_message(self, tmp_path) -> None:
        """Bytes that are not a message do not invent headers or a body."""
        target = tmp_path / "broken.eml"
        target.write_bytes(b"\x00\x01\x02 not a message")
        message = read_eml(target)
        assert message.subject == ""
        assert message.body_text.strip() != "Invoice 20260042"
