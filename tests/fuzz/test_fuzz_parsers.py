"""P15-15: every reader either reads the file or refuses it with a typed error.

The contract is the one a user feels: whatever bytes arrive, the reader returns
its document or raises ``OmniError`` with a code. A ``UnicodeDecodeError``, a
``RecursionError`` or an ``ArrowInvalid`` reaching the screen is a stack trace,
not a message anyone can act on. The import screen wraps these calls in
``imports.service._guarded``, which is why the user sees Arabic today; the reader
itself still has to hold the contract for every other caller.

The matrix is the whole of ``tests/fuzz/hostile.py``: one valid seed per format,
then structural damage (truncation, flipped header, removed entry, zip bomb,
path traversal, XML entity bomb) and format-specific attacks (100 000-deep JSON,
a 10 000-digit integer, a 3 000-part mail, a self-referencing PDF page tree, a
parquet footer that claims more bytes than the file holds).

Two tests run over that matrix:

* the reader contract, with a wall-clock ceiling per case so a hang shows up as
  a failure rather than a stuck CI job;
* the import screen's contract, which is one Arabic sentence for a file it
  cannot read, and never a traceback.

Cases that still break the reader contract are listed in ``KNOWN_DEFECTS`` and
marked ``xfail(strict=True)``. Strict is the point: the day a fix lands the case
passes, the marker turns that into a failure, and the list cannot quietly go
stale. Each id has a focused test in ``test_fuzz_defects.py``.
"""

from __future__ import annotations

import gc
import time
import warnings
from pathlib import Path

import pytest
from tests.fuzz import hostile
from tests.fuzz.readers import READERS

from omni.api import preview_file
from omni.core.exceptions import OmniError

#: A case that needs longer than this is a hang for the person waiting on it.
CASE_SECONDS = 10.0

ARABIC_LETTERS = set("ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ")

#: Open defects: a bare Python exception still escapes this reader for this case.
#: Every entry names the focused test that reproduces it.
KNOWN_DEFECTS: dict[tuple[str, str], str] = {
    # Empty on purpose. DF-01 to DF-06 were open when this file arrived and are
    # closed in commits 556c828 and 020b68a; a case that breaks the contract
    # again belongs here with its own focused test, and strict xfail is what
    # makes the list impossible to leave stale.
}


MATRIX = hostile.matrix()


def _defect_marks(target_id: str, case: str) -> tuple[pytest.MarkDecorator, ...]:
    defect = KNOWN_DEFECTS.get((target_id, case))
    if defect is None:
        return ()
    return (
        pytest.mark.xfail(
            strict=True,
            reason=f"{defect} open: see tests/fuzz/test_fuzz_defects.py",
        ),
    )


READER_PARAMS = [
    pytest.param(
        target,
        case,
        payload,
        id=f"{target.id}:{case}",
        marks=_defect_marks(target.id, case),
    )
    for target, case, payload in MATRIX
]


@pytest.mark.parametrize(("target", "case", "payload"), READER_PARAMS)
def test_a_reader_reads_the_file_or_refuses_it_with_a_code(
    tmp_path: Path, target: hostile.Target, case: str, payload: bytes
) -> None:
    """No bare exception, no hang: one typed answer per hostile file."""
    path = tmp_path / f"{case}{target.suffix}"
    path.write_bytes(payload)
    started = time.monotonic()
    code = None
    message = ""
    try:
        result = READERS[target.name](path)
    except OmniError as refusal:
        code, message = refusal.code, str(refusal)
        result = None
    spent = time.monotonic() - started
    if code is None:
        assert result is not None
    else:
        assert code.startswith("OMNI-"), f"{target.id}:{case} refused without a code"
        assert message.strip(), f"{target.id}:{case} refused without a message"
    assert spent < CASE_SECONDS, f"{target.id}:{case} took {spent:.1f}s"


def _preview_params() -> list[pytest.ParameterSet]:
    """One preview case per (suffix, case): the screen sees a path, not a reader."""
    seen: set[tuple[str, str]] = set()
    params: list[pytest.ParameterSet] = []
    for target, case, payload in MATRIX:
        key = (target.suffix, case)
        if key in seen:
            continue
        seen.add(key)
        # No xfail here: the screen's wrapper already turns a broken reader into
        # Arabic, so every case reaches this contract even while DF-01..DF-05 are
        # open. The screen's own defect (DF-06, a leaked handle) has its own test
        # in ``test_fuzz_defects.py``, where it is measured directly.
        params.append(pytest.param(target.suffix, case, payload, id=f"{target.suffix}:{case}"))
    return params


@pytest.mark.parametrize(("suffix", "case", "payload"), _preview_params())
def test_the_import_screen_answers_in_arabic(
    tmp_path: Path, suffix: str, case: str, payload: bytes
) -> None:
    """A file the screen cannot read is one Arabic sentence, never a traceback.

    The handle check is here because this project runs on Windows: a preview that
    leaves the user's file open keeps it locked until the garbage collector runs,
    so the file cannot be renamed, moved or deleted by the person who just opened
    it. Collecting inside the test is also what keeps a leak from surfacing as a
    failure in whatever unrelated test happens to run next.
    """
    path = tmp_path / f"{case}{suffix}"
    path.write_bytes(payload)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            report = preview_file(path)
        except ValueError as refusal:
            message = str(refusal)
            assert ARABIC_LETTERS & set(message), (
                f"{suffix}:{case} refused in English: {message[:120]}"
            )
            assert "Traceback" not in message
            assert len(message) > 12
        else:
            assert report.row_count >= 0
            assert report.kind
        gc.collect()
    leaks = [
        warning
        for warning in caught
        if issubclass(warning.category, ResourceWarning) and path.name in str(warning.message)
    ]
    assert not leaks, f"{suffix}:{case} left the file open: {leaks[0].message}"
