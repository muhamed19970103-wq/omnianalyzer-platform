"""Statistics and hypothesis tests, written against the standard definitions.

The product does not import scipy: the distribution functions below are the
regularised incomplete beta and gamma functions, so a deployment needs nothing
but the standard library. The tests compare every p-value against scipy on the
same data, which is what makes the numbers here checkable rather than asserted.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

_EPS = 3e-16
_FPMIN = 1e-300
_MAX_ITERATIONS = 500


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz's method)."""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, _MAX_ITERATIONS + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


def beta_inc(a: float, b: float, x: float) -> float:
    """The regularised incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_beta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(log_beta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _gamma_series(a: float, x: float) -> float:
    """The lower regularised gamma function P(a, x) by series."""
    ap = a
    total = 1.0 / a
    delta = total
    for _ in range(_MAX_ITERATIONS):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * _EPS:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gamma_continued_fraction(a: float, x: float) -> float:
    """The upper regularised gamma function Q(a, x) by continued fraction."""
    b = x + 1.0 - a
    c = 1.0 / _FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, _MAX_ITERATIONS + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = b + an / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_inc_upper(a: float, x: float) -> float:
    """The regularised upper incomplete gamma function Q(a, x)."""
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gamma_series(a, x)
    return _gamma_continued_fraction(a, x)


def normal_sf(z: float) -> float:
    """The upper tail of the standard normal distribution."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def normal_cdf(z: float) -> float:
    """The lower tail of the standard normal distribution."""
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def normal_ppf(p: float) -> float:
    """The standard normal quantile: the z whose lower tail is ``p``.

    Found by bisection on :func:`normal_cdf` rather than a rational approximation,
    so the number comes from the same function the tests compare with scipy and
    there is no second set of constants to keep right.
    """
    if not 0.0 < p < 1.0:
        raise ValueError("p must be between zero and one")
    low, high = -40.0, 40.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if normal_cdf(middle) < p:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def t_sf(t: float, df: float) -> float:
    """The upper tail of Student's t distribution."""
    if df <= 0:
        raise ValueError("degrees of freedom must be positive")
    if t < 0:
        return 1.0 - t_sf(-t, df)
    x = df / (df + t * t)
    return 0.5 * beta_inc(df / 2.0, 0.5, x)


def chi2_sf(x: float, df: float) -> float:
    """The upper tail of the chi-square distribution."""
    return gamma_inc_upper(df / 2.0, x / 2.0)


def f_sf(f: float, df1: float, df2: float) -> float:
    """The upper tail of the F distribution."""
    if f <= 0:
        return 1.0
    return beta_inc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


def mean(values: list[float]) -> float:
    """The arithmetic mean."""
    if not values:
        raise ValueError("mean of an empty sample is undefined")
    return math.fsum(values) / len(values)


def variance(values: list[float], *, ddof: int = 1) -> float:
    """The sample variance with a configurable denominator correction."""
    count = len(values)
    if count - ddof <= 0:
        raise ValueError("not enough observations for this ddof")
    average = mean(values)
    return math.fsum((value - average) ** 2 for value in values) / (count - ddof)


def stdev(values: list[float], *, ddof: int = 1) -> float:
    """The sample standard deviation."""
    return math.sqrt(variance(values, ddof=ddof))


def skewness(values: list[float]) -> float:
    """The biased sample skewness, the same definition scipy uses by default."""
    count = len(values)
    average = mean(values)
    m2 = math.fsum((value - average) ** 2 for value in values) / count
    m3 = math.fsum((value - average) ** 3 for value in values) / count
    if m2 == 0:
        return 0.0
    return float(m3 / m2**1.5)


def kurtosis(values: list[float]) -> float:
    """The biased excess kurtosis, the same definition scipy uses by default."""
    count = len(values)
    average = mean(values)
    m2 = math.fsum((value - average) ** 2 for value in values) / count
    m4 = math.fsum((value - average) ** 4 for value in values) / count
    if m2 == 0:
        return 0.0
    return float(m4 / m2**2 - 3.0)


def quantile(values: list[float], q: float) -> float:
    """A quantile with linear interpolation, the definition numpy uses by default."""
    if not values:
        raise ValueError("quantile of an empty sample is undefined")
    if not 0.0 <= q <= 1.0:
        raise ValueError("q must be between 0 and 1")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[int(position)]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


