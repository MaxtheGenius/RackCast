"""ETL for telecommunications: broadband coverage and digital infrastructure.

Sources (no key is needed for any of them):

    - Secretaría de Estado de Telecomunicaciones e Infraestructuras Digitales
      (SETELECO), "Cobertura de Banda Ancha en España": share of households
      covered by each fixed and mobile technology in every municipality, in
      June of each year (one reusable Excel file). Kept: FTTH, 100 Mbps and
      1 Gbps fixed coverage, and 4G, 5G and 5G in the 3.5 GHz band;
    - PeeringDB (https://www.peeringdb.com/api): Internet exchange points
      (IXPs) and interconnection facilities (colocation data centers) in
      Spain, with their coordinates and number of connected networks;
    - TeleGeography Submarine Cable Map (https://www.submarinecablemap.com,
      CC BY-NC-SA 3.0): submarine cable landing stations. Kept: Spanish
      landings of cables in service that reach another country;
    - IGN national transport networks (IDEE OGC API Features): electrified
      railway lines, as a proxy for the long-haul fiber backbone. ADIF
      leases the fiber laid along its rail network and REE's Reintel the
      fiber along its high-voltage lines (whose substations are already in
      the grid step); no open source publishes the backbone routes.

Per municipality (from the centroid): distance to the nearest backbone
corridor, IXP, major interconnection hub (an IXP with at least
``MAJOR_HUB_NETWORKS`` networks, today Madrid and Barcelona), data center
and international cable landing, plus the data centers and network
presences within ``CLUSTER_RADIUS_KM``.

Outputs:
    - ``data/processed/fact_broadband_coverage.parquet`` (municipality, year);
    - ``data/processed/fact_telecom.parquet`` (one row per municipality).

Usage:
    python -m etl.extract_telecom [--force]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.extract_ign_transport import RAW_IGN_DIR, download_collection, read_features
from etl.geo import haversine_km, line_vertices, nearest_distance_km
from etl.utils import download_file, get_logger, write_parquet

COVERAGE_URL = (
    "https://digital.gob.es/content/dam/portal-mtdfp/avance-digital/telecomunicacion-e-infraestructuras-digitales/"
    "areas_interes/banda-ancha/cobertura/documents/Cobertura_BA_Espa%C3%B1a_2021-2025_MUN_PROV_CCAA_Nacional_datosgob_DEF.xlsx"
)
COVERAGE_SHEET = "Municipio_%hogar"
COVERAGE_CODE_COLUMN = "CMUN"
# Header prefix of each kept indicator and its column name. The most
# specific prefixes come first ("5G-Banda 3,5GHz" also starts with "5G").
COVERAGE_METRICS = [
    ("5G-Banda 3,5GHz", "coverage_5g_35ghz_pct"),
    ("5G", "coverage_5g_pct"),
    ("4G", "coverage_4g_pct"),
    ("FTTH", "ftth_coverage_pct"),
    ("Cob. 100Mbps", "coverage_100mbps_pct"),
    ("Cob. 1Gbps", "coverage_1gbps_pct"),
]
COVERAGE_COLUMNS = [column for _, column in COVERAGE_METRICS]

PEERINGDB_URL = "https://www.peeringdb.com/api/{kind}?country=ES"
PEERINGDB_KINDS = ("ix", "fac", "ixfac")
LANDING_POINTS_URL = "https://www.submarinecablemap.com/api/v3/landing-point/landing-point-geo.json"
LANDING_POINT_URL = "https://www.submarinecablemap.com/api/v3/landing-point/{landing_id}.json"
SPANISH_LANDING_SUFFIX = "-spain"
RAILWAY_FILTERS = {"electrified": "true"}

# An IXP counts when at least this many networks are connected to it; the
# smaller ones in PeeringDB are test or dormant exchanges.
MIN_IXP_NETWORKS = 10
MAJOR_HUB_NETWORKS = 50
CLUSTER_RADIUS_KM = 50.0
VERTEX_SPACING_DEG = 0.005

RAW_COVERAGE_PATH = RAW_DIR / "seteleco" / "broadband_coverage_2021_2025.xlsx"
RAW_PEERINGDB_DIR = RAW_DIR / "peeringdb"
RAW_SUBMARINE_DIR = RAW_DIR / "submarine_cables"
RAILWAY_NAME = "electrified_railways"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
COVERAGE_OUTPUT_PATH = PROCESSED_DIR / "fact_broadband_coverage.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_telecom.parquet"

MIN_MUNICIPALITIES = 8_100
MIN_IXPS = 5
MIN_FACILITIES = 30
MIN_LANDINGS = 8
MIN_RAILWAY_SECTIONS = 10_000
MIN_MADRID_DATA_CENTERS = 10

logger = get_logger("telecom")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _download(url: str, destination: Path, force: bool) -> Path:
    try:
        return download_file(url, destination, force=force)
    except (requests.RequestException, RuntimeError) as error:
        raise RuntimeError(
            f"Could not download {url} ({error}). Open it in a browser, save it as {destination} "
            "and run the pipeline again: cached files are reused."
        ) from error


def spanish_landing_ids(landing_points: dict) -> list[str]:
    """Identifiers of the submarine cable landing points in Spain."""
    return sorted(
        feature["properties"]["id"]
        for feature in landing_points.get("features", [])
        if str(feature["properties"].get("id", "")).endswith(SPANISH_LANDING_SUFFIX)
    )


def extract(force: bool = False) -> None:
    """Download coverage, PeeringDB, cable landings and railways (about 25 MB)."""
    _download(COVERAGE_URL, RAW_COVERAGE_PATH, force)
    for kind in PEERINGDB_KINDS:
        _download(PEERINGDB_URL.format(kind=kind), RAW_PEERINGDB_DIR / f"{kind}.json", force)
    geo_path = _download(LANDING_POINTS_URL, RAW_SUBMARINE_DIR / "landing_points.json", force)
    for landing_id in spanish_landing_ids(json.loads(geo_path.read_text(encoding="utf-8"))):
        _download(LANDING_POINT_URL.format(landing_id=landing_id), RAW_SUBMARINE_DIR / f"{landing_id}.json", force)
    session = requests.Session()
    session.headers["User-Agent"] = "RackCast/1.0 (academic data pipeline)"
    download_collection(session, RAILWAY_NAME, "railwaylink", RAILWAY_FILTERS, force)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def _normalize(header: object) -> str:
    return " ".join(str(header).split())


def coverage_columns(headers: list[object]) -> dict[object, tuple[str, int]]:
    """Map each kept header of the coverage sheet to (column, year)."""
    mapping = {}
    for header in headers:
        text = _normalize(header)
        year = re.search(r"\((?:junio\s+)?(\d{4})\)", text)
        if not year:
            continue
        for prefix, column in COVERAGE_METRICS:
            if text.startswith(prefix):
                mapping[header] = (column, int(year.group(1)))
                break
    return mapping


def coverage(sheet: pd.DataFrame) -> pd.DataFrame:
    """Coverage per municipality and year, in % of households (0-100)."""
    mapping = coverage_columns(list(sheet.columns))
    if not mapping:
        raise ValueError("No coverage columns found in the SETELECO sheet")
    codes = sheet[COVERAGE_CODE_COLUMN].astype(str).str.strip().str.zfill(5)
    keep = codes.str.fullmatch(r"\d{5}")
    long = []
    for header, (column, year) in mapping.items():
        values = pd.to_numeric(sheet.loc[keep, header], errors="coerce")
        # Shares slightly above 1 come from rounding in the source.
        long.append(pd.DataFrame({"municipality_code": codes[keep], "year": year, "metric": column, "value": values.clip(0, 1) * 100}))
    frame = (
        pd.concat(long)
        .pivot_table(index=["municipality_code", "year"], columns="metric", values="value", aggfunc="first")
        .reindex(columns=COVERAGE_COLUMNS)
        .round(2)
        .reset_index()
    )
    frame.columns.name = None
    return frame.sort_values(["municipality_code", "year"], ignore_index=True)


def facilities(fac: list[dict]) -> pd.DataFrame:
    """Interconnection facilities (data centers) with coordinates."""
    rows = [
        {
            "facility_id": item["id"],
            "name": item["name"],
            "networks": int(item.get("net_count") or 0),
            "latitude": float(item["latitude"]),
            "longitude": float(item["longitude"]),
        }
        for item in fac
        if item.get("status") == "ok" and item.get("latitude") is not None and item.get("longitude") is not None
    ]
    return pd.DataFrame(rows, columns=["facility_id", "name", "networks", "latitude", "longitude"])


def exchange_points(ix: list[dict], ixfac: list[dict], facility_frame: pd.DataFrame) -> pd.DataFrame:
    """One row per (IXP, facility where it is present) for the active IXPs."""
    active = {
        item["id"]: (item["name"], int(item.get("net_count") or 0))
        for item in ix
        if item.get("status") == "ok" and int(item.get("net_count") or 0) >= MIN_IXP_NETWORKS
    }
    located = facility_frame.set_index("facility_id")
    rows = []
    for link in ixfac:
        if link.get("status") == "ok" and link["ix_id"] in active and link["fac_id"] in located.index:
            name, networks = active[link["ix_id"]]
            site = located.loc[link["fac_id"]]
            rows.append({"name": name, "networks": networks, "latitude": site["latitude"], "longitude": site["longitude"]})
    return pd.DataFrame(rows, columns=["name", "networks", "latitude", "longitude"])


def _landing_name(name: str) -> str:
    return re.sub(r"(, Canary Islands)?, Spain$", "", name)


def international_landings(details: list[dict], year: int = REFERENCE_YEAR) -> pd.DataFrame:
    """Spanish landing points of cables in service that reach another country."""
    rows = []
    for detail in details:
        international = any(
            not cable.get("is_planned")
            and (cable.get("rfs_year") or 0) <= year
            and any(not point.endswith(SPANISH_LANDING_SUFFIX) for point in cable.get("landing_points", []))
            for cable in detail.get("cables", [])
        )
        if international and detail.get("coordinates"):
            longitude, latitude = detail["coordinates"]
            rows.append({"name": _landing_name(detail["name"]), "latitude": latitude, "longitude": longitude})
    return pd.DataFrame(rows, columns=["name", "latitude", "longitude"])


def _landing_details(raw_dir: Path) -> list[dict]:
    """Landing point details with their coordinates from the map layer."""
    geo = json.loads((raw_dir / "landing_points.json").read_text(encoding="utf-8"))
    coordinates = {feature["properties"]["id"]: feature["geometry"]["coordinates"] for feature in geo["features"]}
    details = []
    for landing_id in spanish_landing_ids(geo):
        path = raw_dir / f"{landing_id}.json"
        if path.exists():
            detail = json.loads(path.read_text(encoding="utf-8"))
            detail["coordinates"] = coordinates.get(landing_id)
            details.append(detail)
    return details


def _peeringdb(kind: str, raw_dir: Path) -> list[dict]:
    return json.loads((raw_dir / f"{kind}.json").read_text(encoding="utf-8"))["data"]


def _nearest(latitudes: np.ndarray, longitudes: np.ndarray, targets: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    distances, index = nearest_distance_km(latitudes, longitudes, targets["latitude"].to_numpy(), targets["longitude"].to_numpy())
    return distances.round(2), targets["name"].to_numpy()[index]


def access(municipalities: pd.DataFrame, railways: np.ndarray, facility_frame: pd.DataFrame,
           ixps: pd.DataFrame, landings: pd.DataFrame) -> pd.DataFrame:
    """Distances to the digital infrastructure for every municipality."""
    latitudes, longitudes = municipalities["latitude"].to_numpy(), municipalities["longitude"].to_numpy()
    backbone_km, _ = nearest_distance_km(latitudes, longitudes, railways[:, 0], railways[:, 1])
    ixp_km, ixp_name = _nearest(latitudes, longitudes, ixps)
    hub_km, hub_name = _nearest(latitudes, longitudes, ixps[ixps["networks"] >= MAJOR_HUB_NETWORKS])
    facility_km, facility_name = _nearest(latitudes, longitudes, facility_frame)
    landing_km, landing_name = _nearest(latitudes, longitudes, landings)
    within = haversine_km(
        latitudes[:, None], longitudes[:, None],
        facility_frame["latitude"].to_numpy()[None, :], facility_frame["longitude"].to_numpy()[None, :],
    ) <= CLUSTER_RADIUS_KM
    return pd.DataFrame(
        {
            "municipality_code": municipalities["municipality_code"],
            "nearest_backbone_km": backbone_km.round(2),
            "nearest_ixp_km": ixp_km,
            "nearest_ixp_name": ixp_name,
            "nearest_major_hub_km": hub_km,
            "nearest_major_hub_name": hub_name,
            "nearest_data_center_km": facility_km,
            "nearest_data_center_name": facility_name,
            "data_centers_50km": within.sum(axis=1).astype(int),
            "network_presences_50km": (within * facility_frame["networks"].to_numpy()[None, :]).sum(axis=1).astype(int),
            "nearest_cable_landing_km": landing_km,
            "nearest_cable_landing_name": landing_name,
        }
    )


def transform(
    coverage_path: Path = RAW_COVERAGE_PATH,
    peeringdb_dir: Path = RAW_PEERINGDB_DIR,
    submarine_dir: Path = RAW_SUBMARINE_DIR,
    railway_dir: Path = RAW_IGN_DIR,
    geography_path: Path = GEOGRAPHY_PATH,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Coverage per municipality and year, and access to the infrastructure."""
    if not geography_path.exists():
        raise FileNotFoundError(f"{geography_path} not found. Run the GISCO geography step first.")
    municipalities = (
        pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"]).dropna().reset_index(drop=True)
    )
    coverage_frame = coverage(pd.read_excel(coverage_path, sheet_name=COVERAGE_SHEET, dtype={COVERAGE_CODE_COLUMN: str}))
    facility_frame = facilities(_peeringdb("fac", peeringdb_dir))
    ixps = exchange_points(_peeringdb("ix", peeringdb_dir), _peeringdb("ixfac", peeringdb_dir), facility_frame)
    landings = international_landings(_landing_details(submarine_dir))
    railway_features = read_features(RAILWAY_NAME, railway_dir)
    railways = line_vertices(railway_features, VERTEX_SPACING_DEG)
    telecom = access(municipalities, railways, facility_frame, ixps, landings)
    validate(coverage_frame, telecom, len(railway_features), facility_frame, ixps, landings)
    return coverage_frame, telecom


