"""ETL for transport and logistics: distance to motorways, airports and ports.

Source: Instituto Geográfico Nacional (IGN), national transport networks
(Información Geográfica de Referencia, Redes de Transporte), served through
the IDEE OGC API Features (https://api-features.idee.es). No key is needed.
Three collections are used:

    - ``roadlink``: road sections. The interurban high-capacity network is
      kept: motorways (``motorway``) and dual carriageways of the main road
      network (``dualCarriageway`` with ``functionalclass=mainRoad``), which
      together cover Spain's autopistas and autovías. Urban dual
      carriageways have no road class in the IGN data and are left out;
    - ``aerodromenode``: aerodromes. Airports with an IATA code are kept,
      which are those open to commercial traffic; heliports are excluded;
    - ``portnode``: ports. The 46 ports of general interest of the State
      (Puertos del Estado) are kept, matched by their official IGN names.

Per municipality (from the centroid): distance to the nearest motorway, to
the nearest airport and to the nearest port of general interest, and a
logistics access index that combines them (see ``logistics_index``).

Output: ``data/processed/fact_transport.parquet``.

Usage:
    python -m etl.extract_ign_transport [--force]
"""

from __future__ import annotations

import argparse
import gzip
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from etl.config import HTTP_RETRIES, HTTP_TIMEOUT_SECONDS, PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import nearest_distance_km
from etl.utils import get_logger, write_parquet

API_URL = "https://api-features.idee.es/collections/{collection}/items"
FORM_OF_WAY = "http://inspire.ec.europa.eu/codelist/FormOfWayValue/"
ROAD_QUERIES = {
    "motorway": {"formofway_href": FORM_OF_WAY + "motorway"},
    "dual_carriageway": {"formofway_href": FORM_OF_WAY + "dualCarriageway", "functionalclass": "mainRoad"},
}
PAGE_SIZE = 1000

# Ports of general interest of the State (Puertos del Estado, 28 port
# authorities), with the names they have in the IGN network. Arinaga and
# Granadilla (Canary Islands) are not in the IGN layer; the nearby ports of
# Las Palmas and Santa Cruz de Tenerife cover their area.
GENERAL_INTEREST_PORTS = [
    "Puerto de A Coruña", "Puerto de Alicante", "Puerto de Almería", "Puerto de Carboneras",
    "Puerto de Avilés", "Puerto de Bahía de Algeciras", "Puerto de Tarifa", "Puerto de Cádiz y su bahía",
    "Puerto de Palma", "Puerto de Alcúdia", "Puerto de Maó", "Puerto de Eivissa", "Puerto de La Savina",
    "Puerto de Barcelona", "Puerto de Bilbao", "Puerto de Cartagena", "Puerto de Castellón",
    "Puerto de Ceuta", "Puerto de Ferrol y su ría", "Puerto de San Cibrao", "Puerto de Gijón-Musel",
    "Puerto de Huelva", "Puerto de Las Palmas", "Puerto de Arrecife", "Puerto del Rosario",
    "Puerto de Salinetas", "Puerto de Málaga", "Puerto de Marín y ría de Pontevedra", "Puerto de Melilla",
    "Puerto de Motril", "Puerto de Pasaia", "Puerto de Santa Cruz de Tenerife", "Puerto de Los Cristianos",
    "Puerto de San Sebastián de la Gomera", "Puerto de Santa Cruz de la Palma",
    "Puerto de la Estaca (Valverde)", "Puerto de Santander", "Puerto de Sevilla y su ría",
    "Puerto de Tarragona", "Puerto de Valencia", "Puerto de Sagunto", "Puerto de Gandía", "Puerto de Vigo",
    "Puerto de Vigo y su ría", "Puerto de Vilagarcía de Arousa y su ría",
]
# Road vertices closer than this to the previous kept vertex are dropped:
# enough detail for distances to the nearest kilometre, and far fewer points.
VERTEX_SPACING_DEG = 0.005

# Distance scales of the logistics index (km): a motorway is useful within
# a few kilometres, an airport or a port within an hour or two by road.
INDEX_SCALES_KM = {"highway": 10.0, "airport": 50.0, "port": 100.0}
INDEX_WEIGHTS = {"highway": 0.5, "airport": 0.25, "port": 0.25}

RAW_IGN_DIR = RAW_DIR / "ign"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_transport.parquet"

AIRPORT_COUNT_RANGE = (40, 70)
MIN_PORTS_FOUND = 40
MIN_ROAD_SECTIONS = 15_000

