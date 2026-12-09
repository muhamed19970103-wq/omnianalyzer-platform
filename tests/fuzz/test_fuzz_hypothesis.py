"""Property-based fuzzing: any byte string at all, through the same contract.

The matrix next door is a fixed list of attacks someone thought of. This file is
the other half: Hypothesis generates byte strings the list would never contain,
shrinks a failure to the smallest input that still breaks, and prints it so it can
be replayed.

Bounded on purpose (40 examples per reader, no deadline), because this runs on
every push next to a 3 000-test suite. The JSON reader carries the same two open
defects as the matrix, so it is marked with them rather than excluded: the day
they are fixed, the strict marker fails and the entry comes off.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tests.fuzz.readers import READERS

from omni.core.exceptions import OmniError

TARGETS: tuple[tuple[str, str], ...] = (
    ("read_json", ".json"),
    ("read_generic_xml", ".xml"),
    ("read_eml", ".eml"),
    ("read_msg", ".msg"),
    ("parquet_schema", ".parquet"),
    ("read_workbook", ".xlsx"),
    ("read_docx", ".docx"),
    ("open_document", ".pdf"),
)

#: Empty: DF-01 to DF-03 are closed in commit 556c828, so no reader is allowed a
#: bare exception here any more. A reader that regresses gets an entry again.
OPEN_DEFECTS: dict[str, str] = {}


@pytest.mark.parametrize(("reader", "suffix"), TARGETS, ids=[name for name, _ in TARGETS])
@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(payload=st.binary(max_size=2048))
def test_random_bytes_never_escape_as_a_bare_exception(
    reader: str, suffix: str, payload: bytes, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    """Random bytes are read or refused with a code, never with a stack trace."""
    defect = OPEN_DEFECTS.get(reader)
    if defect is not None:
        request.node.add_marker(pytest.mark.xfail(strict=True, reason=defect))
    path = tmp_path / f"random{suffix}"
    path.write_bytes(payload)
    code = None
    try:
        READERS[reader](path)
    except OmniError as refusal:
        code = refusal.code
    assert code is None or code.startswith("OMNI-")
