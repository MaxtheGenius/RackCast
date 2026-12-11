"""ETL for the structure of the population: age, households and education (INE).

Sources:

    - INE, Household Income Distribution Atlas (ADRH), table 30832
      "Indicadores demográficos": mean age, shares of residents under 18 and
      aged 65 or over, mean household size and share of single-person
      households, for every municipality, 2015 onwards. Like the income
      table, it also covers every census district and section (about
      450 MB), so only the municipal rows are kept when it is downloaded;
    - INE, Population and Housing Census 2021, table 55249: residents by
      highest level of education completed, for every municipality.

Outputs:
    - ``data/processed/fact_population_structure.parquet`` (municipality, year);
    - ``data/processed/fact_education.parquet`` (one row per municipality).

The warehouse build copies the share of residents aged 65 or over and the
share with higher education into ``fact_demographics``.

Usage:
    python -m etl.extract_ine_population_structure [--force]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.extract_ine_socioeconomic import ADRH_MUNICIPAL_ROW, wide
from etl.utils import download_file, download_filtered_lines, get_logger, parse_spanish_number, write_parquet

STRUCTURE_URL = "https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/30832.csv"
EDUCATION_URL = "https://www.ine.es/jaxi/files/tpx/es/csv_bdsc/55249.csv"
CENSUS_YEAR = 2021

STRUCTURE_INDICATORS = {
    "Edad media de la población": "mean_age",
    "Porcentaje de población menor de 18 años": "under_18_pct",
    "Porcentaje de población de 65 y más años": "aged_65_plus_pct",
    "Tamaño medio del hogar": "household_size",
    "Porcentaje de hogares unipersonales": "single_person_households_pct",
}
EDUCATION_LEVELS = {
    "Educación primaria e inferior": "primary_or_less_pct",
    "Primera etapa de Educación Secundaria y similar": "lower_secondary_pct",
    "Segunda etapa de Educación Secundaria y Educación Postsecundaria no Superior": "upper_secondary_pct",
    "Educación Superior": "higher_education_pct",
}
EDUCATION_TOTAL = "TOTAL"
EDUCATION_NOT_APPLICABLE = "No aplicable (menor de 15 años)"
EDUCATION_MUNICIPALITY = re.compile(r"^\d{5} ")

RAW_STRUCTURE_PATH = RAW_DIR / "ine" / "adrh_demographics_30832_municipal.csv.gz"
RAW_EDUCATION_PATH = RAW_DIR / "ine" / "census_2021_education_55249.csv"
STRUCTURE_OUTPUT_PATH = PROCESSED_DIR / "fact_population_structure.parquet"
EDUCATION_OUTPUT_PATH = PROCESSED_DIR / "fact_education.parquet"
MASTER_PATH = PROCESSED_DIR / "dim_municipality.parquet"

MIN_MUNICIPALITIES = 8_000

logger = get_logger("ine_population_structure")


# --------------------------------------------------------------------------
# Extract
# --------------------------------------------------------------------------


def extract(force: bool = False) -> None:
    """Download the municipal rows of the INE household income atlas (population structure) and the
    2021 census table of education levels, unless cached.
    """
    download_filtered_lines(STRUCTURE_URL, RAW_STRUCTURE_PATH, lambda line: bool(ADRH_MUNICIPAL_ROW.match(line)), force=force)
    download_file(EDUCATION_URL, RAW_EDUCATION_PATH, force=force)


# --------------------------------------------------------------------------
# Transform
# --------------------------------------------------------------------------


def structure(path: Path) -> pd.DataFrame:
    """Age and household indicators per municipality and year."""
    raw = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
    raw.columns = range(raw.shape[1])
    raw = raw[raw[3].isin(STRUCTURE_INDICATORS)]
    long = pd.DataFrame(
        {
            "municipality_code": raw[0].str[:5],
            "year": pd.to_numeric(raw[4], errors="coerce").astype("Int64"),
            "column": raw[3].map(STRUCTURE_INDICATORS),
            "value": parse_spanish_number(raw[5]),
        }
    )
    return wide(long, list(STRUCTURE_INDICATORS.values()))


def education(path: Path) -> pd.DataFrame:
    """Shares of residents aged 15 or over by highest level of education, in %.

    Only the totals for both sexes and all nationalities are used.
    """
    raw = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False, encoding="utf-8")
    raw.columns = ["nationality", "national", "municipality", "sex", "level", "unit", "value"]
    raw = raw[(raw["nationality"] == "TOTAL") & (raw["sex"] == "Ambos sexos") & raw["municipality"].str.match(EDUCATION_MUNICIPALITY)]
    counts = raw.assign(code=raw["municipality"].str[:5], value=parse_spanish_number(raw["value"])).pivot_table(
        index="code", columns="level", values="value", aggfunc="first"
    )
    aged_15_plus = counts[EDUCATION_TOTAL] - counts[EDUCATION_NOT_APPLICABLE]
    result = pd.DataFrame({"municipality_code": counts.index, "census_year": CENSUS_YEAR})
    for level, column in EDUCATION_LEVELS.items():
        share = 100 * counts[level] / aged_15_plus.where(aged_15_plus > 0)
        result[column] = share.round(2).to_numpy()
    return result.reset_index(drop=True)


def transform(
    structure_path: Path = RAW_STRUCTURE_PATH,
    education_path: Path = RAW_EDUCATION_PATH,
    master_codes: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Yearly population structure and 2021 education levels of the municipalities of the master list.

    Rows without any indicator are dropped and both tables are validated.
    """
    if master_codes is None:
        master_codes = set(pd.read_parquet(MASTER_PATH, columns=["municipality_code"])["municipality_code"])
    population = structure(structure_path)
    population = population[population["municipality_code"].isin(master_codes)]
    population = population.dropna(subset=list(STRUCTURE_INDICATORS.values()), how="all")
    population = population.sort_values(["municipality_code", "year"], ignore_index=True)
    schooling = education(education_path)
    schooling = schooling[schooling["municipality_code"].isin(master_codes)].sort_values("municipality_code", ignore_index=True)
    validate(population, schooling)
    return population, schooling


