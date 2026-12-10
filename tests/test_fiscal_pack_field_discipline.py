"""Numbers a pack states in prose must also exist in its structure.

A note that repeats a figure the pack holds as a field is a copy, and copies go
stale: move a bracket and the note keeps quoting the old one. These tests read
the shipped packs and fail when a note carries a number the structure no longer
holds, and when a threshold or a cap is not flagged as checked or unchecked.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pytest

from omni.fiscal.incometax import bad_debt_check

ROOT = Path(__file__).resolve().parents[1]
PACKS = {
    "eg-vat": ROOT / "config/packs/eg-vat-2026.json",
    "eg-wht": ROOT / "config/packs/eg-wht-2026.json",
    "eg-income": ROOT / "src/omni/fiscal/data/eg-income-2026.json",
    "eg-income-91": ROOT / "src/omni/fiscal/data/eg-income-91-2005.json",
}

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
#: A number introduced by one of these words may be a reference rather than a
#: figure: an article number, a gazette issue, a decree number or a year.
#:
#: The exemption is deliberately narrow. It only applies to a bare integer right
#: after the word: no decimal point, no percent sign, no scale word (مليار /
#: مليون / ألف) and no currency word after it. So "الحد 300 جنيه طبقًا للمادة 59"
#: still checks 300, while "المادة 59" and "العدد 32" do not. What it cannot tell
#: apart is an article number that is also meant as a figure in the same phrase,
#: such as "المادة 300 جنيه"; reading that needs the sentence parsed, which this
#: test does not do on purpose.
REFERENCE_WORDS = ("المادة", "مادة", "العدد", "بند", "رقم", "القانون", "لسنة", "قرار", "المواد")
CURRENCY_WORDS = ("جنيه", "جنيها", "جنيهًا")
#: A whole run of references, so "المواد 42 و43 و52" leaves nothing behind.
REFERENCE_RUN = re.compile(
    r"(?:المادة|المواد|العدد|بند|رقم|القانون|لسنة|قرار)[\s\u060c,و]*\d[\d\s\u060c,و]*"
)
SCALES = {"مليار": Decimal(10) ** 9, "مليون": Decimal(10) ** 6, "ألف": Decimal(10) ** 3}
NOTE_KEYS = ("note_ar", "statement_ar")


def _pack(name: str) -> dict[str, Any]:
    return json.loads(PACKS[name].read_text(encoding="utf-8"))


def _as_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value.translate(ARABIC_DIGITS).replace(",", ""))
        except InvalidOperation:
            return None
    return None


def _inventory(node: Any, found: set[Decimal] | None = None) -> set[Decimal]:
    """Every number the pack holds as a field, with its percent and fraction forms."""
    found = set() if found is None else found
    if isinstance(node, dict):
        for key, value in node.items():
            if key in NOTE_KEYS or key.endswith("_ar") or key.endswith("_en"):
                continue
            _inventory(value, found)
    elif isinstance(node, list):
        for value in node:
            _inventory(value, found)
    else:
        number = _as_decimal(node)
        if number is not None:
            found.update({number, number * 100, number / 100})
    return found


def _note_numbers(text: str) -> list[tuple[Decimal, str]]:
    out = []
    normalized = REFERENCE_RUN.sub(" ", DATE.sub(" ", text.translate(ARABIC_DIGITS)))
    for match in NUMBER.finditer(normalized):
        raw = match.group(0).replace(",", "")
        try:
            number = Decimal(raw)
        except InvalidOperation:  # pragma: no cover - the regex only matches digits
            continue
        before = normalized[: match.start()].rstrip().split()
        tail = normalized[match.end() : match.end() + 12].lstrip()
        percent = tail.startswith(("%", "٪"))
        scaled = any(tail.startswith(word) for word in SCALES)
        money = any(tail.startswith(word) for word in CURRENCY_WORDS)
        bare_integer = "." not in raw and not percent and not scaled and not money
        if before and before[-1].endswith(REFERENCE_WORDS) and bare_integer:
            continue
        if bare_integer and Decimal(1900) <= number <= Decimal(2100):
            continue
        for word, scale in SCALES.items():
            if tail.startswith(word):
                number *= scale
                break
        out.append((number, match.group(0)))
        if percent:
            out.append((number / 100, match.group(0)))
    return out


def _notes(node: Any) -> list[str]:
    """Every entry note that describes a figure.

    The ``sources`` block is left out on purpose: a note there describes a
    document (its gazette issue, the article numbers a corrigendum rewrites),
    not a figure the pack holds, so its numbers are references by definition.
    """
    out: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "sources":
                continue
            if key in NOTE_KEYS and isinstance(value, str):
                out.append(value)
            else:
                out.extend(_notes(value))
    elif isinstance(node, list):
        for value in node:
            out.extend(_notes(value))
    return out


@pytest.mark.parametrize("name", sorted(PACKS))
def test_every_number_in_a_note_also_exists_in_the_structure(name: str) -> None:
    pack = _pack(name)
    inventory = _inventory(pack)
    stale = []
    for note in _notes(pack):
        for number, raw in _note_numbers(note):
            if number not in inventory:
                stale.append(f"{raw!r} in note {note[:60]!r}")
    assert not stale, "numbers in prose that the structure no longer holds: " + "; ".join(stale)


@pytest.mark.parametrize("name", sorted(PACKS))
def test_no_threshold_is_silent_about_being_checked(name: str) -> None:
    pack = _pack(name)
    for entry in pack.get("thresholds") or ():
        assert "verified" in entry, f"{name} threshold {entry.get('kind')} has no verified flag"
    for rule in pack.get("withholding_rules") or ():
        if "threshold" in rule:
            assert "threshold_verified" in rule, rule["payment_type"]
    for rule in pack.get("rates") or ():
        if "threshold" in rule:
            assert "threshold_verified" in rule, rule["kind"]


def test_a_threshold_from_a_gazette_image_is_not_marked_verified() -> None:
    pack = _pack("eg-wht")
    for rule in pack["withholding_rules"]:
        assert rule["threshold_verified"] is False, rule["payment_type"]


def test_the_bad_debt_cap_is_a_threshold_not_a_rate() -> None:
    pack = _pack("eg-income")
    assert "bad_debt_total_cap" not in {entry["kind"] for entry in pack["rates"]}
    cap = [entry for entry in pack["thresholds"] if entry["kind"] == "bad_debt_total_cap_pct"]
    assert len(cap) == 1
    assert cap[0]["value"] == "1"
    assert "مئوية" in cap[0]["note_ar"]


def test_the_bad_debt_check_still_applies_the_one_percent_cap() -> None:
    within = bad_debt_check(["4000", "5000"], debtors_balance="1000000")
    assert within["total_cap"] == "10000.00"
    assert within["total_cap_pct"] == "1"
    assert within["total_within_cap"] is True
    over = bad_debt_check(["6000", "6000"], debtors_balance="1000000")
    assert over["total_within_cap"] is False


def test_the_scanner_keeps_a_figure_next_to_an_article_reference() -> None:
    """A figure next to an article reference is still checked; the article number is not."""
    numbers = [number for number, _ in _note_numbers("الحد 300 جنيه طبقًا للمادة 59")]
    assert Decimal(300) in numbers
    assert Decimal(59) not in numbers


def test_the_scanner_ignores_a_bare_reference_number() -> None:
    assert _note_numbers("المادة 59 من القانون") == []
    assert _note_numbers("العدد 32 مكرر") == []


def test_the_scanner_reads_a_percentage_and_a_scale_word() -> None:
    assert Decimal("0.2") in [n for n, _ in _note_numbers("20% من الأسهم")]
    assert Decimal(10) ** 9 * 10 in [n for n, _ in _note_numbers("10 مليار جنيه")]


def _threshold_value(pack: dict[str, Any], kind: str) -> Decimal:
    for entry in pack["thresholds"]:
        if entry["kind"] == kind:
            return Decimal(str(entry["value"]))
    raise AssertionError(f"no threshold {kind}")


def _all_prose(pack: dict[str, Any]) -> str:
    return " ".join(_notes(pack))


#: Every duration written out in words must be backed by a field of the same
#: value. The phrase is checked against the pack's prose, and the field against
#: the number the phrase says, so neither side can drift alone. The phrase lives
#: in the rule statement or in a citation that quotes the law; a ``note_ar``
#: points at the field instead of restating it.
BACKED_DURATIONS: tuple[tuple[str, str, Decimal, str], ...] = (
    ("eg-vat", "ثلاث سنوات", Decimal(3), "suspension_max_total_years"),
    ("eg-vat", "السنوات الخمس", Decimal(5), "suspension_disposal_ban_years"),
    ("eg-income", "ستين يومًا", Decimal(60), "real_estate_payment_days"),
)


@pytest.mark.parametrize(("name", "phrase", "expected", "kind"), BACKED_DURATIONS)
def test_a_duration_written_in_words_is_backed_by_a_field(
    name: str, phrase: str, expected: Decimal, kind: str
) -> None:
    pack = _pack(name)
    assert phrase in _all_prose(pack), f"{name} no longer says {phrase!r}"
    assert _threshold_value(pack, kind) == expected


def test_the_one_year_suspension_is_backed_by_its_field() -> None:
    pack = _pack("eg-vat")
    assert "لمدة سنة" in _all_prose(pack)
    assert _threshold_value(pack, "suspension_years") == Decimal(1)


def test_the_ten_million_presumptive_ceiling_is_backed_by_a_band() -> None:
    pack = _pack("eg-income")
    assert "عشرة ملايين" in _all_prose(pack)
    tops = [
        Decimal(str(band.get("max_inclusive") or band.get("max_exclusive")))
        for band in pack["presumptive"]["turnover_bands"]
    ]
    assert max(tops) == Decimal(10) ** 7


def test_the_ten_pound_rounding_step_is_a_field() -> None:
    pack = _pack("eg-income-91")
    assert "عشرة جنيهات" in _all_prose(pack)
    assert Decimal(str(pack["natural_person"]["rounding_step_egp"])) == Decimal(10)


def _note_ar_only(node: Any) -> list[str]:
    """Every ``note_ar`` that describes a figure, with the sources block left out."""
    out: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "sources":
                continue
            if key == "note_ar" and isinstance(value, str):
                out.append(value)
            else:
                out.extend(_note_ar_only(value))
    elif isinstance(node, list):
        for value in node:
            out.extend(_note_ar_only(value))
    return out


@pytest.mark.parametrize("name", sorted(PACKS))
def test_no_note_restates_a_figure_the_structure_holds(name: str) -> None:
    """A note points at the field; it never repeats the figure.

    Two copies of one number drift apart the first time the rate is amended, and
    the copy a reader trusts is the note. ``statement_ar`` is exempt on purpose:
    it is the rule itself, and the forward test above keeps it equal to the field.
    """
    pack = _pack(name)
    inventory = _inventory(pack)
    repeated = []
    for note in _note_ar_only(pack):
        for number, raw in _note_numbers(note):
            if number in inventory:
                repeated.append(f"{raw!r} in note {note[:60]!r}")
    assert not repeated, "notes restating a figure the structure holds: " + "; ".join(repeated)


def test_the_note_scanner_sees_a_repeated_rate() -> None:
    """The guard above is only worth having if it fails on the defect it names."""
    assert Decimal(14) in [n for n, _ in _note_numbers("النسبة العامة 14% على السلع")]