logger = get_logger("ign_transport")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _page_path(name: str, page: int) -> Path:
    return RAW_IGN_DIR / name / f"page_{page:03d}.json.gz"


def _get(session: requests.Session, collection: str, params: dict) -> dict:
    for attempt in range(1, HTTP_RETRIES + 2):
        try:
            response = session.get(API_URL.format(collection=collection), params=params, timeout=HTTP_TIMEOUT_SECONDS * 2)
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as error:
            if attempt > HTTP_RETRIES:
                raise RuntimeError(f"IDEE request failed: {collection} {params}") from error
            logger.warning("IDEE request failed (%s); retrying", type(error).__name__)
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def _download_collection(session: requests.Session, name: str, collection: str, filters: dict, force: bool) -> None:
    """Download every page of a collection into the raw zone (gzip, cached)."""
    done_marker = RAW_IGN_DIR / name / "complete"
    if done_marker.exists() and not force:
        logger.info("Using cached files in %s", done_marker.parent)
        return
    page = 0
    while True:
        path = _page_path(name, page)
        if path.exists() and not force:
            answer = json.loads(gzip.decompress(path.read_bytes()))
        else:
            answer = _get(session, collection, {"f": "json", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE, **filters})
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".part")
            temporary.write_bytes(gzip.compress(json.dumps(answer, ensure_ascii=False).encode("utf-8")))
            temporary.replace(path)
        returned = len(answer.get("features", []))
        if page == 0:
            logger.info("Downloading %s: %s features", name, answer.get("numberMatched", "?"))
        page += 1
        if returned < PAGE_SIZE:
            break
    done_marker.write_text(str(page), encoding="utf-8")


def extract(force: bool = False) -> None:
    """Download the high-capacity roads, aerodromes and ports (about 25 MB)."""
    session = requests.Session()
    session.headers["User-Agent"] = "RackCast/1.0 (academic data pipeline)"
    for name, filters in ROAD_QUERIES.items():
        _download_collection(session, name, "roadlink", filters, force)
    _download_collection(session, "aerodromes", "aerodromenode", {}, force)
    _download_collection(session, "ports", "portnode", {}, force)


def _features(name: str, raw_dir: Path) -> list[dict]:
    features = []
    for path in sorted((raw_dir / name).glob("page_*.json.gz")):
        features.extend(json.loads(gzip.decompress(path.read_bytes())).get("features", []))
    return features


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def road_points(features: list[dict], spacing: float = VERTEX_SPACING_DEG) -> np.ndarray:
    """Vertices of the road sections as (latitude, longitude), thinned out."""
    points = []
    for feature in features:
        geometry = feature.get("geometry") or {}
        lines = geometry.get("coordinates", [])
        if geometry.get("type") == "LineString":
            lines = [lines]
        for line in lines:
            line = np.asarray(line, dtype=float)[:, :2]
            kept = [line[0]]
            for vertex in line[1:]:
                if np.abs(vertex - kept[-1]).max() >= spacing:
                    kept.append(vertex)
            if not np.array_equal(kept[-1], line[-1]):
                kept.append(line[-1])
            points.extend(kept)
    points = np.asarray(points)
    return points[:, ::-1] if len(points) else np.empty((0, 2))


def airports(features: list[dict]) -> pd.DataFrame:
    """Aerodromes with an IATA code that are not heliports."""
    rows = []
    for feature in features:
        properties = feature["properties"]
        kind = str(properties.get("aerodrometype") or "")
        if not properties.get("cod_iata") or kind.endswith("heliportOnly"):
            continue
        longitude, latitude = feature["geometry"]["coordinates"][:2]
        rows.append({"name": properties.get("nombre"), "iata": properties["cod_iata"], "latitude": latitude, "longitude": longitude})
    return pd.DataFrame(rows).drop_duplicates("iata", ignore_index=True)


def ports(features: list[dict], names: list[str] = GENERAL_INTEREST_PORTS) -> tuple[pd.DataFrame, list[str]]:
    """Nodes of the ports of general interest, and the names not found."""
    wanted = set(names)
    rows = []
    for feature in features:
        name = feature["properties"].get("nombre")
        if name in wanted and feature.get("geometry"):
            longitude, latitude = feature["geometry"]["coordinates"][:2]
            rows.append({"name": name, "latitude": latitude, "longitude": longitude})
    frame = pd.DataFrame(rows, columns=["name", "latitude", "longitude"])
    missing = sorted(wanted - set(frame["name"]))
    return frame, missing


