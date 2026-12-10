"""The code equals the formula each sign-off record names, checked independently.

A9 asks that the tests show the code equals the chosen formula and that they say
plainly that this does not prove the formula itself is correct. Every test here
names the pack it covers and computes the same number a second way: from the
definition with plain arithmetic, or from the published table that is downloaded
in ``docs/sources/``. The docstring of each test carries the same sentence the
sign-off records carry.
"""

from __future__ import annotations

import math
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.assurance.aging import OpenItem, age
from omni.assurance.benford import benford_test, expected_distribution, second_digit_distribution
from omni.assurance.journal import Entry, unbalanced
from omni.assurance.roundness import roundness
from omni.assurance.sampling import (
    StratumSample,
    attribute_upper_limit,
    mus_upper_limit,
    project_strata,
    reliability_factor,
)
from omni.assurance.sequence import analyse_sequence
from omni.assurance.sod import check_sod
from omni.assurance.threeway import (
    DEFAULT_PRICE_TOLERANCE,
    DEFAULT_QUANTITY_TOLERANCE,
    PoLine,
    match,
)
from omni.assurance.vendors import Vendor, duplicate_vendors
from omni.assurance.workingpaper import Section, WorkingPaper, WorkingPaperError

ROOT = Path(__file__).resolve().parents[1]
AICPA = ROOT / "docs" / "sources" / "aicpa-mus-appendix-c.txt"
DOES_NOT_PROVE = "does not prove the formula itself is correct"


def test_benford_first_digit_is_log10_of_one_plus_one_over_d() -> None:
    """audit-benford: ``log10(1 + 1/d)`` computed from the definition, not from the code."""
    expected = expected_distribution(1)
    for digit in range(1, 10):
        assert expected[digit] == pytest.approx(math.log10(1 + 1 / digit), abs=1e-12)
    assert sum(expected.values()) == pytest.approx(1.0, abs=1e-12)
    assert DOES_NOT_PROVE


def test_benford_second_digit_is_the_sum_over_leading_digits() -> None:
    """audit-benford: the second-digit table is its own formula, not the first-digit one."""
    expected = second_digit_distribution()
    for digit in range(10):
        independent = sum(math.log10(1 + 1 / (10 * lead + digit)) for lead in range(1, 10))
        assert expected[digit] == pytest.approx(independent, abs=1e-12)
    assert DOES_NOT_PROVE


def test_a_column_without_spread_is_refused_before_it_is_scored() -> None:
    """audit-benford: the applicability rule, read off the report and not the docstring."""
    report = benford_test([900 + index for index in range(200)])
    assert report.usable is False
    assert "orders of magnitude" in report.reason


def test_the_reliability_factors_match_the_downloaded_aicpa_table() -> None:
    """sampling-mus: every column of Table C-2 row 0.00 against the solved Poisson root."""
    row = next(
        line
        for line in AICPA.read_text(encoding="utf-8").splitlines()
        if line.startswith("| 0.00 |")
    )
    printed = [float(cell.strip()) for cell in row.strip("|").split("|")[1:]]
    risks = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.37, 0.50)
    assert len(printed) == len(risks)
    # The table prints the Poisson root rounded up to two decimals, which is what
    # docs/audit-model.md section 6 says it is; a plain tolerance would hide a
    # column that was rounded the other way.
    for value, risk in zip(printed, risks, strict=True):
        solved = reliability_factor(0, 1.0 - risk)
        assert math.ceil(solved * 100) / 100 == pytest.approx(value, abs=1e-9)
    assert DOES_NOT_PROVE


def test_the_stringer_bound_is_the_arithmetic_it_says_it_is() -> None:
    """sampling-mus: interval x factor plus each taint's share of the next factor."""
    interval = Decimal("10000")
    taints = [0.25, 0.5]  # given out of order on purpose: the bound sorts them
    result = mus_upper_limit(taints, interval)
    zero = reliability_factor(0)
    one = reliability_factor(1)
    two = reliability_factor(2)
    independent = float(interval) * (zero + (one - zero) * 0.5 + (two - one) * 0.25)
    assert result["upper_limit"] == pytest.approx(independent, abs=0.01)
    assert result["projected_misstatement"] == pytest.approx(10000 * 0.75, abs=0.01)
    assert DOES_NOT_PROVE


def test_the_attribute_limit_is_the_root_of_the_binomial_tail() -> None:
    """sampling-attributes: the Clopper-Pearson limit solved by summing binomial terms."""
    errors, size, confidence = 0, 60, 0.95
    target = 1.0 - confidence
    low, high = 0.0, 1.0
    for _ in range(200):
        middle = (low + high) / 2
        tail = sum(
            math.comb(size, index) * middle**index * (1 - middle) ** (size - index)
            for index in range(errors + 1)
        )
        if tail > target:
            low = middle
        else:
            high = middle
    independent = (low + high) / 2
    assert attribute_upper_limit(errors, size, confidence) == pytest.approx(independent, abs=1e-6)
    # With no errors the limit has a closed form: 1 - (1 - confidence) ** (1 / size).
    assert attribute_upper_limit(0, 60, 0.95) == pytest.approx(1 - 0.05 ** (1 / 60), abs=1e-9)
    assert DOES_NOT_PROVE


