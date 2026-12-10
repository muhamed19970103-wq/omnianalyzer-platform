"""Benford's law: expected digit frequencies, a chi-square test, and a verdict.

The expected frequency of a first digit ``d`` is ``log10(1 + 1/d)``, and for a
string of digits ``D`` of length ``k`` it is the log of the ratio of ``D + 1`` to
``D``. The test compares observed counts with those frequencies by chi-square and
reports the mean absolute deviation with Nigrini's conformity bands.

Benford's law holds for magnitudes that span several orders of magnitude. A column
of amounts all between 900 and 1,100 cannot follow it, so :func:`applies` refuses
that column with the measured range instead of reporting a meaningless verdict.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from omni.analysis.stats import chi2_sf

#: The largest digit in base ten.
BASE = 10
#: Nigrini's mean-absolute-deviation bands, per digit count: (close, acceptable,
#: marginal). Values above the last band are nonconformity. Taken from Nigrini,
#: "Benford's Law" (2012); the printed table is not on this machine, so the bands
#: are declared as carried-over values, not verified against the book.
MAD_BANDS: dict[int, tuple[float, float, float]] = {
    1: (0.006, 0.012, 0.015),
    2: (0.0012, 0.0018, 0.0022),
    3: (0.00012, 0.00018, 0.00022),
}
#: A column needs this many orders of magnitude of spread to be Benford-shaped.
MIN_DECADES = 2
#: Above this p-value the chi-square does not reject the Benford shape at 5%.
_NOT_REJECTED = 0.05
#: The second digit exists only when the value is written with two digits.
SECOND_POSITION = 2


@dataclass(frozen=True, slots=True)
class BenfordReport:
    """Observed and expected digit counts, the test statistic and the verdict."""

    digits: int
    observations: int
    observed: dict[int, int]
    expected: dict[int, float]
    chi_square: float
    degrees_of_freedom: int
    p_value: float
    mad: float
    conformity: str
    usable: bool
    reason: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)
    #: 1 for the first-digit (or first-two, first-three) test, 2 for the second-digit
    #: test. The expected table is keyed by digit, and the second digit includes 0.
    position: int = 1

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "position": self.position,
            "digits": self.digits,
            "observations": self.observations,
            "observed": {str(key): value for key, value in self.observed.items()},
            "expected": {str(key): round(value, 6) for key, value in self.expected.items()},
            "chi_square": round(self.chi_square, 6),
            "degrees_of_freedom": self.degrees_of_freedom,
            "p_value": self.p_value,
            "mad": round(self.mad, 8),
            "conformity": self.conformity,
            "usable": self.usable,
            "reason": self.reason,
            "notes": list(self.notes),
        }


def expected_distribution(digits: int = 1) -> dict[int, float]:
    """The Benford frequency of every digit string of the given length."""
    if digits < 1:
        raise ValueError("digit count must be at least one")
    low = BASE ** (digits - 1)
    high = BASE**digits
    return {
        value: float(
            Decimal(value + 1).ln() / Decimal(BASE).ln() - Decimal(value).ln() / Decimal(BASE).ln()
        )
        for value in range(low, high)
    }


def leading_digits(values: list[Any], digits: int = 1) -> list[int]:
    """The leading ``digits`` digits of every usable value, zeros and blanks dropped."""
    out: list[int] = []
    for value in values:
        try:
            number = Decimal(str(value)).copy_abs()
        except (InvalidOperation, ValueError):
            continue
        if number == 0:
            continue
        text = format(number, "f").lstrip("0").replace(".", "").lstrip("0")
        if len(text) < digits:
            continue
        out.append(int(text[:digits]))
    return out


def second_digit_distribution() -> dict[int, float]:
    """The Benford frequency of each digit in the second position, zero included.

    The second digit is not distributed like the first: it is
    ``sum over leading digits k of log10(1 + 1/(10k + d))``, which is close to
    uniform and slightly favours zero. The first-digit table cannot stand in for it.
    """
    return {
        digit: float(
            sum(
                Decimal(10 * lead + digit + 1).ln() - Decimal(10 * lead + digit).ln()
                for lead in range(1, BASE)
            )
            / Decimal(BASE).ln()
        )
        for digit in range(BASE)
    }


def second_digits(values: list[Any]) -> list[int]:
    """The second digit of every value, as the value is written.

    The digits are the ones the amount is written with, so a trailing zero is a zero
    in the second position: 50 and 500 have a second digit of 0. A number written
    with a single digit has no second position and is skipped rather than counted as
    zero, because there is nothing there to count.
    """
    out: list[int] = []
    for value in values:
        try:
            number = Decimal(str(value)).copy_abs()
        except (InvalidOperation, ValueError):
            continue
        if number == 0:
            continue
        text = format(number, "f").lstrip("0").replace(".", "").lstrip("0")
        if len(text) < SECOND_POSITION:
            continue
        out.append(int(text[SECOND_POSITION - 1]))
    return out


def second_digit_test(values: list[Any]) -> BenfordReport:
    """Run the second-digit Benford test, the companion of the first-digit one.

    The bands are Nigrini's second-digit mean-absolute-deviation bands, the same
    numbers as the first-two-digit table; like the first-digit bands in this file
    they are carried-over values, not verified against the printed book.
    """
    usable, reason = applies(values)
    expected = second_digit_distribution()
    observed_values = second_digits(values)
    counts = Counter(observed_values)
    observations = len(observed_values)
    observed = {key: counts.get(key, 0) for key in expected}
    if not observations:
        return BenfordReport(
            digits=1,
            observations=0,
            observed=observed,
            expected=expected,
            chi_square=0.0,
            degrees_of_freedom=len(expected) - 1,
            p_value=1.0,
            mad=0.0,
            conformity="undetermined",
            usable=False,
            reason="no usable second digits",
            position=2,
        )
    expected_counts = {key: share * observations for key, share in expected.items()}
    statistic = sum(
        (observed[key] - expected_counts[key]) ** 2 / expected_counts[key]
        for key in expected
        if expected_counts[key] > 0
    )
    degrees = len(expected) - 1
    mad = sum(abs(observed[key] / observations - expected[key]) for key in expected) / len(expected)
    close, acceptable, marginal = MAD_BANDS[2]
    if mad <= close:
        conformity = "close"
    elif mad <= acceptable:
        conformity = "acceptable"
    elif mad <= marginal:
        conformity = "marginal"
    else:
        conformity = "nonconformity"
    p_value = chi2_sf(statistic, degrees)
    notes = ["the second-digit distribution is close to uniform, not the first-digit one"]
    if not usable:
        notes.append(f"the test does not apply: {reason}")
    disagreement = _band_note(conformity, p_value, observations)
    if disagreement:
        notes.append(disagreement)
    return BenfordReport(
        digits=1,
        observations=observations,
        observed=observed,
        expected=expected,
        chi_square=statistic,
        degrees_of_freedom=degrees,
        p_value=p_value,
        mad=mad,
        conformity=conformity,
        usable=usable,
        reason=reason,
        notes=tuple(notes),
        position=2,
    )


def applies(values: list[Any], digits: int = 1) -> tuple[bool, str]:
    """Whether the column is shaped for a Benford test, with the reason when not."""
    numbers = []
    for value in values:
        try:
            number = Decimal(str(value)).copy_abs()
        except (InvalidOperation, ValueError):
            continue
        if number > 0:
            numbers.append(number)
    if len(numbers) < BASE * BASE:
        return False, f"only {len(numbers)} positive values, fewer than 100"
    spread = max(numbers) / min(numbers)
    decades = spread.log10() if spread > 0 else Decimal(0)
    needed = Decimal(digits + MIN_DECADES - 1)
    if decades < needed:
        return (
            False,
            f"values span {float(decades):.2f} orders of magnitude, "
            f"needing at least {float(needed):.2f}",
        )
    return True, ""


def _band_note(conformity: str, p_value: float, observations: int) -> str:
    """A note when the MAD band and the chi-square disagree at this sample size.

    The bands are fixed widths taken from tables calibrated on large samples, while
    the deviation of a small sample carries sampling error: 600 amounts drawn from a
    conforming shape can show a mean absolute deviation several times the band and
    still be an ordinary draw. Reporting the band alone would call that a
    nonconformity, so the disagreement is written down rather than hidden.
    """
    if conformity in {"close", "acceptable"} or p_value < _NOT_REJECTED:
        return ""
    return (
        f"the deviation band calls this {conformity} while the chi-square does not reject "
        f"at 5% (p = {p_value:.4f}) on {observations} values: the bands assume a large "
        f"sample, and at this size the deviation is within sampling error"
    )


def benford_test(values: list[Any], digits: int = 1) -> BenfordReport:
    """Run the first-digit (or first-two, first-three) Benford test."""
    usable, reason = applies(values, digits)
    expected = expected_distribution(digits)
    observed_values = leading_digits(values, digits)
    counts = Counter(observed_values)
    observations = len(observed_values)
    observed = {key: counts.get(key, 0) for key in expected}
    if not observations:
        return BenfordReport(
            digits=digits,
            observations=0,
            observed=observed,
            expected=expected,
            chi_square=0.0,
            degrees_of_freedom=len(expected) - 1,
            p_value=1.0,
            mad=0.0,
            conformity="undetermined",
            usable=False,
            reason="no usable values",
        )
    expected_counts = {key: share * observations for key, share in expected.items()}
    statistic = sum(
        (observed[key] - expected_counts[key]) ** 2 / expected_counts[key]
        for key in expected
        if expected_counts[key] > 0
    )
    degrees = len(expected) - 1
    mad = sum(abs(observed[key] / observations - expected[key]) for key in expected) / len(expected)
    close, acceptable, marginal = MAD_BANDS.get(digits, MAD_BANDS[1])
    if mad <= close:
        conformity = "close"
    elif mad <= acceptable:
        conformity = "acceptable"
    elif mad <= marginal:
        conformity = "marginal"
    else:
        conformity = "nonconformity"
    p_value = chi2_sf(statistic, degrees)
    notes = []
    if not usable:
        notes.append(f"the test does not apply: {reason}")
    notes.append("a chi-square p-value below 0.05 means the digits differ from Benford")
    disagreement = _band_note(conformity, p_value, observations)
    if disagreement:
        notes.append(disagreement)
    return BenfordReport(
        digits=digits,
        observations=observations,
        observed=observed,
        expected=expected,
        chi_square=statistic,
        degrees_of_freedom=degrees,
        p_value=p_value,
        mad=mad,
        conformity=conformity,
        usable=usable,
        reason=reason,
        notes=tuple(notes),
    )