def logistics_index(highway_km: np.ndarray, airport_km: np.ndarray, port_km: np.ndarray) -> np.ndarray:
    """Logistics access index from 0 (remote) to 100 (next to all three).

    Each distance becomes a proximity score ``exp(-distance / scale)``,
    which is 1 on site and falls to 0.37 at the scale distance; the scores
    are weighted (motorway 50 %, airport 25 %, port 25 %).
    """
    score = (
        INDEX_WEIGHTS["highway"] * np.exp(-highway_km / INDEX_SCALES_KM["highway"])
        + INDEX_WEIGHTS["airport"] * np.exp(-airport_km / INDEX_SCALES_KM["airport"])
        + INDEX_WEIGHTS["port"] * np.exp(-port_km / INDEX_SCALES_KM["port"])
    )
    return np.round(100 * score, 1)


def transform(raw_dir: Path = RAW_IGN_DIR, geography_path: Path = GEOGRAPHY_PATH) -> pd.DataFrame:
    """Distances and logistics index for every municipality."""
    if not geography_path.exists():
        raise FileNotFoundError(f"{geography_path} not found. Run the GISCO geography step first.")
    municipalities = (
        pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna().reset_index(drop=True)
    )
    road_features = [feature for name in ROAD_QUERIES for feature in _features(name, raw_dir)]
    roads = road_points(road_features)
    airport_frame = airports(_features("aerodromes", raw_dir))
    port_frame, missing_ports = ports(_features("ports", raw_dir))
    if missing_ports:
        logger.info("Ports of general interest not found in the IGN layer: %s", ", ".join(missing_ports))

    latitudes, longitudes = municipalities["latitude"].to_numpy(), municipalities["longitude"].to_numpy()
    highway_km, _ = nearest_distance_km(latitudes, longitudes, roads[:, 0], roads[:, 1])
    airport_km, airport_index = nearest_distance_km(
        latitudes, longitudes, airport_frame["latitude"].to_numpy(), airport_frame["longitude"].to_numpy()
    )
    port_km, port_index = nearest_distance_km(
        latitudes, longitudes, port_frame["latitude"].to_numpy(), port_frame["longitude"].to_numpy()
    )
    transport = pd.DataFrame(
        {
            "municipality_code": municipalities["municipality_code"],
            "nearest_highway_km": highway_km.round(2),
            "nearest_airport_km": airport_km.round(2),
            "nearest_airport_name": airport_frame["name"].to_numpy()[airport_index],
            "nearest_port_km": port_km.round(2),
            "nearest_port_name": port_frame["name"].to_numpy()[port_index],
            "logistics_access_index": logistics_index(highway_km, airport_km, port_km),
        }
    )
    validate(transport, len(road_features), airport_frame, len(GENERAL_INTEREST_PORTS) - len(missing_ports))
    return transport


def validate(transport: pd.DataFrame, road_sections: int, airport_frame: pd.DataFrame, ports_found: int) -> None:
    """Check the size of each network and known distances."""
    errors = []
    if road_sections < MIN_ROAD_SECTIONS:
        errors.append(f"only {road_sections} high-capacity road sections")
    low, high = AIRPORT_COUNT_RANGE
    if not low <= len(airport_frame) <= high:
        errors.append(f"{len(airport_frame)} airports, expected {low}-{high}")
    if ports_found < MIN_PORTS_FOUND:
        errors.append(f"only {ports_found} ports of general interest found")
    if transport.drop(columns=["nearest_airport_name", "nearest_port_name"]).isna().any().any():
        errors.append("missing values")
    reference = transport.set_index("municipality_code")
    if "28079" in reference.index:
        madrid = reference.loc["28079"]
        # The interurban motorways start within a few kilometers of Madrid's
        # centroid (urban roads such as the M-30 have no road class in the IGN
        # data), Barajas is about 12 km away and the nearest port over 250 km.
        if madrid["nearest_highway_km"] > 10 or madrid["nearest_airport_km"] > 20 or madrid["nearest_port_km"] < 250:
            errors.append("unexpected distances for Madrid")
    if errors:
        raise ValueError("Transport validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d road sections, %d airports, %d ports; median distance to a motorway %.1f km, "
        "to an airport %.0f km, to a port %.0f km",
        road_sections,
        len(airport_frame),
        ports_found,
        transport["nearest_highway_km"].median(),
        transport["nearest_airport_km"].median(),
        transport["nearest_port_km"].median(),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(transport: pd.DataFrame) -> Path:
    return write_parquet(transport, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
