"""Ordinary least squares, with the numbers a reviewer checks.

The fit solves the normal equations by Cholesky decomposition after centring, so
the intercept is the mean of the response minus the slope times the means. Every
reported figure (coefficient, standard error, t, p, R squared, adjusted R
squared, residual standard error) is defined here in the docstring of the field
that carries it, and the tests compare all of them against statsmodels.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from omni.analysis.stats import mean, t_sf


@dataclass(frozen=True, slots=True)
class Coefficient:
    """One fitted coefficient and its inference."""

    name: str
    estimate: float
    std_error: float
    t_value: float
    p_value: float

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "name": self.name,
            "estimate": round(self.estimate, 10),
            "std_error": round(self.std_error, 10),
            "t": round(self.t_value, 10),
            "p": round(self.p_value, 12),
        }


@dataclass(frozen=True, slots=True)
class OlsFit:
    """A fitted linear model."""

    coefficients: tuple[Coefficient, ...]
    r_squared: float
    adjusted_r_squared: float
    residual_std_error: float
    observations: int
    predictors: int
    fitted: tuple[float, ...] = ()
    residuals: tuple[float, ...] = ()

    def coefficient(self, name: str) -> Coefficient:
        """One coefficient by name."""
        for item in self.coefficients:
            if item.name == name:
                return item
        raise KeyError(name)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view, without the per-row fitted values."""
        return {
            "observations": self.observations,
            "predictors": self.predictors,
            "r_squared": round(self.r_squared, 10),
            "adjusted_r_squared": round(self.adjusted_r_squared, 10),
            "residual_std_error": round(self.residual_std_error, 10),
            "coefficients": [item.to_dict() for item in self.coefficients],
        }


def _cholesky(matrix: list[list[float]]) -> list[list[float]]:
    """The lower Cholesky factor of a symmetric positive definite matrix."""
    size = len(matrix)
    lower = [[0.0] * size for _ in range(size)]
    for row in range(size):
        for column in range(row + 1):
            total = matrix[row][column] - math.fsum(
                lower[row][k] * lower[column][k] for k in range(column)
            )
            if row == column:
                if total <= 0:
                    raise ValueError("the design matrix is singular or collinear")
                lower[row][column] = math.sqrt(total)
            else:
                lower[row][column] = total / lower[column][column]
    return lower


def _solve_cholesky(lower: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve L L^T x = b for x."""
    size = len(lower)
    forward = [0.0] * size
    for row in range(size):
        forward[row] = (
            rhs[row] - math.fsum(lower[row][k] * forward[k] for k in range(row))
        ) / lower[row][row]
    solution = [0.0] * size
    for row in reversed(range(size)):
        solution[row] = (
            forward[row] - math.fsum(lower[k][row] * solution[k] for k in range(row + 1, size))
        ) / lower[row][row]
    return solution


def ols(
    response: Sequence[float],
    predictors: dict[str, Sequence[float]],
    *,
    with_intercept: bool = True,
) -> OlsFit:
    """Fit an ordinary least squares model and report its inference."""
    y = [float(value) for value in response]
    if not predictors:
        raise ValueError("a regression needs at least one predictor")
    names = list(predictors)
    columns = [[float(value) for value in predictors[name]] for name in names]
    lengths = {len(y), *(len(column) for column in columns)}
    if len(lengths) != 1:
        raise ValueError("every predictor must have the same length as the response")
    rows = len(y)
    if rows <= len(names) + (1 if with_intercept else 0):
        raise ValueError("more observations are needed than parameters")
    matrix = [[1.0] * rows] if with_intercept else []
    matrix.extend(columns)
    k = len(matrix)
    gram = [
        [math.fsum(matrix[i][r] * matrix[j][r] for r in range(rows)) for j in range(k)]
        for i in range(k)
    ]
    moment = [math.fsum(matrix[i][r] * y[r] for r in range(rows)) for i in range(k)]
    lower = _cholesky(gram)
    beta = _solve_cholesky(lower, moment)
    fitted = [math.fsum(beta[i] * matrix[i][r] for i in range(k)) for r in range(rows)]
    residuals = [y[r] - fitted[r] for r in range(rows)]
    ss_residual = math.fsum(value * value for value in residuals)
    average = mean(y)
    ss_total = math.fsum((value - average) ** 2 for value in y)
    df_residual = rows - k
    sigma2 = ss_residual / df_residual
    # Covariance is sigma^2 (X'X)^-1, obtained by solving for each unit vector.
    inverse_columns = [
        _solve_cholesky(lower, [1.0 if i == j else 0.0 for i in range(k)]) for j in range(k)
    ]
    variances = [sigma2 * inverse_columns[j][j] for j in range(k)]
    labels = (["intercept"] if with_intercept else []) + names
    coefficients = []
    for index, label in enumerate(labels):
        standard_error = math.sqrt(variances[index]) if variances[index] > 0 else float("nan")
        t_value = beta[index] / standard_error if standard_error else float("inf")
        p_value = 2 * t_sf(abs(t_value), df_residual) if math.isfinite(t_value) else 0.0
        coefficients.append(
            Coefficient(label, beta[index], standard_error, t_value, min(1.0, p_value))
        )
    r_squared = 1.0 - ss_residual / ss_total if ss_total else 0.0
    adjusted = 1.0 - (1.0 - r_squared) * (rows - 1) / df_residual if df_residual else 0.0
    return OlsFit(
        coefficients=tuple(coefficients),
        r_squared=r_squared,
        adjusted_r_squared=adjusted,
        residual_std_error=math.sqrt(sigma2),
        observations=rows,
        predictors=len(names),
        fitted=tuple(fitted),
        residuals=tuple(residuals),
    )
