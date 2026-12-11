"""ETL for the socioeconomic profile: household income and companies (INE).

Sources:

    - INE, Household Income Distribution Atlas (ADRH), table 30824
      "Indicadores de renta media y mediana": net and gross income per person
      and per household, and the mean and median income per consumption
      unit, for every municipality, 2015 onwards. INE does not publish a
      municipal GDP; the gross income per person, which comes from tax and
      social security records, is the closest official measure of the
      municipal economy;
    - INE, Central Business Directory (DIRCE), table 4721 "Empresas por
      municipio y actividad principal": active companies on 1 January of
      each year, in total, in industry and in information and
      communications (CNAE section J), by the municipality of their head
      office, 2012 onwards. INE changed the definition of an active company
      in 2022, so the series has a break between 2021 and 2022. For about
      1,200 very small municipalities (median population under 60) INE
      hides the count ("."), to protect statistical confidentiality; they
      have no company figures.

The ADRH table also covers every census district and section (about 390 MB);
only the municipal rows are kept when it is downloaded.

Output: ``data/processed/fact_socioeconomic.parquet`` (municipality, year).
Companies per 1,000 inhabitants are derived in the warehouse build.

Usage:
    python -m etl.extract_ine_socioeconomic [--force]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.utils import download_filtered_lines, get_logger, parse_spanish_number, write_parquet

INCOME_URL = "https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/30824.csv"
COMPANIES_URL = "https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/4721.csv"

# Municipal rows of the ADRH tables: "01001 Alegría-Dulantzi;;;<indicator>;...",
# with empty district and section columns.
ADRH_MUNICIPAL_ROW = re.compile(r"^\d{5} [^;]*;;;")
INCOME_INDICATORS = {
    "Renta neta media por persona": "net_income_per_person_eur",
    "Renta bruta media por persona": "gross_income_per_person_eur",
    "Renta neta media por hogar": "net_income_per_household_eur",
    "Mediana de la renta por unidad de consumo": "median_income_per_unit_eur",
}
# DIRCE rows: "<national total>;<province>;<municipality>;<group>;<year>;<value>".
DIRCE_MUNICIPAL_ROW = re.compile(r"^[^;]*;[^;]*;\d{5} ")
COMPANY_GROUPS = {
    "Total": "companies",
    "Industria": "industry_companies",
    "J Información y comunicaciones": "ict_companies",
}

RAW_INCOME_PATH = RAW_DIR / "ine" / "adrh_income_30824_municipal.csv.gz"
RAW_COMPANIES_PATH = RAW_DIR / "ine" / "dirce_companies_4721_municipal.csv.gz"
OUTPUT_PATH = PROCESSED_DIR / "fact_socioeconomic.parquet"
MASTER_PATH = PROCESSED_DIR / "dim_municipality.parquet"

MIN_MUNICIPALITIES = 8_000
# INE hides the number of companies in about 1,200 very small municipalities.
MIN_COMPANY_MUNICIPALITIES = 6_500
# The ADRH national net income per person was 15,948 EUR in 2024; the
# municipal median is somewhat lower because small rural towns earn less.
MEDIAN_INCOME_RANGE = (9_000, 20_000)

logger = get_logger("ine_socioeconomic")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def _keep_company_row(line: str) -> bool:
    if not DIRCE_MUNICIPAL_ROW.match(line):
        return False
    return line.split(";")[3] in COMPANY_GROUPS


def extract(force: bool = False) -> None:
    """Download the municipal rows of the income and company tables."""
    download_filtered_lines(INCOME_URL, RAW_INCOME_PATH, lambda line: bool(ADRH_MUNICIPAL_ROW.match(line)), force=force)
    download_filtered_lines(COMPANIES_URL, RAW_COMPANIES_PATH, _keep_company_row, force=force)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def _long_table(path: Path, area_column: int, label_column: int, labels: dict[str, str]) -> pd.DataFrame:
    """Read an INE CSV into (municipality_code, year, column, value) rows."""
    raw = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
    raw.columns = range(raw.shape[1])
    raw = raw[raw[label_column].isin(labels)]
    return pd.DataFrame(
        {
            "municipality_code": raw[area_column].str[:5],
            "year": pd.to_numeric(raw[raw.columns[-2]], errors="coerce").astype("Int64"),
            "column": raw[label_column].map(labels),
            "value": parse_spanish_number(raw[raw.columns[-1]]),
        }
    )


def wide(long: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Pivot a long table (one row per municipality, year and indicator) to one column per indicator."""
    frame = long.pivot_table(index=["municipality_code", "year"], columns="column", values="value", aggfunc="first")
    frame = frame.reindex(columns=columns).reset_index()
    frame.columns.name = None
    return frame


