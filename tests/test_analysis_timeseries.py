"""Smoothing and forecasting checked by hand and against statsmodels."""

from __future__ import annotations

import numpy as np
import pytest
from statsmodels.tsa.holtwinters import Holt, SimpleExpSmoothing

from omni.analysis.timeseries import (
    forecast_metrics,
    holt_linear,
    moving_average,
    simple_exponential_smoothing,
)

SERIES = [10.0, 12.0, 11.0, 15.0, 14.0, 17.0, 16.0, 19.0, 18.0, 21.0]


class TestMovingAverage:
    """A trailing moving average has a hand-checkable definition."""

    def test_a_window_of_three_averages_the_last_three_points(self) -> None:
        """The first two points carry no average; the rest are means of three."""
        result = moving_average([1.0, 2.0, 3.0, 4.0], 3)
        assert result.values[2:] == pytest.approx((2.0, 3.0))
        assert result.values[:2] == (None, None)

    def test_the_result_stays_aligned_with_the_series(self) -> None:
        """Every average sits on the point it describes, so a zip by date is safe.

        A shorter tuple shifted every average onto an earlier day: the mean of
        points 3 to 5 landed on the date of point 3's predecessor.
        """
        series = [10.0, 20.0, 30.0, 40.0, 50.0]
        dates = ["d1", "d2", "d3", "d4", "d5"]
        result = moving_average(series, 3)

        assert len(result.values) == len(series) == len(dates)
        paired = dict(zip(dates, result.values, strict=True))
        assert paired["d3"] == pytest.approx(20.0)
        assert paired["d5"] == pytest.approx(40.0)
        assert result.leading_unspecified == 2
        assert result.to_dict()["leading_unspecified"] == 2

    def test_a_window_longer_than_the_series_yields_no_average(self) -> None:
        """No complete window means every point is unspecified, not an empty tuple."""
        result = moving_average([1.0, 2.0], 5)
        assert result.values == (None, None)
        assert result.leading_unspecified == 2

    def test_a_window_below_one_is_refused(self) -> None:
        """A window of zero is not a window."""
        with pytest.raises(ValueError, match="window"):
            moving_average([1.0], 0)


class TestSimpleExponentialSmoothing:
    """The recursion is written out by hand in the test as well."""

    def test_the_level_recursion_matches_a_hand_calculation(self) -> None:
        """With alpha 0.5 the level is the average of the new value and the old level.

        The fitted values are the forecasts standing before each point: 10 with
        nothing behind it, then 10 (the level after the first point), then 15.
        """
        forecast = simple_exponential_smoothing([10.0, 20.0, 30.0], alpha=0.5, horizon=2)
        assert forecast.fitted == pytest.approx((10.0, 10.0, 15.0))
        assert forecast.forecast == pytest.approx((22.5, 22.5))

    def test_the_recursion_matches_an_independent_loop(self) -> None:
        """The same recursion written again in the test gives the same level."""
        level = SERIES[0]
        for value in SERIES[1:]:
            level = 0.3 * value + 0.7 * level
        forecast = simple_exponential_smoothing(SERIES, alpha=0.3, horizon=3)
        assert forecast.forecast[0] == pytest.approx(level, rel=1e-12)

    def test_the_forecast_is_within_one_percent_of_statsmodels(self) -> None:
        """Statsmodels estimates the starting level and applies a bias correction.

        Its recursion is therefore not identical to this one, so the check is a
        tolerance: the forecast must still land within one percent.
        """
        expected = SimpleExpSmoothing(np.array(SERIES), initialization_method="estimated").fit(
            smoothing_level=0.3, optimized=False
        )
        forecast = simple_exponential_smoothing(SERIES, alpha=0.3, horizon=3)
        assert forecast.forecast[0] == pytest.approx(float(expected.forecast(1)[0]), rel=0.01)

    def test_an_alpha_outside_the_unit_interval_is_refused(self) -> None:
        """Alpha is a weight, so it lives in (0, 1]."""
        with pytest.raises(ValueError, match="alpha"):
            simple_exponential_smoothing(SERIES, alpha=1.5)


