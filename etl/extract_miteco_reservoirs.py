"""ETL for reservoirs: water availability and hydrological droughts per municipality.

Source: MITECO, Boletín Hidrológico semanal (weekly hydrological bulletin),
published as public ArcGIS feature layers behind the bulletin's map viewer:

    - ``Embalses_Mapa``: every peninsular reservoir larger than 5 hm³ in the
      latest bulletin, with its location, capacity and stored volume;
    - ``Embalses_Total``: every weekly record since 1988, from which the
      annual mean stored volume of each reservoir is computed on the server.

The bulletin covers the mainland only, so the Balearic and Canary Islands,
Ceuta and Melilla get no reservoir indicators (their supply relies largely
on groundwater and desalination).

Per municipality and year, the reservoirs within ``RADIUS_KM`` are taken as
its water reserve:

    - ``water_availability_hm3``: their mean stored volume in the year;
    - ``reservoir_fill_pct``: that volume as a share of their capacity;
    - ``hydrological_drought``: true when the fill is below the 25th
      percentile of the same reservoirs' annual fills since 1990, that is, a
      year drier than three out of four for that area.

Outputs:
    - ``data/processed/reservoirs.parquet``: the reservoirs, for the map;
    - ``data/processed/fact_water.parquet``: annual indicators, 2016-2025;
    - ``data/processed/fact_reservoir_access.parquet``: nearest reservoir and
      capacity within ``RADIUS_KM`` of each municipality.

Usage:
    python -m etl.extract_miteco_reservoirs [--force]
"""

from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from etl import arcgis
from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import haversine_km, nearest_distance_km
from etl.utils import get_logger, write_parquet

RESERVOIRS_LAYER = arcgis.layer_url("Embalses_Mapa", 0)
HISTORY_LAYER = arcgis.layer_url("Embalses_Total", 0)

HISTORY_FIRST_YEAR = 1990
FIRST_YEAR = 2016
LAST_YEAR = 2025
RADIUS_KM = 100
# A reservoir-year is used only with most of its weekly records.
MIN_WEEKS = 40
DROUGHT_PERCENTILE = 25
# MITECO reports about 56,000 hm³ of peninsular capacity.
TOTAL_CAPACITY_RANGE_HM3 = (50_000, 60_000)
RESERVOIR_COUNT_RANGE = (300, 450)
# Only the islands, Ceuta and Melilla (about 2 % of municipalities) lack
# bulletin reservoirs within reach.
MIN_COVERAGE = 0.9

RAW_MITECO_DIR = RAW_DIR / "miteco"
RESERVOIRS_RAW_PATH = RAW_MITECO_DIR / "reservoirs.geojson"
HISTORY_RAW_DIR = RAW_MITECO_DIR / "reservoir_history"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
RESERVOIRS_OUTPUT_PATH = PROCESSED_DIR / "reservoirs.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_water.parquet"
ACCESS_OUTPUT_PATH = PROCESSED_DIR / "fact_reservoir_access.parquet"

logger = get_logger("miteco_reservoirs")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _history_path(year: int) -> Path:
    return HISTORY_RAW_DIR / f"{year}.json"


def extract(force: bool = False) -> None:
    """Download the reservoir list and one statistics query per year (cached)."""
    if force or not RESERVOIRS_RAW_PATH.exists():
        logger.info("Downloading the reservoir list from MITECO")
        reservoirs = arcgis.query_all_geojson(
            RESERVOIRS_LAYER,
            {"outFields": "EMBALSE_ID,embalse_nombre,agua_total,agua_actual,ambito_nombre,Uso,fecha"},
        )
        arcgis.save_json(reservoirs, RESERVOIRS_RAW_PATH)
    else:
        logger.info("Using cached file %s", RESERVOIRS_RAW_PATH)

    statistics = json.dumps(
        [
            {"statisticType": "avg", "onStatisticField": "agua_actual", "outStatisticFieldName": "mean_stored_hm3"},
            {"statisticType": "max", "onStatisticField": "agua_total", "outStatisticFieldName": "capacity_hm3"},
            {"statisticType": "count", "onStatisticField": "agua_actual", "outStatisticFieldName": "weeks"},
        ]
    )
    years = [year for year in range(HISTORY_FIRST_YEAR, LAST_YEAR + 1) if force or not _history_path(year).exists()]
    if years:
        logger.info("Downloading %d years of reservoir history from MITECO", len(years))
    for year in years:
        answer = arcgis.query(
            HISTORY_LAYER,
            {
                "where": f"boletin_anyo={year}",
                "groupByFieldsForStatistics": "EMBALSE_ID",
                "outStatistics": statistics,
                "f": "json",
            },
        )
        arcgis.save_json([feature["attributes"] for feature in answer.get("features", [])], _history_path(year))


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def read_reservoirs(path: Path = RESERVOIRS_RAW_PATH) -> pd.DataFrame:
    """Reservoir id, name, basin, use, capacity, stored volume and location."""
    rows = []
    for feature in arcgis.load_json(path)["features"]:
        properties, geometry = feature["properties"], feature.get("geometry")
        if not geometry:
            continue
        longitude, latitude = geometry["coordinates"][:2]
        rows.append(
            {
                "reservoir_id": int(properties["EMBALSE_ID"]),
                "reservoir_name": str(properties["embalse_nombre"]).strip(),
                "basin_name": str(properties.get("ambito_nombre") or "").strip(),
                "use": str(properties.get("Uso") or "").strip(),
                "capacity_hm3": float(properties["agua_total"]),
                "stored_hm3": float(properties["agua_actual"]) if properties.get("agua_actual") is not None else np.nan,
                "bulletin_date": pd.to_datetime(properties.get("fecha"), unit="ms", errors="coerce"),
                "latitude": float(latitude),
                "longitude": float(longitude),
            }
        )
    reservoirs = pd.DataFrame(rows).drop_duplicates("reservoir_id")
    return reservoirs.sort_values("reservoir_id", ignore_index=True)


