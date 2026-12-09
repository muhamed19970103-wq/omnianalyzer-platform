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
