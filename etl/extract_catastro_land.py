"""ETL for available land: urban plots, industrial use and land value.

Source: Dirección General del Catastro, municipal statistics of the urban
real estate cadastre ("Estadísticas catastrales, datos municipios"). Two
Excel files are published every year with the register on 31 December of
the previous year:

    - ``PARCELAS<year>.xls``: urban plots, built and vacant (solares), by
      size band, and their surface;
    - ``URBANA<year>.xls``: urban properties by use (residential,
      industrial, offices, ...) and the cadastral value of land and
      buildings.

The Basque Country and Navarre keep their own cadastres, so their
municipalities are not in these files and their land indicators stay
empty.

Per municipality: urban land area, vacant plots and their area (with the
plots of more than 1 ha, the size a large data center needs), industrial
properties and their share of all urban properties, and the mean cadastral
value of urban land per m². The cadastral value is set by the Catastro for
tax purposes, below the market price and revised in different years in
each municipality (``cadastral_valuation_year``); it is used because it
covers almost every municipality.

Output: ``data/processed/fact_land.parquet``.

Usage:
    python -m etl.extract_catastro_land [--year 2026] [--force]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.utils import download_file, get_logger, write_parquet

BASE_URL = "https://www.catastro.hacienda.gob.es/documentos/estadisticas/{table}{year}.xls"
TABLES = ("PARCELAS", "URBANA")
CODE_COLUMN = "COD_INE_MUNI"
# Signature of the binary Excel 97-2003 format. For a year that is not
# published yet, the Catastro answers with an HTML page instead.
XLS_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
# Provinces with their own cadastre: Álava, Navarre, Gipuzkoa and Bizkaia.
FORAL_PROVINCES = {"01", "31", "20", "48"}

RAW_CATASTRO_DIR = RAW_DIR / "catastro"
OUTPUT_PATH = PROCESSED_DIR / "fact_land.parquet"

MIN_MUNICIPALITIES = 7_500

logger = get_logger("catastro_land")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _is_xls(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(len(XLS_SIGNATURE)) == XLS_SIGNATURE


def extract(year: int = REFERENCE_YEAR, force: bool = False) -> int:
    """Download both tables for ``year``, or for the year before if not yet published.

    Returns the year of the files downloaded.
    """
    for candidate in (year, year - 1):
        paths = []
        for table in TABLES:
            path = RAW_CATASTRO_DIR / f"{table.lower()}_{candidate}.xls"
            download_file(BASE_URL.format(table=table, year=candidate), path, force=force)
            paths.append(path)
        if all(_is_xls(path) for path in paths):
            return candidate
        for path in paths:
            path.unlink(missing_ok=True)
        logger.info("The Catastro has not published the %d tables yet; trying %d", candidate, candidate - 1)
    raise RuntimeError(f"No Catastro municipal tables found for {year} or {year - 1}")


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def _read(path: Path) -> pd.DataFrame:
    # The Catastro's files have a size that is not a whole number of OLE2
    # sectors. xlrd reads them correctly but prints a warning for each file
    # to the console, so its messages are discarded.
    with open(os.devnull, "w", encoding="utf-8") as discard:
        frame = pd.read_excel(path, dtype={CODE_COLUMN: str}, engine="xlrd", engine_kwargs={"logfile": discard})
    frame[CODE_COLUMN] = frame[CODE_COLUMN].astype(str).str.strip().str.zfill(5)
    return frame[frame[CODE_COLUMN].str.fullmatch(r"\d{5}")]


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    numerator, denominator = numerator.astype(float), denominator.astype(float)
    return (numerator / denominator.where(denominator > 0)).replace([np.inf, -np.inf], np.nan)


def land(plots: pd.DataFrame, urban: pd.DataFrame, year: int) -> pd.DataFrame:
    """Land indicators per municipality from the two Catastro tables."""
    frame = plots.merge(urban, on=CODE_COLUMN, how="outer", suffixes=("", "_urban"))
    return pd.DataFrame(
        {
            "municipality_code": frame[CODE_COLUMN],
            "cadastre_year": year,
            "urban_land_km2": (frame["SUPERF_URB"] / 1e6).round(3),
            "urban_plots": frame["PARCELAS_URB"].astype("Int64"),
            "vacant_plots": frame["SOLAR_URB"].astype("Int64"),
            "vacant_land_ha": (frame["SUP_SOLAR"] / 1e4).round(2),
            "vacant_plots_1000_10000m2": frame["SOLAR10000"].astype("Int64"),
            "vacant_plots_over_1ha": frame["SOLARREST"].astype("Int64"),
            "industrial_properties": frame["UU_INDUSTRIAL"].astype("Int64"),
            "industrial_share_pct": (100 * _ratio(frame["UU_INDUSTRIAL"], frame["UURBANAS"])).round(2),
            "land_cadastral_value_eur_m2": _ratio(frame["V_SUELO"], frame["SUPERF_URB_urban"]).round(2),
            "cadastral_valuation_year": pd.to_numeric(frame["ULT_REVISION"], errors="coerce").astype("Int64"),
        }
    ).sort_values("municipality_code", ignore_index=True)


def transform(year: int, raw_dir: Path = RAW_CATASTRO_DIR, master: pd.DataFrame | None = None) -> pd.DataFrame:
    """Read both tables, build the indicators and keep the master's municipalities."""
    plots = _read(raw_dir / f"parcelas_{year}.xls")
    urban = _read(raw_dir / f"urbana_{year}.xls")
    result = land(plots, urban, year)
    if master is None:
        master = pd.read_parquet(PROCESSED_DIR / "dim_municipality.parquet", columns=["municipality_code"])
    unknown = sorted(set(result["municipality_code"]) - set(master["municipality_code"]))
    if unknown:
        logger.info("Dropping %d codes not in the master table: %s", len(unknown), ", ".join(unknown[:10]))
        result = result[~result["municipality_code"].isin(unknown)].reset_index(drop=True)
    validate(result, set(master["municipality_code"]))
    return result


def validate(result: pd.DataFrame, master_codes: set[str]) -> None:
    """Check coverage, consistency and known values."""
    errors = []
    if len(result) < MIN_MUNICIPALITIES:
        errors.append(f"only {len(result)} municipalities")
    if result["municipality_code"].duplicated().any():
        errors.append("duplicated municipality codes")
    missing = master_codes - set(result["municipality_code"])
    unexpected = sorted(code for code in missing if code[:2] not in FORAL_PROVINCES)
    if len(unexpected) > 20:
        errors.append(f"{len(unexpected)} municipalities outside the foral provinces are missing")
    if (result["vacant_plots"] > result["urban_plots"]).any():
        errors.append("more vacant plots than urban plots")
    numeric = result.drop(columns=["municipality_code"]).select_dtypes("number")
    if (numeric < 0).any().any():
        errors.append("negative values")
    reference = result.set_index("municipality_code")
    if "28079" in reference.index and reference.loc["28079", "industrial_properties"] < 5_000:
        errors.append("too few industrial properties in Madrid")
    if errors:
        raise ValueError("Catastro land validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d municipalities (%d without data in the foral provinces), %d vacant plots over 1 ha, "
        "median cadastral land value %.1f EUR/m²",
        len(result), len(missing) - len(unexpected), int(result["vacant_plots_over_1ha"].sum()),
        result["land_cadastral_value_eur_m2"].median(),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(result: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(result, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL for the latest tables published up to ``year``."""
    published = extract(year, force=force)
    return load(transform(published))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=REFERENCE_YEAR, help="year of the cadastre tables")
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(arguments.year, force=arguments.force)
