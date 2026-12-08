"""ETL for electricity demand and generation from Red Eléctrica (REE).

Source: REData, the open data API of Red Eléctrica, Spain's transmission
system operator (https://www.ree.es/es/datos/apidatos). No key is needed.
Two series are used, both in MWh:

    - ``demanda/evolucion``: electricity demand;
    - ``generacion/evolucion-renovable-no-renovable``: generation split into
      renewable and non-renewable sources, as REE classifies them.

They are downloaded per autonomous community and year, and for the whole of
Spain per month (the history used later to forecast demand). The API limits
the length of each request, so the period is split into short windows.

Outputs:
    - ``data/processed/fact_electricity_region.parquet``: demand, generation,
      renewable share and generation/demand ratio per region and year.
    - ``data/processed/fact_electricity_monthly.parquet``: national demand
      and generation per month (``scope_code`` "ES").

Usage:
    python -m etl.extract_ree_electricity [--force]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd
import requests

from etl.config import HTTP_RETRIES, HTTP_TIMEOUT_SECONDS, PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.reference import REGIONS
from etl.utils import get_logger, write_parquet

API_URL = "https://apidatos.ree.es/es/datos/{widget}"
DEMAND_WIDGET = "demanda/evolucion"
GENERATION_WIDGET = "generacion/evolucion-renovable-no-renovable"
# Series titles in the API answers.
DEMAND_SERIES = "Demanda"
RENEWABLE_SERIES = "Renovable"
NON_RENEWABLE_SERIES = "No renovable"

FIRST_YEAR = 2015
LAST_YEAR = 2025
# The API refuses annual requests longer than a few years and monthly
# requests longer than one year.
ANNUAL_WINDOW_YEARS = 3
NATIONAL_SCOPE = "ES"
SECONDS_BETWEEN_CALLS = 0.5

# INE region code -> REE electricity-system filter (geo_limit, geo_id).
# The peninsular regions are "ccaa"; the islands, Ceuta and Melilla are
# separate electricity systems with their own filter.
REE_REGIONS: dict[str, tuple[str, int]] = {
    "01": ("ccaa", 4),  # Andalucía
    "02": ("ccaa", 5),  # Aragón
    "03": ("ccaa", 11),  # Principado de Asturias
    "04": ("baleares", 8743),  # Illes Balears
    "05": ("canarias", 8742),  # Canarias
    "06": ("ccaa", 6),  # Cantabria
    "07": ("ccaa", 8),  # Castilla y León
    "08": ("ccaa", 7),  # Castilla-La Mancha
    "09": ("ccaa", 9),  # Cataluña
    "10": ("ccaa", 15),  # Comunitat Valenciana
    "11": ("ccaa", 16),  # Extremadura
    "12": ("ccaa", 17),  # Galicia
    "13": ("ccaa", 13),  # Comunidad de Madrid
    "14": ("ccaa", 21),  # Región de Murcia
    "15": ("ccaa", 14),  # Comunidad Foral de Navarra
    "16": ("ccaa", 10),  # País Vasco
    "17": ("ccaa", 20),  # La Rioja
    "18": ("ceuta", 8744),  # Ceuta
    "19": ("melilla", 8745),  # Melilla
}

RAW_REE_DIR = RAW_DIR / "ree"
REGION_OUTPUT_PATH = PROCESSED_DIR / "fact_electricity_region.parquet"
MONTHLY_OUTPUT_PATH = PROCESSED_DIR / "fact_electricity_monthly.parquet"

# The regional values must add up to the national total within this margin.
NATIONAL_TOLERANCE = 0.02
# Plausible national demand in a year (TWh), as a sanity check.
NATIONAL_DEMAND_RANGE_MWH = (220e6, 300e6)

logger = get_logger("ree_electricity")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def annual_windows(first: int = FIRST_YEAR, last: int = LAST_YEAR) -> list[tuple[int, int]]:
    """Split the period into windows of at most ``ANNUAL_WINDOW_YEARS``."""
    return [(start, min(start + ANNUAL_WINDOW_YEARS - 1, last)) for start in range(first, last + 1, ANNUAL_WINDOW_YEARS)]


def _raw_path(widget: str, scope: str, start: int, end: int, time_trunc: str) -> Path:
    name = f"{scope}_{start}_{end}_{time_trunc}.json"
    return RAW_REE_DIR / widget.replace("/", "_") / name


def _requests() -> list[dict]:
    """Every API request of the ETL, with its raw-zone file."""
    planned = []
    for widget in (DEMAND_WIDGET, GENERATION_WIDGET):
        for region_code, (geo_limit, geo_id) in REE_REGIONS.items():
            for start, end in annual_windows():
                planned.append(
                    {
                        "widget": widget,
                        "params": {
                            "start_date": f"{start}-01-01T00:00",
                            "end_date": f"{end}-12-31T23:59",
                            "time_trunc": "year",
                            "geo_trunc": "electric_system",
                            "geo_limit": geo_limit,
                            "geo_ids": geo_id,
                        },
                        "path": _raw_path(widget, region_code, start, end, "year"),
                    }
                )
        for year in range(FIRST_YEAR, LAST_YEAR + 1):
            planned.append(
                {
                    "widget": widget,
                    "params": {
                        "start_date": f"{year}-01-01T00:00",
                        "end_date": f"{year}-12-31T23:59",
                        "time_trunc": "month",
                    },
                    "path": _raw_path(widget, NATIONAL_SCOPE, year, year, "month"),
                }
            )
    return planned


def _fetch(session: requests.Session, widget: str, params: dict) -> dict:
    """Call the API, retrying on network errors and temporary refusals."""
    url = API_URL.format(widget=widget)
    for attempt in range(1, HTTP_RETRIES + 3):
        try:
            response = session.get(url, params=params, timeout=HTTP_TIMEOUT_SECONDS)
            answer = response.json()
            if response.ok and "included" in answer:
                return answer
            # REE answers "not available at this moment" when it is busy.
            reason = json.dumps(answer.get("errors", answer))[:200]
            raise RuntimeError(f"REE answered {response.status_code}: {reason}")
        except (requests.RequestException, ValueError, RuntimeError) as error:
            if attempt >= HTTP_RETRIES + 2:
                raise RuntimeError(f"REE request failed: {widget} {params}") from error
            logger.warning("REE request failed (%s); retrying", error)
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def extract(force: bool = False) -> None:
    """Download every request not yet in the raw zone (about 180 calls).

    The first run takes a few minutes; an interrupted run resumes where it
    stopped, and later runs reuse the cached answers.
    """
    planned = _requests()
    missing = [item for item in planned if force or not item["path"].exists()]
    if not missing:
        logger.info("Using cached REE files in %s (%d requests)", RAW_REE_DIR, len(planned))
        return

    logger.info("Downloading %d of %d REE requests", len(missing), len(planned))
    session = requests.Session()
    session.headers.update({"Accept": "application/json", "User-Agent": "Mozilla/5.0 (RackCast data pipeline)"})
    for position, item in enumerate(missing, start=1):
        answer = _fetch(session, item["widget"], item["params"])
        item["path"].parent.mkdir(parents=True, exist_ok=True)
        temporary = item["path"].with_name(item["path"].name + ".part")
        temporary.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        temporary.replace(item["path"])
        if position % 20 == 0 or position == len(missing):
            logger.info("Downloaded %d/%d REE requests", position, len(missing))
        time.sleep(SECONDS_BETWEEN_CALLS)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def parse_series(answer: dict) -> pd.DataFrame:
    """Turn one API answer into rows of (series, year, month, value_mwh)."""
    rows = []
    for series in answer.get("included", []):
        title = series["attributes"]["title"]
        for point in series["attributes"].get("values", []):
            # Timestamps are local time ("2025-01-01T00:00:00.000+01:00"):
            # the date part is the period, whatever the offset.
            stamp = point["datetime"][:10]
            rows.append(
                {
                    "series": title,
                    "year": int(stamp[:4]),
                    "month": int(stamp[5:7]),
                    "value_mwh": float(point["value"]),
                }
            )
    return pd.DataFrame(rows, columns=["series", "year", "month", "value_mwh"])


def _read(path: Path) -> pd.DataFrame:
    return parse_series(json.loads(path.read_text(encoding="utf-8")))


def _pivot(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """One column per series, checking that each expected series is present."""
    table = frame.pivot_table(index=keys, columns="series", values="value_mwh", aggfunc="sum")
    expected = [DEMAND_SERIES, RENEWABLE_SERIES, NON_RENEWABLE_SERIES]
    missing = [series for series in expected if series not in table.columns]
    if missing:
        raise ValueError(f"REE answers lack the series {missing}")
    # REE leaves out a generation series that is zero in a period (a small
    # system with no renewable plants, for example); demand is never zero.
    generation = [RENEWABLE_SERIES, NON_RENEWABLE_SERIES]
    absent = table[generation].isna()
    if absent.any().any():
        logger.info("Treating %d absent generation values as zero", int(absent.sum().sum()))
        table[generation] = table[generation].fillna(0.0)
    table = table[expected].rename(
        columns={
            DEMAND_SERIES: "demand_mwh",
            RENEWABLE_SERIES: "renewable_generation_mwh",
            NON_RENEWABLE_SERIES: "non_renewable_generation_mwh",
        }
    )
    return table.reset_index()


def transform_regions(raw_dir: Path = RAW_REE_DIR) -> pd.DataFrame:
    """Annual demand and generation per region, with derived indicators.

    ``renewable_share_pct`` is the renewable share of the electricity
    generated in the region. ``generation_demand_ratio`` compares what the
    region generates with what it consumes: above 1 it exports electricity,
    below 1 it depends on imports from other regions.
    """
    frames = []
    for widget in (DEMAND_WIDGET, GENERATION_WIDGET):
        for region_code in REE_REGIONS:
            for start, end in annual_windows():
                path = raw_dir / widget.replace("/", "_") / f"{region_code}_{start}_{end}_year.json"
                frames.append(_read(path).assign(region_code=region_code))
    regions = _pivot(pd.concat(frames, ignore_index=True), ["region_code", "year"])

    regions["generation_mwh"] = regions["renewable_generation_mwh"] + regions["non_renewable_generation_mwh"]
    regions["renewable_share_pct"] = (100 * regions["renewable_generation_mwh"] / regions["generation_mwh"]).round(2)
    regions["generation_demand_ratio"] = (regions["generation_mwh"] / regions["demand_mwh"]).round(3)
    for column in ["demand_mwh", "generation_mwh", "renewable_generation_mwh"]:
        regions[column] = regions[column].round(1)
    regions["year"] = regions["year"].astype("int64")
    return regions[
        [
            "region_code",
            "year",
            "demand_mwh",
            "generation_mwh",
            "renewable_generation_mwh",
            "renewable_share_pct",
            "generation_demand_ratio",
        ]
    ].sort_values(["region_code", "year"], ignore_index=True)


def transform_national_monthly(raw_dir: Path = RAW_REE_DIR) -> pd.DataFrame:
    """National demand and generation per month."""
    frames = []
    for widget in (DEMAND_WIDGET, GENERATION_WIDGET):
        for year in range(FIRST_YEAR, LAST_YEAR + 1):
            path = raw_dir / widget.replace("/", "_") / f"{NATIONAL_SCOPE}_{year}_{year}_month.json"
            frames.append(_read(path))
    monthly = _pivot(pd.concat(frames, ignore_index=True), ["year", "month"])
    monthly.insert(0, "scope_code", NATIONAL_SCOPE)
    for column in ["demand_mwh", "renewable_generation_mwh", "non_renewable_generation_mwh"]:
        monthly[column] = monthly[column].round(1)
    monthly[["year", "month"]] = monthly[["year", "month"]].astype("int64")
    return monthly.sort_values(["year", "month"], ignore_index=True)


def validate(regions: pd.DataFrame, monthly: pd.DataFrame) -> None:
    """Check completeness, consistency between sources and plausible values."""
    errors = []
    years = list(range(FIRST_YEAR, LAST_YEAR + 1))

    expected_rows = len(REE_REGIONS) * len(years)
    if len(regions) != expected_rows or set(regions["region_code"]) != set(REGIONS):
        errors.append(f"expected {expected_rows} region-years for every region, found {len(regions)}")
    if len(monthly) != 12 * len(years):
        errors.append(f"expected {12 * len(years)} national months, found {len(monthly)}")
    for frame, name in [(regions, "regional"), (monthly, "monthly")]:
        if frame.isna().any().any():
            errors.append(f"missing values in the {name} table")
    if (regions[["demand_mwh", "generation_mwh"]] <= 0).any().any():
        errors.append("non-positive regional demand or generation")
    if not regions["renewable_share_pct"].between(0, 100).all():
        errors.append("renewable share outside 0-100 %")

    # The regions must add up to the national figures of the monthly series.
    national = monthly.groupby("year")[["demand_mwh"]].sum()
    regional = regions.groupby("year")[["demand_mwh"]].sum()
    gap = (regional["demand_mwh"] / national["demand_mwh"] - 1).abs()
    if (gap > NATIONAL_TOLERANCE).any():
        errors.append(f"regional demand differs from the national total by up to {gap.max():.1%}")
    low, high = NATIONAL_DEMAND_RANGE_MWH
    if not national["demand_mwh"].between(low, high).all():
        errors.append("national annual demand outside the plausible range")

    if errors:
        raise ValueError("REE electricity validation failed: " + "; ".join(errors))
    latest = regions[regions["year"] == LAST_YEAR]
    logger.info(
        "Validation passed: %d regions, years %d-%d; %d national demand %.1f TWh, renewable share %.1f %%",
        regions["region_code"].nunique(),
        FIRST_YEAR,
        LAST_YEAR,
        LAST_YEAR,
        national.loc[LAST_YEAR, "demand_mwh"] / 1e6,
        100 * latest["renewable_generation_mwh"].sum() / latest["generation_mwh"].sum(),
    )


def transform(raw_dir: Path = RAW_REE_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build and validate the regional and the national monthly tables."""
    regions = transform_regions(raw_dir)
    monthly = transform_national_monthly(raw_dir)
    validate(regions, monthly)
    return regions, monthly


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(regions: pd.DataFrame, monthly: pd.DataFrame) -> tuple[Path, Path]:
    """Write both tables to the processed zone."""
    return write_parquet(regions, REGION_OUTPUT_PATH), write_parquet(monthly, MONTHLY_OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> tuple[Path, Path]:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(*transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
