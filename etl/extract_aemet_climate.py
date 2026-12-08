"""ETL for municipal climate: temperature, humidity, extreme heat and wind.

Source: AEMET OpenData, the open data service of the Spanish State
Meteorological Agency. Two datasets are used:

    - the inventory of climatological stations (code, name, coordinates);
    - validated daily climatological values of every station, which the API
      serves in windows of at most 15 days.

AEMET measures the weather at about 900 stations, not in every municipality.
The ETL therefore works in three stages:

    1. Daily values are cleaned (decimal commas, out-of-range readings).
    2. They are summarised per station and year. A station-year needs at
       least ``MIN_VALID_DAYS`` valid days of a variable to be used for it.
    3. Each municipality receives, per year and variable, the
       inverse-distance-weighted average of its nearest stations
       (see ``etl.geo.inverse_distance_weighting``).

The API needs a free key, read from the ``AEMET_API_KEY`` environment
variable (see the installation guide). Downloads are cached in the raw zone,
so the key is only needed until every file has been downloaded, and an
interrupted download resumes where it stopped.

Output: ``data/processed/fact_climate.parquet``, one row per municipality and
year of the reference period.

Usage:
    python -m etl.extract_aemet_climate [--force]
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from etl.config import HTTP_RETRIES, HTTP_TIMEOUT_SECONDS, PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.geo import inverse_distance_weighting
from etl.utils import get_logger, write_parquet

API_BASE_URL = "https://opendata.aemet.es/opendata/api"
STATIONS_ENDPOINT = "/valores/climatologicos/inventarioestaciones/todasestaciones"
DAILY_ENDPOINT = (
    "/valores/climatologicos/diarios/datos/fechaini/{start}T00:00:00UTC"
    "/fechafin/{end}T23:59:59UTC/todasestaciones"
)
API_KEY_VARIABLE = "AEMET_API_KEY"
# AEMET serves its files in ISO-8859-15, not UTF-8.
SOURCE_ENCODING = "iso-8859-15"

# Reference period: the last ten complete years.
PERIOD_START = date(2016, 1, 1)
PERIOD_END = date(2025, 12, 31)
# The API refuses daily requests longer than 15 days.
CHUNK_DAYS = 15
# Pause between API calls, to stay within AEMET's per-minute limit.
MIN_SECONDS_BETWEEN_CALLS = 1.6
# Wait after AEMET answers that the per-minute limit was reached.
RATE_LIMIT_WAIT_SECONDS = 61

RAW_AEMET_DIR = RAW_DIR / "aemet"
STATIONS_RAW_PATH = RAW_AEMET_DIR / "stations.json"
DAILY_RAW_DIR = RAW_AEMET_DIR / "daily"
GEOGRAPHY_PATH = PROCESSED_DIR / "municipality_geography.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_climate.parquet"

# Daily fields used, renamed to the warehouse vocabulary.
DAILY_FIELDS = {
    "indicativo": "station_code",
    "fecha": "date",
    "tmed": "mean_temperature_c",
    "tmax": "max_temperature_c",
    "hrMedia": "relative_humidity_pct",
    "velmedia": "mean_wind_speed_ms",
}
# Physically plausible ranges; readings outside them are treated as errors.
PLAUSIBLE_RANGES = {
    "mean_temperature_c": (-30.0, 45.0),
    "max_temperature_c": (-25.0, 50.0),
    "relative_humidity_pct": (0.0, 100.0),
    "mean_wind_speed_ms": (0.0, 40.0),
}
# A day counts as extreme heat when the maximum temperature reaches 35 °C.
EXTREME_HEAT_THRESHOLD_C = 35.0
# A station-year needs this many valid days of a variable (about 82 %).
MIN_VALID_DAYS = 300
# Municipal values are interpolated from this many nearest stations.
NEIGHBOUR_STATIONS = 4
# Each year must have at least this many usable temperature stations.
MIN_STATIONS_PER_YEAR = 500
# Plausible ranges of the municipal annual values.
OUTPUT_RANGES = {
    "mean_temperature_c": (0.0, 28.0),
    "max_temperature_c": (15.0, 50.0),
    "relative_humidity_pct": (20.0, 100.0),
    "extreme_heat_days": (0, 200),
    "mean_wind_speed_ms": (0.0, 15.0),
}
OUTPUT_COLUMNS = ["municipality_code", "year", *OUTPUT_RANGES]

logger = get_logger("aemet_climate")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def daily_windows(start: date = PERIOD_START, end: date = PERIOD_END) -> list[tuple[date, date]]:
    """Split the reference period into consecutive windows of ``CHUNK_DAYS``."""
    windows = []
    window_start = start
    while window_start <= end:
        window_end = min(window_start + timedelta(days=CHUNK_DAYS - 1), end)
        windows.append((window_start, window_end))
        window_start = window_end + timedelta(days=1)
    return windows


def daily_raw_path(window_start: date, window_end: date) -> Path:
    """Raw-zone file of one daily window."""
    return DAILY_RAW_DIR / f"{window_start.isoformat()}_{window_end.isoformat()}.json.gz"


class AemetClient:
    """Minimal AEMET OpenData client with pacing and retries.

    Every AEMET request takes two steps: the endpoint answers with a small
    JSON whose ``datos`` field is a temporary URL, and that URL serves the
    data itself. The key is sent as a query parameter and never logged.
    """

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "Mozilla/5.0 (RackCast data pipeline)"
        self._last_call = 0.0

    def _get(self, url: str, params: dict | None = None) -> requests.Response:
        wait = MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()
        return self._session.get(url, params=params, timeout=HTTP_TIMEOUT_SECONDS)

    def fetch(self, endpoint: str) -> str:
        """Return the data of ``endpoint`` as text, or ``"[]"`` if there is none."""
        for attempt in range(1, HTTP_RETRIES + 3):
            try:
                response = self._get(API_BASE_URL + endpoint, params={"api_key": self._api_key})
                if response.status_code == 401:
                    raise RuntimeError(
                        f"AEMET rejected the API key in {API_KEY_VARIABLE}. "
                        "Check it, or request a new one (see the installation guide)."
                    )
                if response.status_code == 429:
                    raise _RateLimited
                response.raise_for_status()
                answer = response.json()
                status = answer.get("estado")
                if status == 429:
                    raise _RateLimited
                if status == 404:
                    return "[]"  # AEMET's answer when no data matches.
                if status != 200 or "datos" not in answer:
                    raise RuntimeError(f"AEMET answered {status}: {answer.get('descripcion')}")

                data = self._get(answer["datos"])
                if data.status_code == 429:
                    raise _RateLimited
                data.raise_for_status()
                return data.content.decode(SOURCE_ENCODING)
            except _RateLimited:
                logger.info("AEMET usage limit reached; waiting %d s", RATE_LIMIT_WAIT_SECONDS)
                time.sleep(RATE_LIMIT_WAIT_SECONDS)
            except (requests.RequestException, ValueError) as error:
                if attempt >= HTTP_RETRIES + 2:
                    raise RuntimeError(f"AEMET request failed: {endpoint}") from error
                logger.warning("AEMET request failed (%s); retrying", type(error).__name__)
                time.sleep(2**attempt)
        raise RuntimeError(f"AEMET usage limit still reached after several waits: {endpoint}")


class _RateLimited(Exception):
    """AEMET answered that its per-minute usage limit was reached."""


def _write_text(path: Path, text: str) -> None:
    """Write ``text`` atomically, gzip-compressed if the name ends in .gz."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    data = text.encode("utf-8")
    temporary.write_bytes(gzip.compress(data) if path.suffix == ".gz" else data)
    temporary.replace(path)


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    return (gzip.decompress(data) if path.suffix == ".gz" else data).decode("utf-8")


