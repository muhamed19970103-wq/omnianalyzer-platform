"""Phase 4 unit tests: number normalisation, row layout, review, worker isolation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.extract.documents import extract_fields, recover_decimals
from omni.extract.models import BBox, ExtractedValue, TextLine, Word
from omni.extract.normalize import (
    digits_in,
    parse_amount,
    parse_date_iso,
    reversed_arabic_amount,
    similarity,
    unify_arabic,
)
from omni.extract.review import build_review_queue
from omni.extract.workers import TASKS, run_isolated


def _value(field: str, value: str, confidence: float = 0.8) -> ExtractedValue:
    return ExtractedValue(field=field, value=value, confidence=confidence, method="text")


class TestNormalize:
    """The number rules the whole extractor leans on."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("410.40", "410.40"),
            ("٤١٠.٤٠", "410.40"),
            ("1,234.50", "1234.50"),
            ("1.234,50", "1234.50"),
            ("(120.00)", "-120.00"),
            ("-120.00", "-120.00"),
            ("360", "360"),
            ("", None),
        ],
    )
    def test_parse_amount(self, text: str, expected: str | None) -> None:
        """Arabic-Indic digits, both separator conventions, and parentheses."""
        parsed = parse_amount(text)
        if expected is None:
            assert parsed is None
        else:
            assert parsed == Decimal(expected)

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("\u200f١٢٬٣٤٥٫٦٧\u200f", "12345.67"),  # RLM around the amount
            ("\u2067١٢٬٣٤٥٫٦٧\u2069", "12345.67"),  # bidi isolate around it
            ("١٢٬\u200f٣٤٥٫٦٧", "12345.67"),  # RLM inside the number
            ("١٢٬٣٤٥٫٦٧\u200e", "12345.67"),  # LRM after it
            ("\u061c12,345.67", "12345.67"),  # Arabic letter mark before it
            ("\u202b١٢٬٣٤٥٫٦٧\u202c", "12345.67"),  # an embedding pair
        ],
    )
    def test_a_bidi_mark_does_not_eat_an_amount(self, text: str, expected: str) -> None:
        """Arabic PDFs and Arabic OCR output carry bidi marks around numbers.

        An invisible mark is not a digit, so it must not decide whether the
        number can be read: the amount is either read or reported missing, and
        here it is read.
        """
        assert parse_amount(text) == Decimal(expected)

    def test_a_bidi_mark_does_not_break_a_label_hit(self) -> None:
        """The label and its amount sit on one line, RLM at the start and all."""
        line = TextLine(
            text="\u200fالإجمالي ١٢٬٣٤٥٫٦٧ ج.م\u200f",
            bbox=BBox(x0=10, y0=20, x1=600, y1=40),
            page=1,
        )
        values = extract_fields([line], ["total"], ocr=True, confidences={1: 0.9})
        assert values[0].value == "12345.67"

    def test_reversed_arabic_amount(self) -> None:
        """A generator that shapes Arabic can emit the digits back to front."""
        assert reversed_arabic_amount("٠٤.٠١٤") == Decimal("410.40")

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("2026/01/02", "2026-01-02"),
            ("2026-01-02", "2026-01-02"),
            ("2026.1.2", "2026-01-02"),
            ("nope", None),
        ],
    )
    def test_parse_date_iso(self, text: str, expected: str | None) -> None:
        """Separators vary between documents; the ISO form does not."""
        assert parse_date_iso(text) == expected

    def test_unify_arabic_folds_letter_shapes(self) -> None:
        """Alef and taa marbuta variants must compare equal."""
        assert unify_arabic("مؤسسة النيل") == unify_arabic("مؤسسه النيل")
        assert similarity(unify_arabic("بقالة الأمانة"), unify_arabic("بقاله الامانه")) >= 0.85

    def test_digits_in_keeps_order(self) -> None:
        """Digits are collected in reading order, separators dropped."""
        assert digits_in("رقم 2026-0042") == "20260042"


