"""ETL for municipal population (INE, official Municipal Register figures).

Source: INE table 29005, "Cifras oficiales del padrón por municipio", the
official population of every municipality on 1 January of each year since
1996, by sex. The bulk CSV is semicolon-separated with the columns
Municipios ("44001 Ababuj"), Sexo (Total, Hombres, Mujeres), Periodo (year)
and Total (population with "." as thousands separator, empty if the
municipality did not exist that year).

Output: ``data/processed/fact_demographics.parquet`` with one row per
municipality and year: total population and its change over 10 years.

Usage:
    python -m etl.extract_ine_population [--force]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.utils import download_file, get_logger, write_parquet

SOURCE_URL = "https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/29005.csv"
RAW_PATH = RAW_DIR / "ine" / "population_29005.csv"
MASTER_PATH = PROCESSED_DIR / "dim_municipality.parquet"
OUTPUT_PATH = PROCESSED_DIR / "fact_demographics.parquet"

# Years over which the population change is measured.
CHANGE_WINDOW_YEARS = 10

# Spain's official population has stayed between 39 and 55 million since 1996.
NATIONAL_POPULATION_RANGE = (39_000_000, 55_000_000)

logger = get_logger("ine_population")


def extract(force: bool = False) -> Path:
    """Download the full population table (all municipalities and years)."""
    return download_file(SOURCE_URL, RAW_PATH, force=force)


def _parse_population(values: pd.Series) -> pd.Series:
    """Convert INE figures such as "3.486.621" to integers; empty values become missing."""
    cleaned = values.astype(str).str.strip().str.strip('"').str.replace(".", "", regex=False)
    cleaned = cleaned.where(cleaned.str.fullmatch(r"\d+"), None)
    return pd.to_numeric(cleaned).astype("Int64")


def transform(
    raw_path: Path,
    municipality_codes: set[str] | None = None,
    check_national_total: bool = True,
) -> pd.DataFrame:
    """Turn the INE CSV into one row per municipality and year.

    Steps:
        1. Keep the rows for both sexes combined ("Total").
        2. Split "44001 Ababuj" into the 5-digit code.
        3. Parse the population and drop years in which the municipality
           did not exist (empty values).
        4. Keep only municipalities in the master table, logging the rest
           (municipalities that have since merged or disappeared).
        5. Compute the population change over ``CHANGE_WINDOW_YEARS`` years.
        6. Validate the result (see ``validate``).

    ``check_national_total`` can be disabled for small test files.
    """
    raw = pd.read_csv(raw_path, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
    raw.columns = [column.strip() for column in raw.columns]

    totals = raw[raw["Sexo"].str.strip() == "Total"].copy()
    totals["municipality_code"] = totals["Municipios"].str.extract(r"^(\d{5})\s", expand=False)
    totals = totals.dropna(subset=["municipality_code"])

    frame = pd.DataFrame(
        {
            "municipality_code": totals["municipality_code"],
            "year": pd.to_numeric(totals["Periodo"].str.strip()).astype(int),
            "population": _parse_population(totals["Total"]),
        }
    ).dropna(subset=["population"])

    if municipality_codes is not None:
        unknown = sorted(set(frame["municipality_code"]) - municipality_codes)
        if unknown:
            logger.info(
                "Dropping %d municipality codes not in the master table "
                "(merged or dissolved municipalities): %s",
                len(unknown),
                ", ".join(unknown),
            )
        frame = frame[frame["municipality_code"].isin(municipality_codes)]

    frame = frame.sort_values(["municipality_code", "year"]).reset_index(drop=True)
    frame["population_change_pct"] = _population_change(frame)

    validate(frame, check_national_total=check_national_total)
    return frame


def _population_change(frame: pd.DataFrame) -> pd.Series:
    """Percentage change versus ``CHANGE_WINDOW_YEARS`` years earlier, when both years exist."""
    earlier = frame[["municipality_code", "year", "population"]].copy()
    earlier["year"] += CHANGE_WINDOW_YEARS
    merged = frame[["municipality_code", "year", "population"]].merge(
        earlier, on=["municipality_code", "year"], how="left", suffixes=("", "_earlier")
    )
    previous = merged["population_earlier"].astype("Float64")
    change = (merged["population"].astype("Float64") - previous) / previous * 100
    change = change.where(previous > 0)
    return change.round(2).to_numpy(dtype="float64", na_value=float("nan"))


def validate(frame: pd.DataFrame, check_national_total: bool = True) -> None:
    """Check the population table and raise if a rule fails.

    Rules:
        - One row per municipality and year.
        - No negative populations.
        - Every year's national total is within the historical range.
    """
    errors = []
    if frame.duplicated(["municipality_code", "year"]).any():
        errors.append("duplicate municipality and year rows")
    if (frame["population"] < 0).any():
        errors.append("negative population values")

    if check_national_total:
        totals = frame.groupby("year")["population"].sum()
        low, high = NATIONAL_POPULATION_RANGE
        outside = totals[(totals < low) | (totals > high)]
        if not outside.empty:
            errors.append(f"national totals out of range for years {list(outside.index)}")

    if errors:
        raise ValueError("Population table failed validation: " + "; ".join(errors))

    latest = frame["year"].max()
    logger.info(
        "Validation passed: %d rows, %d municipalities, years %d-%d, %s inhabitants in %d",
        len(frame),
        frame["municipality_code"].nunique(),
        frame["year"].min(),
        latest,
        f"{int(frame.loc[frame['year'] == latest, 'population'].sum()):,}",
        latest,
    )


def load(frame: pd.DataFrame) -> Path:
    """Write the population facts to the processed zone."""
    return write_parquet(frame, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface; all years are loaded."""
    codes = None
    if MASTER_PATH.exists():
        codes = set(pd.read_parquet(MASTER_PATH, columns=["municipality_code"])["municipality_code"])
    else:
        logger.warning("Master table not found; municipality codes are not filtered.")
    return load(transform(extract(force=force), municipality_codes=codes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
