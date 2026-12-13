"""Data services of the RackCast web app.

Every function here returns plain, JSON-ready Python objects for the API
in ``app/server.py``. The warehouse is read once and cached; the simulator
itself (``models/simulator.py``) recomputes on every request, which takes
well under a tenth of a second for all 8,132 municipalities.
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, fields, replace
from functools import lru_cache, wraps
from typing import Any, TypeVar

import duckdb
import numpy as np
import pandas as pd

from etl.config import PROCESSED_DIR, WAREHOUSE_PATH
from etl.reference import PROVINCES, REGIONS
from models import forecast, simulator
from models.features import FEATURES, LABEL_OF, load_feature_table
from models.viability import DOMAIN_WEIGHTS, SUITABILITY_WEIGHT

GEOJSON_PATH = PROCESSED_DIR / "municipalities.geojson"

# The Canary Islands are drawn in an inset next to the peninsula, as in
# official maps of Spain: their provinces are shifted east and north.
CANARY_PROVINCES = ("35", "38")
CANARY_SHIFT = (5.5, 7.0)  # degrees of longitude and latitude
COORDINATE_DECIMALS = 3  # about 100 m: plenty for a national map

DOMAINS = {
    "energy": ("Energy", "Grid access, voltage and the regional energy mix"),
    "connectivity": ("Connectivity", "Fiber, 5G, Internet exchanges and submarine cables"),
    "water": ("Water", "Reservoir stress, droughts and the state of aquifers"),
    "climate": ("Climate", "Temperature, heat waves and humidity for free cooling"),
    "land": ("Land", "Vacant urban plots, industrial land and land value"),
    "risk": ("Natural risk", "Flood exposure and seismic hazard"),
    "socioeconomic": ("Socioeconomic", "Talent, companies, income and population"),
    "environmental": ("Environmental", "Protected areas and the grid's carbon intensity"),
}

ELECTRICITY_SYSTEMS = {
    "PEN": "Peninsular system", "04": "Balearic Islands", "05": "Canary Islands", "18": "Ceuta", "19": "Melilla",
}

# Variables of fact_forecast: label, unit, divisor for display and the
# series group that holds their history (national, regional or per system).
FORECAST_VARIABLES = {
    "electricity_demand_mwh": {
        "label": "Electricity demand", "unit": "TWh", "scale": 1e6, "digits": 1,
        "groups": {"national": "electricity_demand_national", "regional": "electricity_demand_regional"},
        "yearly": "sum",
    },
    "electricity_price_eur_mwh": {
        "label": "Wholesale electricity price", "unit": "EUR/MWh", "scale": 1.0, "digits": 1,
        "groups": {"national": "electricity_price"}, "yearly": "mean",
    },
    "renewable_share_pct": {
        "label": "Renewable share of generation", "unit": "%", "scale": 1.0, "digits": 1,
        "groups": {"national": "renewable_share"},
    },
    "co2_intensity_t_per_mwh": {
        "label": "Carbon intensity of electricity", "unit": "g CO2-eq/kWh", "scale": 1e-3, "digits": 0,
        "groups": {"system": "co2_intensity"},
    },
    "population": {
        "label": "Population", "unit": "million", "scale": 1e6, "digits": 2,
        "groups": {"national": "population_national", "regional": "population_regional"},
    },
}


class WarehouseMissing(RuntimeError):
    """The Data Warehouse, its scores or its forecasts have not been built yet."""


T = TypeVar("T")


def loaded_once(function: Callable[[], T]) -> Callable[[], T]:
    """Cache a loader's result, computing it once even when requests ask for it at the same time.

    ``lru_cache`` alone lets concurrent first calls (the warm-up thread and
    a visitor) all compute the same table; a lock makes the others wait for
    the first. ``cache_clear`` forgets the result, as with ``lru_cache``.
    """
    cached = lru_cache(maxsize=1)(function)
    lock = threading.Lock()

    @wraps(function)
    def wrapper() -> T:
        """Return the cached value, computing it once even when requests arrive together."""
        with lock:
            return cached()

    wrapper.cache_clear = cached.cache_clear  # type: ignore[attr-defined]
    return wrapper


def require_warehouse() -> None:
    """Raise ``WarehouseMissing`` until the pipeline has built the Data Warehouse."""
    if not WAREHOUSE_PATH.exists():
        raise WarehouseMissing("The Data Warehouse has not been built yet. Run python -m etl.run_pipeline first.")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def clean(value: Any) -> Any:
    """A JSON-safe version of ``value``: NaN and NA become None, numpy scalars Python ones."""
    if isinstance(value, dict):
        return {str(key): clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if isinstance(value, np.ndarray):
        return [clean(item) for item in value.tolist()]
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return value


def province_name(code: str) -> str:
    """The display name of a province from its two-digit code."""
    return PROVINCES[code][1] if code in PROVINCES else code


def region_name(code: str) -> str:
    """The display name of a region (autonomous community or city) from its two-digit code."""
    return REGIONS[code][1] if code in REGIONS else code


@contextmanager
def warehouse() -> Iterator[duckdb.DuckDBPyConnection]:
    """A read-only connection to the warehouse, closed on exit.

    Opening the file costs more than a small query, so a request that runs
    several queries shares one connection; none stays open between
    requests, so the pipeline can replace the file while the app runs.
    """
    require_warehouse()
    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as connection:
        yield connection


def query(sql: str, parameters: list | None = None, connection: duckdb.DuckDBPyConnection | None = None) -> pd.DataFrame:
    """Run a read-only query on the warehouse, on ``connection`` if given."""
    if connection is not None:
        return connection.execute(sql, parameters or []).df()
    with warehouse() as own:
        return own.execute(sql, parameters or []).df()


@loaded_once
def context() -> simulator.Context:
    """Municipalities, scores, profiles and forecasts, loaded once."""
    require_warehouse()
    try:
        return simulator.load_context()
    except FileNotFoundError as error:
        raise WarehouseMissing(str(error)) from error


# --------------------------------------------------------------------------
# Map
# --------------------------------------------------------------------------


def _round_ring(ring: list, decimals: int) -> list:
    """Round a ring's coordinates and drop the consecutive duplicates rounding creates."""
    rounded = []
    for lon, lat, *_ in ring:
        point = [round(lon, decimals), round(lat, decimals)]
        if not rounded or point != rounded[-1]:
            rounded.append(point)
    if rounded and rounded[0] != rounded[-1]:
        rounded.append(rounded[0])
    return rounded