def read_history(raw_dir: Path = HISTORY_RAW_DIR) -> pd.DataFrame:
    """Annual mean stored volume per reservoir; incomplete years are dropped."""
    frames = []
    for year in range(HISTORY_FIRST_YEAR, LAST_YEAR + 1):
        records = arcgis.load_json(raw_dir / f"{year}.json")
        frame = pd.DataFrame(records)
        if frame.empty:
            continue
        frames.append(frame.assign(year=year))
    history = pd.concat(frames, ignore_index=True).rename(columns={"EMBALSE_ID": "reservoir_id"})
    history = history[(history["weeks"] >= MIN_WEEKS) & (history["capacity_hm3"] > 0)]
    history = history.dropna(subset=["mean_stored_hm3"])
    return history[["reservoir_id", "year", "mean_stored_hm3", "capacity_hm3", "weeks"]].reset_index(drop=True)


def _within_radius(municipalities: pd.DataFrame, reservoirs: pd.DataFrame) -> np.ndarray:
    """Boolean matrix: is reservoir j within ``RADIUS_KM`` of municipality i?"""
    distances = haversine_km(
        municipalities["latitude"].to_numpy()[:, None],
        municipalities["longitude"].to_numpy()[:, None],
        reservoirs["latitude"].to_numpy()[None, :],
        reservoirs["longitude"].to_numpy()[None, :],
    )
    return distances <= RADIUS_KM


def reservoir_access(municipalities: pd.DataFrame, reservoirs: pd.DataFrame, nearby: np.ndarray) -> pd.DataFrame:
    """Nearest reservoir and the capacity within reach of each municipality."""
    distances, nearest = nearest_distance_km(
        municipalities["latitude"].to_numpy(),
        municipalities["longitude"].to_numpy(),
        reservoirs["latitude"].to_numpy(),
        reservoirs["longitude"].to_numpy(),
    )
    return pd.DataFrame(
        {
            "municipality_code": municipalities["municipality_code"].to_numpy(),
            "nearest_reservoir_km": distances.round(2),
            "nearest_reservoir_name": reservoirs["reservoir_name"].to_numpy()[nearest],
            "reservoirs_within_100km": nearby.sum(axis=1).astype("int64"),
            "reservoir_capacity_100km_hm3": (nearby @ reservoirs["capacity_hm3"].to_numpy()).round(1),
        }
    )


