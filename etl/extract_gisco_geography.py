"""ETL for municipal geography: centroid coordinates, area and boundaries.

Source: Eurostat GISCO, Local Administrative Units (LAU) 2024 at 1:1 million
scale, in TopoJSON with WGS84 coordinates (EPSG:4326). In Spain each LAU is
a municipality, identified as ``ES_<5-digit INE code>``, with its official
area in ``AREA_KM2``.

Outputs:
    - ``data/processed/municipality_geography.parquet``: latitude and
      longitude of each municipality's centroid and its area in km².
      The warehouse build adds them to ``dim_municipality``.
    - ``data/processed/municipalities.geojson``: Spanish municipal boundaries
      for the dashboard map.

Usage:
    python -m etl.extract_gisco_geography [--force]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import TopoJSONDecoder, polygon_centroid
from etl.utils import download_file, get_logger, write_parquet

LAU_YEAR = 2024
SOURCE_URL = (
    "https://gisco-services.ec.europa.eu/distribution/v2/lau/topojson/"
    f"LAU_RG_01M_{LAU_YEAR}_4326.json"
)
RAW_PATH = RAW_DIR / "gisco" / f"lau_{LAU_YEAR}_4326.topojson.json"
MASTER_PATH = PROCESSED_DIR / "dim_municipality.parquet"
OUTPUT_PATH = PROCESSED_DIR / "municipality_geography.parquet"
GEOJSON_PATH = PROCESSED_DIR / "municipalities.geojson"

# Bounding box that contains Spain, the Balearic and Canary Islands, Ceuta and Melilla.
LATITUDE_RANGE = (27.0, 44.5)
LONGITUDE_RANGE = (-18.5, 4.5)
# Spain covers about 506,000 km².
TOTAL_AREA_RANGE_KM2 = (495_000, 515_000)
# Minimum share of master-table municipalities that must have geography.
MIN_COVERAGE = 0.99
# Decimal places kept in the map file (5 places is about 1 meter).
GEOJSON_PRECISION = 5

logger = get_logger("gisco_geography")


def extract(force: bool = False) -> Path:
    """Download the European LAU boundaries (about 45 MB)."""
    return download_file(SOURCE_URL, RAW_PATH, force=force)


def _spanish_geometries(topology: dict) -> list[dict]:
    """Return the Spanish municipality geometries of the topology."""
    collection = next(iter(topology["objects"].values()))
    return [
        geometry
        for geometry in collection["geometries"]
        if str(geometry.get("id", "")).startswith("ES_") and geometry.get("type")
    ]


def transform(
    raw_path: Path,
    municipality_codes: set[str] | None = None,
    check_totals: bool = True,
) -> tuple[pd.DataFrame, dict]:
    """Compute each municipality's centroid and area, and build the map file.

    Returns:
        A table with ``municipality_code``, ``latitude``, ``longitude`` and
        ``area_km2``, and a GeoJSON FeatureCollection of the boundaries.

    ``check_totals`` can be disabled for small test files.
    """
    topology = json.loads(Path(raw_path).read_text(encoding="utf-8"))
    decoder = TopoJSONDecoder(topology)

    rows = []
    features = []
    for geometry in _spanish_geometries(topology):
        code = geometry["id"][3:]
        properties = geometry.get("properties", {})
        polygons = decoder.polygons(geometry)
        latitude, longitude = polygon_centroid(polygons)
        rows.append(
            {
                "municipality_code": code,
                "latitude": round(latitude, 6),
                "longitude": round(longitude, 6),
                "area_km2": float(properties["AREA_KM2"]) if properties.get("AREA_KM2") is not None else None,
            }
        )
        features.append(
            {
                "type": "Feature",
                "id": code,
                "properties": {"municipality_code": code, "name": properties.get("LAU_NAME")},
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [
                        [ring.round(GEOJSON_PRECISION).tolist() for ring in rings] for rings in polygons
                    ],
                },
            }
        )

    frame = pd.DataFrame(rows)
    if municipality_codes is not None:
        unknown = sorted(set(frame["municipality_code"]) - municipality_codes)
        if unknown:
            logger.info("Dropping %d codes not in the master table: %s", len(unknown), ", ".join(unknown))
        frame = frame[frame["municipality_code"].isin(municipality_codes)]
        features = [feature for feature in features if feature["id"] in municipality_codes]

    frame = frame.sort_values("municipality_code").reset_index(drop=True)
    validate(frame, municipality_codes, check_totals=check_totals)
    return frame, {"type": "FeatureCollection", "features": features}


def validate(
    frame: pd.DataFrame,
    municipality_codes: set[str] | None = None,
    check_totals: bool = True,
) -> None:
    """Check the geography table and raise if a rule fails.

    Rules:
        - One row per municipality.
        - Every centroid lies inside Spain's bounding box.
        - Every area is positive and the national total is realistic.
        - At least ``MIN_COVERAGE`` of the master table is covered.
    """
    errors = []
    if frame["municipality_code"].duplicated().any():
        errors.append("duplicate municipality codes")

    outside = frame[
        ~frame["latitude"].between(*LATITUDE_RANGE) | ~frame["longitude"].between(*LONGITUDE_RANGE)
    ]
    if not outside.empty:
        errors.append(f"centroids outside Spain: {list(outside['municipality_code'])[:10]}")

    if (frame["area_km2"].fillna(0) <= 0).any():
        errors.append("missing or non-positive areas")

    if check_totals:
        total_area = frame["area_km2"].sum()
        if not TOTAL_AREA_RANGE_KM2[0] <= total_area <= TOTAL_AREA_RANGE_KM2[1]:
            errors.append(f"total area {total_area:,.0f} km² outside the expected range")

    if municipality_codes:
        missing = sorted(municipality_codes - set(frame["municipality_code"]))
        coverage = 1 - len(missing) / len(municipality_codes)
        if missing:
            logger.warning("%d municipalities without geography: %s", len(missing), ", ".join(missing[:20]))
        if coverage < MIN_COVERAGE:
            errors.append(f"only {coverage:.1%} of municipalities have geography")

    if errors:
        raise ValueError("Geography table failed validation: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d municipalities, total area %s km²",
        len(frame),
        f"{frame['area_km2'].sum():,.0f}",
    )


def load(frame: pd.DataFrame, geojson: dict) -> Path:
    """Write the geography table and the map file to the processed zone."""
    GEOJSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    GEOJSON_PATH.write_text(json.dumps(geojson, separators=(",", ":")), encoding="utf-8")
    logger.info("Wrote %d boundaries to %s", len(geojson["features"]), GEOJSON_PATH)
    return write_parquet(frame, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    codes = None
    if MASTER_PATH.exists():
        codes = set(pd.read_parquet(MASTER_PATH, columns=["municipality_code"])["municipality_code"])
    else:
        logger.warning("Master table not found; municipality codes are not filtered.")
    frame, geojson = transform(extract(force=force), municipality_codes=codes)
    return load(frame, geojson)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