def _shift_ring(ring: list, shift: tuple[float, float]) -> list:
    return [[lon + shift[0], lat + shift[1]] for lon, lat in ring]


def simplify_geometry(geometry: dict, decimals: int = COORDINATE_DECIMALS,
                      shift: tuple[float, float] | None = None) -> dict:
    """Round a (Multi)Polygon to ``decimals`` and optionally shift it.

    Rings that collapse to fewer than four points are dropped, so tiny
    islets do not leave degenerate polygons behind.
    """
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    result = []
    for polygon in polygons:
        rings = []
        for ring in polygon:
            ring = _shift_ring(ring, shift) if shift else ring
            ring = _round_ring(ring, decimals)
            if len(ring) >= 4:
                rings.append(ring)
        if rings:
            result.append(rings)
    return {"type": "MultiPolygon", "coordinates": result}


def canary_frame(features_: list[dict]) -> list[list[float]]:
    """Corners of the inset frame drawn around the shifted Canary Islands."""
    lons, lats = [], []
    for feature in features_:
        if feature["properties"]["municipality_code"][:2] in CANARY_PROVINCES:
            for polygon in feature["geometry"]["coordinates"]:
                for lon, lat in polygon[0]:
                    lons.append(lon)
                    lats.append(lat)
    if not lons:
        return []
    west, east, south, north = min(lons) - 0.35, max(lons) + 0.35, min(lats) - 0.35, max(lats) + 0.35
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


