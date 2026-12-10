"""The attribute upper limit against an independent binomial computation.

The product computes the Clopper-Pearson bound through the incomplete beta
function. This file computes the same bound a second way, by bisecting the
binomial tail with ``math.comb``, so a mistake in the beta path cannot pass
unnoticed. It says nothing about whether Clopper-Pearson is the right bound for
the sampling pack; that is the sign-off question recorded in docs/signoff/.
"""

from __future__ import annotations

import math

import pytest

from omni.assurance.sampling import attribute_upper_limit

#: The one-sided confidence the sampling pack uses for an attribute sample.
CONFIDENCE = 0.95


def _binomial_tail(errors: int, sample_size: int, rate: float) -> float:
    """The chance of at most ``errors`` errors at this rate, in this sample size."""
    return sum(
        math.comb(sample_size, index) * rate**index * (1.0 - rate) ** (sample_size - index)
        for index in range(errors + 1)
    )


def _independent_upper(errors: int, sample_size: int, confidence: float = CONFIDENCE) -> float:
    """The rate where the binomial tail equals one minus the confidence."""
    low, high = 0.0, 1.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if _binomial_tail(errors, sample_size, middle) > 1.0 - confidence:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


@pytest.mark.parametrize(
    ("errors", "sample_size"),
    [(0, 60), (1, 60), (3, 60), (0, 100), (3, 100), (0, 250), (3, 1000)],
)
def test_upper_limit_matches_the_independent_binomial_bound(errors: int, sample_size: int) -> None:
    """The beta path and the binomial bisection agree to a millionth."""
    expected = _independent_upper(errors, sample_size)
    measured = attribute_upper_limit(sample_size=sample_size, errors=errors, confidence=CONFIDENCE)
    assert measured == pytest.approx(expected, abs=1e-6), (
        f"{errors} errors in {sample_size}: code gave {measured!r}, "
        f"the binomial bisection gave {expected!r}"
    )


def test_the_published_reliability_factors_solve_the_poisson_equation() -> None:
    """The documented factors are solutions of P(X <= k) = 0.05, not copied constants."""
    for errors, factor in ((0, 3.00), (1, 4.75), (3, 7.76)):
        low, high = 0.0, 60.0
        for _ in range(200):
            middle = (low + high) / 2.0
            tail = sum(
                math.exp(-middle) * middle**index / math.factorial(index)
                for index in range(errors + 1)
            )
            if tail > 0.05:
                low = middle
            else:
                high = middle
        solved = (low + high) / 2.0
        assert solved == pytest.approx(factor, abs=0.01), (
            f"{errors} errors: the equation gives {solved!r}, the published table says {factor}"
        )
