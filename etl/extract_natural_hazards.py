"""ETL for natural hazards: river flood risk and seismic hazard.

Sources (no key is needed for either):

    - MITECO, National Flood Zone Mapping System (SNCZI): flood risk maps of
      the Areas of Potential Significant Flood Risk (ARPSI), "risk to the
      population" layers for the 100-year and 500-year floods. Each record
      gives a municipality's inhabitants inside the flood zone and the area
      of the zone. The maps cover every river basin district managed by the
      State and the islands; the internal basins of Catalonia and the
      Andalusian Mediterranean basins are mapped by their regions and are not
      in these layers, so their municipalities have no flood indicators
      rather than a false zero;
    - EFEHR, 2020 European Seismic Hazard Model (ESHM20, CC BY 4.0): peak
      ground acceleration on rock with a 10 % probability of being exceeded
      in 50 years (475-year return period), on a 0.1° grid, from the EFEHR
      hazard web service. The model covers mainland Spain, the Balearic
      Islands and Ceuta, not the Canary Islands or Melilla.

Per municipality: number of ARPSI, inhabitants in the 100-year and 500-year
flood zones (absolute and as a share of the population), area of the
100-year flood zone, and the seismic peak ground acceleration (inverse
distance weighting of the four nearest grid points) with its band in the
Spanish seismic code (NCSE-02).

Output: ``data/processed/fact_natural_hazards.parquet``.

Usage:
    python -m etl.extract_natural_hazards [--force]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd

from etl import arcgis
from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import inverse_distance_weighting, nearest_distance_km
from etl.utils import ascii_text, download_file, get_logger, write_parquet

FLOOD_SCENARIOS = {
    "t100": arcgis.layer_url("ARPSIs_Riesgo_T_100", 1),
    "t500": arcgis.layer_url("ARPSIs_Riesgo_T_500", 1),
}
FLOOD_FIELDS = "ID_MUNICIP,COD_ARPSI,DEMARCACIO,N_HAB_MUNI,NUM_AFE_MU,SUPERFICIE"
FLOOD_COLUMNS = [
    "flood_risk_areas",
    "flood_population_t100",
    "flood_population_t100_pct",
    "flood_risk_area_t100_km2",
    "flood_population_t500",
    "flood_population_t500_pct",
]

HAZARD_URL = "https://efehr-services.ethz.ch/hazard/api/v1/maps/area"
HAZARD_PARAMS = {
    "lon_min": -9.5, "lat_min": 35.0, "lon_max": 4.5, "lat_max": 44.0,
    "modelid": 81,  # ESHM20
    "imt": "PGA",
    "poe": 0.002103, "timespan": 1,  # annual rate of a 475-year return period
    "soiltype": "rock_vs30_800ms-1",
    "aggregationtype": "arithmetic", "aggregationlevel": 0.5,  # mean hazard
    "format": "json",
}
# A municipality takes the hazard of grid points within this distance only;
# farther away (Canary Islands, Melilla) the model has no value.
MAX_GRID_DISTANCE_KM = 15.0
# Bands of the basic seismic acceleration in NCSE-02 (in g): no seismic
# design below 0.04, height limits from 0.08 and stricter ones from 0.12.
SEISMIC_BANDS = [(0.04, "low"), (0.08, "moderate"), (0.12, "high"), (np.inf, "very high")]

RAW_FLOOD_DIR = RAW_DIR / "miteco" / "flood_risk"
RAW_HAZARD_PATH = RAW_DIR / "efehr" / "eshm20_pga_475.json"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
WATER_STATUS_PATH = PROCESSED_DIR / "fact_water_status.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_natural_hazards.parquet"

MIN_FLOOD_RECORDS = 5_000
MIN_FLOOD_MUNICIPALITIES = 6_000
MIN_SEISMIC_MUNICIPALITIES = 7_900

logger = get_logger("natural_hazards")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def extract(force: bool = False) -> None:
    """Download the flood risk records (attributes only) and the hazard grid."""
    for scenario, url in FLOOD_SCENARIOS.items():
        path = RAW_FLOOD_DIR / f"population_{scenario}.geojson"
        if path.exists() and not force:
            logger.info("Using cached file %s", path)
            continue
        logger.info("Downloading the %s flood risk records from MITECO", scenario)
        arcgis.save_json(arcgis.query_all_geojson(url, {"outFields": FLOOD_FIELDS, "returnGeometry": "false"}), path)
    download_file(f"{HAZARD_URL}?{urlencode(HAZARD_PARAMS)}", RAW_HAZARD_PATH, force=force)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def district_key(name: object) -> str:
    """River basin district name reduced to upper-case letters and digits.

    The flood layers and the water body layers spell some districts
    differently ("Galicia Costa" and "GALICIA-COSTA").
    """
    text = ascii_text(name or "")
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def flood_records(path: Path) -> pd.DataFrame:
    """The attributes of a flood risk layer, one row per municipality with its five-digit code."""
    rows = [feature["properties"] for feature in arcgis.load_json(path)["features"]]
    frame = pd.DataFrame(rows, columns=FLOOD_FIELDS.split(","))
    frame["ID_MUNICIP"] = frame["ID_MUNICIP"].astype(str).str.strip().str.zfill(5)
    return frame


def flood_by_municipality(records: pd.DataFrame, scenario: str) -> pd.DataFrame:
    """Inhabitants, share of the population and flood zone area per municipality.

    ``NUM_AFE_MU`` is the municipality's total of inhabitants in the flood
    zone, repeated on every record of that municipality.
    """
    grouped = records.groupby("ID_MUNICIP").agg(
        population=("NUM_AFE_MU", "max"),
        inhabitants=("N_HAB_MUNI", "max"),
        area_km2=("SUPERFICIE", "sum"),
        areas=("COD_ARPSI", "nunique"),
    )
    share = 100 * grouped["population"] / grouped["inhabitants"].where(grouped["inhabitants"] > 0)
    return pd.DataFrame(
        {
            f"flood_population_{scenario}": grouped["population"].astype("Int64"),
            f"flood_population_{scenario}_pct": share.clip(upper=100).round(2),
            f"flood_risk_area_{scenario}_km2": grouped["area_km2"].round(3),
            f"flood_risk_areas_{scenario}": grouped["areas"].astype("Int64"),
        }
    ).rename_axis("municipality_code")


def flood(municipalities: pd.DataFrame, districts: pd.Series, raw_dir: Path) -> pd.DataFrame:
    """Flood indicators for every municipality.

    Municipalities in a district that the layers cover but without records
    get zero; those in a district the layers do not cover stay empty.
    """
    result = municipalities[["municipality_code"]].set_index("municipality_code")
    covered_districts: set[str] = set()
    for scenario in FLOOD_SCENARIOS:
        records = flood_records(raw_dir / f"population_{scenario}.geojson")
        covered_districts |= set(records["DEMARCACIO"].map(district_key))
        result = result.join(flood_by_municipality(records, scenario))
    covered = districts.reindex(result.index).map(district_key).isin(covered_districts)
    columns = [column for column in result.columns if column.startswith("flood_")]
    result.loc[covered, columns] = result.loc[covered, columns].fillna(0)
    result["flood_risk_areas"] = result["flood_risk_areas_t100"]
    return result.reset_index()[["municipality_code"] + FLOOD_COLUMNS]


def hazard_points(path: Path) -> pd.DataFrame:
    """Grid points of the seismic hazard model with their peak ground acceleration."""
    points = json.loads(path.read_text(encoding="utf-8"))["points"]
    return pd.DataFrame(points)[["lat", "lon", "value"]].rename(columns={"lat": "latitude", "lon": "longitude"})


def seismic_band(pga: pd.Series) -> pd.Series:
    """The hazard band (``SEISMIC_BANDS``) of each peak ground acceleration; missing values stay missing."""
    labels = pd.Series(pd.NA, index=pga.index, dtype="string")
    lower = 0.0
    for upper, label in SEISMIC_BANDS:
        labels[(pga >= lower) & (pga < upper)] = label
        lower = upper
    return labels


def seismic(municipalities: pd.DataFrame, grid: pd.DataFrame) -> pd.DataFrame:
    """Peak ground acceleration (475-year return period) at every municipality and its hazard band.

    Values are interpolated from the nearest grid points; municipalities farther than
    ``MAX_GRID_DISTANCE_KM`` from the grid get none.
    """
    latitudes, longitudes = municipalities["latitude"].to_numpy(), municipalities["longitude"].to_numpy()
    nearest_km, _ = nearest_distance_km(latitudes, longitudes, grid["latitude"].to_numpy(), grid["longitude"].to_numpy())
    pga = inverse_distance_weighting(
        latitudes, longitudes, grid["latitude"].to_numpy(), grid["longitude"].to_numpy(), grid["value"].to_numpy()
    )
    pga = pd.Series(np.where(nearest_km <= MAX_GRID_DISTANCE_KM, pga, np.nan)).round(4)
    return pd.DataFrame(
        {"municipality_code": municipalities["municipality_code"], "seismic_pga_475_g": pga, "seismic_hazard_band": seismic_band(pga)}
    )


def transform(
    raw_flood_dir: Path = RAW_FLOOD_DIR,
    hazard_path: Path = RAW_HAZARD_PATH,
    geography_path: Path = GEOGRAPHY_PATH,
    water_status_path: Path = WATER_STATUS_PATH,
) -> pd.DataFrame:
    """Flood exposure and seismic hazard of every municipality, validated.

    Needs the geography and the water status steps: the flood maps are organized by river basin
    district.
    """
    for path, step in ((geography_path, "GISCO geography"), (water_status_path, "MITECO water status")):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run the {step} step first.")
    municipalities = (
        pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna().reset_index(drop=True)
    )
    districts = pd.read_parquet(water_status_path, columns=["municipality_code", "river_basin_district"]).set_index(
        "municipality_code"
    )["river_basin_district"]
    hazards = flood(municipalities, districts, raw_flood_dir).merge(
        seismic(municipalities, hazard_points(hazard_path)), on="municipality_code", how="left"
    )
    validate(hazards, raw_flood_dir)
    return hazards


def validate(hazards: pd.DataFrame, raw_flood_dir: Path) -> None:
    """Check the size of the sources, coverage and known values."""
    errors = []
    for scenario in FLOOD_SCENARIOS:
        records = len(flood_records(raw_flood_dir / f"population_{scenario}.geojson"))
        if records < MIN_FLOOD_RECORDS:
            errors.append(f"only {records} flood records for {scenario}")
    flood_covered = int(hazards["flood_population_t100"].notna().sum())
    seismic_covered = int(hazards["seismic_pga_475_g"].notna().sum())
    if flood_covered < MIN_FLOOD_MUNICIPALITIES:
        errors.append(f"flood indicators for only {flood_covered} municipalities")
    if seismic_covered < MIN_SEISMIC_MUNICIPALITIES:
        errors.append(f"seismic hazard for only {seismic_covered} municipalities")
    if (hazards["flood_population_t500"] < hazards["flood_population_t100"]).sum() > 0.01 * flood_covered:
        errors.append("the 500-year flood affects fewer people than the 100-year flood too often")
    reference = hazards.set_index("municipality_code")

    def value(code: str, column: str) -> float:
        """The value of a column for a municipality, or NaN when it is missing."""
        found = reference[column].get(code) if code in reference.index else None
        return float("nan") if found is None or pd.isna(found) else float(found)

    # Known values: Valencia lies on the Turia and its old riverbed, Granada
    # in the most seismic area of the Peninsula, Madrid in a quiet one.
    if "46250" in reference.index and not value("46250", "flood_population_t100") > 1_000:
        errors.append("no flood risk in Valencia")
    if "18087" in reference.index and not value("18087", "seismic_pga_475_g") > 0.12:
        errors.append("seismic hazard in Granada not above 0.12 g")
    if "28079" in reference.index and not value("28079", "seismic_pga_475_g") < 0.04:
        errors.append("seismic hazard in Madrid not below 0.04 g")
    if errors:
        raise ValueError("Natural hazards validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: flood indicators for %d municipalities (%d with people in the 100-year flood zone), "
        "seismic hazard for %d; %d municipalities in the high or very high seismic bands",
        flood_covered,
        int((hazards["flood_population_t100"] > 0).sum()),
        seismic_covered,
        int(hazards["seismic_hazard_band"].isin(["high", "very high"]).sum()),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(hazards: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(hazards, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
