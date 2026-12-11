"""ETL for the electricity grid: transmission substations near each municipality.

A data center of tens of megawatts connects to the transmission network
(220 kV and 400 kV on the mainland; 66 kV and above on the islands), so the
distance to its substations is a key location factor.

Sources:
    - Red Eléctrica (REE): the official list of transmission network nodes,
      with their voltage, published with the grid-strength (WSCR) thresholds.
      REE does not publish coordinates.
    - OpenStreetMap (OSM), through the Overpass API: location, name and
      voltage of the substations. Data © OpenStreetMap contributors, ODbL.

A substation is treated as part of the transmission network when OSM gives
it a transmission voltage (220 kV or more) and it is not a power plant,
railway or industrial substation, or when its name and voltage match a node
of REE's official list (this adds the island nodes of 66 and 132 kV). Only
substations inside a Spanish municipality are kept.

Outputs:
    - ``data/processed/substations.parquet``: the transmission substations,
      for the dashboard map.
    - ``data/processed/fact_grid_access.parquet``: per municipality, the
      distance to the nearest substation and to the nearest 400 kV
      substation, and the substations within 25 km.

Usage:
    python -m etl.extract_grid_substations [--force]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from etl.config import HTTP_RETRIES, PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import haversine_km, locate_points, nearest_distance_km
from etl.utils import ascii_text, download_file, get_logger, write_parquet

REE_NODES_URL = "https://www.ree.es/sites/default/files/12_CLIENTES/Documentos/UmbralesWSCR_NudosRdT.xlsx"
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
# Substations of 66 kV or more inside a box that covers Spain and its islands.
OVERPASS_QUERY = """
[out:json][timeout:300];
nwr["power"="substation"]["voltage"~"(^|;)(66000|110000|132000|220000|400000)(;|$)"](27.5,-18.5,44.0,4.5);
out center tags;
"""
OVERPASS_TIMEOUT_SECONDS = 360
# Overpass servers refuse anonymous scripts: they ask clients to identify
# themselves with a descriptive User-Agent.
OVERPASS_HEADERS = {
    "User-Agent": "RackCast/1.0 (academic data pipeline; https://github.com/MaxtheGenius/RackCast)",
    "Accept": "application/json",
}

REE_NODES_RAW_PATH = RAW_DIR / "ree" / "transmission_nodes.xlsx"
OSM_RAW_PATH = RAW_DIR / "osm" / "substations.json"
GEOJSON_PATH = PROCESSED_DIR / "municipalities.geojson"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
SUBSTATIONS_OUTPUT_PATH = PROCESSED_DIR / "substations.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_grid_access.parquet"

TRANSMISSION_MIN_KV = 220
# OSM substation types that do not give access to the public grid.
EXCLUDED_TYPES = {"generation", "converter", "traction", "industrial", "minor_distribution", "transition", "compensation"}
# Words that do not identify a substation ("Subestación eléctrica de ...").
NAME_STOPWORDS = {
    "SUBESTACION", "SUBESTACIONES", "SUBESTACIO", "SUBESTACAO", "SUBSTACION", "ELECTRICA", "ELECTRICO",
    "TRANSFORMADORA", "TRANSFORMACION", "CENTRAL", "DE", "DEL", "DELS", "LA", "LAS", "LOS", "EL", "ELS", "LES",
    "SE", "SET", "ST", "STR", "REE", "KV", "CT", "CN", "ET", "NUDO",
}
RADIUS_KM = 25
# Expected size of the network and minimum share of REE nodes found in OSM.
SUBSTATION_COUNT_RANGE = (400, 2500)
MIN_REE_COVERAGE = 0.5

logger = get_logger("grid_substations")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _download_osm(destination: Path) -> Path:
    """Run the Overpass query, trying several public servers."""
    last_error: Exception | None = None
    for attempt in range(1, HTTP_RETRIES + 1):
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                logger.info("Querying OpenStreetMap substations at %s (attempt %d)", endpoint, attempt)
                response = requests.post(
                    endpoint,
                    data={"data": OVERPASS_QUERY},
                    headers=OVERPASS_HEADERS,
                    timeout=OVERPASS_TIMEOUT_SECONDS,
                )
                if not response.ok:
                    raise ValueError(f"HTTP {response.status_code}: {response.text[:120]!r}")
                answer = response.json()  # an overloaded server answers with HTML
                if len(answer.get("elements", [])) < SUBSTATION_COUNT_RANGE[0]:
                    raise ValueError(f"incomplete answer: {answer.get('remark', '')[:120]!r}")
                destination.parent.mkdir(parents=True, exist_ok=True)
                temporary = destination.with_name(destination.name + ".part")
                temporary.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
                temporary.replace(destination)
                logger.info("Saved %d OSM substations to %s", len(answer["elements"]), destination)
                return destination
            except (requests.RequestException, ValueError) as error:
                last_error = error
                logger.warning("Overpass server unavailable (%s)", str(error)[:160] or type(error).__name__)
        time.sleep(30 * attempt)
    raise RuntimeError(
        "No Overpass server answered. Run the query in OVERPASS_QUERY at "
        f"https://overpass-turbo.eu, export the result as raw JSON to {destination}, "
        "then run the pipeline again: cached files are reused."
    ) from last_error


def extract(force: bool = False) -> tuple[Path, Path]:
    """Download REE's node list and the OSM substations (cached)."""
    nodes_path = download_file(REE_NODES_URL, REE_NODES_RAW_PATH, force=force)
    if OSM_RAW_PATH.exists() and not force:
        logger.info("Using cached file %s", OSM_RAW_PATH)
        return nodes_path, OSM_RAW_PATH
    return nodes_path, _download_osm(OSM_RAW_PATH)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def name_tokens(name: str) -> frozenset[str]:
    """Identifying words of a substation name, without accents or filler words.

    "Subestación eléctrica de L'Espluga 400 kV" -> {"ESPLUGA"}.
    """
    plain = ascii_text(name).upper()
    words = "".join(character if character.isalnum() else " " for character in plain).split()
    return frozenset(
        word
        for word in words
        if len(word) > 1 and word not in NAME_STOPWORDS and not word.removesuffix("KV").isdigit()
    )


