"""ETL for the environmental impact domain: protected areas and carbon intensity.

Sources (no key is needed for any of them):

    - MITECO, Natura 2000 network (ArcGIS layer "Red_Natura_2000"): the
      sites of community importance and special areas of conservation
      (Habitats Directive) and the special protection areas for birds
      (Birds Directive). The layer splits the network into pieces where the
      two kinds of site overlap or do not; only the land pieces are used;
    - MITECO, Spanish Inventory of Protected Natural Areas (ArcGIS layer
      "Espacios_Naturales_Protegidos"): national and natural parks, nature
      reserves, natural monuments and the other areas protected by national
      or regional law (the two marine protected areas are left out);
    - Red Eléctrica (REData API): electricity generation by technology in
      each region, marked as with or without CO2-equivalent emissions, and
      the national emissions of each emitting technology.

A data center inside or next to a protected area needs a stricter
environmental assessment, and the carbon footprint of its electricity
depends on how the grid it draws from generates power. Per municipality:
the share and area of its land inside the Natura 2000 network and inside
protected natural areas, sampled on a grid of points, and the distance from
its centroid to the nearest Natura 2000 site (zero when the centroid lies in
one). Per region and year: the low-carbon share of the generation, the
estimated CO2 emissions and the carbon intensity of the region's generation
and of the electricity system it belongs to (the peninsular system, or the
Balearic, Canary, Ceuta and Melilla systems).

REE publishes emissions by technology only for Spain as a whole, so each
technology's national emission factor (tonnes per MWh) is applied to its
generation in each region. The factors reproduce REE's national intensity.

Outputs:
    ``data/processed/fact_environment.parquet`` (one row per municipality)
    ``data/processed/fact_emissions_region.parquet`` (region, year)

Usage:
    python -m etl.extract_environment [--force]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from etl import arcgis
from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.extract_ree_electricity import (
    RAW_REE_DIR,
    REE_REGIONS,
    SECONDS_BETWEEN_CALLS,
    annual_windows,
    fetch,
)
from etl.geo import PreparedPolygons, covered_share, nearest_distance_km
from etl.utils import get_logger, write_parquet

# --- Protected areas (MITECO) ---------------------------------------------
NATURA_URL = arcgis.layer_url("Red_Natura_2000", 0)
NATURA_PARAMS = {
    "where": "MARINO_RN = 0",  # land pieces only
    "outFields": "site_code,SITE_NAME",
    # Simplify the outlines to about 100 m, far finer than the sampling grid.
    "maxAllowableOffset": 0.001,
    "geometryPrecision": 5,
}
PROTECTED_URL = arcgis.layer_url("Espacios_Naturales_Protegidos", 0)
PROTECTED_PARAMS = {
    # The two marine protected areas are at sea and very large.
    "where": "odesignate <> 'Área Marina Protegida'",
    "outFields": "site_name,odesignate",
    "maxAllowableOffset": 0.001,
    "geometryPrecision": 5,
}
RAW_NATURA_PATH = RAW_DIR / "miteco" / "natura2000" / "natura2000_land.geojson"
RAW_PROTECTED_PATH = RAW_DIR / "miteco" / "protected_areas" / "protected_natural_areas.geojson"

# Sampling grid per municipality and spacing of the outline points used to
# measure distances (0.01° is about 1 km).
POINTS_PER_SIDE = 24
BOUNDARY_SPACING_DEGREES = 0.01

# --- Carbon intensity (REE) -----------------------------------------------
STRUCTURE_WIDGET = "generacion/estructura-generacion-emisiones-asociadas"
EMISSIONS_WIDGET = "generacion/no-renovables-detalle-emisiones-CO2"
EMITTING_TYPE = "Con emisiones de CO2 eq."
TOTAL_EMISSIONS_SERIES = "Total tCO2 eq."
NATIONAL_INTENSITY_SERIES = "tCO2 eq./MWh"
NATIONAL_SCOPE = "ES"
# Regions in the peninsular electricity system; the rest are systems of their own.
PENINSULAR_LIMIT = "ccaa"
# Generation below this (MWh) gives no reliable emission factor.
MIN_FACTOR_GENERATION_MWH = 1.0

GEOJSON_PATH = PROCESSED_DIR / "municipalities.geojson"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
ENVIRONMENT_OUTPUT_PATH = PROCESSED_DIR / "fact_environment.parquet"
EMISSIONS_OUTPUT_PATH = PROCESSED_DIR / "fact_emissions_region.parquet"

# --- Validation -------------------------------------------------------------
MIN_NATURA_FEATURES = 5_000
MIN_PROTECTED_FEATURES = 1_000
MIN_MUNICIPALITIES = 8_100
# Spain's Natura 2000 network covers about 138,000 km² of land (27 %). The
# land areas of the protected natural areas add up to about 102,000 km², part
# of it counted twice where two designations overlap.
NATURA_LAND_RANGE_KM2 = (125_000, 150_000)
PROTECTED_LAND_RANGE_KM2 = (60_000, 110_000)
# The computed national intensity must match REE's published value.
INTENSITY_TOLERANCE = 0.02

logger = get_logger("environment")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _raw_ree_path(widget: str, scope: str, start: int, end: int) -> Path:
    return RAW_REE_DIR / widget.replace("/", "_") / f"{scope}_{start}_{end}_year.json"


def ree_requests() -> list[dict]:
    """Every REE request of this step, with its raw-zone file."""
    planned = []
    for start, end in annual_windows():
        period = {"start_date": f"{start}-01-01T00:00", "end_date": f"{end}-12-31T23:59", "time_trunc": "year"}
        for region_code, (geo_limit, geo_id) in REE_REGIONS.items():
            planned.append(
                {
                    "widget": STRUCTURE_WIDGET,
                    "params": {**period, "geo_trunc": "electric_system", "geo_limit": geo_limit, "geo_ids": geo_id},
                    "path": _raw_ree_path(STRUCTURE_WIDGET, region_code, start, end),
                }
            )
        planned.append(
            {
                "widget": EMISSIONS_WIDGET,
                "params": period,
                "path": _raw_ree_path(EMISSIONS_WIDGET, NATIONAL_SCOPE, start, end),
            }
        )
    return planned


def extract_ree(force: bool = False) -> None:
    """Download the REE answers (generation by technology and emissions) that are not in the raw zone yet.

    With ``force`` every answer is downloaded again. REE prepares each answer on request, so the
    requests are spaced out.
    """
    planned = ree_requests()
    missing = [item for item in planned if force or not item["path"].exists()]
    if not missing:
        logger.info("Using cached REE emission files (%d requests)", len(planned))
        return
    logger.info(
        "Downloading %d of %d REE emission requests; REE prepares each answer on request, "
        "so this takes about 10 seconds per request",
        len(missing),
        len(planned),
    )
    session = requests.Session()
    session.headers.update({"Accept": "application/json", "User-Agent": "Mozilla/5.0 (RackCast data pipeline)"})
    for position, item in enumerate(missing, start=1):
        answer = fetch(session, item["widget"], item["params"])
        arcgis.save_json(answer, item["path"])
        if position % 5 == 0 or position == len(missing):
            logger.info("Downloaded %d/%d REE emission requests", position, len(missing))
        time.sleep(SECONDS_BETWEEN_CALLS)


def extract_protected_areas(force: bool = False) -> None:
    """Download the Natura 2000 sites and the protected natural areas from MITECO, unless cached."""
    for name, url, params, path in (
        ("Natura 2000 sites", NATURA_URL, NATURA_PARAMS, RAW_NATURA_PATH),
        ("protected natural areas", PROTECTED_URL, PROTECTED_PARAMS, RAW_PROTECTED_PATH),
    ):
        if path.exists() and not force:
            logger.info("Using cached file %s", path)
            continue
        logger.info("Downloading the %s from MITECO", name)
        collection = arcgis.query_all_geojson(url, params)
        arcgis.save_json(collection, path)
        logger.info("Saved %d features to %s", len(collection["features"]), path)


def extract(force: bool = False) -> None:
    """Download every raw file of the step: the protected areas and the REE generation and emissions."""
    extract_protected_areas(force=force)
    extract_ree(force=force)


# --------------------------------------------------------------------------
# Transform: protected areas
# --------------------------------------------------------------------------


def _with_ids(collection: dict, name_field: str) -> list[dict]:
    """Features with a position id and a ``name`` property."""
    features = []
    for position, feature in enumerate(collection.get("features", [])):
        properties = feature.get("properties") or {}
        features.append(
            {
                "type": "Feature",
                "id": str(position),
                "properties": {"name": str(properties.get(name_field) or "").strip() or None},
                "geometry": feature.get("geometry"),
            }
        )
    return features


def protected_area_indicators(
    municipalities: dict,
    geography: pd.DataFrame,
    natura: list[dict],
    protected: list[dict],
) -> pd.DataFrame:
    """Shares and areas inside protected land, and distance to Natura 2000."""
    boundaries = municipalities["features"]
    logger.info("Sampling %d municipalities against %d Natura 2000 pieces", len(boundaries), len(natura))
    natura_share = covered_share(boundaries, natura, points_per_side=POINTS_PER_SIDE)
    logger.info("Sampling %d municipalities against %d protected natural areas", len(boundaries), len(protected))
    protected_share = covered_share(boundaries, protected, points_per_side=POINTS_PER_SIDE)

    frame = geography[["municipality_code", "latitude", "longitude", "area_km2"]].copy()
    frame["natura2000_share_pct"] = frame["municipality_code"].map(lambda code: natura_share.get(code, (np.nan, 0))[0])
    frame["protected_area_share_pct"] = frame["municipality_code"].map(
        lambda code: protected_share.get(code, (np.nan, 0))[0]
    )
    for column in ("natura2000_share_pct", "protected_area_share_pct"):
        frame[column] = (100 * frame[column]).round(2)
    frame["natura2000_area_km2"] = (frame["natura2000_share_pct"] / 100 * frame["area_km2"]).round(3)
    frame["protected_area_km2"] = (frame["protected_area_share_pct"] / 100 * frame["area_km2"]).round(3)

    # Distance from the centroid to the nearest Natura 2000 site: zero inside
    # one, otherwise to the nearest point of a site's outline.
    sites = PreparedPolygons(natura)
    located = frame.dropna(subset=["latitude", "longitude"]).index
    latitudes = frame.loc[located, "latitude"].to_numpy()
    longitudes = frame.loc[located, "longitude"].to_numpy()
    containing = sites.covering(longitudes, latitudes)
    edge_lat, edge_lon, edge_owner = sites.boundary_points(BOUNDARY_SPACING_DEGREES)
    distances, nearest = nearest_distance_km(latitudes, longitudes, edge_lat, edge_lon)
    owner = np.where(containing >= 0, containing, edge_owner[nearest])
    frame.loc[located, "nearest_natura2000_km"] = np.where(containing >= 0, 0.0, distances).round(2)
    frame.loc[located, "nearest_natura2000_name"] = [sites.properties[index]["name"] for index in owner]
    return frame[
        [
            "municipality_code",
            "natura2000_share_pct",
            "natura2000_area_km2",
            "nearest_natura2000_km",
            "nearest_natura2000_name",
            "protected_area_share_pct",
            "protected_area_km2",
        ]
    ]


# --------------------------------------------------------------------------
# Transform: carbon intensity
# --------------------------------------------------------------------------


def parse_answer(answer: dict) -> pd.DataFrame:
    """Rows of (series, type, year, value) from one REE answer."""
    rows = []
    for series in answer.get("included", []):
        attributes = series["attributes"]
        for point in attributes.get("values", []):
            rows.append(
                {
                    "series": attributes["title"],
                    "type": attributes.get("type"),
                    "year": int(point["datetime"][:4]),
                    "value": float(point["value"]),
                }
            )
    return pd.DataFrame(rows, columns=["series", "type", "year", "value"])


def _read(path: Path) -> pd.DataFrame:
    return parse_answer(json.loads(path.read_text(encoding="utf-8")))


def regional_generation(raw_dir: Path = RAW_REE_DIR) -> pd.DataFrame:
    """Yearly generation by technology of every region, from the cached REE answers."""
    frames = []
    for start, end in annual_windows():
        for region_code in REE_REGIONS:
            path = raw_dir / STRUCTURE_WIDGET.replace("/", "_") / f"{region_code}_{start}_{end}_year.json"
            frames.append(_read(path).assign(region_code=region_code))
    generation = pd.concat(frames, ignore_index=True)
    return generation.rename(columns={"series": "technology", "value": "generation_mwh"})


def national_emissions(raw_dir: Path = RAW_REE_DIR) -> pd.DataFrame:
    """Yearly national CO2-equivalent emissions by technology, from the cached REE answers."""
    frames = []
    for start, end in annual_windows():
        path = raw_dir / EMISSIONS_WIDGET.replace("/", "_") / f"{NATIONAL_SCOPE}_{start}_{end}_year.json"
        frames.append(_read(path))
    return pd.concat(frames, ignore_index=True).drop(columns="type")


def emission_factors(generation: pd.DataFrame, emissions: pd.DataFrame) -> pd.DataFrame:
    """National emission factor (t CO2-eq per MWh) of each technology and year."""
    totals = {TOTAL_EMISSIONS_SERIES, NATIONAL_INTENSITY_SERIES}
    by_technology = emissions[~emissions["series"].isin(totals)].rename(
        columns={"series": "technology", "value": "emissions_t"}
    )
    national = generation.groupby(["technology", "year"], as_index=False)["generation_mwh"].sum()
    factors = by_technology.merge(national, on=["technology", "year"], how="left")
    reliable = factors["generation_mwh"] >= MIN_FACTOR_GENERATION_MWH
    factors["factor_t_per_mwh"] = np.where(reliable, factors["emissions_t"] / factors["generation_mwh"], 0.0)

    emitting = set(generation.loc[generation["type"] == EMITTING_TYPE, "technology"])
    unmatched = sorted(emitting - set(factors["technology"]))
    if unmatched:
        raise ValueError(f"REE reports emitting technologies without emission data: {unmatched}")
    return factors[["technology", "year", "factor_t_per_mwh"]]


def carbon_intensity(generation: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """Emissions, carbon intensity and low-carbon share per region and year."""
    rows = generation.merge(factors, on=["technology", "year"], how="left")
    rows["factor_t_per_mwh"] = rows["factor_t_per_mwh"].fillna(0.0)
    rows["emissions_t"] = rows["generation_mwh"] * rows["factor_t_per_mwh"]
    rows["low_carbon_mwh"] = rows["generation_mwh"].where(rows["type"] != EMITTING_TYPE, 0.0)
    regions = rows.groupby(["region_code", "year"], as_index=False)[["generation_mwh", "emissions_t", "low_carbon_mwh"]].sum()

    system = regions["region_code"].map(
        lambda code: "peninsular" if REE_REGIONS[code][0] == PENINSULAR_LIMIT else code
    )
    systems = regions.assign(system=system).groupby(["system", "year"])[["generation_mwh", "emissions_t"]].transform("sum")

    return pd.DataFrame(
        {
            "region_code": regions["region_code"],
            "year": regions["year"].astype("int64"),
            "low_carbon_share_pct": (100 * regions["low_carbon_mwh"] / regions["generation_mwh"]).round(2),
            "co2_emissions_t": regions["emissions_t"].round(1),
            "co2_intensity_t_per_mwh": (regions["emissions_t"] / regions["generation_mwh"]).round(4),
            "system_co2_intensity_t_per_mwh": (systems["emissions_t"] / systems["generation_mwh"]).round(4),
        }
    ).sort_values(["region_code", "year"], ignore_index=True)


# --------------------------------------------------------------------------
# Transform and validate
# --------------------------------------------------------------------------


def transform(
    natura_path: Path = RAW_NATURA_PATH,
    protected_path: Path = RAW_PROTECTED_PATH,
    geojson_path: Path = GEOJSON_PATH,
    geography_path: Path = GEOGRAPHY_PATH,
    raw_ree_dir: Path = RAW_REE_DIR,
    check_totals: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Environmental indicators per municipality and carbon intensity per region and year.

    Measures the share of each municipality covered by Natura 2000 and by protected natural areas
    and the distance to the nearest site, and applies national emission factors per technology to
    the regional generation. Both tables are validated before they are returned.
    """
    for path in (geojson_path, geography_path):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run the GISCO geography step first.")
    natura = _with_ids(arcgis.load_json(natura_path), "SITE_NAME")
    protected = _with_ids(arcgis.load_json(protected_path), "site_name")
    municipalities = json.loads(geojson_path.read_text(encoding="utf-8"))
    geography = pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude", "area_km2"])
    environment = protected_area_indicators(municipalities, geography, natura, protected)

    generation = regional_generation(raw_ree_dir)
    emissions = national_emissions(raw_ree_dir)
    intensity = carbon_intensity(generation, emission_factors(generation, emissions))

    validate(environment, intensity, emissions, generation, len(natura), len(protected), check_totals=check_totals)
    return environment, intensity