def extract(force: bool = False) -> None:
    """Download the station inventory and every daily window not yet cached.

    The first run makes about 250 requests and takes 10 to 20 minutes;
    later runs reuse the raw zone and need no key.
    """
    windows = daily_windows()
    missing = [window for window in windows if force or not daily_raw_path(*window).exists()]
    if not force and STATIONS_RAW_PATH.exists() and not missing:
        logger.info("Using cached AEMET files in %s (%d daily windows)", RAW_AEMET_DIR, len(windows))
        return

    api_key = os.environ.get(API_KEY_VARIABLE, "").strip()
    if not api_key:
        raise RuntimeError(
            f"The {API_KEY_VARIABLE} environment variable is not set. Request a free key at "
            "https://opendata.aemet.es/centrodedescargas/altaUsuario and follow the "
            "installation guide to set it."
        )
    client = AemetClient(api_key)

    if force or not STATIONS_RAW_PATH.exists():
        _write_text(STATIONS_RAW_PATH, client.fetch(STATIONS_ENDPOINT))
        logger.info("Saved the station inventory to %s", STATIONS_RAW_PATH)

    logger.info("Downloading %d of %d daily windows from AEMET", len(missing), len(windows))
    for position, (window_start, window_end) in enumerate(missing, start=1):
        endpoint = DAILY_ENDPOINT.format(start=window_start.isoformat(), end=window_end.isoformat())
        _write_text(daily_raw_path(window_start, window_end), client.fetch(endpoint))
        if position % 10 == 0 or position == len(missing):
            logger.info("Downloaded %d/%d daily windows (up to %s)", position, len(missing), window_end)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def _coordinate(value: str) -> float:
    """Convert an AEMET coordinate such as ``394924N`` or ``0032943W`` to degrees.

    The digits are degrees, minutes and seconds (DDMMSS or DDDMMSS) and the
    letter is the hemisphere; west and south are negative.
    """
    value = value.strip().upper()
    digits, hemisphere = value[:-1], value[-1]
    if hemisphere not in "NSEW" or not digits.isdigit() or len(digits) not in (6, 7):
        raise ValueError(f"Unexpected AEMET coordinate: {value!r}")
    degrees = int(digits[:-4]) + int(digits[-4:-2]) / 60 + int(digits[-2:]) / 3600
    return -degrees if hemisphere in "SW" else degrees


