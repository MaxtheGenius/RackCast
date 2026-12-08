"""Build the RackCast Data Warehouse in DuckDB from the processed Data Lake.

The warehouse is a derived artifact: it is rebuilt from scratch on every
run from the processed zone of the Data Lake, so the build is repeatable and
never leaves stale rows behind. It creates every table in
``warehouse/schema.sql`` and loads the dimensions from
``data/processed/dim_municipality.parquet``.

Usage:
    python -m warehouse.build_warehouse
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from etl.config import PROCESSED_DIR, SCHEMA_PATH, WAREHOUSE_PATH
from etl.reference import PROVINCES, REGIONS
from etl.utils import get_logger

logger = get_logger("warehouse")

MUNICIPALITY_COLUMNS = [
    "municipality_code",
    "municipality_name",
    "municipality_display_name",
    "check_digit",
    "province_code",
    "region_code",
    "reference_year",
]


def create_schema(connection: duckdb.DuckDBPyConnection, schema_path: Path = SCHEMA_PATH) -> None:
    """Create all warehouse tables that do not exist yet."""
    connection.execute(schema_path.read_text(encoding="utf-8"))
    logger.info("Schema applied from %s", schema_path)


def load_dimensions(connection: duckdb.DuckDBPyConnection, municipalities: pd.DataFrame) -> None:
    """Load the region, province and municipality dimensions.

    Tables are filled parent-first so every foreign key resolves.
    """
    regions = pd.DataFrame(
        [(code, official, display) for code, (official, display) in REGIONS.items()],
        columns=["region_code", "region_name", "region_display_name"],
    )
    provinces = pd.DataFrame(
        [(code, official, display, region) for code, (official, display, region) in PROVINCES.items()],
        columns=["province_code", "province_name", "province_display_name", "region_code"],
    )
    municipalities = municipalities[MUNICIPALITY_COLUMNS]

    connection.register("regions_frame", regions)
    connection.register("provinces_frame", provinces)
    connection.register("municipalities_frame", municipalities)
    connection.execute("INSERT INTO dim_region SELECT * FROM regions_frame")
    connection.execute("INSERT INTO dim_province SELECT * FROM provinces_frame")
    connection.execute(
        f"INSERT INTO dim_municipality ({', '.join(MUNICIPALITY_COLUMNS)}) "
        "SELECT * FROM municipalities_frame"
    )

    for table in ("dim_region", "dim_province", "dim_municipality"):
        count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        logger.info("%s: %d rows", table, count)


def build(warehouse_path: Path = WAREHOUSE_PATH) -> Path:
    """Rebuild the warehouse file and load all available data into it."""
    municipalities_path = PROCESSED_DIR / "dim_municipality.parquet"
    if not municipalities_path.exists():
        raise FileNotFoundError(
            f"{municipalities_path} not found. Run the INE municipalities ETL first."
        )

    warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    for stale_file in (warehouse_path, warehouse_path.with_suffix(".duckdb.wal")):
        stale_file.unlink(missing_ok=True)

    with duckdb.connect(str(warehouse_path)) as connection:
        create_schema(connection)
        load_dimensions(connection, pd.read_parquet(municipalities_path))
    logger.info("Warehouse ready at %s", warehouse_path)
    return warehouse_path


if __name__ == "__main__":
    build()