class TestHoltLinear:
    """Holt's method is checked by hand, then against statsmodels."""

    def test_the_level_and_trend_recursion_matches_a_hand_calculation(self) -> None:
        """Alpha and beta of 0.5 on three points gives a level and a trend.

        Fitted: the first point itself, then the forecasts 12 and 14 that stood
        before the second and third points. The forecast after the third is 16.75.
        """
        forecast = holt_linear([10.0, 12.0, 15.0], alpha=0.5, beta=0.5, horizon=2)
        assert forecast.fitted == pytest.approx((10.0, 12.0, 14.0))
        assert forecast.forecast == pytest.approx((16.75, 19.0))

    def test_the_recursion_matches_an_independent_loop(self) -> None:
        """The same level and trend recursion written again in the test agrees."""
        level, trend = SERIES[0], SERIES[1] - SERIES[0]
        for value in SERIES[1:]:
            previous = level
            level = 0.4 * value + 0.6 * (level + trend)
            trend = 0.2 * (level - previous) + 0.8 * trend
        forecast = holt_linear(SERIES, alpha=0.4, beta=0.2, horizon=2)
        assert forecast.forecast[0] == pytest.approx(level + trend, rel=1e-12)

    def test_the_forecast_is_within_two_percent_of_statsmodels(self) -> None:
        """With a known start, statsmodels differs only by its bias correction."""
        expected = Holt(
            np.array(SERIES),
            initialization_method="known",
            initial_level=SERIES[0],
            initial_trend=SERIES[1] - SERIES[0],
        ).fit(smoothing_level=0.4, smoothing_trend=0.2, optimized=False)
        forecast = holt_linear(SERIES, alpha=0.4, beta=0.2, horizon=2)
        assert forecast.forecast[0] == pytest.approx(float(expected.forecast(1)[0]), rel=0.02)

    def test_a_short_series_is_refused(self) -> None:
        """Holt's method needs a level and a trend to start from."""
        with pytest.raises(ValueError, match="three observations"):
            holt_linear([1.0, 2.0], alpha=0.5, beta=0.5)


class TestMetrics:
    """Forecast error is reported as MAE, RMSE and MAPE."""

    def test_the_three_errors_are_computed_by_hand(self) -> None:
        """Errors of 1, -2 and 3 give MAE 2, RMSE sqrt(14/3) and MAPE 20."""
        metrics = forecast_metrics([10.0, 10.0, 10.0], [11.0, 8.0, 13.0])
        assert metrics.mae == pytest.approx(2.0)
        assert metrics.rmse == pytest.approx((14 / 3) ** 0.5)
        assert metrics.mape == pytest.approx(20.0)

    def test_a_zero_actual_is_left_out_of_mape(self) -> None:
        """Dividing by zero is not a percentage, so that point is skipped."""
        metrics = forecast_metrics([0.0, 10.0], [1.0, 12.0])
        assert metrics.mape == pytest.approx(20.0)
        assert metrics.mae == pytest.approx(1.5)

    def test_mismatched_lengths_are_refused(self) -> None:
        """Two series of different lengths cannot be compared point by point."""
        with pytest.raises(ValueError, match="same length"):
            forecast_metrics([1.0], [1.0, 2.0])


class TestFittedValuesAreForecasts:
    """A fitted value must be a forecast that could have been made, not hindsight.

    ``fitted[i]`` used to be the level after observation ``i`` was folded in, so the
    number compared with that observation already contained it. At alpha of one the
    reported error was exactly zero on any series, which reads as a perfect forecast
    of pure noise. The tests below pin the alignment that makes the error real.
    """

    def test_a_fitted_value_equals_the_forecast_from_the_points_before_it(self) -> None:
        """Fitted at i is what the method would have said with only the first i points."""
        for index in range(2, len(SERIES)):
            prefix = SERIES[:index]
            forecast = simple_exponential_smoothing(prefix, alpha=0.4, horizon=1)
            full = simple_exponential_smoothing(SERIES, alpha=0.4, horizon=1)
            assert full.fitted[index] == pytest.approx(forecast.forecast[0], rel=1e-12)

    def test_a_holt_fitted_value_equals_the_forecast_from_the_points_before_it(self) -> None:
        """The same alignment for the method with a trend."""
        for index in range(3, len(SERIES)):
            prefix = SERIES[:index]
            forecast = holt_linear(prefix, alpha=0.4, beta=0.2, horizon=1)
            full = holt_linear(SERIES, alpha=0.4, beta=0.2, horizon=1)
            assert full.fitted[index] == pytest.approx(forecast.forecast[0], rel=1e-12)

    def test_the_first_fitted_value_is_the_first_observation(self) -> None:
        """Nothing precedes the first point, so there is nothing to forecast it from."""
        assert simple_exponential_smoothing(SERIES, alpha=0.5).fitted[0] == SERIES[0]
        assert holt_linear(SERIES, alpha=0.5, beta=0.5).fitted[0] == SERIES[0]

    def test_alpha_of_one_reports_the_naive_error_and_not_zero(self) -> None:
        """With alpha 1 the forecast is yesterday's value, and the error is the change."""
        forecast = simple_exponential_smoothing(SERIES, alpha=1.0)
        metrics = forecast_metrics(SERIES, forecast.fitted)
        expected = sum(
            abs(SERIES[index] - SERIES[index - 1]) for index in range(1, len(SERIES))
        ) / len(SERIES)
        assert metrics.mae == pytest.approx(expected, rel=1e-12)
        assert metrics.mae > 0.0
