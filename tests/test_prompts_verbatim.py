"""The eighteen prompts are the only statement of the 171 items.

The document is a verbatim record, so the test checks the record and not the
prose: the bytes after the sentinel line must hash to the digest the header
names. An edit to the text, an "improved" wording, a translated sentence or a
reformatted table all fail here, which is the point.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

DOCUMENT = Path(__file__).resolve().parents[1] / "docs" / "prompts-18-verbatim.md"
SENTINEL = b"<!-- VERBATIM-BEGIN -->\n"


def _split() -> tuple[str, bytes]:
    raw = DOCUMENT.read_bytes()
    head, marker, body = raw.partition(SENTINEL)
    assert marker, "the verbatim sentinel line is missing"
    return head.decode("utf-8"), body


def test_the_verbatim_text_is_byte_identical_to_what_arrived() -> None:
    head, body = _split()
    recorded = re.search(r"sha256 للنص المنقول: `([0-9a-f]{64})`", head)
    assert recorded, "the header must name the sha256 of the verbatim text"
    assert hashlib.sha256(body).hexdigest() == recorded.group(1), (
        "the prompt text was edited; it is a verbatim record and must stay as it arrived"
    )


def test_the_one_redaction_is_named_and_the_digest_before_it_is_kept() -> None:
    """A redaction is allowed only when the header names it and keeps the old digest."""
    head, body = _split()
    redaction = re.search(r"تنازل مقصود:.*?`([0-9a-f]{64})`", head, flags=re.S)
    assert redaction, "the header must name the redaction and the digest before it"
    before = redaction.group(1)
    assert before == "48a11ec267f0630a413f5b22c468d9a4b55d578d5b273b9c7b21bd3cb9a3bbe6", (
        "the digest recorded for the text as it arrived is not the one measured"
    )
    assert hashlib.sha256(body).hexdigest() != before, (
        "the file claims a redaction but the text is byte-identical to what arrived"
    )
    assert "اسم واحد" in head, "the header must say what was removed, not only that something was"
    assert "wamid" in head, "the header must say what was removed, not only that something was"


def test_every_prompt_is_present_and_named() -> None:
    _head, body = _split()
    text = body.decode("utf-8")
    headers = re.findall(r"^===== PROMPT @ ", text, flags=re.M)
    assert len(headers) == 18, f"expected 18 prompts, found {len(headers)}"
    for phase in range(1, 13):
        assert f"PHASE {phase} - " in text, f"Phase {phase} prompt is missing"
    assert "PHASE 13B - " in text
    assert "PHASE 14 - " in text
    assert "PHASE 15 - " in text
