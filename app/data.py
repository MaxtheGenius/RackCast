"""Data access for the RackCast app.

Everything is read once from the Data Warehouse and cached by Streamlit,
so moving a slider only recomputes the simulation, never the queries.
"""

from __future__ import annotations

import json

import duckdb
import pandas as pd
import streamlit as st

from etl.config import WAREHOUSE_PATH
from models import forecast, simulator
from models.features import LABEL_OF
from models.viability import DOMAIN_WEIGHTS

DOMAIN_LABELS = {
    "energy": "Energy",
    "connectivity": "Connectivity",
    "water": "Water",
    "climate": "Climate",
    "land": "Land",
    "risk": "Natural risk",
    "socioeconomic": "Socioeconomic",
    "environmental": "Environmental",
}
assert set(DOMAIN_LABELS) == set(DOMAIN_WEIGHTS)

# The variables of fact_forecast, with their label, unit and scale.
FORECAST_VARIABLES = {
    "electricity_demand_mwh": ("Electricity demand", "TWh", 1e6),
    "electricity_price_eur_mwh": ("Wholesale electricity price", "EUR/MWh", 1.0),
    "renewable_share_pct": ("Renewable share of generation", "%", 1.0),
    "co2_intensity_t_per_mwh": ("Carbon intensity of electricity", "g CO2-eq/kWh", 1e-3),
    "population": ("Population", "millions", 1e6),
}
# Series group that holds the history of each variable and scope.
HISTORY_GROUP = {
    ("electricity_demand_mwh", "national"): "electricity_demand_national",
    ("electricity_demand_mwh", "regional"): "electricity_demand_regional",
    ("electricity_price_eur_mwh", "national"): "electricity_price",
    ("renewable_share_pct", "national"): "renewable_share",
    ("co2_intensity_t_per_mwh", "system"): "co2_intensity",
    ("population", "national"): "population_national",
    ("population", "regional"): "population_regional",
}


class WarehouseMissing(RuntimeError):
    """The warehouse, the scores or the forecasts have not been built."""


def warehouse_ready() -> bool:
    return WAREHOUSE_PATH.exists()


@st.cache_resource(show_spinner="Loading the Data Warehouse...")
def context() -> simulator.Context:
    """Municipalities, scores, profiles and forecasts for the simulator."""
    if not warehouse_ready():
        raise WarehouseMissing("The Data Warehouse has not been built yet.")
    try:
        return simulator.load_context()
    except Exception as error:
        raise WarehouseMissing(str(error)) from error


def query(sql: str, parameters: list | None = None) -> pd.DataFrame:
    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as connection:
        return connection.execute(sql, parameters or []).df()


@st.cache_data(show_spinner=False)
def drivers(municipality_code: str) -> pd.DataFrame:
    """SHAP contributions of every model indicator for one municipality."""
    frame = query(
        "SELECT feature, domain, feature_value, shap_value FROM fact_viability_drivers "
        "WHERE municipality_code = ? ORDER BY ABS(shap_value) DESC",
        [municipality_code],
    )
    frame["label"] = frame["feature"].map(LABEL_OF).fillna(frame["feature"])
    return frame


@st.cache_data(show_spinner=False)
def profile(municipality_code: str) -> dict:
    """Every profile view of one municipality, as label -> value."""
    views = {
        "Energy": "energy_profile",
        "Connectivity": "telecom_profile",
        "Water": "water_profile",
        "Climate": "climate_normals",
        "Land and natural hazards": "land_profile",
        "Socioeconomic": "socioeconomic_profile",
        "Environmental": "environmental_profile",
    }
    result = {}
    for title, view in views.items():
        frame = query(f"SELECT * FROM {view} WHERE municipality_code = ?", [municipality_code])
        if "year" in frame:
            frame = frame.sort_values("year").tail(1)
        result[title] = frame.drop(columns=["municipality_code"]).iloc[0].to_dict() if not frame.empty else {}
    return result


@st.cache_data(show_spinner=False)
def forecasts() -> pd.DataFrame:
    frame = query("SELECT * FROM fact_forecast")
    frame["period"] = pd.to_datetime(frame["period"])
    return frame


@st.cache_data(show_spinner=False)
def accuracy() -> pd.DataFrame:
    return query("SELECT * FROM fact_forecast_accuracy ORDER BY series_group, mape_pct")


@st.cache_data(show_spinner=False)
def history() -> dict[str, pd.DataFrame]:
    """Observed series of every forecast group (wide: one column per scope)."""
    return forecast.prepare_series(forecast.load_tables())


@st.cache_data(show_spinner=False)
def region_names() -> dict[str, str]:
    from etl.reference import REGIONS

    return {code: names[1] for code, names in REGIONS.items()}


@st.cache_data(show_spinner=False)
def forecast_metrics() -> dict:
    path = forecast.ARTIFACTS_DIR / "forecast_metrics.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