def _voltages_kv(value: str) -> list[int]:
    """Parse an OSM voltage tag such as ``"400000;220000"`` into kV."""
    voltages = []
    for part in str(value).split(";"):
        try:
            voltages.append(round(float(part) / 1000))
        except ValueError:
            continue
    return sorted({voltage for voltage in voltages if voltage > 0}, reverse=True)


def read_ree_nodes(path: Path = REE_NODES_RAW_PATH) -> pd.DataFrame:
    """REE's transmission nodes: one row per node name and voltage."""
    nodes = pd.read_excel(path, sheet_name=0, dtype=str)
    nodes.columns = [str(column).strip() for column in nodes.columns]
    name_column = next(column for column in nodes.columns if column.lower().startswith("nudo"))
    voltage_column = next(column for column in nodes.columns if column.lower().startswith("tens"))
    nodes = pd.DataFrame(
        {
            "node_name": nodes[name_column].str.strip(),
            "voltage_kv": pd.to_numeric(nodes[voltage_column], errors="coerce"),
        }
    ).dropna()
    nodes["voltage_kv"] = nodes["voltage_kv"].astype(int)
    return nodes.drop_duplicates(ignore_index=True)


def read_osm_substations(path: Path = OSM_RAW_PATH) -> pd.DataFrame:
    """Name, type, voltages and position of every OSM substation."""
    elements = json.loads(path.read_text(encoding="utf-8"))["elements"]
    rows = []
    for element in elements:
        tags = element.get("tags", {})
        center = element.get("center", element)
        voltages = _voltages_kv(tags.get("voltage", ""))
        if "lat" not in center or not voltages:
            continue
        rows.append(
            {
                "osm_id": f"{element['type']}/{element['id']}",
                "substation_name": tags.get("name", "").strip(),
                "substation_type": tags.get("substation", "").strip().lower(),
                "operator": tags.get("operator", "").strip(),
                "voltages_kv": voltages,
                "max_voltage_kv": voltages[0],
                "latitude": float(center["lat"]),
                "longitude": float(center["lon"]),
            }
        )
    return pd.DataFrame(rows)


def match_ree_nodes(substations: pd.DataFrame, nodes: pd.DataFrame) -> tuple[pd.Series, float]:
    """Find the OSM substations that correspond to REE's nodes.

    A substation matches a node when every identifying word of the node's
    name appears in the substation's name and the substation has the node's
    voltage. Returns the matched node names per substation ("" if none) and
    the share of REE nodes that were found.
    """
    tokens = substations["substation_name"].map(name_tokens)
    matched: dict[int, list[str]] = {}
    found = 0
    for node in nodes.itertuples(index=False):
        node_tokens = name_tokens(node.node_name)
        if not node_tokens:
            continue
        voltage = node.voltage_kv
        hits = substations.index[
            tokens.map(node_tokens.issubset) & substations["voltages_kv"].map(lambda kv, voltage=voltage: voltage in kv)
        ]
        found += bool(len(hits))
        for index in hits:
            names = matched.setdefault(index, [])
            if node.node_name not in names:
                names.append(node.node_name)
    labels = pd.Series({index: "; ".join(names) for index, names in matched.items()}, dtype=str)
    labels = labels.reindex(substations.index, fill_value="")
    return labels, found / len(nodes) if len(nodes) else 0.0


def select_transmission(
    substations: pd.DataFrame, nodes: pd.DataFrame, features: list[dict]
) -> tuple[pd.DataFrame, float]:
    """Keep the Spanish substations of the transmission network.

    Returns them with the share of REE nodes found in OpenStreetMap.
    """
    substations = substations.copy()
    substations["ree_node"], coverage = match_ree_nodes(substations, nodes)
    by_voltage = (substations["max_voltage_kv"] >= TRANSMISSION_MIN_KV) & ~substations["substation_type"].isin(
        EXCLUDED_TYPES
    )
    by_ree = substations["ree_node"] != ""
    selected = substations[by_voltage | by_ree].copy()

    selected["municipality_code"] = locate_points(
        selected["latitude"].to_numpy(), selected["longitude"].to_numpy(), features
    )
    abroad = selected["municipality_code"].isna()
    logger.info("Discarding %d substations outside Spain", int(abroad.sum()))
    selected = selected[~abroad]
    selected["voltages_kv"] = selected["voltages_kv"].map(lambda kv: ";".join(str(value) for value in kv))
    return selected.sort_values(["municipality_code", "osm_id"], ignore_index=True), coverage


