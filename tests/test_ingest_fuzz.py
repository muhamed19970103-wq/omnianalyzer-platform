"""Fuzzing the readers: mutated files must fail cleanly or succeed, never crash.

The fuzzer mutates real bytes of a real workbook and a real CSV. The contract is
narrow and checkable: every outcome is either an :class:`OmniError` (a typed,
reported failure) or a successful ingestion. A ``MemoryError``, ``IndexError``,
``RecursionError`` or a segfault is a bug, and this test fails on it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_builder import build_corpus
from omni.core.exceptions import OmniError
from omni.ingest import IngestOptions, ingest
from omni.ingest.sniff import SniffError

FUZZ_CASES = 200


_SEEDS: dict[str, bytes] | None = None


def _seeds() -> dict[str, bytes]:
    """Build the seed bytes once, outside the test signature.

    Keeping them out of the parameters matters: Hypothesis prints the arguments
    of a failing example, and a 5 kB workbook in the signature turns every
    failure report into a 33 kB blob that hides the real error.
    """
    global _SEEDS
    if _SEEDS is None:
        import tempfile

        corpus = build_corpus(Path(tempfile.mkdtemp(prefix="omni-fuzz-")))
        _SEEDS = {
            "xlsx": corpus["clean"].read_bytes(),
            "csv": corpus["arabic_utf8_bom"].read_bytes(),
            "messy": corpus["messy"].read_bytes(),
        }
    return _SEEDS


def _mutate(data: bytes, operations: list[tuple[int, int]]) -> bytes:
    buffer = bytearray(data)
    for position, value in operations:
        if not buffer:
            break
        index = position % len(buffer)
        buffer[index] = value
    return bytes(buffer)


@settings(
    max_examples=FUZZ_CASES,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    kind=st.sampled_from(["xlsx", "csv", "messy"]),
    operations=st.lists(
        st.tuples(st.integers(min_value=0, max_value=10**6), st.integers(0, 255)), max_size=12
    ),
)
def test_mutated_files_never_crash(
    tmp_path: Path, kind: str, operations: list[tuple[int, int]]
) -> None:
    payload = _mutate(_seeds()[kind], operations)
    target = tmp_path / f"fuzzed.{kind}"
    target.write_bytes(payload)
    try:
        result = ingest(target, IngestOptions(password="s3cret-pass"))
    except (OmniError, SniffError):
        return
    assert result.report.source_sha256 == __import__("hashlib").sha256(payload).hexdigest()
