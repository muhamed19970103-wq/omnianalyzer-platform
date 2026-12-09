"""The trust vocabulary: kinds, scores, and the record behind a number."""

from __future__ import annotations

import pytest

from omni.trust import (
    Confidence,
    Provenance,
    ValueKind,
    kind_from_origin,
    kind_label,
    kind_tone,
)


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("cell", ValueKind.FACT),
        ("source", ValueKind.FACT),
        ("extracted", ValueKind.FACT),
        ("computed", ValueKind.COMPUTED),
        ("aggregate", ValueKind.COMPUTED),
        ("suggestion", ValueKind.SUGGESTION),
        ("model", ValueKind.SUGGESTION),
        ("", ValueKind.UNKNOWN),
        (None, ValueKind.UNKNOWN),
        ("something nobody declared", ValueKind.UNKNOWN),
    ],
)
def test_an_origin_word_names_its_kind(origin: str | None, expected: ValueKind) -> None:
    assert kind_from_origin(origin) is expected


def test_an_unrecognised_origin_is_never_guessed() -> None:
    assert kind_from_origin("half-known") is ValueKind.UNKNOWN
    assert kind_label(ValueKind.UNKNOWN) == "غير معروف"
    assert kind_tone(ValueKind.UNKNOWN) == "neutral"


def test_every_kind_has_a_word_and_a_tone() -> None:
    for kind in ValueKind:
        assert kind_label(kind)
        assert kind_tone(kind) in {"neutral", "info", "warning"}


def test_a_value_without_a_score_says_so() -> None:
    empty = Confidence()
    assert empty.has_score is False
    assert empty.percent is None
    assert empty.tone == ""


@pytest.mark.parametrize(
    ("score", "percent", "tone"),
    [
        (0.9, "90%", "success"),
        (0.8, "80%", "success"),
        (0.6, "60%", "warning"),
        (0.1, "10%", "danger"),
    ],
)
def test_a_real_score_is_reported_with_its_tone(score: float, percent: str, tone: str) -> None:
    confidence = Confidence(score, "محرك القواعد")
    assert confidence.has_score is True
    assert confidence.percent == percent
    assert confidence.tone == tone


def test_a_score_outside_the_range_is_refused() -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        Confidence(1.5)


def test_the_popover_lines_carry_the_source_the_steps_and_the_score() -> None:
    record = Provenance(
        kind=ValueKind.COMPUTED,
        source="ورقة قيود • خلية D12",
        steps=("قراءة الملف", "جمع المدين"),
        confidence=Confidence(0.87, "محرك القواعد"),
    )
    lines = record.lines()
    assert lines[0] == "النوع: محسوب"
    assert "المصدر: ورقة قيود • خلية D12" in lines
    assert "1. قراءة الملف" in lines
    assert "2. جمع المدين" in lines
    assert "درجة الثقة: 87% (محرك القواعد)" in lines


def test_an_unscored_number_says_there_is_no_score() -> None:
    lines = Provenance(kind=ValueKind.FACT, source="خلية").lines()
    assert any("بدون درجة" in line for line in lines)
    assert not any("%" in line for line in lines)


def test_a_record_without_a_source_is_marked_as_unrecorded() -> None:
    lines = Provenance().lines()
    assert "المصدر: غير مسجَّل" in lines


def test_the_chart_boxes_are_named_when_they_exist() -> None:
    record = Provenance(boxes=(("column", (0.1, 0.2, 0.3, 0.4)),))
    assert record.has_boxes is True
    assert any("المنطقة على الرسم: column" in line for line in record.lines())
    assert Provenance().has_boxes is False


def test_the_record_as_data_is_plain_json_shaped() -> None:
    payload = Provenance(
        kind=ValueKind.SUGGESTION,
        source="اقتراح تصنيف",
        steps=("قاعدة 7",),
        confidence=Confidence(0.4, "نموذج"),
        boxes=(("bar", (0.0, 0.0, 1.0, 1.0)),),
    ).as_dict()
    assert payload["kind"] == "suggestion"
    assert payload["steps"] == ["قاعدة 7"]
    assert payload["confidence"] == 0.4
    assert payload["confidence_source"] == "نموذج"
    assert payload["boxes"] == [["bar", [0.0, 0.0, 1.0, 1.0]]]