class TestDecimalRecovery:
    """A lost separator may be restored only when the arithmetic proves it."""

    def test_recovers_when_the_equation_closes(self) -> None:
        """360.00 + 5040.00 = 41040.00 closes after shifting both by two places."""
        values = [
            _value("subtotal", "360.00"),
            _value("tax", "5040.00"),
            _value("total", "41040.00"),
        ]
        updated, check = recover_decimals(values)
        assert check is not None
        assert check["check"] == "decimal_recovery"
        by_name = {value.field: value for value in updated}
        assert by_name["tax"].value == "50.40"
        assert by_name["total"].value == "410.40"
        assert by_name["subtotal"].value == "360.00"
        assert by_name["tax"].confidence <= 0.5

    def test_leaves_values_alone_when_nothing_closes(self) -> None:
        """A wrong digit is not a lost separator, and is not invented."""
        values = [_value("subtotal", "360.00"), _value("tax", "4.00"), _value("total", "41040.00")]
        updated, check = recover_decimals(values)
        assert check is None
        assert [value.value for value in updated] == ["360.00", "4.00", "41040.00"]

    def test_untouched_when_the_equation_already_closes(self) -> None:
        """No shift is applied to an invoice that is already consistent."""
        values = [_value("subtotal", "360.00"), _value("tax", "50.40"), _value("total", "410.40")]
        _updated, check = recover_decimals(values)
        assert check is None


class TestReviewQueue:
    """Low confidence and failed arithmetic must reach a human."""

    def test_low_confidence_value_is_queued(self) -> None:
        """A value under the threshold is flagged with its reason."""
        items = build_review_queue([_value("total", "410.40", confidence=0.4)], threshold=0.9)
        assert [item.field for item in items] == ["total"]
        assert "confidence" in items[0].reason.lower()

    def test_confident_validated_value_is_not_queued(self) -> None:
        """A clean read stays out of the queue."""
        value = ExtractedValue(
            field="total", value="410.40", confidence=0.95, method="text", validated=True
        )
        assert build_review_queue([value], threshold=0.9) == []


class TestWorkerIsolation:
    """A worker that dies must not take the pipeline with it."""

    def test_echo_round_trip(self) -> None:
        """A healthy task returns its payload."""
        outcome = run_isolated("echo", {"value": 7}, timeout=30)
        assert outcome.ok
        assert outcome.payload["echo"] == 7

    def test_sigkill_is_reported_not_raised(self) -> None:
        """A worker killed with SIGKILL comes back as a failed outcome."""
        outcome = run_isolated("crash_on_purpose", {"signal": 9}, timeout=30)
        assert not outcome.ok
        # POSIX reports the signal as a negative code (-9) or the shell's 128+n
        # (137). Windows has no signals: the process is ended by
        # TerminateProcess and the code comes back as the 9 that was asked for,
        # so all three are the same fact.
        assert outcome.exit_code in {-9, 137, 9}, outcome.exit_code
        assert outcome.seconds < 30

    def test_timeout_kills_the_worker(self) -> None:
        """A worker that overruns is killed and reported as such."""
        outcome = run_isolated("sleep_forever", {}, timeout=2)
        assert not outcome.ok
        assert outcome.killed

    def test_registered_tasks_are_reachable(self) -> None:
        """The tasks these tests use are registered under the names they call."""
        assert {"echo", "crash_on_purpose", "sleep_forever"} <= set(TASKS)


class TestLayoutHelpers:
    """Words are grouped into lines before any field is read."""

    def test_group_lines_keeps_a_row_together(self) -> None:
        """Two words on one baseline become one line."""
        from omni.extract.layout import group_lines

        words = [
            Word(text="Total", bbox=BBox(10, 100, 40, 110), page=0, confidence=0.9),
            Word(text="410.40", bbox=BBox(60, 100, 100, 110), page=0, confidence=0.9),
            Word(text="Other", bbox=BBox(10, 200, 40, 210), page=0, confidence=0.9),
        ]
        lines = group_lines(words)
        assert len(lines) == 2
        assert "410.40" in lines[0].text