def read_stations(path: Path = STATIONS_RAW_PATH) -> pd.DataFrame:
    """Station code, name and decimal coordinates from the inventory."""
    stations = pd.DataFrame(json.loads(_read_text(path)))
    return pd.DataFrame(
        {
            "station_code": stations["indicativo"].astype(str).str.strip(),
            "station_name": stations["nombre"].astype(str).str.strip(),
            "latitude": stations["latitud"].map(_coordinate),
            "longitude": stations["longitud"].map(_coordinate),
        }
    ).drop_duplicates("station_code")


def _to_number(series: pd.Series) -> pd.Series:
    """Parse AEMET numbers, which use a decimal comma ("12,3")."""
    return pd.to_numeric(series.astype("string").str.replace(",", ".", regex=False), errors="coerce")


def _clean_window(records: list[dict]) -> pd.DataFrame:
    """Select, rename and parse the fields used from one daily window."""
    frame = pd.DataFrame(records)
    for field in DAILY_FIELDS:
        if field not in frame:
            frame[field] = pd.NA
    frame = frame[list(DAILY_FIELDS)].rename(columns=DAILY_FIELDS)
    frame["station_code"] = frame["station_code"].astype(str).str.strip()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    for column in PLAUSIBLE_RANGES:
        frame[column] = _to_number(frame[column]).astype(float)
    return frame.dropna(subset=["date"])


def read_daily(paths: list[Path]) -> pd.DataFrame:
    """Combine the daily windows into one clean table of station-days.

    Each window is parsed as soon as it is read, so the ten years (about
    three million station-days) fit comfortably in memory.
    """
    frames = []
    for path in paths:
        records = json.loads(_read_text(path))
        if records:
            frames.append(_clean_window(records))
    if not frames:
        raise ValueError("The AEMET daily files contain no data.")
    daily = pd.concat(frames, ignore_index=True)

    for column, (low, high) in PLAUSIBLE_RANGES.items():
        implausible = daily[column].notna() & ~daily[column].between(low, high)
        if implausible.any():
            logger.info("Discarding %d implausible %s readings", int(implausible.sum()), column)
            daily[column] = daily[column].mask(implausible)

    duplicates = daily.duplicated(["station_code", "date"])
    if duplicates.any():
        logger.info("Discarding %d duplicated station-days", int(duplicates.sum()))
        daily = daily[~duplicates]
    return daily.reset_index(drop=True)


def station_years(daily: pd.DataFrame) -> pd.DataFrame:
    """Summarise the daily values per station and year.

    A value is kept only if the station has at least ``MIN_VALID_DAYS``
    valid days of that variable in the year; otherwise it is left empty,
    because an incomplete year would bias the average (a station that
    misses the summer would look cold).
    """
    daily = daily.assign(
        year=daily["date"].dt.year,
        extreme_heat=(daily["max_temperature_c"] >= EXTREME_HEAT_THRESHOLD_C).astype(float).where(
            daily["max_temperature_c"].notna()
        ),
    )
    grouped = daily.groupby(["station_code", "year"])
    summary = grouped.agg(
        mean_temperature_c=("mean_temperature_c", "mean"),
        max_temperature_c=("max_temperature_c", "max"),
        relative_humidity_pct=("relative_humidity_pct", "mean"),
        extreme_heat_days=("extreme_heat", "sum"),
        mean_wind_speed_ms=("mean_wind_speed_ms", "mean"),
    )
    valid_days = grouped[list(PLAUSIBLE_RANGES)].count()
    for column, source in [
        ("mean_temperature_c", "mean_temperature_c"),
        ("max_temperature_c", "max_temperature_c"),
        ("relative_humidity_pct", "relative_humidity_pct"),
        ("extreme_heat_days", "max_temperature_c"),
        ("mean_wind_speed_ms", "mean_wind_speed_ms"),
    ]:
        summary[column] = summary[column].where(valid_days[source] >= MIN_VALID_DAYS)
    return summary.reset_index()