def transform(
    income_path: Path = RAW_INCOME_PATH,
    companies_path: Path = RAW_COMPANIES_PATH,
    master_codes: set[str] | None = None,
) -> pd.DataFrame:
    """Income per person and household and active companies, per municipality and year.

    Merges the income atlas and the business directory, keeps the municipalities of the master
    list (dropping merged or dissolved ones) and the rows with at least one value, and validates
    the result.
    """
    income = wide(_long_table(income_path, 0, 3, INCOME_INDICATORS), list(INCOME_INDICATORS.values()))
    companies = wide(_long_table(companies_path, 2, 3, COMPANY_GROUPS), list(COMPANY_GROUPS.values()))
    for column in COMPANY_GROUPS.values():
        companies[column] = companies[column].round().astype("Int64")
    result = income.merge(companies, on=["municipality_code", "year"], how="outer")
    if master_codes is None:
        master_codes = set(pd.read_parquet(MASTER_PATH, columns=["municipality_code"])["municipality_code"])
    unknown = sorted(set(result["municipality_code"]) - master_codes)
    if unknown:
        logger.info("Dropping %d codes not in the master table (merged or dissolved municipalities)", len(unknown))
        result = result[result["municipality_code"].isin(master_codes)]
    result = result.dropna(subset=list(INCOME_INDICATORS.values()) + list(COMPANY_GROUPS.values()), how="all")
    result = result.sort_values(["municipality_code", "year"], ignore_index=True)
    validate(result)
    return result


def validate(result: pd.DataFrame) -> None:
    """Check coverage, consistency and the national level of income."""
    errors = []
    if result.duplicated(["municipality_code", "year"]).any():
        errors.append("duplicated municipality-years")
    income_year = int(result.loc[result["net_income_per_person_eur"].notna(), "year"].max())
    latest_income = result[result["year"] == income_year]
    company_year = int(result.loc[result["companies"].notna(), "year"].max())
    latest_companies = result[result["year"] == company_year]
    if latest_income["net_income_per_person_eur"].notna().sum() < MIN_MUNICIPALITIES:
        errors.append(f"income for only {latest_income['net_income_per_person_eur'].notna().sum()} municipalities")
    if latest_companies["companies"].notna().sum() < MIN_COMPANY_MUNICIPALITIES:
        errors.append(f"companies for only {latest_companies['companies'].notna().sum()} municipalities")
    low, high = MEDIAN_INCOME_RANGE
    median_income = latest_income["net_income_per_person_eur"].median()
    if not low <= median_income <= high:
        errors.append(f"median net income per person {median_income:.0f} EUR outside {low}-{high}")
    if (result["gross_income_per_person_eur"] < result["net_income_per_person_eur"]).any():
        errors.append("gross income below net income")
    if (result["ict_companies"] > result["companies"]).any() or (result["industry_companies"] > result["companies"]).any():
        errors.append("more companies in a sector than in total")
    madrid = latest_companies.set_index("municipality_code")
    if "28079" in madrid.index and not madrid.loc["28079", "companies"] > 100_000:
        errors.append("fewer than 100,000 companies in Madrid")
    if errors:
        raise ValueError("Socioeconomic validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: income for %d municipalities in %d (median net income per person %.0f EUR), "
        "companies for %d municipalities in %d (%d in total, %d in information and communications)",
        int(latest_income["net_income_per_person_eur"].notna().sum()), income_year, median_income,
        int(latest_companies["companies"].notna().sum()), company_year,
        int(latest_companies["companies"].sum()), int(latest_companies["ict_companies"].sum()),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(result: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(result, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
