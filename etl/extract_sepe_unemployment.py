"""ETL for registered unemployment per municipality (SEPE).

Source: Servicio Público de Empleo Estatal (SEPE), open data "Paro registrado
por municipios": the people registered as unemployed at the end of each
month in every municipality, one CSV file per year. The files start with a
title line, are semicolon-separated and hide counts below five as "<5".

Per municipality and year: the mean of the monthly figures (12, except in a
file that misses a month, such as 2020, which stops in November). In about
2,400 small municipalities some or all months are hidden as "<5" (between one
and four people; a true zero is written as "0"). Those months count as 2.5,
the middle of the range, which can be off by at most 1.5 people;
``months_below_five`` records how many months of the year were estimated
this way, so the analysis can leave them out if needed.

The warehouse build turns this count into an unemployment rate: registered
unemployed people over the population aged 18 to 64. It is a registered
unemployment rate, lower than the survey-based (EPA) rate, but it is the only
one published for every municipality.

Output: ``data/processed/fact_unemployment.parquet`` (municipality, year).

Usage:
    python -m etl.extract_sepe_unemployment [--force]
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import pandas as pd
import requests

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.utils import ascii_text, download_file, get_logger, parse_spanish_number, write_parquet

BASE_URL = "https://sede.sepe.gob.es/es/portaltrabaja/resources/sede/datos_abiertos/datos/Paro_por_municipios_{year}_csv.csv"
FIRST_YEAR = 2016
MONTHS = 12
BELOW_FIVE = "<5"
# Value given to a month hidden as "<5": the middle of the range 1-4.
BELOW_FIVE_ESTIMATE = 2.5
COLUMNS = {"codigo mes": "month", "codigo municipio": "municipality_code", "total paro registrado": "unemployed"}

RAW_SEPE_DIR = RAW_DIR / "sepe"
OUTPUT_PATH = PROCESSED_DIR / "fact_unemployment.parquet"
MASTER_PATH = PROCESSED_DIR / "dim_municipality.parquet"

MIN_MUNICIPALITIES = 8_000
# Spain had between 2.3 and 4.0 million registered unemployed people a year
# on average since 2016.
NATIONAL_RANGE = (2_000_000, 4_500_000)

logger = get_logger("sepe_unemployment")


def years(reference_year: int = REFERENCE_YEAR) -> range:
    """Complete years available: from ``FIRST_YEAR`` to the year before the reference."""
    return range(FIRST_YEAR, reference_year)


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def extract(reference_year: int = REFERENCE_YEAR, force: bool = False) -> None:
    """Download the monthly registered unemployment of every complete year before ``reference_year``.

    If the server refuses a download, the error explains how to save the file by hand.
    """
    for year in years(reference_year):
        url, path = BASE_URL.format(year=year), RAW_SEPE_DIR / f"unemployment_{year}.csv"
        try:
            download_file(url, path, force=force)
        except (requests.RequestException, RuntimeError) as error:
            raise RuntimeError(
                f"Could not download {url} ({error}). Open it in a browser, save it as {path} "
                "and run the pipeline again: cached files are reused."
            ) from error


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def _key(name: str) -> str:
    text = ascii_text(name)
    return " ".join(text.lower().split())


def read_year(path: Path) -> pd.DataFrame:
    """Monthly unemployment per municipality from one yearly SEPE file."""
    content = path.read_bytes()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    lines = text.splitlines()
    header = next(index for index, line in enumerate(lines) if _key(line).startswith("codigo mes"))
    raw = pd.read_csv(io.StringIO("\n".join(lines[header:])), sep=";", dtype=str, keep_default_na=False)
    raw = raw.rename(columns={column: COLUMNS[_key(column)] for column in raw.columns if _key(column) in COLUMNS})
    missing = set(COLUMNS.values()) - set(raw.columns)
    if missing:
        raise ValueError(f"{path.name} has no columns for {sorted(missing)}")
    frame = pd.DataFrame(
        {
            "municipality_code": raw["municipality_code"].str.strip().str.zfill(5),
            "month": raw["month"].str.strip(),
            "unemployed": parse_spanish_number(raw["unemployed"]),
            "below_five": raw["unemployed"].str.strip() == BELOW_FIVE,
        }
    )
    return frame[frame["municipality_code"].str.fullmatch(r"\d{5}") & frame["month"].str.fullmatch(r"\d{6}")]


def yearly(monthly: pd.DataFrame, year: int) -> pd.DataFrame:
    """Yearly mean per municipality over every month the file publishes.

    A municipality needs a value, estimated or not, for each of those months.
    The 2020 file, for example, stops in November, so 2020 is the mean of
    11 months.
    """
    published = monthly["month"].nunique()
    if published < MONTHS:
        logger.warning("The SEPE file for %d has %d months; the yearly mean uses those", year, published)
    values = monthly["unemployed"].where(~monthly["below_five"], BELOW_FIVE_ESTIMATE)
    grouped = monthly.assign(value=values).groupby("municipality_code").agg(
        mean=("value", "mean"), months=("value", "count"), below_five=("below_five", "sum")
    )
    complete = grouped["months"] == published
    return pd.DataFrame(
        {
            "municipality_code": grouped.index,
            "year": year,
            "registered_unemployed": grouped["mean"].where(complete).round(1).to_numpy(),
            "months_below_five": grouped["below_five"].astype(int).to_numpy(),
        }
    )


def transform(
    raw_dir: Path = RAW_SEPE_DIR, reference_year: int = REFERENCE_YEAR, master_codes: set[str] | None = None
) -> pd.DataFrame:
    """Yearly registered unemployment of the municipalities of the master list, validated."""
    if master_codes is None:
        master_codes = set(pd.read_parquet(MASTER_PATH, columns=["municipality_code"])["municipality_code"])
    frames = []
    for year in years(reference_year):
        path = raw_dir / f"unemployment_{year}.csv"
        if path.exists():
            frames.append(yearly(read_year(path), year))
        else:
            logger.warning("No SEPE file for %d", year)
    result = pd.concat(frames, ignore_index=True)
    result = result[result["municipality_code"].isin(master_codes)].sort_values(["municipality_code", "year"], ignore_index=True)
    validate(result)
    return result


def validate(result: pd.DataFrame) -> None:
    """Raise ``ValueError`` unless the data is complete and plausible.

    The latest year must have a full year of data for ``MIN_MUNICIPALITIES`` municipalities, no
    municipality may have more than 12 months, and the national total must lie in ``NATIONAL_RANGE``.
    """
    errors = []
    latest_year = int(result["year"].max())
    latest = result[result["year"] == latest_year]
    complete = int(latest["registered_unemployed"].notna().sum())
    if complete < MIN_MUNICIPALITIES:
        errors.append(f"a full year of data for only {complete} municipalities in {latest_year}")
    if (result["months_below_five"] > MONTHS).any():
        errors.append("more than 12 months for a municipality and year")
    national = latest["registered_unemployed"].sum()
    low, high = NATIONAL_RANGE
    if not low <= national <= high:
        errors.append(f"{national:,.0f} registered unemployed in {latest_year}, outside {low:,}-{high:,}")
    if errors:
        raise ValueError("SEPE unemployment validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d-%d, %d municipalities with a full year in %d (%d with some months below five), "
        "%s registered unemployed on average",
        int(result["year"].min()), latest_year, complete, latest_year,
        int((latest["months_below_five"] > 0).sum()), f"{national:,.0f}",
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(result: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(result, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL for the complete years before ``year``."""
    extract(year, force=force)
    return load(transform(reference_year=year))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=REFERENCE_YEAR, help="reference year; complete years before it are used")
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(arguments.year, force=arguments.force)