def grid_access(municipalities: pd.DataFrame, substations: pd.DataFrame) -> pd.DataFrame:
    """Distance-based grid indicators for every municipality."""
    latitudes = municipalities["latitude"].to_numpy()
    longitudes = municipalities["longitude"].to_numpy()
    distances, nearest = nearest_distance_km(
        latitudes, longitudes, substations["latitude"].to_numpy(), substations["longitude"].to_numpy()
    )
    extra_high = substations[substations["max_voltage_kv"] >= 400]
    distances_400, _ = nearest_distance_km(
        latitudes, longitudes, extra_high["latitude"].to_numpy(), extra_high["longitude"].to_numpy()
    )

    counts = np.zeros(len(municipalities), dtype=int)
    max_voltage = np.zeros(len(municipalities), dtype=int)
    station_voltage = substations["max_voltage_kv"].to_numpy()
    for start in range(0, len(municipalities), 512):
        matrix = haversine_km(
            latitudes[start : start + 512, None],
            longitudes[start : start + 512, None],
            substations["latitude"].to_numpy()[None, :],
            substations["longitude"].to_numpy()[None, :],
        )
        within = matrix <= RADIUS_KM
        counts[start : start + 512] = within.sum(axis=1)
        max_voltage[start : start + 512] = np.where(within, station_voltage[None, :], 0).max(axis=1)

    nearest_rows = substations.iloc[nearest]
    names = nearest_rows["substation_name"].where(nearest_rows["substation_name"] != "", nearest_rows["ree_node"])
    return pd.DataFrame(
        {
            "municipality_code": municipalities["municipality_code"].to_numpy(),
            "nearest_substation_km": distances.round(2),
            "nearest_substation_name": names.to_numpy(),
            "nearest_substation_kv": nearest_rows["max_voltage_kv"].to_numpy().astype("int64"),
            "nearest_400kv_substation_km": distances_400.round(2),
            "substations_within_25km": counts.astype("int64"),
            "max_voltage_within_25km_kv": max_voltage.astype("int64"),
        }
    )


def validate(substations: pd.DataFrame, access: pd.DataFrame, coverage: float, municipality_count: int) -> None:
    """Check the size of the network, REE coverage and the municipal table."""
    errors = []
    low, high = SUBSTATION_COUNT_RANGE
    if not low <= len(substations) <= high:
        errors.append(f"{len(substations)} transmission substations, expected {low}-{high}")
    if coverage < MIN_REE_COVERAGE:
        errors.append(f"only {coverage:.0%} of REE's nodes were found in OpenStreetMap")
    if len(access) != municipality_count or access["municipality_code"].duplicated().any():
        errors.append("the grid table must have one row per municipality")
    if access.drop(columns="nearest_substation_name").isna().any().any():
        errors.append("missing values in the grid table")
    if (access["nearest_substation_km"] > access["nearest_400kv_substation_km"] + 1e-9).any():
        errors.append("a 400 kV substation is closer than the nearest substation")
    if errors:
        raise ValueError("Grid validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d transmission substations (%d of 400 kV), %.0f %% of REE nodes located; "
        "median distance to the grid %.1f km",
        len(substations),
        int((substations["max_voltage_kv"] >= 400).sum()),
        100 * coverage,
        access["nearest_substation_km"].median(),
    )


def transform(
    nodes_path: Path = REE_NODES_RAW_PATH,
    osm_path: Path = OSM_RAW_PATH,
    geojson_path: Path = GEOJSON_PATH,
    geography_path: Path = GEOGRAPHY_PATH,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build the substation table and the municipal grid indicators."""
    for path in (geojson_path, geography_path):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run the GISCO geography step first.")
    nodes = read_ree_nodes(nodes_path)
    features = json.loads(geojson_path.read_text(encoding="utf-8"))["features"]
    substations, coverage = select_transmission(read_osm_substations(osm_path), nodes, features)
    municipalities = pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna()
    access = grid_access(municipalities.reset_index(drop=True), substations)
    validate(substations, access, coverage, len(municipalities))
    columns = [
        "osm_id",
        "substation_name",
        "ree_node",
        "substation_type",
        "operator",
        "voltages_kv",
        "max_voltage_kv",
        "latitude",
        "longitude",
        "municipality_code",
    ]
    return substations[columns], access


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(substations: pd.DataFrame, access: pd.DataFrame) -> tuple[Path, Path]:
    """Write the substation list and the grid fact table."""
    return write_parquet(substations, SUBSTATIONS_OUTPUT_PATH), write_parquet(access, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> tuple[Path, Path]:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    nodes_path, osm_path = extract(force=force)
    return load(*transform(nodes_path, osm_path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
