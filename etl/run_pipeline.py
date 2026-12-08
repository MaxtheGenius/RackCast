"""Run the complete RackCast data pipeline: every ETL step, then the warehouse build.

New ETL scripts are added to ``STEPS`` in the order they must run. Each step
exposes a ``run(year, force)`` function.

Usage:
    python -m etl.run_pipeline [--year 2026] [--force]
"""

from __future__ import annotations

import argparse

from etl import (
    extract_aemet_climate,
    extract_gisco_geography,
    extract_grid_substations,
    extract_ine_municipalities,
    extract_ine_population,
    extract_ine_water,
    extract_miteco_reservoirs,
    extract_miteco_water_status,
    extract_ree_electricity,
)
from etl.config import REFERENCE_YEAR
from etl.utils import get_logger
from warehouse import build_warehouse

# The master municipality table must run first: every other step joins to it.
STEPS = [
    ("INE municipalities", extract_ine_municipalities.run),
    ("INE population", extract_ine_population.run),
    ("GISCO geography", extract_gisco_geography.run),
    # Climate interpolates station data, so it needs the municipal coordinates.
    ("AEMET climate", extract_aemet_climate.run),
    ("REE electricity", extract_ree_electricity.run),
    # The grid step places substations in municipalities, so it also needs the geography.
    ("Grid substations", extract_grid_substations.run),
    ("MITECO reservoirs", extract_miteco_reservoirs.run),
    ("MITECO water status", extract_miteco_water_status.run),
    ("INE water supply", extract_ine_water.run),
]

logger = get_logger("pipeline")


def main(year: int = REFERENCE_YEAR, force: bool = False) -> None:
    """Run every ETL step in order and rebuild the Data Warehouse."""
    for name, step in STEPS:
        logger.info("Step: %s", name)
        step(year, force=force)
    logger.info("Step: Data Warehouse build")
    build_warehouse.build()
    logger.info("Pipeline finished")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the RackCast data pipeline.")
    parser.add_argument("--year", type=int, default=REFERENCE_YEAR)
    parser.add_argument("--force", action="store_true", help="download every source again")
    arguments = parser.parse_args()
    main(arguments.year, force=arguments.force)
