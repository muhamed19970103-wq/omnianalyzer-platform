"""P15-6: the parser either reads the file or refuses it with a typed error.

The contract under fuzz is narrow and it is the one that matters in the field:
whatever bytes arrive, ``load_table`` returns a dataset or raises ``OmniError``.
A bare ``StopIteration``, ``IndexError`` or ``UnicodeDecodeError`` escaping to the
UI is a crash with a stack trace, not a message a user can act on.

The runs are bounded (a fixed corpus plus a fixed number of seeded mutants), so
this file is safe to run in CI on every push.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from tests.fuzz.corpus import NAMED, mutations

from omni.api import load_table, preview_file
from omni.core.exceptions import OmniError, OmniValueError


def _write(folder: Path, name: str, payload: bytes) -> Path:
    path = folder / f"{name}.csv"
    path.write_bytes(payload)
    return path


def _load(path: Path) -> tuple[str, object]:
    """Load a file and say whether it was read or refused, without swallowing a crash."""
    try:
        return "accepted", load_table(path)
    except OmniError as refusal:
        return "refused", refusal


@pytest.mark.parametrize("name", sorted(NAMED))
def test_named_hostile_input_fails_cleanly(tmp_path: Path, name: str) -> None:
    """Every named case is either read or refused with OmniError, never a bare crash."""
    path = _write(tmp_path, name, NAMED[name])
    outcome, result = _load(path)
    if outcome == "refused":
        assert result.code.startswith("OMNI-")  # type: ignore[attr-defined]
        assert result.context.get("path") == str(path)  # type: ignore[attr-defined]
    else:
        assert result.row_count >= 0  # type: ignore[attr-defined]


@pytest.mark.parametrize("name", sorted(NAMED))
def test_preview_never_raises_on_hostile_input(tmp_path: Path, name: str) -> None:
    """The preview answers with a report or a written refusal, never with a crash.

    The contract changed on 9 December: ``preview`` is a gate, not only a probe.
    A file that cannot be imported is refused with a coded, Arabic, actionable
    ``OmniValueError``; that refusal is part of the contract. Any other exception
    (``MemoryError``, ``BadZipFile``, ``struct.error``, ``RecursionError``,
    ``UnicodeDecodeError``, ...) is still a failure: a stack trace is not an answer.
    """
    path = _write(tmp_path, name, NAMED[name])
    try:
        preview = preview_file(path)
    except OmniValueError as error:
        assert error.code.startswith("OMNI-")  # noqa: PT017  # the contract accepts either branch, a coded refusal or a preview
        assert error.message.strip()  # noqa: PT017  # the contract accepts either branch, a coded refusal or a preview
        assert any("\u0600" <= ch <= "\u06ff" for ch in error.message)  # noqa: PT017  # the contract accepts either branch, a coded refusal or a preview
        if name == "blank_lines_only":
            assert error.code == "OMNI-IO-011"  # noqa: PT017  # the contract accepts either branch, a coded refusal or a preview
    else:
        assert preview.kind
        assert preview.row_count >= 0


# CI raises this so the fuzz job covers more ground than the everyday run; the
# corpus is seeded, so a larger count is a superset and a failure stays replayable.
CASES = int(os.environ.get("OMNI_FUZZ_CASES", "200"))


def test_seeded_mutants_fail_cleanly(tmp_path: Path) -> None:
    """Deterministic mutants (200 by default): same contract as the named cases."""
    accepted = 0
    refused = 0
    for name, payload in mutations(count=CASES):
        outcome, _ = _load(_write(tmp_path, name, payload))
        refused += outcome == "refused"
        accepted += outcome == "accepted"
    assert accepted + refused == CASES
    assert refused > 0, "the mutator stopped producing input the parser rejects"


def test_empty_file_is_refused_not_crashed(tmp_path: Path) -> None:
    """Regression: an empty file used to escape as a bare StopIteration."""
    path = _write(tmp_path, "empty", b"")
    with pytest.raises(OmniError) as caught:
        load_table(path)
    assert caught.value.code == "OMNI-PARSE-001"
    assert "header" in caught.value.context.get("detail", "")


def test_duplicate_column_names_are_refused_not_crashed(tmp_path: Path) -> None:
    """Regression: three columns named "a" escaped as a bare KeyError from the schema."""
    path = _write(tmp_path, "dup", b"a,a,a\n1,2,3\n")
    with pytest.raises(OmniError) as caught:
        load_table(path)
    assert caught.value.code == "OMNI-PARSE-001"
    assert "duplicate column names: a" in caught.value.context.get("detail", "")


def test_a_header_line_beyond_the_csv_limit_is_refused_not_crashed(tmp_path: Path) -> None:
    """Regression: a 500 KB single line escaped as _csv.Error from the header peek."""
    path = _write(tmp_path, "wide", b"x" * 500_000)
    with pytest.raises(OmniError) as caught:
        load_table(path)
    assert caught.value.code == "OMNI-PARSE-001"