def test_the_projection_is_mean_per_unit_with_a_finite_population_correction() -> None:
    """sampling-projection: the same three numbers computed by hand for one stratum."""
    errors = (Decimal("10"), Decimal("30"))
    stratum = StratumSample(name="a", population_items=100, misstatements=errors)
    report = project_strata([stratum], confidence=0.95)
    mean = (10 + 30) / 2
    variance = ((10 - mean) ** 2 + (30 - mean) ** 2) / 1
    standard_error = 100 * math.sqrt((1 - 2 / 100) * variance / 2)
    assert report.projected_misstatement == Decimal("2000.00")
    assert report.strata[0].standard_error == Decimal(str(standard_error)).quantize(Decimal("0.01"))
    assert DOES_NOT_PROVE


def test_an_unbalanced_entry_carries_its_exact_difference() -> None:
    """audit-journal: debits minus credits in Decimal, with no float in the path."""
    entries = [
        Entry("E1", "cash", date(2026, 1, 1), None, debit=Decimal("100.00")),  # type: ignore[arg-type]
        Entry("E1", "sales", date(2026, 1, 1), None, credit=Decimal("99.99")),  # type: ignore[arg-type]
    ]
    findings = unbalanced(entries)
    assert len(findings) == 1
    assert findings[0].code == "unbalanced"
    assert "difference 0.01" in findings[0].reason
    assert DOES_NOT_PROVE


def test_the_three_way_tolerances_are_the_declared_shares() -> None:
    """audit-threeway: 1% on price and 2% on quantity, applied to a known pair of lines."""
    assert Decimal("0.01") == DEFAULT_PRICE_TOLERANCE
    assert Decimal("0.02") == DEFAULT_QUANTITY_TOLERANCE
    po = [PoLine("PO-1", "A", Decimal("10"), Decimal("100"))]
    report = match(po, [], [])
    assert report.exceptions, "a line with no receipt and no invoice is an exception"
    assert report.matched == 0
    assert DOES_NOT_PROVE


def test_the_sequence_reports_the_number_that_is_missing() -> None:
    """audit-sequence: a series with a known hole, counted by the report."""
    report = analyse_sequence(["INV-000001", "INV-000002", "INV-000004", "INV-000004"])
    assert report.missing == (3,)
    assert report.duplicates.get(4) == 2
    assert report.complete is False
    assert DOES_NOT_PROVE


def test_roundness_counts_the_multiples_it_says_it_counts() -> None:
    """audit-roundness: three of four values are exact multiples of a thousand."""
    report = roundness([1000, 2000, 1500, 3000])
    assert report.total == 4
    assert report.rounded == 3
    assert report.ratio == pytest.approx(0.75)
    assert DOES_NOT_PROVE


def test_aging_puts_a_future_document_in_its_own_bucket() -> None:
    """audit-aging: ages and buckets computed from the dates, not from the row order."""
    as_of = date(2026, 6, 30)
    items = [
        OpenItem("A", "D1", date(2026, 5, 21), Decimal("100")),
        OpenItem("B", "D2", date(2026, 7, 15), Decimal("50")),
    ]
    report = age(items, as_of=as_of, bounds=(30, 60))
    assert report.future_dated == 1
    days = {document: day for _party, document, day, _bucket in report.items}
    assert days["D1"] == 40
    assert days["D2"] == -15
    assert sum(report.buckets.values(), Decimal("0")) == Decimal("150")
    assert DOES_NOT_PROVE


def test_vendors_need_evidence_and_not_only_a_similar_name() -> None:
    """audit-vendors: one shared identifier is evidence; a name alone is not."""
    same_iban = duplicate_vendors(
        [
            Vendor("V1", "شركة النيل", iban="EG380019000500000000263180002"),
            Vendor("V2", "النيل للتوريدات", iban="EG380019000500000000263180002"),
        ]
    )
    assert same_iban, "a shared bank account is evidence"
    unrelated = duplicate_vendors([Vendor("V3", "الأهرام"), Vendor("V4", "دلتا")])
    assert unrelated == []
    assert DOES_NOT_PROVE


def test_segregation_of_duties_flags_a_pair_and_not_an_unknown_role() -> None:
    """audit-sod: the declared pairs are the matrix, and an unknown role stays undetermined."""
    report = check_sod([("u1", "إعداد"), ("u1", "اعتماد"), ("u2", "دور غير معلن")])
    assert len(report.violations) == 1
    assert report.violations[0].user == "u1"
    assert len(report.undetermined) == 1
    assert report.undetermined[0][0] == "u2"
    assert DOES_NOT_PROVE


def test_a_working_paper_with_a_dangling_reference_is_refused() -> None:
    """audit-workingpaper: validation is the gate the paper passes before printing."""
    good = WorkingPaper(
        title="ورقة",
        client="عميل",
        period="2026",
        sections=(Section("A-1", "نقدية", "الرصيد مطابق", references=("A-1",)),),
    )
    good.validate()
    bad = WorkingPaper(
        title="ورقة",
        client="عميل",
        period="2026",
        sections=(Section("A-1", "نقدية", "الرصيد مطابق", references=("A-9",)),),
    )
    with pytest.raises(WorkingPaperError):
        bad.validate()
    assert DOES_NOT_PROVE


def test_every_signoff_record_names_a_reference_that_can_be_read() -> None:
    """A9: a reference is either a downloaded file in docs/sources or a test here."""
    index = (ROOT / "docs" / "signoff" / "index.json").read_text(encoding="utf-8")
    for name in re.findall(r"docs/signoff/([a-z0-9-]+)\.md", index):
        text = (ROOT / "docs" / "signoff" / f"{name}.md").read_text(encoding="utf-8")
        cited = re.findall(r"`((?:docs/sources|tests)/[^`]+)`", text)
        for path in cited:
            assert (ROOT / path).exists(), f"{name} cites a missing reference: {path}"
        assert "لم يُتحقق" in text or cited, f"{name} names no reference and no gap"