@loaded_once
def geojson_bytes() -> bytes:
    """Municipal boundaries for the web maps: rounded, Canary Islands in an inset."""
    if not GEOJSON_PATH.exists():
        raise WarehouseMissing("The municipal boundaries have not been built yet. Run python -m etl.run_pipeline first.")
    source = json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))
    output = []
    for feature in source["features"]:
        code = feature["properties"]["municipality_code"]
        shift = CANARY_SHIFT if code[:2] in CANARY_PROVINCES else None
        geometry = simplify_geometry(feature["geometry"], shift=shift)
        if geometry["coordinates"]:
            output.append({"type": "Feature", "id": code,
                           "properties": {"municipality_code": code, "name": feature["properties"].get("name")},
                           "geometry": geometry})
    collection = {"type": "FeatureCollection", "features": output, "rackcast": {"canary_frame": canary_frame(output)}}
    return json.dumps(collection, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


# --------------------------------------------------------------------------
# Municipalities
# --------------------------------------------------------------------------


@loaded_once
def features() -> pd.DataFrame:
    """The model's indicator table, one row per municipality.

    Yes/no indicators (stored as 0 and 1) become booleans, so the profile
    shows them as yes or no.
    """
    require_warehouse()
    table = load_feature_table().set_index("municipality_code")
    for column in table.columns:
        values = table[column].dropna()
        if pd.api.types.is_numeric_dtype(values) and len(values) and values.isin([0, 1]).all():
            table[column] = table[column].astype("boolean")
    return table


def municipality_index() -> list[dict]:
    """Every municipality for the search box and the maps, best first."""
    towns = context().municipalities.sort_values("viability_rank")
    return clean([
        {
            "code": code,
            "name": row.municipality,
            "province": province_name(row.province_code),
            "region": region_name(row.region_code),
            "score": row.viability_score,
            "rank": row.viability_rank,
        }
        for code, row in towns.iterrows()
    ])


def _domain_scores(row: pd.Series) -> list[dict]:
    return [
        {"key": key, "label": label, "description": description, "score": row[f"{key}_score"],
         "weight": DOMAIN_WEIGHTS[key]}
        for key, (label, description) in DOMAINS.items()
    ]


def municipality_detail(code: str) -> dict:
    """Scores, drivers, indicators and demand forecast of one municipality."""
    towns = context().municipalities
    if code not in towns.index:
        raise KeyError(code)
    town = towns.loc[code]

    with warehouse() as connection:
        drivers = query(
            "SELECT feature, domain, feature_value, shap_value FROM fact_viability_drivers "
            "WHERE municipality_code = ? AND shap_value <> 0 ORDER BY ABS(shap_value) DESC LIMIT 10",
            [code], connection,
        )
        observed = query(
            "SELECT year, electricity_consumption_mwh AS value FROM fact_energy WHERE municipality_code = ? ORDER BY year",
            [code], connection,
        )
        future = query(
            "SELECT year, demand_mwh AS value, lower_80_mwh AS lower_80, upper_80_mwh AS upper_80, "
            "lower_95_mwh AS lower_95, upper_95_mwh AS upper_95 FROM municipal_demand_forecast "
            "WHERE municipality_code = ? ORDER BY year",
            [code], connection,
        )
    indicators = features().loc[code] if code in features().index else pd.Series(dtype=float)
    profile = []
    for key, (label, _) in DOMAINS.items():
        items = [
            {"label": feature.label, "value": indicators.get(feature.name), "higher_is_better": feature.higher_is_better}
            for feature in FEATURES
            if feature.domain == key and feature.name in indicators.index
        ]
        profile.append({"key": key, "label": label, "items": items})

    return clean({
        "code": code,
        "name": town["municipality"],
        "province": province_name(town["province_code"]),
        "region": region_name(town["region_code"]),
        "population": town["population"],
        "data_centers": town["data_centers"],
        "rank": town["viability_rank"],
        "total": len(towns),
        "viability": town["viability_score"],
        "suitability": town["suitability_score"],
        "market_fit": town["market_fit_score"],
        "domains": _domain_scores(town),
        "drivers": [
            {"label": LABEL_OF.get(row.feature, row.feature), "domain": row.domain, "value": row.feature_value,
             "shap": row.shap_value}
            for row in drivers.itertuples()
        ],
        "profile": profile,
        "demand": {
            "history": {"x": observed["year"].tolist(), "y": observed["value"].tolist()},
            "forecast": future.to_dict(orient="list"),
            "unit": "MWh",
        },
    })


# --------------------------------------------------------------------------
# Forecasts
# --------------------------------------------------------------------------


@loaded_once
def forecast_history() -> dict[str, pd.DataFrame]:
    """Observed series of every forecast group (wide: one column per scope)."""
    require_warehouse()
    return forecast.prepare_series(forecast.load_tables())


def scope_name(variable: str, scope: str) -> str:
    """The name of a forecast's scope: Spain, a region or an electricity system."""
    if variable == "co2_intensity_t_per_mwh":
        return ELECTRICITY_SYSTEMS.get(scope, scope)
    return "Spain" if scope == "ES" else region_name(scope)


def forecast_catalog() -> dict:
    """Variables, their scopes and frequencies, for the Forecasts page.

    Each scope lists its own frequencies: the monthly forecasts exist for
    Spain only, so a region offers the yearly one alone.
    """
    table = query("SELECT DISTINCT variable, scope_code, frequency FROM fact_forecast")

    def frequencies(rows: pd.DataFrame) -> list[str]:
        """The frequencies of a scope, yearly first."""
        return sorted(rows["frequency"].unique(), key=lambda frequency: frequency != "year")

    catalog = []
    for variable, meta in FORECAST_VARIABLES.items():
        rows = table[table["variable"] == variable]
        if rows.empty:
            continue
        scopes = sorted(rows["scope_code"].unique(), key=lambda code: (code not in ("ES", "PEN"), code))
        catalog.append({
            "variable": variable, "label": meta["label"], "unit": meta["unit"],
            "scopes": [
                {"code": code, "name": scope_name(variable, code), "frequencies": frequencies(rows[rows["scope_code"] == code])}
                for code in scopes
            ],
            "frequencies": frequencies(rows),
        })
    return {"variables": catalog}


def _history_group(variable: str, scope: str) -> str:
    groups = FORECAST_VARIABLES[variable]["groups"]
    if "system" in groups:
        return groups["system"]
    return groups["national"] if scope == "ES" else groups["regional"]


def observed_series(variable: str, scope: str, frequency: str) -> pd.Series:
    """The observed history of a variable at the frequency of its forecast."""
    group = _history_group(variable, scope)
    series = forecast_history()[group][scope].dropna()
    method = FORECAST_VARIABLES[variable].get("yearly")
    if frequency == "year" and method and isinstance(series.index, pd.DatetimeIndex) and series.index.month.nunique() > 1:
        series = series.groupby(series.index.year).agg(method)
        series.index = pd.to_datetime([f"{year}-01-01" for year in series.index])
    return series


def forecast_series(variable: str, scope: str, frequency: str) -> dict:
    """History, forecast with intervals and backtest of one series."""
    if variable not in FORECAST_VARIABLES:
        raise KeyError(variable)
    meta = FORECAST_VARIABLES[variable]
    group = _history_group(variable, scope)
    with warehouse() as connection:
        future = query(
            "SELECT period, method, specification, value, lower_80, upper_80, lower_95, upper_95 FROM fact_forecast "
            "WHERE variable = ? AND scope_code = ? AND frequency = ? ORDER BY period",
            [variable, scope, frequency], connection,
        )
        accuracy = query(
            "SELECT method, mape_pct, coverage_80_pct, coverage_95_pct, forecasts, selected "
            "FROM fact_forecast_accuracy WHERE series_group = ? ORDER BY mape_pct",
            [group], connection,
        )
    if future.empty:
        raise KeyError(f"{variable}/{scope}/{frequency}")
    observed = observed_series(variable, scope, frequency)
    scale = meta["scale"]
    future["period"] = pd.to_datetime(future["period"])
    return clean({
        "variable": variable, "label": meta["label"], "unit": meta["unit"], "digits": meta["digits"],
        "scope": scope, "scope_name": scope_name(variable, scope), "frequency": frequency,
        "method": future["method"].iloc[0], "specification": future["specification"].iloc[0],
        "history": {"x": [d.strftime("%Y-%m-%d") for d in observed.index], "y": (observed / scale).tolist()},
        "forecast": {
            "x": future["period"].dt.strftime("%Y-%m-%d").tolist(),
            **{column: (future[column] / scale).tolist()
               for column in ("value", "lower_80", "upper_80", "lower_95", "upper_95")},
        },
        "accuracy": accuracy.to_dict(orient="records"),
    })


# --------------------------------------------------------------------------
# Overview
# --------------------------------------------------------------------------


def _headline(variable: str, scope: str) -> dict:
    series = forecast_series(variable, scope, "year")
    history = series["history"]
    return {
        "variable": variable, "label": series["label"], "unit": series["unit"], "digits": series["digits"],
        "scope_name": series["scope_name"],
        "last_observed": {"year": int(history["x"][-1][:4]), "value": history["y"][-1]},
        "last_forecast": {"year": int(series["forecast"]["x"][-1][:4]), "value": series["forecast"]["value"][-1],
                          "lower_95": series["forecast"]["lower_95"][-1], "upper_95": series["forecast"]["upper_95"][-1]},
        "history": {"x": history["x"][-11:], "y": history["y"][-11:]},
        "forecast": series["forecast"],
    }


@loaded_once
def overview() -> dict:
    """Key figures, the top municipalities and the forecast headlines."""
    from etl.run_pipeline import STEPS

    towns = context().municipalities
    default = simulator.simulate(simulator.DataCenter(), context())
    top = towns.sort_values("viability_rank").head(10)
    forecasts = query("SELECT COUNT(*) AS n FROM fact_forecast")["n"].iloc[0]
    return clean({
        "figures": {
            "municipalities": len(towns),
            "pipelines": len(STEPS),
            "indicators": len(FEATURES),
            "municipalities_with_data_centers": int((towns["data_centers"] > 0).sum()),
            "data_centers": int(towns["data_centers"].sum()),
            "feasible_default": int(default["feasible"].sum()),
            "forecasts": int(forecasts),
            "horizon_years": forecast.HORIZON_YEARS,
        },
        "best": {"code": top.index[0], "name": top["municipality"].iloc[0], "score": top["viability_score"].iloc[0],
                 "province": province_name(top["province_code"].iloc[0])},
        "top": [
            {"code": code, "name": row.municipality, "province": province_name(row.province_code),
             "score": row.viability_score, "rank": row.viability_rank, "data_centers": row.data_centers}
            for code, row in top.iterrows()
        ],
        "domains": [
            {"key": key, "label": label, "description": description, "weight": DOMAIN_WEIGHTS[key]}
            for key, (label, description) in DOMAINS.items()
        ],
        "blend": {"suitability": SUITABILITY_WEIGHT, "market_fit": round(1 - SUITABILITY_WEIGHT, 2)},
        "headlines": [
            _headline("electricity_demand_mwh", "ES"),
            _headline("electricity_price_eur_mwh", "ES"),
            _headline("renewable_share_pct", "ES"),
            _headline("co2_intensity_t_per_mwh", "PEN"),
        ],
    })


# --------------------------------------------------------------------------
# Simulator
# --------------------------------------------------------------------------

# How the simulator form is drawn: groups of inputs with label, unit, limits
# and step. ``optional`` inputs are derived by the simulator when left empty.
FORM = [
    {"key": "infrastructure", "label": "Infrastructure", "fields": [
        {"name": "it_power_mw", "label": "IT power", "unit": "MW", "min": 0.5, "max": 1000, "step": 0.5, "control": "range", "range_max": 300},
        {"name": "built_area_m2", "label": "Built area", "unit": "m²", "min": 100, "max": 1_000_000, "step": 500},
        {"name": "technical_rooms", "label": "Technical rooms", "unit": "", "min": 0, "max": 500, "step": 1},
        {"name": "racks", "label": "Racks", "unit": "", "min": 0, "max": 100_000, "step": 50},
        {"name": "servers", "label": "Servers", "unit": "", "min": 0, "max": 2_000_000, "step": 500},
        {"name": "storage_pb", "label": "Storage", "unit": "PB", "min": 0, "max": 100_000, "step": 1},
        {"name": "compute_tflops", "label": "Computing capacity", "unit": "TFLOPS", "min": 0, "max": 1e9, "step": 1000},
        {"name": "tier", "label": "Tier", "control": "segmented", "options": list(simulator.TIERS)},
    ]},
    {"key": "energy", "label": "Energy", "fields": [
        {"name": "pue", "label": "PUE", "unit": "", "min": 1.0, "max": 2.5, "step": 0.01, "control": "range"},
        {"name": "utilization", "label": "Average IT load", "unit": "%", "min": 10, "max": 100, "step": 1,
         "control": "range", "percent": True},
        {"name": "renewable_required_pct", "label": "Renewable energy required", "unit": "%", "min": 0, "max": 100,
         "step": 5, "control": "range"},
        {"name": "own_solar_mw", "label": "Own solar PV", "unit": "MW", "min": 0, "max": 1000, "step": 1},
        {"name": "own_wind_mw", "label": "Own wind", "unit": "MW", "min": 0, "max": 1000, "step": 1},
        {"name": "annual_consumption_mwh", "label": "Annual consumption", "unit": "MWh", "min": 0, "max": 1e8,
         "step": 1000, "optional": True, "hint": "Derived from IT power × PUE × hours × load"},
        {"name": "peak_power_mw", "label": "Peak power", "unit": "MW", "min": 0, "max": 5000, "step": 0.5,
         "optional": True, "hint": "Derived from IT power × PUE"},
    ]},
    {"key": "water", "label": "Water", "fields": [
        {"name": "cooling_type", "label": "Cooling", "control": "segmented", "options": list(simulator.COOLING_TYPES)},
        {"name": "wue_l_per_kwh", "label": "WUE", "unit": "L/kWh", "min": 0, "max": 5, "step": 0.01, "optional": True,
         "hint": "Derived from the cooling type"},
        {"name": "water_liters_per_day", "label": "Water use", "unit": "L/day", "min": 0, "max": 1e8, "step": 1000,
         "optional": True, "hint": "Derived from the WUE and the IT energy"},
    ]},
    {"key": "connectivity", "label": "Connectivity", "fields": [
        {"name": "traffic_average_gbps", "label": "Average traffic", "unit": "Gbps", "min": 0, "max": 100_000, "step": 10},
        {"name": "traffic_peak_gbps", "label": "Peak traffic", "unit": "Gbps", "min": 0, "max": 400_000, "step": 10},
        {"name": "operators_required", "label": "Network operators within 50 km", "unit": "", "min": 0, "max": 100, "step": 1},
        {"name": "max_latency_ms", "label": "Maximum latency to a major hub", "unit": "ms", "min": 1, "max": 50,
         "step": 0.5, "control": "range"},
    ]},
    {"key": "economics", "label": "Economics", "fields": [
        {"name": "initial_investment_eur", "label": "Initial investment", "unit": "EUR", "min": 0, "max": 1e11,
         "step": 1e6, "optional": True, "hint": "Derived from 9 M EUR per MW of IT power"},
        {"name": "operating_costs_eur_year", "label": "Other operating costs", "unit": "EUR/year", "min": 0,
         "max": 1e10, "step": 1e5, "optional": True, "hint": "Derived as 2 % of the investment per year"},
        {"name": "useful_life_years", "label": "Useful life", "unit": "years", "min": 5, "max": 30, "step": 1,
         "control": "range"},
        {"name": "staff", "label": "Staff", "unit": "people", "min": 0, "max": 10_000, "step": 5},
    ]},
]

ASSUMPTION_FIELDS = [
    {"name": "access_toll_eur_mwh", "label": "Network tolls and charges", "unit": "EUR/MWh", "min": 0, "max": 200, "step": 1},
    {"name": "revenue_eur_per_kw_month", "label": "Colocation price", "unit": "EUR/kW/month", "min": 0, "max": 1000, "step": 5},
    {"name": "staff_cost_eur", "label": "Cost per employee", "unit": "EUR/year", "min": 0, "max": 500_000, "step": 1000},
    {"name": "investment_eur_per_mw", "label": "Construction cost", "unit": "EUR/MW", "min": 0, "max": 5e7, "step": 1e5},
    {"name": "discount_rate_pct", "label": "Discount rate", "unit": "%", "min": 0, "max": 15, "step": 0.5},
    {"name": "transit_eur_per_mbps_month", "label": "IP transit price", "unit": "EUR/Mbps/month", "min": 0, "max": 10,
     "step": 0.05},
    {"name": "electricity_pass_through", "label": "Customers pay the electricity at cost", "control": "switch"},
]


def simulator_schema() -> dict:
    """Defaults and limits of every simulator input, for the form."""
    center = asdict(simulator.DataCenter())
    assumptions = asdict(simulator.Assumptions())
    first_year = context().first_year
    return clean({
        "groups": FORM,
        "assumptions": ASSUMPTION_FIELDS,
        "defaults": {"center": center, "assumptions": assumptions, "weights": dict(DOMAIN_WEIGHTS),
                     "suitability_weight": SUITABILITY_WEIGHT, "start_year": first_year,
                     "exclude_high_regulatory_risk": False},
        "domains": [{"key": key, "label": label} for key, (label, _) in DOMAINS.items()],
        "start_years": [first_year, first_year + simulator.START_YEAR_SPAN],
    })


FORM_FIELDS = {item["name"]: item for group in FORM for item in group["fields"]}
ADJUSTABLE_ASSUMPTIONS = {item["name"]: item for item in ASSUMPTION_FIELDS}


def check_limits(values: dict, specs: dict[str, dict]) -> None:
    """Refuse values outside the limits the form shows (``min`` and ``max``).

    The same limits bound the API, so no request can ask for a data center
    the form could not describe. Percentages shown in the form (``percent``)
    are shares in the simulator: 10-100 % in the form is 0.1-1 here. Types
    are checked first, so the comparison never fails.
    """
    for name, value in values.items():
        spec = specs.get(name)
        if spec is None or "min" not in spec or value is None:
            continue
        simulator.check_number(name, value)
        scale = 100 if spec.get("percent") else 1
        low, high = spec["min"] / scale, spec["max"] / scale
        if not low <= value <= high:
            raise simulator.SimulationError(f"{name} must be between {low:g} and {high:g}")


def build_center(values: dict | None) -> simulator.DataCenter:
    """The data center with the given inputs, checked against the form's limits."""
    values = values or {}
    if not isinstance(values, dict):
        raise simulator.SimulationError("center must be an object of input values")
    center = simulator.with_values(simulator.DataCenter(), **values)
    check_limits(values, FORM_FIELDS)
    return center


def build_assumptions(values: dict | None) -> simulator.Assumptions:
    """Assumptions with the given overrides.

    Only the assumptions the form offers can be changed (the others keep
    their documented defaults); unknown names are rejected, and every
    value is checked for its type and the form's limits.
    """
    values = values or {}
    known = {item.name for item in fields(simulator.Assumptions)}
    unknown = set(values) - known
    if unknown:
        raise simulator.SimulationError(f"unknown assumptions: {', '.join(sorted(unknown))}")
    fixed = set(values) - set(ADJUSTABLE_ASSUMPTIONS)
    if fixed:
        raise simulator.SimulationError(f"assumptions that keep their documented defaults: {', '.join(sorted(fixed))}")
    assumptions = replace(simulator.Assumptions(), **values)
    assumptions.validate()
    check_limits(values, ADJUSTABLE_ASSUMPTIONS)
    return assumptions


RANKING_COLUMNS = [
    "municipality", "province_code", "region_code", "viability_score", "viability_rank", "recommended_rank",
    "feasible", "grid_status", "grid_capacity_mw", "water_risk", "regulatory_risk", "latency_ms", "operators_ok",
    "energy_share_of_municipal_pct", "water_share_of_municipal_use_pct",
]


def run_simulation(
    center_values: dict | None = None,
    assumption_values: dict | None = None,
    weights: dict[str, float] | None = None,
    suitability_weight: float = SUITABILITY_WEIGHT,
    start_year: int | None = None,
    exclude_high_regulatory_risk: bool = False,
    municipality: str | None = None,
    top: int = 25,
) -> dict:
    """Simulate a data center in every municipality and detail one of them.

    Returns the data center's own balance, the number of feasible
    municipalities, the ``top`` recommended ones, compact arrays for the
    map, and the year-by-year outlook, checks and territorial impact at
    ``municipality`` (the best recommended one when not given).
    """
    center = build_center(center_values)
    assumptions = build_assumptions(assumption_values)
    ctx = context()
    result = simulator.simulate(center, ctx, weights, suitability_weight, start_year, assumptions,
                                exclude_high_regulatory_risk)
    code = municipality if municipality in result.index else result.index[0]
    outlook, summary = simulator.municipality_outlook(center, ctx, code, start_year, assumptions)
    flows = simulator.balance(center, assumptions)
    row = result.loc[code]

    ranking = result.head(top)
    return clean({
        "balance": asdict(flows),
        "design": simulator.design_checks(center, assumptions),
        "feasible": int(result["feasible"].sum()),
        "total": len(result),
        "ranking": [
            {"code": index, "name": item["municipality"], "province": province_name(item["province_code"]),
             **{column: item[column] for column in RANKING_COLUMNS[3:]}}
            for index, item in ranking.iterrows()
        ],
        "map": {
            "codes": result.index.tolist(),
            "score": result["viability_score"].round(1).tolist(),
            "feasible": result["feasible"].tolist(),
        },
        "selected": {
            "code": code,
            "name": row["municipality"],
            "province": province_name(row["province_code"]),
            "region": region_name(row["region_code"]),
            "row": {column: row[column] for column in result.columns if column not in ("latitude", "longitude")},
            "summary": summary,
            "outlook": {"year": outlook.index.tolist(),
                        **{column: outlook[column].tolist() for column in outlook.columns}},
        },
        "assumptions": {
            "local_jobs_per_mw": assumptions.local_jobs_per_mw,
            "local_spending_share": assumptions.local_spending_share,
            "electricity_tax_pct": assumptions.electricity_tax_pct,
            "access_toll_eur_mwh": assumptions.access_toll_eur_mwh,
            "discount_rate_pct": assumptions.discount_rate_pct,
        },
    })