def validate(coverage_frame: pd.DataFrame, telecom: pd.DataFrame, railway_sections: int,
             facility_frame: pd.DataFrame, ixps: pd.DataFrame, landings: pd.DataFrame) -> None:
    """Check the size of each source and known values."""
    errors = []
    latest_year = int(coverage_frame["year"].max())
    latest = coverage_frame[coverage_frame["year"] == latest_year].set_index("municipality_code")
    if len(latest) < MIN_MUNICIPALITIES:
        errors.append(f"coverage for only {len(latest)} municipalities in {latest_year}")
    if latest[COVERAGE_COLUMNS].isna().any().any():
        errors.append(f"coverage values missing in {latest_year}")
    values = coverage_frame[COVERAGE_COLUMNS].to_numpy(dtype=float)
    if ((values < 0) | (values > 100)).any():
        errors.append("coverage values outside 0-100 %")
    if railway_sections < MIN_RAILWAY_SECTIONS:
        errors.append(f"only {railway_sections} electrified railway sections")
    if len(facility_frame) < MIN_FACILITIES:
        errors.append(f"only {len(facility_frame)} data centers")
    if ixps["name"].nunique() < MIN_IXPS:
        errors.append(f"only {ixps['name'].nunique()} IXPs")
    if len(landings) < MIN_LANDINGS:
        errors.append(f"only {len(landings)} international cable landings")
    if telecom.isna().any().any():
        errors.append("missing distances")
    reference = telecom.set_index("municipality_code")
    if "28079" in reference.index:
        # Madrid hosts the largest IXPs and data centers and has a dense rail network.
        madrid = reference.loc["28079"]
        if madrid["nearest_major_hub_km"] > 25 or madrid["nearest_backbone_km"] > 5 or madrid["data_centers_50km"] < MIN_MADRID_DATA_CENTERS:
            errors.append("unexpected values for Madrid")
        if "28079" in latest.index and latest.loc["28079", "ftth_coverage_pct"] < 95:
            errors.append("FTTH coverage below 95 % in Madrid")
    if "08019" in reference.index and reference.loc["08019", "nearest_cable_landing_km"] > 25:
        # Barcelona and Sant Adrià host landings of Mediterranean cables.
        errors.append("no cable landing near Barcelona")
    if errors:
        raise ValueError("Telecom validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: coverage for %d municipalities (%d-%d), %d data centers, %d IXPs, "
        "%d international cable landings, %d railway sections; median FTTH coverage %.1f %%, "
        "median distance to an IXP %.0f km",
        len(latest), coverage_frame["year"].min(), latest_year, len(facility_frame), ixps["name"].nunique(),
        len(landings), railway_sections, latest["ftth_coverage_pct"].median(), telecom["nearest_ixp_km"].median(),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(coverage_frame: pd.DataFrame, telecom: pd.DataFrame) -> Path:
    """Save the broadband coverage and the telecommunications indicators in the processed zone.

    Returns the path of the telecommunications indicators.
    """
    write_parquet(coverage_frame, COVERAGE_OUTPUT_PATH)
    return write_parquet(telecom, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(*transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
