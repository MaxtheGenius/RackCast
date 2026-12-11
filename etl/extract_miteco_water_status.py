"""ETL for the status of water bodies: water quality and aquifer stress.

Source: MITECO, status of every water body assessed in the third cycle of
the river basin management plans (Planes Hidrológicos de Cuenca 2022-2027),
published as public ArcGIS feature layers. These assessments, required by
the EU Water Framework Directive, are the official measure of water quality
and of groundwater over-abstraction in Spain.

Per municipality:

    - ``surface_water_good_pct``: share of the rivers and lakes within
      ``RADIUS_KM`` whose global status is good or better (water quality);
    - ``aquifer_overexploited``: true when the municipality lies over a
      groundwater body in poor quantitative status, that is, one from which
      more water is abstracted than is recharged (water stress);
    - ``groundwater_good_status``: true when every groundwater body under the
      municipality is in good global (quantitative and chemical) status;
    - ``river_basin_district``: the river basin district of the nearest
      surface water body.

Output: ``data/processed/fact_water_status.parquet``.

Usage:
    python -m etl.extract_miteco_water_status [--force]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from etl import arcgis
from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import features_containing_points, haversine_km, nearest_distance_km, polygon_centroid
from etl.utils import get_logger, write_parquet

SERVICE = "Estado_global_Masas_de_agua_PHC_2022___2027"
GROUNDWATER_LAYER = arcgis.layer_url(SERVICE, 0)
RIVERS_LAYER = arcgis.layer_url(SERVICE, 1)
LAKES_LAYER = arcgis.layer_url(SERVICE, 2)

# Geometry simplification requested from the server, in degrees (about 200
# meters for aquifers; rivers and lakes only need a representative point).
GROUNDWATER_TOLERANCE = 0.002
SURFACE_TOLERANCE = 0.005
FIELDS = "CodMasa,EstGlobal,CodDemarc,NomDemarc"

RAW_STATUS_DIR = RAW_DIR / "miteco" / "water_status"
GROUNDWATER_RAW_PATH = RAW_STATUS_DIR / "groundwater.geojson"
RIVERS_RAW_PATH = RAW_STATUS_DIR / "rivers.geojson"
LAKES_RAW_PATH = RAW_STATUS_DIR / "lakes.geojson"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_water_status.parquet"

RADIUS_KM = 25
GOOD_SURFACE = "Bueno o mejor"
POOR_SURFACE = "Peor que bueno"
GOOD_GROUNDWATER = "Bueno"
POOR_GROUNDWATER = "Malo"
# Expected size of each layer.
COUNT_RANGES = {"groundwater": (700, 900), "rivers": (3500, 4500), "lakes": (700, 1000)}

logger = get_logger("miteco_water_status")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def extract(force: bool = False) -> None:
    """Download the three layers (about 15 MB in total, cached)."""
    downloads = [
        (GROUNDWATER_LAYER, GROUNDWATER_RAW_PATH, {"outFields": f"{FIELDS},EstCuDesc", "maxAllowableOffset": GROUNDWATER_TOLERANCE}),
        (RIVERS_LAYER, RIVERS_RAW_PATH, {"outFields": FIELDS, "maxAllowableOffset": SURFACE_TOLERANCE}),
        (
            LAKES_LAYER,
            LAKES_RAW_PATH,
            {"outFields": FIELDS, "maxAllowableOffset": SURFACE_TOLERANCE, "where": "Categoria='Lago'"},
        ),
    ]
    for url, path, params in downloads:
        if path.exists() and not force:
            logger.info("Using cached file %s", path)
            continue
        logger.info("Downloading %s from MITECO", path.stem)
        collection = arcgis.query_all_geojson(url, params)
        arcgis.save_json(collection, path)
        logger.info("Saved %d features to %s", len(collection["features"]), path)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def representative_point(geometry: dict) -> tuple[float, float] | None:
    """A (latitude, longitude) point that stands for a river or lake.

    Lakes use the area-weighted centroid; rivers use the middle vertex of
    their longest part, which always lies on the river.
    """
    if not geometry:
        return None
    kind, coordinates = geometry["type"], geometry["coordinates"]
    if kind in ("Polygon", "MultiPolygon"):
        polygons = [coordinates] if kind == "Polygon" else coordinates
        return polygon_centroid([[np.asarray(ring, dtype=float)[:, :2] for ring in polygon] for polygon in polygons])
    if kind in ("LineString", "MultiLineString"):
        parts = [coordinates] if kind == "LineString" else coordinates
        longest = max(parts, key=len)
        longitude, latitude = longest[len(longest) // 2][:2]
        return float(latitude), float(longitude)
    return None


def read_surface(paths: list[Path]) -> pd.DataFrame:
    """Rivers and lakes with their status, district and representative point."""
    rows = []
    for path in paths:
        for feature in arcgis.load_json(path)["features"]:
            point = representative_point(feature.get("geometry"))
            properties = feature["properties"]
            if point is None:
                continue
            rows.append(
                {
                    "water_body_code": properties["CodMasa"],
                    "status": properties.get("EstGlobal") or "",
                    "district_code": properties.get("CodDemarc") or "",
                    "district_name": str(properties.get("NomDemarc") or "").strip(),
                    "latitude": point[0],
                    "longitude": point[1],
                    "layer": path.stem,
                }
            )
    return pd.DataFrame(rows)


def read_groundwater(path: Path = GROUNDWATER_RAW_PATH) -> list[dict]:
    """Groundwater bodies as GeoJSON features whose ``id`` is the body code."""
    features = []
    for feature in arcgis.load_json(path)["features"]:
        if feature.get("geometry"):
            features.append({**feature, "id": feature["properties"]["CodMasa"]})
    return features


def groundwater_status(municipalities: pd.DataFrame, features: list[dict]) -> pd.DataFrame:
    """Aquifer flags for every municipality, from the bodies under its centroid."""
    by_code = {feature["id"]: feature["properties"] for feature in features}
    containing = features_containing_points(
        municipalities["latitude"].to_numpy(), municipalities["longitude"].to_numpy(), features
    )
    rows = []
    for codes in containing:
        statuses = [by_code[code] for code in dict.fromkeys(codes)]
        rows.append(
            {
                "groundwater_bodies": len(statuses),
                "aquifer_overexploited": any(s.get("EstCuDesc") == POOR_GROUNDWATER for s in statuses) if statuses else None,
                "groundwater_good_status": all(s.get("EstGlobal") == GOOD_GROUNDWATER for s in statuses) if statuses else None,
            }
        )
    frame = pd.DataFrame(rows)
    for column in ("aquifer_overexploited", "groundwater_good_status"):
        frame[column] = frame[column].astype("boolean")
    frame["groundwater_bodies"] = frame["groundwater_bodies"].astype("int64")
    return frame


def surface_quality(municipalities: pd.DataFrame, surface: pd.DataFrame) -> pd.DataFrame:
    """Share of assessed rivers and lakes in good status within ``RADIUS_KM``."""
    assessed = surface[surface["status"].isin([GOOD_SURFACE, POOR_SURFACE])].reset_index(drop=True)
    good = (assessed["status"] == GOOD_SURFACE).to_numpy()
    counts = np.zeros(len(municipalities), dtype=int)
    good_counts = np.zeros(len(municipalities), dtype=int)
    latitudes = municipalities["latitude"].to_numpy()
    longitudes = municipalities["longitude"].to_numpy()
    for start in range(0, len(municipalities), 512):
        within = (
            haversine_km(
                latitudes[start : start + 512, None],
                longitudes[start : start + 512, None],
                assessed["latitude"].to_numpy()[None, :],
                assessed["longitude"].to_numpy()[None, :],
            )
            <= RADIUS_KM
        )
        counts[start : start + 512] = within.sum(axis=1)
        good_counts[start : start + 512] = within[:, good].sum(axis=1)

    with np.errstate(invalid="ignore", divide="ignore"):
        share = np.where(counts > 0, 100 * good_counts / counts, np.nan)
    return pd.DataFrame(
        {
            "surface_water_bodies_25km": counts.astype("int64"),
            "surface_water_good_pct": np.round(share, 1),
        }
    )


def river_basin_district(municipalities: pd.DataFrame, surface: pd.DataFrame, groundwater: list[dict]) -> pd.Series:
    """District of the nearest water body, surface or groundwater.

    Groundwater bodies are included because some islands have aquifers but
    no assessed rivers or lakes.
    """
    points = [surface[["district_name", "latitude", "longitude"]]]
    centroids = []
    for feature in groundwater:
        latitude, longitude = representative_point(feature["geometry"])
        centroids.append((str(feature["properties"].get("NomDemarc") or "").strip(), latitude, longitude))
    points.append(pd.DataFrame(centroids, columns=["district_name", "latitude", "longitude"]))
    points = pd.concat(points, ignore_index=True)
    points = points[points["district_name"] != ""]
    _, nearest = nearest_distance_km(
        municipalities["latitude"].to_numpy(),
        municipalities["longitude"].to_numpy(),
        points["latitude"].to_numpy(),
        points["longitude"].to_numpy(),
    )
    return pd.Series(points["district_name"].to_numpy()[nearest], name="river_basin_district")


def validate(status: pd.DataFrame, layer_counts: dict[str, int], municipality_count: int) -> None:
    """Check layer sizes and the coverage of the municipal table."""
    errors = []
    for layer, count in layer_counts.items():
        low, high = COUNT_RANGES[layer]
        if not low <= count <= high:
            errors.append(f"{count} {layer} water bodies, expected {low}-{high}")
    if len(status) != municipality_count or status["municipality_code"].duplicated().any():
        errors.append("the table must have one row per municipality")
    if status["surface_water_good_pct"].notna().mean() < 0.95:
        errors.append("fewer than 95 % of municipalities have assessed rivers or lakes nearby")
    if status["river_basin_district"].eq("").any():
        errors.append("municipalities without a river basin district")
    if errors:
        raise ValueError("Water status validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %s; %.0f %% of municipalities over an overexploited aquifer, "
        "median share of nearby rivers and lakes in good status %.0f %%",
        ", ".join(f"{count} {layer}" for layer, count in layer_counts.items()),
        100 * status["aquifer_overexploited"].fillna(False).mean(),
        status["surface_water_good_pct"].median(),
    )


def transform(
    groundwater_path: Path = GROUNDWATER_RAW_PATH,
    rivers_path: Path = RIVERS_RAW_PATH,
    lakes_path: Path = LAKES_RAW_PATH,
    geography_path: Path = GEOGRAPHY_PATH,
) -> pd.DataFrame:
    """Build the water status table for every municipality."""
    if not geography_path.exists():
        raise FileNotFoundError(f"{geography_path} not found. Run the GISCO geography step first.")
    municipalities = (
        pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna().reset_index(drop=True)
    )
    groundwater = read_groundwater(groundwater_path)
    surface = read_surface([rivers_path, lakes_path])
    status = pd.concat(
        [
            municipalities[["municipality_code"]],
            river_basin_district(municipalities, surface, groundwater),
            surface_quality(municipalities, surface),
            groundwater_status(municipalities, groundwater),
        ],
        axis=1,
    )
    layer_counts = {
        "groundwater": len(groundwater),
        "rivers": int((surface["layer"] == rivers_path.stem).sum()),
        "lakes": int((surface["layer"] == lakes_path.stem).sum()),
    }
    validate(status, layer_counts, len(municipalities))
    return status


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(status: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(status, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
