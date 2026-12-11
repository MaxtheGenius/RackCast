"""ETL for the wholesale electricity price in Spain, month by month.

Source: Red Eléctrica (REData API), widget
``mercados/componentes-precio-energia-cierre-desglose``: the components of
the final price of the energy bought on the wholesale market, per month,
in EUR/MWh. No key is needed. The API accepts monthly requests of up to
two years; this step asks for one year at a time.

The final price adds up the day-ahead and intraday markets, the adjustment
services that keep the system balanced, the capacity payments and, from
June 2022 to 2024, the adjustment that financed the gas price cap. It is the
energy part of what a large consumer such as a data center pays; network
access tolls, charges and taxes come on top of it (the simulator adds them).

Output:
    ``data/processed/fact_electricity_price.parquet`` (one row per month)

Usage:
    python -m etl.extract_ree_prices [--force]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd
import requests

from etl.config import PROCESSED_DIR, REFERENCE_YEAR
from etl.extract_ree_electricity import (
    FIRST_YEAR,
    LAST_YEAR,
    RAW_REE_DIR,
    SECONDS_BETWEEN_CALLS,
    fetch,
)
from etl.utils import get_logger, write_parquet

PRICE_WIDGET = "mercados/componentes-precio-energia-cierre-desglose"
RAW_PRICE_DIR = RAW_REE_DIR / PRICE_WIDGET.replace("/", "_")
OUTPUT_PATH = PROCESSED_DIR / "fact_electricity_price.parquet"

# Series title in the API answer -> output column.
SERIES = {
    "Mercado diario": "day_ahead_price_eur_mwh",
    "Mercado intradiario (subastas MIBEL y continuo)": "intraday_price_eur_mwh",
    "Servicios de ajuste": "adjustment_services_eur_mwh",
    "Pagos por capacidad": "capacity_payments_eur_mwh",
    "Mecanismo ajuste RD-L 10/2022": "gas_cap_adjustment_eur_mwh",
    "Precio total (€/MWh)": "final_price_eur_mwh",
    "Energía de cierre (MWh)": "closing_energy_mwh",
}
COMPONENTS = [
    "day_ahead_price_eur_mwh",
    "intraday_price_eur_mwh",
    "adjustment_services_eur_mwh",
    "capacity_payments_eur_mwh",
    "gas_cap_adjustment_eur_mwh",
]
# Series that only exist in some years: missing means zero. The gas price
# cap (Royal Decree-Law 10/2022) applied from June 2022 to 2024.
OPTIONAL_SERIES = ["gas_cap_adjustment_eur_mwh"]

# Validation. The published components do not cover everything in the final
# price (the interruptibility service until 2020, for example), so the rest
# is kept as "other components" and must stay small; monthly prices must
# stay in a plausible range.
OTHER_COMPONENTS_LIMIT_EUR = 5.0
PRICE_RANGE_EUR_MWH = (15.0, 400.0)
# The 2022 energy crisis must show: a yearly mean over this price.
CRISIS_YEAR, CRISIS_MIN_PRICE = 2022, 150.0

logger = get_logger("ree_prices")


def _raw_path(year: int, raw_dir: Path = RAW_PRICE_DIR) -> Path:
    return raw_dir / f"ES_{year}_{year}_month.json"


def extract(force: bool = False) -> None:
    """Download the monthly components of the final electricity price for every year not cached yet.

    One request per year; with ``force`` every year is downloaded again.
    """
    years = [year for year in range(FIRST_YEAR, LAST_YEAR + 1) if force or not _raw_path(year).exists()]
    if not years:
        logger.info("Using cached REE price files in %s", RAW_PRICE_DIR)
        return
    logger.info("Downloading the monthly electricity price for %d years", len(years))
    session = requests.Session()
    session.headers.update({"Accept": "application/json", "User-Agent": "Mozilla/5.0 (RackCast data pipeline)"})
    RAW_PRICE_DIR.mkdir(parents=True, exist_ok=True)
    for year in years:
        params = {"start_date": f"{year}-01-01T00:00", "end_date": f"{year}-12-31T23:59", "time_trunc": "month"}
        answer = fetch(session, PRICE_WIDGET, params)
        path = _raw_path(year)
        temporary = path.with_name(path.name + ".part")
        temporary.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
        time.sleep(SECONDS_BETWEEN_CALLS)


def parse_answer(answer: dict) -> pd.DataFrame:
    """Rows of (series, year, month, value) from one answer.

    The answer groups the series (markets, adjustment services, payments,
    total, energy); each group lists its series under ``content``.
    """
    rows = []
    for group in answer.get("included", []):
        for series in group["attributes"].get("content", []):
            title = series["attributes"]["title"]
            for point in series["attributes"].get("values", []):
                stamp = point["datetime"][:10]
                rows.append({"series": title, "year": int(stamp[:4]), "month": int(stamp[5:7]), "value": float(point["value"])})
    return pd.DataFrame(rows, columns=["series", "year", "month", "value"])


def transform(raw_dir: Path = RAW_PRICE_DIR, years: range | None = None) -> pd.DataFrame:
    """One row per month with each component of the final price, the remainder and the final price.

    Values are rounded to the cent; ``other_components_eur_mwh`` is what the published components
    do not explain.
    """
    years = years or range(FIRST_YEAR, LAST_YEAR + 1)
    frames = [parse_answer(json.loads(_raw_path(year, raw_dir).read_text(encoding="utf-8"))) for year in years]
    long = pd.concat(frames, ignore_index=True)
    long = long[long["series"].isin(SERIES)]
    wide = long.pivot_table(index=["year", "month"], columns="series", values="value", aggfunc="first").reset_index()
    wide = wide.rename(columns=SERIES)
    for column in OPTIONAL_SERIES:
        wide[column] = wide[column].fillna(0.0) if column in wide else 0.0
    missing = sorted(set(SERIES.values()) - set(wide.columns))
    if missing:
        raise ValueError(f"REE price answers lack the series {missing}")
    wide[["year", "month"]] = wide[["year", "month"]].astype("int64")
    # REE adds some subtotals in floating point (4.489999...): round to the cent.
    wide[[*COMPONENTS, "final_price_eur_mwh"]] = wide[[*COMPONENTS, "final_price_eur_mwh"]].round(2)
    wide["other_components_eur_mwh"] = (wide["final_price_eur_mwh"] - wide[COMPONENTS].sum(axis=1)).round(2)
    columns = ["year", "month", *COMPONENTS, "other_components_eur_mwh", "final_price_eur_mwh", "closing_energy_mwh"]
    return wide[columns].sort_values(["year", "month"], ignore_index=True)


def validate(frame: pd.DataFrame, years: range | None = None) -> None:
    """Raise ``ValueError`` unless every month is complete and plausible.

    The unexplained remainder must stay small, prices must lie in ``PRICE_RANGE_EUR_MWH``, and the
    price crisis of ``CRISIS_YEAR`` must show.
    """
    years = years or range(FIRST_YEAR, LAST_YEAR + 1)
    errors = []
    expected = 12 * len(years)
    if len(frame) != expected or frame[["final_price_eur_mwh", *COMPONENTS]].isna().any().any():
        errors.append(f"{len(frame)} complete months, {expected} expected")
    other = frame["other_components_eur_mwh"].abs()
    if (other > OTHER_COMPONENTS_LIMIT_EUR).any():
        errors.append(f"unexplained price components over {OTHER_COMPONENTS_LIMIT_EUR} EUR/MWh in {int((other > OTHER_COMPONENTS_LIMIT_EUR).sum())} months")
    low, high = PRICE_RANGE_EUR_MWH
    if not frame["final_price_eur_mwh"].between(low, high).all():
        errors.append(f"final prices outside {low}-{high} EUR/MWh")
    yearly = frame.groupby("year")["final_price_eur_mwh"].mean()
    if CRISIS_YEAR in yearly.index and yearly[CRISIS_YEAR] < CRISIS_MIN_PRICE:
        errors.append(f"{CRISIS_YEAR} mean price {yearly[CRISIS_YEAR]:.1f} EUR/MWh, expected over {CRISIS_MIN_PRICE}")
    if errors:
        raise ValueError("Electricity price validation failed: " + "; ".join(errors))
    last = int(frame["year"].max())
    logger.info(
        "Validation passed: %d months, %d-%d; mean final price %.1f EUR/MWh in %d (%.1f in %d)",
        len(frame),
        int(frame["year"].min()),
        last,
        yearly[last],
        last,
        yearly.get(CRISIS_YEAR, float("nan")),
        CRISIS_YEAR,
    )


def load(frame: pd.DataFrame) -> Path:
    """Save the table in the processed zone of the Data Lake and return the file's path."""
    return write_parquet(frame, OUTPUT_PATH)


def run(year: int = REFERENCE_YEAR, force: bool = False) -> Path:
    """Run the full ETL. ``year`` is accepted for a common interface."""
    extract(force=force)
    frame = transform()
    validate(frame)
    return load(frame)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    arguments = parser.parse_args()
    run(force=arguments.force)
