"""Fuzz the PDF reader: mutated bytes must produce typed errors, never a crash."""

from __future__ import annotations

import random

import pymupdf
import pytest

from omni.core.exceptions import OmniError
from omni.extract import ExtractOptions, extract_document


def _sample(path) -> None:
    """A small, real PDF to mutate."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((60, 80), "Tax Invoice", fontsize=16)
    page.insert_text((60, 110), "Invoice No: 20260042", fontsize=11)
    page.insert_text((60, 130), "Total: 410.40", fontsize=11)
    document.save(str(path))
    document.close()


@pytest.mark.parametrize("seed", range(20))
def test_mutated_pdf_raises_only_typed_errors(tmp_path, seed: int) -> None:
    """Twenty byte-level mutations either extract or raise an OmniError."""
    sample = tmp_path / f"sample-{seed}.pdf"
    _sample(sample)
    data = bytearray(sample.read_bytes())
    rng = random.Random(seed)
    for _ in range(rng.randint(1, 12)):
        position = rng.randrange(len(data))
        data[position] = rng.randrange(256)
    mutated = tmp_path / f"mutated-{seed}.pdf"
    mutated.write_bytes(bytes(data))
    try:
        extract_document(mutated, ExtractOptions(ocr=False, tables=False))
    except OmniError as exc:
        assert exc.code.startswith("OMNI-EXT"), exc.code
    except Exception as exc:
        raise AssertionError(f"untyped failure {type(exc).__name__}: {exc}") from exc


def test_truncated_pdf_is_a_typed_error(tmp_path) -> None:
    """A file cut in half must be reported, not guessed at."""
    sample = tmp_path / "truncated.pdf"
    _sample(sample)
    data = sample.read_bytes()
    sample.write_bytes(data[: len(data) // 2])
    with pytest.raises(OmniError) as caught:
        extract_document(sample, ExtractOptions(ocr=False))
    assert caught.value.code.startswith("OMNI-EXT")


def test_empty_file_is_a_typed_error(tmp_path) -> None:
    """Zero bytes is a document error with a code, not a traceback."""
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(OmniError) as caught:
        extract_document(empty, ExtractOptions(ocr=False))
    assert caught.value.code.startswith("OMNI-EXT")
