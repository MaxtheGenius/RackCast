"""Run the complete RackCast data pipeline: every ETL step, the warehouse build,
the viability model and the time series forecasts.

New ETL scripts are added to ``STEPS`` in the order they must run. Each step
exposes a ``run(year, force)`` function.

Every run is also written to ``logs/pipeline.log``, so its result can be
reviewed after the console is closed. With ``--check`` the test suite runs
after the build, and its output goes to the same log.

Usage:
    python -m etl.run_pipeline [--year 2026] [--force] [--check]
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

from etl import (
    extract_aemet_climate,
    extract_catastro_land,
    extract_environment,
    extract_gisco_geography,
    extract_grid_substations,
    extract_ign_transport,
    extract_ine_municipalities,
    extract_ine_population,
    extract_ine_population_structure,
    extract_ine_socioeconomic,
    extract_ine_water,
    extract_miteco_reservoirs,
    extract_miteco_water_status,
    extract_natural_hazards,
    extract_ree_electricity,
    extract_ree_prices,
    extract_sepe_unemployment,
    extract_telecom,
)
from etl.config import REFERENCE_YEAR, ROOT_DIR
from etl.utils import get_logger
from models import forecast, viability
from warehouse import build_warehouse

# The master municipality table must run first: every other step joins to it.
STEPS = [
    ("INE municipalities", extract_ine_municipalities.run),
    ("INE population", extract_ine_population.run),
    ("GISCO geography", extract_gisco_geography.run),
    # Climate interpolates station data, so it needs the municipal coordinates.
    ("AEMET climate", extract_aemet_climate.run),
    ("REE electricity", extract_ree_electricity.run),
    ("REE electricity prices", extract_ree_prices.run),
    # The grid step places substations in municipalities, so it also needs the geography.
    ("Grid substations", extract_grid_substations.run),
    ("MITECO reservoirs", extract_miteco_reservoirs.run),
    ("MITECO water status", extract_miteco_water_status.run),
    ("INE water supply", extract_ine_water.run),
    ("IGN transport", extract_ign_transport.run),
    ("Telecommunications", extract_telecom.run),
    ("Catastro land", extract_catastro_land.run),
    # Flood coverage depends on each municipality's river basin district,
    # which the water status step assigns.
    ("Natural hazards", extract_natural_hazards.run),
    ("INE socioeconomic", extract_ine_socioeconomic.run),
    ("INE population structure", extract_ine_population_structure.run),
    ("SEPE unemployment", extract_sepe_unemployment.run),
    ("Environmental impact", extract_environment.run),
]

logger = get_logger("pipeline")

LOG_PATH = ROOT_DIR / "logs" / "pipeline.log"


def _log_to_file(path: Path = LOG_PATH) -> logging.FileHandler:
    """Copy every log line of this run to ``path``, replacing the previous run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, mode="w", encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    logging.getLogger().addHandler(handler)
    return handler


def run_tests(log_path: Path = LOG_PATH) -> int:
    """Run the test suite, showing its output and appending it to the log."""
    logger.info("Step: test suite")
    process = subprocess.Popen(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"],
        cwd=ROOT_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    with log_path.open("a", encoding="utf-8") as log:
        for line in process.stdout:
            print(line, end="")
            log.write(line)
    return process.wait()


def main(year: int = REFERENCE_YEAR, force: bool = False, check: bool = False) -> int:
    """Run every ETL step in order, rebuild the Data Warehouse, score the
    municipalities, forecast and optionally test.

    Returns the exit code: 0 when everything passed.
    """
    handler = _log_to_file()
    try:
        for name, step in STEPS:
            logger.info("Step: %s", name)
            step(year, force=force)
        logger.info("Step: Data Warehouse build")
        build_warehouse.build()
        logger.info("Step: Viability model")
        viability.run()
        logger.info("Step: Time series forecasts")
        forecast.run()
        logger.info("Pipeline finished")
    except Exception:
        logger.exception("Pipeline failed")
        return 1
    finally:
        handler.flush()
    if check:
        handler.close()
        logging.getLogger().removeHandler(handler)
        return run_tests()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the RackCast data pipeline.")
    parser.add_argument("--year", type=int, default=REFERENCE_YEAR)
    parser.add_argument("--force", action="store_true", help="download every source again")
    parser.add_argument("--check", action="store_true", help="run the test suite after the build")
    arguments = parser.parse_args()
    sys.exit(main(arguments.year, force=arguments.force, check=arguments.check))