def annual_water(
    municipalities: pd.DataFrame, reservoirs: pd.DataFrame, history: pd.DataFrame, nearby: np.ndarray
) -> pd.DataFrame:
    """Stored volume, fill and drought flag per municipality and year."""
    years = list(range(HISTORY_FIRST_YEAR, LAST_YEAR + 1))
    position = {reservoir_id: index for index, reservoir_id in enumerate(reservoirs["reservoir_id"])}
    stored = np.zeros((len(reservoirs), len(years)))
    capacity = np.zeros((len(reservoirs), len(years)))
    for record in history.itertuples(index=False):
        if record.reservoir_id in position:
            stored[position[record.reservoir_id], record.year - years[0]] = record.mean_stored_hm3
            capacity[position[record.reservoir_id], record.year - years[0]] = record.capacity_hm3

    nearby_float = nearby.astype(float)
    stored_nearby = nearby_float @ stored  # municipalities x years
    capacity_nearby = nearby_float @ capacity
    with np.errstate(invalid="ignore", divide="ignore"):
        fill = np.where(capacity_nearby > 0, 100 * stored_nearby / capacity_nearby, np.nan)
    with warnings.catch_warnings():
        # Municipalities without reservoirs in reach have no fill at all.
        warnings.simplefilter("ignore", RuntimeWarning)
        threshold = np.nanpercentile(fill, DROUGHT_PERCENTILE, axis=1)

    frames = []
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        column = year - years[0]
        year_fill = fill[:, column]
        has_data = ~np.isnan(year_fill)
        frames.append(
            pd.DataFrame(
                {
                    "municipality_code": municipalities["municipality_code"].to_numpy(),
                    "year": year,
                    "water_availability_hm3": np.where(has_data, stored_nearby[:, column], np.nan).round(1),
                    "reservoir_fill_pct": year_fill.round(1),
                    "hydrological_drought": pd.array(
                        np.where(has_data, year_fill < threshold, None), dtype="boolean"
                    ),
                }
            )
        )
    water = pd.concat(frames, ignore_index=True)
    water["year"] = water["year"].astype("int64")
    return water


def validate(reservoirs: pd.DataFrame, water: pd.DataFrame, access: pd.DataFrame, municipality_count: int) -> None:
    """Check the reservoir network and the municipal tables."""
    errors = []
    low, high = RESERVOIR_COUNT_RANGE
    if not low <= len(reservoirs) <= high:
        errors.append(f"{len(reservoirs)} reservoirs, expected {low}-{high}")
    low, high = TOTAL_CAPACITY_RANGE_HM3
    if not low <= reservoirs["capacity_hm3"].sum() <= high:
        errors.append(f"total capacity {reservoirs['capacity_hm3'].sum():,.0f} hm³ outside {low:,}-{high:,}")
    if len(access) != municipality_count or len(water) != municipality_count * (LAST_YEAR - FIRST_YEAR + 1):
        errors.append("the municipal tables must cover every municipality and year")
    fill = water["reservoir_fill_pct"].dropna()
    if not fill.between(0, 100).all():
        errors.append("reservoir fill outside 0-100 %")
    # Mainland municipalities must have reservoirs within reach.
    covered = water.groupby("municipality_code")["reservoir_fill_pct"].count() > 0
    if covered.mean() < MIN_COVERAGE:
        errors.append(f"only {covered.mean():.0%} of municipalities have reservoirs within {RADIUS_KM} km")
    if errors:
        raise ValueError("Reservoir validation failed: " + "; ".join(errors))
    latest = water[water["year"] == LAST_YEAR]
    logger.info(
        "Validation passed: %d reservoirs (%.0f hm³), %.0f %% of municipalities covered; "
        "%d mean fill %.1f %%, %.0f %% of covered municipalities in hydrological drought",
        len(reservoirs),
        reservoirs["capacity_hm3"].sum(),
        100 * covered.mean(),
        LAST_YEAR,
        latest["reservoir_fill_pct"].mean(),
        100 * latest["hydrological_drought"].mean(),
    )


def transform(
    reservoirs_path: Path = RESERVOIRS_RAW_PATH,
    history_dir: Path = HISTORY_RAW_DIR,
    geography_path: Path = GEOGRAPHY_PATH,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build the reservoir list and the municipal water tables."""
    if not geography_path.exists():
        raise FileNotFoundError(f"{geography_path} not found. Run the GISCO geography step first.")
    reservoirs = read_reservoirs(reservoirs_path)
    history = read_history(history_dir)
    municipalities = (
        pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna().reset_index(drop=True)
    )
    nearby = _within_radius(municipalities, reservoirs)
    access = reservoir_access(municipalities, reservoirs, nearby)
    water = annual_water(municipalities, reservoirs, history, nearby)
    validate(reservoirs, water, access, len(municipalities))
    return reservoirs, water, access


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(reservoirs: pd.DataFrame, water: pd.DataFrame, access: pd.DataFrame) -> tuple[Path, Path, Path]:
    """Save the reservoirs, the yearly water indicators and the reservoir access per municipality.

    Returns the paths of the three files.
    """
    return (
        write_parquet(reservoirs, RESERVOIRS_OUTPUT_PATH),
        write_parquet(water, OUTPUT_PATH),
        write_parquet(access, ACCESS_OUTPUT_PATH),
    )


def run(year: int = REFERENCE_YEAR, force: bool = False) -> tuple[Path, Path, Path]:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(*transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
