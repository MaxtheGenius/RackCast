"""ETL for public water supply per region from the INE.

Source: INE, "Estadística sobre el suministro y saneamiento del agua",
table 48779 ("Indicadores sobre el suministro de agua por comunidades y
ciudades autónomas"), in liters per inhabitant and day. The survey is annual
until 2014 and every two years since then. Ceuta and Melilla are published
together, so both cities receive the joint value.

The warehouse build turns these rates into an estimate of each
municipality's water use (rate x population), because no open source
publishes municipal water consumption for the whole of Spain.

Output: ``data/processed/fact_water_supply_region.parquet``.

Usage:
    python -m etl.extract_ine_water [--force]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, RAW_DIR, REFERENCE_YEAR
from etl.reference import REGIONS
from etl.utils import ascii_text, download_file, get_logger, write_parquet

SOURCE_URL = "https://www.ine.es/jaxi/files/tpx/es/csv_bdsc/48779.csv"
RAW_PATH = RAW_DIR / "ine" / "water_supply_48779.csv"
OUTPUT_PATH = PROCESSED_DIR / "fact_water_supply_region.parquet"

# Indicator labels in the INE file -> warehouse columns (liters/inhabitant/day,
# except the losses, which are a percentage).
INDICATORS = {
    "2. Volumen de agua suministrada a la red de abastecimiento público": "supplied_l_per_inhabitant_day",
    "2.1. Volumen total de agua registrada y distribuida": "distributed_l_per_inhabitant_day",
    "2.1.1. Volumen de agua registrada y distribuida a los Hogares": "households_l_per_inhabitant_day",
    "3. Porcentaje de pérdidas reales sobre el volumen de agua suministrada": "real_losses_pct",
}
JOINT_REGIONS = {"ceuta y melilla": ["18", "19"]}
FIRST_YEAR = 2010
# Plausible household consumption (liters per inhabitant and day).
HOUSEHOLD_RANGE = (60, 300)

logger = get_logger("ine_water")


def _key(name: str) -> str:
    """Comparable form of a region name: no accents, case or spacing differences."""
    plain = ascii_text(name).lower()
    return " ".join(plain.replace("-", " ").split())


REGION_CODES = {_key(official): code for code, (official, _display) in REGIONS.items()}


def extract(force: bool = False) -> Path:
    """Download the INE table (about 220 KB)."""
    return download_file(SOURCE_URL, RAW_PATH, force=force)


def transform(raw_path: Path = RAW_PATH) -> pd.DataFrame:
    """One row per region and survey year, with the supply indicators."""
    raw = pd.read_csv(raw_path, sep=";", dtype=str, encoding="utf-8")
    raw.columns = ["region", "indicator", "year", "value"]
    raw = raw[raw["indicator"].isin(INDICATORS) & (raw["region"] != "España")]
    raw["value"] = pd.to_numeric(raw["value"].str.replace(".", "", regex=False).str.replace(",", ".", regex=False), errors="coerce")
    raw["year"] = raw["year"].astype(int)
    raw = raw[raw["year"] >= FIRST_YEAR]

    rows = []
    unknown = set()
    for record in raw.itertuples(index=False):
        key = _key(record.region)
        codes = JOINT_REGIONS.get(key) or ([REGION_CODES[key]] if key in REGION_CODES else [])
        if not codes:
            unknown.add(record.region)
        for code in codes:
            rows.append((code, record.year, INDICATORS[record.indicator], record.value))
    if unknown:
        raise ValueError(f"Unknown regions in the INE water table: {sorted(unknown)}")

    supply = (
        pd.DataFrame(rows, columns=["region_code", "year", "indicator", "value"])
        .pivot_table(index=["region_code", "year"], columns="indicator", values="value")
        .reset_index()
    )
    supply.columns.name = None
    supply["year"] = supply["year"].astype("int64")
    columns = ["region_code", "year", *INDICATORS.values()]
    supply = supply.reindex(columns=columns).sort_values(["region_code", "year"], ignore_index=True)
    validate(supply)
    return supply


def validate(supply: pd.DataFrame) -> None:
    """Every region present each survey year, with plausible values."""
    errors = []
    if set(supply["region_code"]) != set(REGIONS):
        errors.append(f"regions missing: {sorted(set(REGIONS) - set(supply['region_code']))}")
    per_year = supply.groupby("year")["region_code"].nunique()
    if (per_year != len(REGIONS)).any():
        errors.append(f"incomplete years: {per_year[per_year != len(REGIONS)].to_dict()}")
    households = supply["households_l_per_inhabitant_day"]
    low, high = HOUSEHOLD_RANGE
    if households.isna().any() or not households.between(low, high).all():
        errors.append(f"household consumption missing or outside {low}-{high} liters per day")
    if supply.duplicated(["region_code", "year"]).any():
        errors.append("duplicated region-years")
    if errors:
        raise ValueError("INE water validation failed: " + "; ".join(errors))
    logger.info(
        "Validation passed: %d regions, survey years %s",
        supply["region_code"].nunique(),
        ", ".join(str(year) for year in sorted(supply["year"].unique())),
    )


def load(supply: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(supply, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    return load(transform(extract(force=force)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