def validate(population: pd.DataFrame, schooling: pd.DataFrame) -> None:
    """Check coverage, ranges and known values."""
    errors = []
    latest_year = int(population["year"].max())
    latest = population[population["year"] == latest_year].set_index("municipality_code")
    if latest["aged_65_plus_pct"].notna().sum() < MIN_MUNICIPALITIES:
        errors.append(f"age structure for only {latest['aged_65_plus_pct'].notna().sum()} municipalities in {latest_year}")
    if len(schooling) < MIN_MUNICIPALITIES:
        errors.append(f"education for only {len(schooling)} municipalities")
    shares = ["under_18_pct", "aged_65_plus_pct", "single_person_households_pct"]
    if not population[shares].stack().dropna().between(0, 100).all():
        errors.append("age or household shares outside 0-100 %")
    if (population["under_18_pct"] + population["aged_65_plus_pct"] > 100).any():
        errors.append("under-18 and 65-plus shares add up to more than 100 %")
    level_total = schooling[list(EDUCATION_LEVELS.values())].sum(axis=1)
    if not level_total.dropna().between(99, 101).all():
        errors.append("education shares do not add up to 100 %")
    if "28079" in latest.index and not 40 <= latest.loc["28079", "mean_age"] <= 48:
        errors.append("unexpected mean age in Madrid")
    if errors:
        raise ValueError("Population structure validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: age structure for %d municipalities, %d-%d (median share aged 65 or over %.1f %% in %d); "
        "education for %d municipalities (median share with higher education %.1f %%)",
        int(latest["aged_65_plus_pct"].notna().sum()), int(population["year"].min()), latest_year,
        latest["aged_65_plus_pct"].median(), latest_year, len(schooling), schooling["higher_education_pct"].median(),
    )


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load(population: pd.DataFrame, schooling: pd.DataFrame) -> Path:
    """Save the education and the population structure tables in the processed zone.

    Returns the path of the population structure table.
    """
    write_parquet(schooling, EDUCATION_OUTPUT_PATH)
    return write_parquet(population, STRUCTURE_OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    return load(*transform())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