def validate(
    environment: pd.DataFrame,
    intensity: pd.DataFrame,
    emissions: pd.DataFrame,
    generation: pd.DataFrame,
    natura_features: int,
    protected_features: int,
    check_totals: bool = True,
) -> None:
    """Check coverage, national totals, known places and the carbon figures."""
    errors = []
    covered = int(environment["natura2000_share_pct"].notna().sum())
    natura_km2 = float(environment["natura2000_area_km2"].sum())
    protected_km2 = float(environment["protected_area_km2"].sum())
    if check_totals:
        if natura_features < MIN_NATURA_FEATURES:
            errors.append(f"only {natura_features} Natura 2000 pieces")
        if protected_features < MIN_PROTECTED_FEATURES:
            errors.append(f"only {protected_features} protected natural areas")
        if covered < MIN_MUNICIPALITIES:
            errors.append(f"protected-area shares for only {covered} municipalities")
        if not NATURA_LAND_RANGE_KM2[0] <= natura_km2 <= NATURA_LAND_RANGE_KM2[1]:
            errors.append(f"Natura 2000 land of {natura_km2:,.0f} km², outside {NATURA_LAND_RANGE_KM2}")
        if not PROTECTED_LAND_RANGE_KM2[0] <= protected_km2 <= PROTECTED_LAND_RANGE_KM2[1]:
            errors.append(f"protected natural areas of {protected_km2:,.0f} km², outside {PROTECTED_LAND_RANGE_KM2}")
    for column in ("natura2000_share_pct", "protected_area_share_pct"):
        values = environment[column].dropna()
        if ((values < 0) | (values > 100)).any():
            errors.append(f"{column} outside 0-100")
    if (environment["nearest_natura2000_km"].dropna() < 0).any():
        errors.append("negative distances to Natura 2000")

    reference = environment.set_index("municipality_code")

    def value(code: str, column: str) -> float:
        """The value of a column for a municipality, or NaN when it is missing."""
        found = reference[column].get(code) if code in reference.index else None
        return float("nan") if found is None or pd.isna(found) else float(found)

    # Known places: Almonte holds most of Doñana; the Picos de Europa
    # National Park covers about half of Cabrales; L'Hospitalet de Llobregat
    # is fully urban.
    if "21005" in reference.index and not value("21005", "natura2000_share_pct") > 50:
        errors.append("Almonte (Doñana) not over 50 % Natura 2000")
    if "33008" in reference.index and not value("33008", "protected_area_share_pct") > 35:
        errors.append("Cabrales (Picos de Europa) not over 35 % protected")
    if "08101" in reference.index and not value("08101", "natura2000_share_pct") < 5:
        errors.append("L'Hospitalet de Llobregat over 5 % Natura 2000")

    expected_rows = len(REE_REGIONS) * intensity["year"].nunique()
    if len(intensity) != expected_rows or intensity["co2_intensity_t_per_mwh"].isna().any():
        errors.append(f"carbon intensity for {len(intensity)} region-years, {expected_rows} expected")
    if ((intensity["co2_intensity_t_per_mwh"] < 0) | (intensity["co2_intensity_t_per_mwh"] > 1.2)).any():
        errors.append("carbon intensity outside 0-1.2 t/MWh")
    published = emissions[emissions["series"] == NATIONAL_INTENSITY_SERIES].set_index("year")["value"]
    national = intensity.groupby("year")["co2_emissions_t"].sum() / generation.groupby("year")["generation_mwh"].sum()
    for year, reported in published.items():
        computed = national.get(year)
        if computed is None or abs(computed - reported) > INTENSITY_TOLERANCE * reported + 0.001:
            errors.append(f"national intensity {computed} in {year}, REE publishes {reported:.4f}")
    # The island systems burn fuel and gas, so they are always more carbon
    # intensive than the peninsular system.
    peninsular = intensity[intensity["region_code"] == "13"].set_index("year")["system_co2_intensity_t_per_mwh"]
    for island in ("04", "05"):
        own = intensity[intensity["region_code"] == island].set_index("year")["system_co2_intensity_t_per_mwh"]
        if not (own > peninsular.reindex(own.index)).all():
            errors.append(f"the electricity system of region {island} not above the peninsular one")
    if errors:
        raise ValueError("Environment validation failed: " + "; ".join(errors))

    latest = intensity[intensity["year"] == intensity["year"].max()]
    logger.info(
        "Validation passed: protected-area shares for %d municipalities; Natura 2000 land %s km² "
        "(%d municipalities with some), protected natural areas %s km²; %d-%d carbon intensity, "
        "peninsular system %.3f t CO2/MWh in %d",
        covered,
        f"{natura_km2:,.0f}",
        int((environment["natura2000_share_pct"] > 0).sum()),
        f"{protected_km2:,.0f}",
        int(intensity["year"].min()),
        int(intensity["year"].max()),
        float(latest.loc[latest["region_code"] == "13", "system_co2_intensity_t_per_mwh"].iloc[0]),
        int(latest["year"].iloc[0]),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(environment: pd.DataFrame, intensity: pd.DataFrame) -> tuple[Path, Path]:
    """Save the environmental indicators and the regional carbon intensity in the processed zone.

    Returns the paths of both files.
    """
    return write_parquet(environment, ENVIRONMENT_OUTPUT_PATH), write_parquet(intensity, EMISSIONS_OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> tuple[Path, Path]:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(*transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