def interpolate(summary: pd.DataFrame, stations: pd.DataFrame, municipalities: pd.DataFrame) -> pd.DataFrame:
    """Estimate every variable for every municipality and year from the stations."""
    located = summary.merge(stations, on="station_code", how="inner")
    unknown = sorted(set(summary["station_code"]) - set(stations["station_code"]))
    if unknown:
        logger.info("Ignoring %d stations missing from the inventory", len(unknown))

    frames = []
    for year, group in located.groupby("year"):
        usable = int(group["mean_temperature_c"].notna().sum())
        if usable < MIN_STATIONS_PER_YEAR:
            raise ValueError(f"Only {usable} stations have complete temperature data for {year}.")
        result = pd.DataFrame({"municipality_code": municipalities["municipality_code"], "year": int(year)})
        for column in OUTPUT_RANGES:
            result[column] = inverse_distance_weighting(
                municipalities["latitude"].to_numpy(),
                municipalities["longitude"].to_numpy(),
                group["latitude"].to_numpy(),
                group["longitude"].to_numpy(),
                group[column].to_numpy(),
                neighbours=NEIGHBOUR_STATIONS,
            )
        frames.append(result)
    climate = pd.concat(frames, ignore_index=True)

    for column in ["mean_temperature_c", "max_temperature_c", "relative_humidity_pct"]:
        climate[column] = climate[column].round(1)
    climate["mean_wind_speed_ms"] = climate["mean_wind_speed_ms"].round(2)
    climate["extreme_heat_days"] = climate["extreme_heat_days"].round().astype("int64")
    climate["year"] = climate["year"].astype("int64")
    return climate[OUTPUT_COLUMNS]


def validate(
    climate: pd.DataFrame,
    years: range = range(PERIOD_START.year, PERIOD_END.year + 1),
    check_reference_municipalities: bool = True,
) -> None:
    """Check completeness, plausible ranges and known climate contrasts."""
    errors = []
    found_years = sorted(climate["year"].unique())
    if found_years != list(years):
        errors.append(f"expected years {years.start}-{years.stop - 1}, found {found_years}")
    if climate.duplicated(["municipality_code", "year"]).any():
        errors.append("duplicated (municipality_code, year) rows")
    if climate[list(OUTPUT_RANGES)].isna().any().any():
        errors.append("missing values after interpolation")
    for column, (low, high) in OUTPUT_RANGES.items():
        outside = climate[~climate[column].between(low, high)]
        if not outside.empty:
            errors.append(f"{len(outside)} values of {column} outside [{low}, {high}]")

    if check_reference_municipalities:
        normals = climate.groupby("municipality_code")[list(OUTPUT_RANGES)].mean()
        # Seville (41091) is far warmer than Soria (42173), and has many more
        # extreme heat days; Las Palmas de Gran Canaria (35016) has a mild
        # oceanic climate with no extreme heat in a normal year.
        if {"41091", "42173", "35016"} <= set(normals.index):
            if normals.loc["41091", "mean_temperature_c"] - normals.loc["42173", "mean_temperature_c"] < 5:
                errors.append("Seville should be at least 5 °C warmer than Soria")
            if normals.loc["41091", "extreme_heat_days"] < 30:
                errors.append("Seville should have at least 30 extreme heat days a year")
            if not 18 <= normals.loc["35016", "mean_temperature_c"] <= 24:
                errors.append("Las Palmas de Gran Canaria should average 18-24 °C")
        else:
            logger.warning("Reference municipalities missing; contrast checks skipped.")

    if errors:
        raise ValueError("AEMET climate validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d rows, %d municipalities, years %d-%d",
        len(climate),
        climate["municipality_code"].nunique(),
        found_years[0],
        found_years[-1],
    )


def transform(
    stations_path: Path = STATIONS_RAW_PATH,
    daily_paths: list[Path] | None = None,
    geography_path: Path = GEOGRAPHY_PATH,
    years: range = range(PERIOD_START.year, PERIOD_END.year + 1),
    check_reference_municipalities: bool = True,
) -> pd.DataFrame:
    """Turn the raw AEMET files into validated municipal climate per year."""
    if not geography_path.exists():
        raise FileNotFoundError(
            f"{geography_path} not found. Run the GISCO geography step first: "
            "municipal coordinates are needed to interpolate the station data."
        )
    if daily_paths is None:
        daily_paths = [daily_raw_path(*window) for window in daily_windows()]
    stations = read_stations(stations_path)
    daily = read_daily(daily_paths)
    summary = station_years(daily)
    logger.info(
        "Read %d station-days from %d stations; %d station-years",
        len(daily),
        daily["station_code"].nunique(),
        len(summary),
    )
    municipalities = pd.read_parquet(geography_path, columns=["municipality_code", "latitude", "longitude"])
    municipalities = municipalities.dropna().reset_index(drop=True)
    climate = interpolate(summary, stations, municipalities)
    validate(climate, years=years, check_reference_municipalities=check_reference_municipalities)
    return climate


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(climate: pd.DataFrame) -> Path:
    """Write the climate fact table to the processed zone."""
    return write_parquet(climate, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
