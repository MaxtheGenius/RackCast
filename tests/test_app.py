"""Tests for the Streamlit app: chart builders and a headless run of every page."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app import charts
from etl.config import WAREHOUSE_PATH

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "streamlit_app.py")


def _forecast_rows(years=range(2026, 2031), value=100.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "period": pd.to_datetime([f"{year}-01-01" for year in years]),
            "value": value,
            "lower_80": value * 0.9,
            "upper_80": value * 1.1,
            "lower_95": value * 0.8,
            "upper_95": value * 1.2,
        }
    )


def test_status_label_never_relies_on_color_alone() -> None:
    assert charts.status_label("low") == "✅ low"
    assert charts.status_label("insufficient") == "⛔ insufficient"
    assert charts.status_label("medium").endswith("medium")


def test_score_map_highlights_a_municipality() -> None:
    frame = pd.DataFrame(
        {"municipality": ["A", "B", "C"], "latitude": [40.0, 41.0, None], "longitude": [-3.0, -4.0, -5.0],
         "viability_score": [80.0, 20.0, 50.0]},
        index=["1", "2", "3"],
    )
    figure = charts.score_map(frame, "viability_score", "Title", highlight="1")
    assert len(figure.data) == 2
    # The municipality without coordinates is left out; low scores first.
    assert list(figure.data[0].text) == ["B", "A"]
    assert list(figure.data[1].text) == ["A"]


def test_fan_chart_draws_history_forecast_and_intervals() -> None:
    history = pd.Series([90.0, 95.0], index=pd.to_datetime(["2024-01-01", "2025-01-01"]))
    figure = charts.fan_chart(history, _forecast_rows(), "Title", "TWh", scale=10)
    names = [trace.name for trace in figure.data]
    assert names == ["95 % interval", "80 % interval", "Observed", "Forecast (median)"]
    np.testing.assert_allclose(figure.data[3].y, 10.0)


def test_domain_and_shap_bars() -> None:
    labels = {"energy": "Energy", "water": "Water"}
    figure = charts.domain_bars(pd.Series({"energy_score": 80.0, "water_score": 40.0}), labels, "Domains")
    assert list(figure.data[0].x) == [80.0, 40.0]
    drivers = pd.DataFrame({"label": ["a", "b", "c"], "shap_value": [0.5, -0.2, 0.0], "feature_value": [1, 2, 3]})
    shap = charts.shap_bars(drivers, "SHAP")
    # Zero contributions are dropped; the largest is drawn at the top.
    assert list(shap.data[0].y) == ["b", "a"]
    assert shap.data[0].marker.color == (charts.DIVERGING_NEGATIVE, charts.DIVERGING_POSITIVE)


def test_outlook_charts_mark_the_years_beyond_the_forecast() -> None:
    years = pd.Index(range(2026, 2031), name="year")
    outlook = pd.DataFrame(
        {
            "electricity_cost_eur": 10e6, "electricity_cost_low_eur": 8e6, "electricity_cost_high_eur": 13e6,
            "staff_cost_eur": 2e6, "other_cost_eur": 1e6, "operating_cost_eur": 13e6, "revenue_eur": 20e6,
            "carbon_footprint_t": 5_000.0, "carbon_footprint_low_t": 4_000.0, "carbon_footprint_high_t": 7_000.0,
            "indirect_emissions_t": 9_000.0, "extrapolated": [False, False, False, True, True],
        },
        index=years,
    )
    cost = charts.cost_range_chart(outlook, "Cost")
    np.testing.assert_allclose(cost.data[1].y, 13.0)
    assert len(cost.layout.shapes) == 1
    assert cost.layout.shapes[0].x0 == 2028.5
    emissions = charts.emissions_chart(outlook, "Emissions")
    np.testing.assert_allclose(emissions.data[1].y, 5_000.0)


def test_accuracy_bars_mark_the_selected_method() -> None:
    accuracy = pd.DataFrame({"method": ["naive", "ets"], "mape_pct": [4.0, 3.0], "selected": [False, True]})
    figure = charts.accuracy_bars(accuracy, "Backtest")
    assert list(figure.data[0].y) == ["naive", "ets"]
    assert figure.data[0].text[1].endswith("(selected)")


PAGE_SCRIPT = """
import sys
sys.path.insert(0, {root!r})
from app import streamlit_app
streamlit_app.{page}_page()
"""


@pytest.mark.parametrize("page", ["overview", "municipality", "simulator", "forecasts"])
def test_every_page_runs_on_the_warehouse(page: str) -> None:
    if not WAREHOUSE_PATH.exists():
        pytest.skip("the Data Warehouse has not been built")
    from streamlit.testing.v1 import AppTest

    # The whole app (navigation, logo, default page), then each page alone.
    if page == "overview":
        test = AppTest.from_file(APP, default_timeout=180)
    else:
        test = AppTest.from_string(PAGE_SCRIPT.format(page=page, root=str(ROOT)), default_timeout=180)
    test.run()
    assert not test.exception, [element.message for element in test.exception]
    assert not test.error, [element.value for element in test.error]
