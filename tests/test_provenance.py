"""Tests for the provenance record and its invariants."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from tests.factories import cell_location, method, provenance, source_ref

from omni.provenance.models import (
    REVIEW_THRESHOLD,
    Confidence,
    ConfidenceBasis,
    Method,
    PageLocation,
    Provenance,
    confidence_from_signals,
)


def test_valid_provenance_hashes_and_traces() -> None:
    record = provenance()
    assert len(record.content_hash) == 64
    trace = record.one_click_trace()
    assert trace["value_id"] == "value-1"
    assert trace["sources"][0]["sha256"] == "0" * 63 + "1"
    assert trace["method"]["name"] == "direct_read"
    assert trace["confidence"]["review_required"] is False


def test_content_hash_is_stable_and_sensitive() -> None:
    first = provenance()
    second = provenance()
    assert first.content_hash == second.content_hash
    changed = provenance(value_id="value-2")
    assert changed.content_hash != first.content_hash


def test_provenance_requires_a_source() -> None:
    with pytest.raises(ValidationError):
        provenance(sources=[])


def test_provenance_rejects_duplicate_source_ids() -> None:
    with pytest.raises(ValidationError, match="unique"):
        provenance(sources=[source_ref("a"), source_ref("a")])


def test_provenance_rejects_bad_hash() -> None:
    with pytest.raises(ValidationError):
        source_ref(sha256="not-a-hash")


def test_integrity_verified_requires_timestamp() -> None:
    with pytest.raises(ValidationError, match="integrity_verified_at"):
        source_ref(integrity="verified")


def test_confidence_below_threshold_forces_review() -> None:
    with pytest.raises(ValidationError, match="review_required"):
        Confidence(score=REVIEW_THRESHOLD - 0.01, basis=ConfidenceBasis.STATISTICAL)


def test_confidence_exact_must_be_certain() -> None:
    with pytest.raises(ValidationError, match=r"score >= 0\.99"):
        Confidence(score=0.95, basis=ConfidenceBasis.EXACT)


def test_computed_value_needs_transformations() -> None:
    with pytest.raises(ValidationError, match="transformation"):
        provenance(method=method(name=Method.COMPUTATION))


def test_join_needs_two_sources() -> None:
    with pytest.raises(ValidationError, match="at least two sources"):
        provenance(
            method=method(name=Method.JOIN),
            transformation_ids=["t1"],
        )


def test_ocr_cannot_claim_exact_basis() -> None:
    with pytest.raises(ValidationError, match="cannot claim basis='exact'"):
        provenance(
            method=method(name=Method.OCR, tool="paddleocr", tool_version="2.8.1"),
            location=PageLocation(page=1),
            confidence=Confidence(score=1.0, basis=ConfidenceBasis.EXACT),
        )


def test_ocr_with_model_score_works_and_flags_review() -> None:
    record = provenance(
        method=method(name=Method.OCR, tool="paddleocr", tool_version="2.8.1"),
        location=PageLocation(page=1),
        confidence=Confidence(score=0.72, basis=ConfidenceBasis.MODEL_SCORE, review_required=True),
    )
    assert record.needs_review() is True
    assert record.one_click_trace()["confidence"]["review_required"] is True


def test_ocr_must_point_at_page_or_text_span() -> None:
    with pytest.raises(ValidationError, match="page or a text span"):
        provenance(
            method=method(name=Method.OCR),
            location=cell_location(),
            confidence=Confidence(
                score=0.8, basis=ConfidenceBasis.MODEL_SCORE, review_required=True
            ),
        )


def test_confidence_from_signals_takes_the_minimum() -> None:
    confidence = confidence_from_signals(
        basis=ConfidenceBasis.CROSS_CHECKED,
        signals={"ocr_score": 0.97, "checksum": 0.61},
    )
    assert confidence.score == 0.61
    assert confidence.review_required is True
    assert list(confidence.signals) == ["checksum", "ocr_score"]


def test_confidence_from_signals_rejects_empty_and_out_of_range() -> None:
    with pytest.raises(ValueError, match="at least one signal"):
        confidence_from_signals(basis=ConfidenceBasis.HEURISTIC, signals={})
    with pytest.raises(ValueError, match="outside"):
        confidence_from_signals(basis=ConfidenceBasis.HEURISTIC, signals={"x": 1.5})


def test_provenance_is_frozen() -> None:
    record = provenance()
    with pytest.raises(ValidationError):
        record.value_id = "other"  # type: ignore[misc]


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**provenance().model_dump(mode="json"), "extra": 1})
