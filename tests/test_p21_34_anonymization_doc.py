"""P21-34: the anonymization procedure documented in docs/ is the one the code runs.

The doc claims specific behaviour (five kinds detected, re-detect returns zero,
names are NOT masked, the record holds hashes and counts only). Each claim is
checked here so the doc cannot drift away from the code silently.
"""

from __future__ import annotations

from pathlib import Path

from omni.security import pii

DOC = Path(__file__).resolve().parents[1] / "docs" / "anonymization.md"

SAMPLE = (
    "عميل: أحمد علي، موبايل 01012345678، بطاقة 4111 1111 1111 1111، "
    "بريد a.ali@example.com، رقم قومي 29807150101234"
)


def test_p21_34_doc_exists_and_names_the_five_kinds() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "`email`" in text
    assert "`eg_phone`" in text
    assert "`eg_national_id`" in text
    assert "`eg_iban`" in text
    assert "`card`" in text
    # The honest limitation must stay in the doc.
    assert "مراجعة يدوية" in text
    assert "مجهول الهوية" in text
    assert "أحمد علي" in text


def test_p21_34_documented_procedure_leaves_no_findings() -> None:
    result = pii.mask(SAMPLE)
    assert set(dict(result.record.counts)) == {"card", "eg_national_id", "eg_phone", "email"}
    assert not pii.detect(result.masked)
    # KEEP_LAST digits stay readable, exactly as the doc says.
    assert "*******5678" in result.masked
    assert "***************1111" in result.masked


def test_p21_34_record_holds_hashes_and_counts_only() -> None:
    result = pii.mask(SAMPLE)
    payload = result.record.to_dict()
    blob = repr(payload)
    for raw in ("01012345678", "4111 1111 1111 1111", "a.ali@example.com", "29807150101234"):
        assert raw not in blob
    assert len(payload["input_sha256"]) == 64
    assert len(payload["output_sha256"]) == 64


def test_p21_34_names_are_not_masked_so_manual_review_is_required() -> None:
    """If this ever fails, pii learned names: update the doc, do not delete the test."""
    result = pii.mask(SAMPLE)
    assert "أحمد علي" in result.masked
