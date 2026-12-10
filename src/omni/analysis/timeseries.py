"""Time series smoothing and forecasting, with forecast error measured.

Three methods, each written from its definition: a centred-free moving average,
simple exponential smoothing, and Holt's linear trend. Each returns the fitted
series and the forecast, and `forecast_metrics` reports MAE, RMSE and MAPE so a
forecast is judged by a number rather than by how it looks.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

#: Smoothing needs a first value and a second to update from.
_MIN_SMOOTHING_POINTS = 2
#: Holt's method needs three values: level, trend, then an update.
_MIN_HOLT_POINTS = 3
#: Money is shown to the currency's minor unit, so a money series is rounded there.
MONEY_DECIMALS: Final[int] = 2
_MONEY_QUANTUM: Final[Decimal] = Decimal(1).scaleb(-MONEY_DECIMALS)


def money_scale(values: Sequence[float | None]) -> tuple[Decimal | None, ...]:
    """Round a smoothed money series to the currency's minor unit, once, on the way out.

    Smoothing runs in float, and the error it leaves is around 1e-12: 199,996
    smoothed amounts of 0.07 came to 13,999.720000000001. That error is invisible at
    two decimals, but the raw float travels on to everything that formats it, and a
    chart tells an amount from a count by the column's own values, so a column of
    floats is read as a count and labelled as one. Rounding here is what keeps a
    smoothed series money: the values come back as ``Decimal`` at the currency
    scale, and 13,999.72 is what every display downstream makes of them.

    Half-up, not ``round``: ``round(2.675, 2)`` is 2.67 because 2.675 is stored just
    below itself, and a cent that disappears in a money figure is the whole point.
    """
    rounded: list[Decimal | None] = []
    for value in values:
        if value is None:
            rounded.append(None)
            continue
        rounded.append(Decimal(str(value)).quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP))
    return tuple(rounded)


def _view(values: Sequence[float | None], money: bool) -> list[Any]:
    """A series as a JSON list: at the currency scale for money, ten places otherwise."""
    if money:
        return list(money_scale(values))
    return [None if value is None else round(value, 10) for value in values]


@dataclass(frozen=True, slots=True)
class Forecast:
    """A fitted series and the forecast that follows it."""

    method: str
    fitted: tuple[float, ...]
    forecast: tuple[float, ...]
    alpha: float
    beta: float | None = None

    def to_dict(self, *, money: bool = False) -> dict[str, Any]:
        """A JSON-ready view; ``money`` rounds the series to the currency scale."""
        return {
            "method": self.method,
            "alpha": self.alpha,
            "beta": self.beta,
            "fitted": _view(self.fitted, money),
            "forecast": _view(self.forecast, money),
        }


@dataclass(frozen=True, slots=True)
class Metrics:
    """Forecast error, in the units of the series and as a percentage."""

    mae: float
    rmse: float
    mape: float | None

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "mae": round(self.mae, 10),
            "rmse": round(self.rmse, 10),
            "mape": None if self.mape is None else round(self.mape, 10),
        }


@dataclass(frozen=True, slots=True)
class MovingAverage:
    """A trailing moving average that keeps its place in the series.

    ``values`` is the same length as the input, with ``None`` where the window is
    not full yet. A shorter tuple looks tidier and is a trap: pairing it with the
    dates by position shifts every average onto the wrong day, and nothing in the
    result says it happened. ``leading_unspecified`` says how many points at the
    front carry no average, so a caller can skip them on purpose.
    """

    window: int
    values: tuple[float | None, ...]
    leading_unspecified: int = 0

    def to_dict(self, *, money: bool = False) -> dict[str, Any]:
        """A JSON-ready view; ``money`` rounds the series to the currency scale."""
        return {
            "window": self.window,
            "leading_unspecified": self.leading_unspecified,
            "values": _view(self.values, money),
        }


def moving_average(values: Sequence[float], window: int) -> MovingAverage:
    """A trailing moving average, aligned with the series it came from."""
    if window < 1:
        raise ValueError("window must be at least one")
    series = [float(value) for value in values]
    out: list[float | None] = []
    for index in range(len(series)):
        if index + 1 < window:
            out.append(None)
            continue
        chunk = series[index + 1 - window : index + 1]
        out.append(math.fsum(chunk) / window)
    return MovingAverage(
        window=window,
        values=tuple(out),
        leading_unspecified=min(window - 1, len(series)),
    )


def simple_exponential_smoothing(
    values: Sequence[float], *, alpha: float, horizon: int = 1
) -> Forecast:
    """Simple exponential smoothing, with the first value as the starting level.

    ``fitted[i]`` is the forecast that was standing before observation ``i`` was
    seen, so comparing it with the series measures forecast error. The first point
    has no forecast behind it and is reported as itself. Appending the updated
    level instead would report a fit that already contains the point it is
    compared with, which reads as a perfect forecast at ``alpha`` of one.
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    series = [float(value) for value in values]
    if len(series) < _MIN_SMOOTHING_POINTS:
        raise ValueError("smoothing needs at least two observations")
    level = series[0]
    fitted = [level]
    for value in series[1:]:
        fitted.append(level)
        level = alpha * value + (1 - alpha) * level
    return Forecast(
        method="simple exponential smoothing",
        fitted=tuple(fitted),
        forecast=tuple(level for _ in range(horizon)),
        alpha=alpha,
    )


def holt_linear(
    values: Sequence[float], *, alpha: float, beta: float, horizon: int = 1
) -> Forecast:
    """Holt's linear trend method, initialised from the first two observations.

    As in :func:`simple_exponential_smoothing`, ``fitted[i]`` is the forecast made
    from the first ``i`` points, so the error it shows is an error the method could
    actually have made.
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    if not 0.0 <= beta <= 1.0:
        raise ValueError("beta must be in [0, 1]")
    series = [float(value) for value in values]
    if len(series) < _MIN_HOLT_POINTS:
        raise ValueError("Holt's method needs at least three observations")
    level = series[0]
    trend = series[1] - series[0]
    fitted = [level]
    for value in series[1:]:
        fitted.append(level + trend)
        previous_level = level
        level = alpha * value + (1 - alpha) * (level + trend)
        trend = beta * (level - previous_level) + (1 - beta) * trend
    forecast = tuple(level + step * trend for step in range(1, horizon + 1))
    return Forecast(
        method="holt linear trend",
        fitted=tuple(fitted),
        forecast=forecast,
        alpha=alpha,
        beta=beta,
    )


def forecast_metrics(actual: Sequence[float], predicted: Sequence[float]) -> Metrics:
    """MAE, RMSE and MAPE of a prediction against what happened."""
    if len(actual) != len(predicted):
        raise ValueError("actual and predicted must have the same length")
    if not actual:
        raise ValueError("metrics of an empty series are undefined")
    errors = [float(a) - float(p) for a, p in zip(actual, predicted, strict=True)]
    mae = math.fsum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(math.fsum(error * error for error in errors) / len(errors))
    with_value = [
        (float(a), float(p)) for a, p in zip(actual, predicted, strict=True) if float(a) != 0.0
    ]
    mape = (
        math.fsum(abs((a - p) / a) for a, p in with_value) / len(with_value) * 100.0
        if with_value
        else None
    )
    return Metrics(mae=mae, rmse=rmse, mape=mape)