@dataclass(frozen=True, slots=True)
class Summary:
    """The descriptive numbers a reviewer asks for first."""

    count: int
    mean: float
    stdev: float
    minimum: float
    q1: float
    median: float
    q3: float
    maximum: float
    skewness: float
    kurtosis: float

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "count": self.count,
            "mean": round(self.mean, 10),
            "stdev": round(self.stdev, 10),
            "min": self.minimum,
            "q1": round(self.q1, 10),
            "median": round(self.median, 10),
            "q3": round(self.q3, 10),
            "max": self.maximum,
            "skewness": round(self.skewness, 10),
            "kurtosis": round(self.kurtosis, 10),
        }


def describe(values: list[float]) -> Summary:
    """Every descriptive number at once."""
    return Summary(
        count=len(values),
        mean=mean(values),
        stdev=stdev(values),
        minimum=min(values),
        q1=quantile(values, 0.25),
        median=quantile(values, 0.5),
        q3=quantile(values, 0.75),
        maximum=max(values),
        skewness=skewness(values),
        kurtosis=kurtosis(values),
    )


@dataclass(frozen=True, slots=True)
class TestResult:
    """One hypothesis test: the statistic, the p-value and what was assumed."""

    method: str
    statistic: float
    p_value: float
    df: float | None = None
    alternative: Literal["two-sided", "greater", "less"] = "two-sided"
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "method": self.method,
            "statistic": round(self.statistic, 10),
            "p_value": round(self.p_value, 12),
            "df": self.df,
            "alternative": self.alternative,
            "note": self.note,
        }


def t_test_one_sample(
    values: list[float],
    mu: float,
    *,
    alternative: Literal["two-sided", "greater", "less"] = "two-sided",
) -> TestResult:
    """Student's one-sample t test of the mean against a hypothesised value."""
    count = len(values)
    if count < 2:
        raise ValueError("a t test needs at least two observations")
    average = mean(values)
    standard_error = stdev(values) / math.sqrt(count)
    if standard_error == 0:
        raise ValueError("the sample has no variation, so the t statistic is undefined")
    t = (average - mu) / standard_error
    df = count - 1
    if alternative == "two-sided":
        p_value = 2 * t_sf(abs(t), df)
    elif alternative == "greater":
        p_value = t_sf(t, df)
    else:
        p_value = t_sf(-t, df)
    return TestResult(
        "one-sample t", t, min(1.0, p_value), float(df), alternative, "Student t, sample variance"
    )


