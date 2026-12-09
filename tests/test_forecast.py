"""Tests for the time series forecasts (models/forecast.py).

The baseline methods and the backtest, selection, aggregation and
reconciliation logic run everywhere; the statsmodels methods are tested
only where statsmodels is installed.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from models import forecast

REGION_CODES = [f"{code:02d}" for code in range(1, 20)]


def _rng(seed: int = 0) -> np.random.Generator:
    return np.random.default_rng(seed)


def _monthly_series(years: int = 11, growth: float = 0.005, noise: float = 0.01, seed: int = 1) -> np.ndarray:
    """A positive monthly series with a yearly pattern, a trend and noise."""
    months = np.arange(12 * years)
    pattern = 0.08 * np.cos(2 * np.pi * months / 12)
    noise = _rng(seed).normal(0, noise, len(months))
    return 20e6 * np.exp(pattern + growth * months / 12 + noise)


def _synthetic_tables() -> dict[str, pd.DataFrame]:
    """Warehouse-like tables with plausible values for every group."""
    years = np.arange(2015, 2026)
    demand = _monthly_series()
    monthly = pd.DataFrame(
        {
            "scope_code": "ES",
            "year": np.repeat(years, 12),
            "month": np.tile(np.arange(1, 13), len(years)),
            "demand_mwh": demand,
            "renewable_generation_mwh": demand * np.linspace(0.35, 0.55, len(demand)),
            "non_renewable_generation_mwh": demand * np.linspace(0.65, 0.45, len(demand)),
        }
    )
    yearly_demand = monthly.groupby("year")["demand_mwh"].sum().to_numpy()
    weights = np.linspace(1, 3, len(REGION_CODES))
    weights /= weights.sum()
    regional = pd.DataFrame(
        [
            {"region_code": code, "year": year, "demand_mwh": total * weight}
            for year, total in zip(years, yearly_demand, strict=True)
            for code, weight in zip(REGION_CODES, weights, strict=True)
        ]
    )
    price = pd.DataFrame(
        {
            "year": np.repeat(years, 12),
            "month": np.tile(np.arange(1, 13), len(years)),
            "final_price_eur_mwh": 60 * np.exp(_rng(2).normal(0, 0.25, 12 * len(years))),
        }
    )
    emissions = pd.DataFrame(
        [
            {
                "region_code": code,
                "year": year,
                "system_co2_intensity_t_per_mwh": (0.7 if code in forecast.NON_PENINSULAR_SYSTEMS else 0.25)
                * 0.93 ** (year - 2015),
            }
            for code in REGION_CODES
            for year in years
        ]
    )
    population_years = [1996, *range(1998, 2027)]  # no register in 1997
    population = pd.DataFrame(
        [
            {"region_code": code, "year": year, "population": 47e6 * weight * 1.006 ** (year - 1996)}
            for code, weight in zip(REGION_CODES, weights, strict=True)
            for year in population_years
        ]
    )
    return {"monthly": monthly, "regional": regional, "price": price, "emissions": emissions, "population": population}


def _baseline_groups() -> list[forecast.SeriesGroup]:
    """The real groups with only the methods that do not need statsmodels."""
    return [
        dataclasses.replace(
            group, methods=tuple(method for method in group.methods if method not in forecast.STATSMODELS_METHODS)
        )
        for group in forecast.GROUPS
    ]


# --------------------------------------------------------------------------
# Inputs and transforms
# --------------------------------------------------------------------------


def test_transforms_round_trip() -> None:
    values = np.array([0.5, 12.0, 99.5])
    for transform in ("log", "logit", "none"):
        back = forecast.from_model_scale(forecast.to_model_scale(values, transform), transform)
        assert np.allclose(back, values)
    with pytest.raises(ValueError):
        forecast.to_model_scale(np.array([0.0, 1.0]), "log")
    with pytest.raises(ValueError):
        forecast.to_model_scale(np.array([50.0, 100.0]), "logit")


def test_contiguous_years_starts_after_the_last_gap() -> None:
    index = pd.to_datetime(["1996-01-01", "1998-01-01", "1999-01-01", "2000-01-01"])
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0]}, index=index)
    assert list(forecast.contiguous_years(frame).index.year) == [1998, 1999, 2000]


def test_prepare_series_builds_every_group() -> None:
    series = forecast.prepare_series(_synthetic_tables())
    assert set(series) == {group.name for group in forecast.GROUPS}
    assert series["electricity_demand_national"].shape == (132, 1)
    assert list(series["co2_intensity"].columns) == ["PEN", "04", "05", "18", "19"]
    # The national population is the sum of the regions, from 1998 (no gaps).
    population = series["population_national"]["ES"]
    assert population.index[0].year == 1998
    assert population.iloc[-1] == pytest.approx(series["population_regional"].iloc[-1].sum())
    share = series["renewable_share"]["ES"]
    assert 35 < share.iloc[0] < share.iloc[-1] < 55


# --------------------------------------------------------------------------
# Baseline methods
# --------------------------------------------------------------------------


def test_naive_and_drift_points() -> None:
    y = np.array([1.0, 2.0, 3.5, 4.0, 5.5])
    naive = forecast.naive(y, 3, 1, 200, _rng())
    drift = forecast.drift(y, 3, 1, 200, _rng())
    assert np.allclose(naive.point, 5.5)
    assert np.allclose(drift.point, 5.5 + 1.125 * np.arange(1, 4))
    assert naive.paths.shape == drift.paths.shape == (200, 3)


def test_drift_interval_grows_like_the_textbook_formula() -> None:
    y = np.cumsum(_rng(3).normal(0.5, 1.0, 30))
    sigma = np.std(np.diff(y) - np.diff(y).mean(), ddof=1)
    result = forecast.drift(y, 10, 1, 20_000, _rng(4))
    horizon = np.arange(1, 11)
    expected = sigma * np.sqrt(horizon * (1 + horizon / (len(y) - 1)))
    assert np.allclose(result.paths.std(axis=0), expected, rtol=0.05)


def test_seasonal_naive_repeats_the_last_season() -> None:
    y = np.log(_monthly_series(years=3))
    result = forecast.seasonal_naive(y, 18, 12, 100, _rng())
    assert np.allclose(result.point[:12], y[-12:])
    assert np.allclose(result.point[12:], y[-12:-6])
    # A month two years ahead accumulates two years of shocks.
    spread = result.paths.std(axis=0)
    assert spread[12:].mean() > spread[:12].mean()
    with pytest.raises(forecast.ForecastError):
        forecast.seasonal_naive(y[:20], 6, 12, 10, _rng())


def test_mean_method_reverts_to_the_average() -> None:
    y = np.log(60 * np.exp(_rng(5).normal(0, 0.2, 120)))
    result = forecast.mean(y, 24, 12, 5000, _rng(6))
    assert np.allclose(result.point, y.mean())
    # The spread does not grow with the horizon.
    spread = result.paths.std(axis=0)
    assert spread[-1] == pytest.approx(spread[0], rel=0.1)


# --------------------------------------------------------------------------
# Backtest, selection, aggregation, reconciliation
# --------------------------------------------------------------------------


def test_backtest_prefers_seasonal_naive_for_a_seasonal_series() -> None:
    group = forecast.SeriesGroup("demo", "electricity_demand_mwh", "month", "log", ("naive", "seasonal_naive"))
    index = pd.date_range("2015-01-01", periods=132, freq="MS")
    frame = pd.DataFrame({"ES": _monthly_series(growth=0.0, noise=0.005)}, index=index)
    scores = forecast.backtest(group, frame)
    assert list(scores["method"]) == ["naive", "seasonal_naive"]
    assert (scores["forecasts"] == 3 * 24).all()
    assert forecast.select_method(scores) == "seasonal_naive"
    assert scores["coverage_95_pct"].between(0, 100).all()


def test_backtest_reports_a_failing_method() -> None:
    group = forecast.SeriesGroup("demo", "population", "year", "log", ("naive", "drift"))
    index = pd.to_datetime([f"{year}-01-01" for year in range(2018, 2026)])
    frame = pd.DataFrame({"ES": np.linspace(100, 120, 8)}, index=index)
    scores = forecast.backtest(group, frame)
    # Three years of training: drift needs at least three, naive works.
    assert scores.set_index("method").loc["naive", "mape_pct"] >= 0
    assert forecast.select_method(scores) in {"naive", "drift"}
    failed = scores.assign(mape_pct=np.nan)
    with pytest.raises(forecast.ForecastError):
        forecast.select_method(failed)


def test_monthly_forecast_adds_up_into_years() -> None:
    group = forecast.SeriesGroup("demo", "electricity_demand_mwh", "month", "log", ("seasonal_naive",), aggregate="sum")
    index = pd.date_range("2015-01-01", periods=132, freq="MS")
    frame = pd.DataFrame({"ES": _monthly_series()}, index=index)
    table = forecast.forecast_group(group, frame, "seasonal_naive")
    monthly = table[table["frequency"] == "month"]
    yearly = table[table["frequency"] == "year"]
    assert len(monthly) == 120 and len(yearly) == 10
    assert monthly["period"].iloc[0] == pd.Timestamp("2026-01-01")
    assert yearly["period"].iloc[-1] == pd.Timestamp("2035-01-01")
    first_year = monthly["value"].iloc[:12].sum()
    assert yearly["value"].iloc[0] == pytest.approx(first_year, rel=0.01)
    assert (yearly["lower_95"] < yearly["value"]).all() and (yearly["value"] < yearly["upper_95"]).all()


def test_reconcile_scales_regions_to_the_national_total() -> None:
    periods = pd.to_datetime(["2026-01-01", "2027-01-01"])
    national = pd.DataFrame(
        {"scope_code": "ES", "frequency": "year", "period": periods, "value": [100.0, 110.0]}
    )
    regional = pd.DataFrame(
        {
            "scope_code": ["01", "02", "01", "02"],
            "frequency": "year",
            "period": np.repeat(periods, 2),
            **{column: [30.0, 60.0, 40.0, 60.0] for column in forecast.VALUE_COLUMNS},
        }
    )
    reconciled = forecast.reconcile(regional, national)
    totals = reconciled.groupby("period")["value"].sum()
    assert list(totals) == pytest.approx([100.0, 110.0])
    # Shares are kept: region 01 stays a third of 2026.
    assert reconciled["value"].iloc[0] == pytest.approx(100 / 3)
    assert (reconciled["upper_95"] == reconciled["value"]).all()


def test_build_and_validate_with_baseline_methods() -> None:
    series = forecast.prepare_series(_synthetic_tables())
    table, accuracy = forecast.build_forecasts(series, _baseline_groups())
    forecast.validate(table, accuracy, series)

    counts = table.groupby(["variable", "frequency"]).size().to_dict()
    assert counts[("electricity_demand_mwh", "month")] == 120
    assert counts[("electricity_demand_mwh", "year")] == 10 * 20
    assert counts[("population", "year")] == 10 * 20
    assert counts[("co2_intensity_t_per_mwh", "year")] == 50
    assert accuracy.groupby("series_group")["selected"].sum().eq(1).all()

    population = table[(table["variable"] == "population") & (table["scope_code"] == "ES")]
    assert population["period"].min().year == 2027  # the register ends in 2026

    report = forecast.summary(table, accuracy)
    assert report["headline"]["co2_intensity_t_per_mwh"]["scope"] == "PEN"
    assert len(report["selected"]) == len(forecast.GROUPS)


def test_validate_rejects_regions_that_do_not_add_up() -> None:
    series = forecast.prepare_series(_synthetic_tables())
    table, accuracy = forecast.build_forecasts(series, _baseline_groups())
    broken = table.copy()
    region = (broken["variable"] == "population") & (broken["scope_code"] == "01")
    broken.loc[region, "value"] *= 1.5
    broken.loc[region, ["upper_80", "upper_95"]] *= 2
    with pytest.raises(ValueError, match="add up"):
        forecast.validate(broken, accuracy, series)


# --------------------------------------------------------------------------
# statsmodels methods
# --------------------------------------------------------------------------


def test_ets_and_sarima_forecast_a_monthly_series() -> None:
    pytest.importorskip("statsmodels")
    group = forecast.GROUP_BY_NAME["electricity_demand_national"]
    y = np.log(_monthly_series(years=8))
    for method in ("ets", "sarima"):
        result = forecast.forecast_series(y, method, 24, group, _rng(7), n_paths=200)
        assert result.paths.shape == (200, 24)
        assert np.isfinite(result.paths).all()
        # The yearly pattern carries on: winter above summer.
        assert result.point[0] > result.point[6]
        assert result.specification


def test_stationary_sarima_reverts_to_the_mean() -> None:
    pytest.importorskip("statsmodels")
    group = forecast.GROUP_BY_NAME["electricity_price"]
    noise = _rng(8).normal(0, 0.1, 120)
    y = np.empty(120)
    y[0] = np.log(60)
    for step in range(1, 120):
        y[step] = np.log(60) + 0.8 * (y[step - 1] - np.log(60)) + noise[step]
    y[-1] = np.log(150)  # a price spike at the end
    result = forecast.forecast_series(y, "sarima", 120, group, _rng(9), n_paths=200)
    assert "with mean" in result.specification
    assert abs(result.point[-1] - y.mean()) < abs(y[-1] - y.mean()) / 3


def test_arima_and_ets_forecast_a_short_yearly_series() -> None:
    pytest.importorskip("statsmodels")
    group = forecast.GROUP_BY_NAME["population_national"]
    y = np.log(40e6 * 1.01 ** np.arange(12) * np.exp(_rng(10).normal(0, 0.002, 12)))
    for method in ("arima", "ets"):
        result = forecast.forecast_series(y, method, 10, group, _rng(11), n_paths=200)
        assert result.point[-1] > y[-1]
        assert result.paths.shape == (200, 10)


def test_check_invertible_ma_rejects_boundary_coefficients() -> None:
    names = ["intercept", "ar.L1", "ma.L1", "ma.S.L12", "sigma2"]
    errors = [0.01, 0.05, 0.08, 0.1, 1e-5]
    forecast.check_invertible_ma([0.0, 0.6, 0.45, -0.5, 1e-4], errors, names)
    # Estimate at the boundary.
    with pytest.raises(forecast.ForecastError, match="ma.S.L12"):
        forecast.check_invertible_ma([0.0, 0.6, 0.45, -0.9994, 1e-4], errors, names)
    # Confidence interval reaching the boundary (the case of Spanish demand).
    with pytest.raises(forecast.ForecastError, match="ma.S.L12"):
        forecast.check_invertible_ma([0.0, 0.6, 0.45, -0.924], [0.01, 0.05, 0.08, 0.33], names[:4])
    # Standard error that statsmodels could not compute.
    with pytest.raises(forecast.ForecastError, match="ma.L1"):
        forecast.check_invertible_ma([0.3], [np.nan], ["ma.L1"])
    # Autoregressive terms near 1 are not moving-average terms.
    forecast.check_invertible_ma([0.0, 0.99, 0.45, -0.5, 1e-4], errors, names)


def test_sarima_rejects_an_over_differenced_candidate() -> None:
    pytest.importorskip("statsmodels")
    # A fixed trend line and seasonal pattern plus white noise: a seasonal
    # difference over-differences it, so on 30 years of data the seasonal MA
    # coefficient of SARIMA(0,0,0)(0,1,1) goes to -1 and the fit is rejected.
    months = np.arange(360)
    y = (
        np.log(20e6) - 0.0005 * months + 0.08 * np.sin(2 * np.pi * months / 12)
        + _rng(1).normal(0, 0.02, 360)
    )
    candidates = dict(forecast._arima_candidates(y, 12, "seasonal_drift"))
    with pytest.raises(forecast.ForecastError, match="invertibility"):
        candidates["SARIMA(0, 0, 0)(0, 1, 1)[12] with drift"]()
    # The other candidates still compete, so a specification is always found.
    result = forecast.forecast_series(
        y, "sarima", 24, forecast.GROUP_BY_NAME["electricity_demand_national"], _rng(13), n_paths=200
    )
    assert result.paths.shape == (200, 24)