def t_test_two_sample(
    first: list[float],
    second: list[float],
    *,
    equal_variance: bool = False,
    alternative: Literal["two-sided", "greater", "less"] = "two-sided",
) -> TestResult:
    """Two-sample t test; Welch's by default, pooled when ``equal_variance`` is set."""
    n1, n2 = len(first), len(second)
    if n1 < 2 or n2 < 2:
        raise ValueError("a two-sample t test needs two observations per group")
    mean1, mean2 = mean(first), mean(second)
    var1, var2 = variance(first), variance(second)
    if equal_variance:
        pooled = ((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2)
        standard_error = math.sqrt(pooled * (1 / n1 + 1 / n2))
        df = float(n1 + n2 - 2)
        method = "two-sample t (pooled)"
    else:
        standard_error = math.sqrt(var1 / n1 + var2 / n2)
        numerator = (var1 / n1 + var2 / n2) ** 2
        denominator = (var1 / n1) ** 2 / (n1 - 1) + (var2 / n2) ** 2 / (n2 - 1)
        df = numerator / denominator
        method = "Welch t"
    if standard_error == 0:
        raise ValueError("both samples have no variation, so the t statistic is undefined")
    t = (mean1 - mean2) / standard_error
    if alternative == "two-sided":
        p_value = 2 * t_sf(abs(t), df)
    elif alternative == "greater":
        p_value = t_sf(t, df)
    else:
        p_value = t_sf(-t, df)
    return TestResult(
        method, t, min(1.0, p_value), df, alternative, "unequal variances unless pooled"
    )


def t_test_paired(
    first: list[float],
    second: list[float],
    *,
    alternative: Literal["two-sided", "greater", "less"] = "two-sided",
) -> TestResult:
    """Paired t test on the differences of two equal-length samples."""
    if len(first) != len(second):
        raise ValueError("a paired test needs two samples of the same length")
    differences = [a - b for a, b in zip(first, second, strict=True)]
    result = t_test_one_sample(differences, 0.0, alternative=alternative)
    return TestResult(
        "paired t",
        result.statistic,
        result.p_value,
        result.df,
        alternative,
        "t test on differences",
    )


def chi_square_independence(table: list[list[float]]) -> TestResult:
    """Pearson's chi-square test of independence for a contingency table."""
    rows = len(table)
    columns = len(table[0]) if rows else 0
    if rows < 2 or columns < 2:
        raise ValueError("a contingency table needs at least two rows and two columns")
    if any(len(row) != columns for row in table):
        raise ValueError("every row of the table must have the same length")
    row_totals = [math.fsum(row) for row in table]
    column_totals = [math.fsum(table[r][c] for r in range(rows)) for c in range(columns)]
    total = math.fsum(row_totals)
    if total <= 0:
        raise ValueError("the table is empty")
    statistic = 0.0
    small = 0
    for r in range(rows):
        for c in range(columns):
            expected = row_totals[r] * column_totals[c] / total
            if expected <= 0:
                continue
            if expected < 5:
                small += 1
            statistic += (table[r][c] - expected) ** 2 / expected
    df = (rows - 1) * (columns - 1)
    note = "Pearson chi-square"
    if small:
        note += f"; {small} cells have an expected count below 5"
    return TestResult(
        "chi-square independence", statistic, chi2_sf(statistic, df), float(df), "two-sided", note
    )


def _ranks(values: list[float]) -> list[float]:
    """Average ranks, with ties sharing the mean of their positions."""
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        average = (position + end) / 2.0 + 1.0
        for index in range(position, end + 1):
            ranks[order[index]] = average
        position = end + 1
    return ranks


def mann_whitney(first: list[float], second: list[float]) -> TestResult:
    """Mann-Whitney U test, with the normal approximation and a tie correction."""
    n1, n2 = len(first), len(second)
    if n1 < 1 or n2 < 1:
        raise ValueError("Mann-Whitney needs at least one observation per group")
    combined = list(first) + list(second)
    ranks = _ranks(combined)
    rank_sum = math.fsum(ranks[:n1])
    u1 = rank_sum - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u = min(u1, u2)
    total = n1 + n2
    tie_counts: dict[float, int] = {}
    for value in combined:
        tie_counts[value] = tie_counts.get(value, 0) + 1
    tie_term = sum(count**3 - count for count in tie_counts.values())
    variance_u = n1 * n2 / 12.0 * ((total + 1) - tie_term / (total * (total - 1)))
    if variance_u <= 0:
        raise ValueError("every observation is tied, so the U statistic has no variance")
    z = (u - n1 * n2 / 2.0) / math.sqrt(variance_u)
    note = "normal approximation with tie correction; the statistic is U of the first sample"
    return TestResult(
        "Mann-Whitney U", u1, min(1.0, 2 * normal_sf(abs(z))), None, "two-sided", note
    )


def anova_one_way(groups: list[list[float]]) -> TestResult:
    """One-way analysis of variance across three or more groups."""
    if len(groups) < 2:
        raise ValueError("ANOVA needs at least two groups")
    if any(len(group) < 2 for group in groups):
        raise ValueError("every group needs at least two observations")
    all_values = [value for group in groups for value in group]
    grand_mean = mean(all_values)
    between = math.fsum(len(group) * (mean(group) - grand_mean) ** 2 for group in groups)
    within = math.fsum((value - mean(group)) ** 2 for group in groups for value in group)
    df_between = len(groups) - 1
    df_within = len(all_values) - len(groups)
    if within == 0:
        raise ValueError("no within-group variation, so F is undefined")
    f = (between / df_between) / (within / df_within)
    return TestResult(
        "one-way ANOVA",
        f,
        f_sf(f, df_between, df_within),
        float(df_within),
        "two-sided",
        f"df between {df_between}, df within {df_within}",
    )
