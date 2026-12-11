"""Build the RackCast Data Warehouse in DuckDB from the processed Data Lake.

The warehouse is a derived artifact: it is rebuilt from scratch on every
run from the processed zone of the Data Lake, so the build is repeatable and
never leaves stale rows behind. It creates every table in
``warehouse/schema.sql``, loads the dimensions from
``data/processed/dim_municipality.parquet`` and loads every fact table whose
Parquet file exists in ``data/processed/``.

Usage:
    python -m warehouse.build_warehouse
"""

from __future__ import annotations

import os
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
GEOGRAPHY_COLUMNS = ["latitude", "longitude", "area_km2"]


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
    columns = MUNICIPALITY_COLUMNS + [column for column in GEOGRAPHY_COLUMNS if column in municipalities]
    municipalities = municipalities[columns]

    connection.register("regions_frame", regions)
    connection.register("provinces_frame", provinces)
    connection.register("municipalities_frame", municipalities)
    connection.execute("INSERT INTO dim_region SELECT * FROM regions_frame")
    connection.execute("INSERT INTO dim_province SELECT * FROM provinces_frame")
    connection.execute(
        f"INSERT INTO dim_municipality ({', '.join(columns)}) "
        "SELECT * FROM municipalities_frame"
    )

    for table in ("dim_region", "dim_province", "dim_municipality"):
        count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        logger.info("%s: %d rows", table, count)


def load_facts(connection: duckdb.DuckDBPyConnection, processed_dir: Path = PROCESSED_DIR) -> None:
    """Load every fact table that has a Parquet file in the processed zone.

    Each fact table ``fact_<domain>`` is filled from
    ``data/processed/fact_<domain>.parquet`` when that file exists, so a new
    ETL step only has to write its file.
    """
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE 'fact_%' ORDER BY table_name"
        ).fetchall()
    ]
    for table in tables:
        path = processed_dir / f"{table}.parquet"
        if path.exists():
            load_fact_table(connection, table, pd.read_parquet(path), source=path.name)


def load_fact_table(
    connection: duckdb.DuckDBPyConnection, table: str, frame: pd.DataFrame, source: str = "frame"
) -> int:
    """Append a data frame to a fact table and return the table's row count.

    Columns are matched by name; columns of the table that the frame does not
    provide stay empty (NULL). A frame column that the table does not have is
    an error, because it would be lost silently otherwise.
    """
    table_columns = [
        row[0]
        for row in connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position",
            [table],
        ).fetchall()
    ]
    extra = sorted(set(frame.columns) - set(table_columns))
    if extra:
        raise ValueError(f"{source} has columns that {table} does not define: {extra}")

    columns = [column for column in table_columns if column in frame.columns]
    connection.register("fact_frame", frame[columns])
    connection.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) SELECT {', '.join(columns)} FROM fact_frame"
    )
    connection.unregister("fact_frame")
    count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    logger.info("%s: %d rows", table, count)
    return count


def attach_geography(municipalities: pd.DataFrame, processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    """Add centroid coordinates and area to the municipalities, if available."""
    path = processed_dir / "municipality_geography.parquet"
    if not path.exists():
        logger.warning("No geography file found; coordinates and areas stay empty.")
        return municipalities
    geography = pd.read_parquet(path, columns=["municipality_code"] + GEOGRAPHY_COLUMNS)
    return municipalities.merge(geography, on="municipality_code", how="left")


def derive_metrics(connection: duckdb.DuckDBPyConnection) -> None:
    """Compute metrics that combine several sources once everything is loaded.

    - ``fact_demographics.population_density_km2``: population divided by the
      municipality's area.
    - ``fact_energy.electricity_consumption_mwh``: the region's electricity
      demand multiplied by the municipality's share of the regional
      population in the same year.
    - ``fact_water.municipal_water_use_hm3``: the municipality's population
      multiplied by the region's water distributed per inhabitant and day,
      from the latest INE survey up to that year.
    - ``fact_demographics.aging_rate_pct``, ``higher_education_pct`` and
      ``unemployment_rate_pct``: the share aged 65 or over of the same year,
      the share with higher education of the latest census up to that year,
      and the registered unemployed over the population aged 18 to 64 (from
      the latest age structure up to that year).
    - ``fact_socioeconomic.companies_per_1000_inhabitants``: active companies
      over the population of the same year.
    """
    connection.execute(
        """
        UPDATE fact_demographics AS d
        SET population_density_km2 = ROUND(d.population / m.area_km2, 2)
        FROM dim_municipality AS m
        WHERE m.municipality_code = d.municipality_code AND m.area_km2 > 0
        """
    )
    filled = connection.execute(
        "SELECT COUNT(*) FROM fact_demographics WHERE population_density_km2 IS NOT NULL"
    ).fetchone()[0]
    logger.info("Derived population density for %d rows", filled)

    # Municipal electricity consumption: the region's demand shared out by
    # population. An estimate, because no open source publishes municipal
    # consumption for the whole of Spain.
    connection.execute(
        """
        INSERT INTO fact_energy (municipality_code, year, electricity_consumption_mwh)
        SELECT
            d.municipality_code,
            d.year,
            ROUND(r.demand_mwh * d.population / SUM(d.population) OVER (PARTITION BY m.region_code, d.year), 1)
        FROM fact_demographics AS d
        JOIN dim_municipality AS m ON m.municipality_code = d.municipality_code
        JOIN fact_electricity_region AS r ON r.region_code = m.region_code AND r.year = d.year
        WHERE d.population IS NOT NULL
        """
    )
    estimated = connection.execute("SELECT COUNT(*) FROM fact_energy").fetchone()[0]
    logger.info("Estimated municipal electricity consumption for %d rows", estimated)

    # Municipal water use: population x the region's liters per inhabitant
    # and day distributed by the public network, from the latest INE survey
    # up to that year (the survey is biennial), converted to hm³ per year.
    connection.execute(
        """
        UPDATE fact_water AS w
        SET municipal_water_use_hm3 = ROUND(estimate.use_hm3, 4)
        FROM (
            SELECT d.municipality_code, d.year,
                   d.population * s.distributed_l_per_inhabitant_day * 365 / 1e9 AS use_hm3
            FROM fact_demographics AS d
            JOIN dim_municipality AS m ON m.municipality_code = d.municipality_code
            ASOF JOIN fact_water_supply_region AS s
                ON s.region_code = m.region_code AND d.year >= s.year
        ) AS estimate
        WHERE estimate.municipality_code = w.municipality_code AND estimate.year = w.year
        """
    )
    water_estimated = connection.execute(
        "SELECT COUNT(*) FROM fact_water WHERE municipal_water_use_hm3 IS NOT NULL"
    ).fetchone()[0]
    logger.info("Estimated municipal water use for %d rows", water_estimated)

    connection.execute(
        """
        UPDATE fact_demographics AS d
        SET aging_rate_pct = s.aged_65_plus_pct
        FROM fact_population_structure AS s
        WHERE s.municipality_code = d.municipality_code AND s.year = d.year
        """
    )
    connection.execute(
        """
        UPDATE fact_demographics AS d
        SET higher_education_pct = e.higher_education_pct
        FROM fact_education AS e
        WHERE e.municipality_code = d.municipality_code AND d.year >= e.census_year
        """
    )
    # Registered unemployment rate: SEPE's yearly mean of registered unemployed
    # people over the population aged 18 to 64, which comes from the padrón
    # population and the latest ADRH age structure up to that year. Before
    # 2020 the ADRH misses about 1,300 small municipalities; for those years
    # their earliest age structure is used, since it changes slowly.
    connection.execute(
        """
        UPDATE fact_demographics AS d
        SET unemployment_rate_pct = ROUND(estimate.rate, 2)
        FROM (
            WITH earliest AS (
                SELECT * FROM fact_population_structure
                QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year) = 1
            ),
            matched AS (
                SELECT u.municipality_code, u.year, u.registered_unemployed,
                       s.under_18_pct, s.aged_65_plus_pct
                FROM fact_unemployment AS u
                ASOF LEFT JOIN fact_population_structure AS s
                    ON s.municipality_code = u.municipality_code AND u.year >= s.year
                WHERE u.registered_unemployed IS NOT NULL
            ),
            shares AS (
                SELECT m.municipality_code, m.year, m.registered_unemployed,
                       COALESCE(m.under_18_pct, e.under_18_pct) + COALESCE(m.aged_65_plus_pct, e.aged_65_plus_pct)
                           AS outside_working_age_pct
                FROM matched AS m
                LEFT JOIN earliest AS e ON e.municipality_code = m.municipality_code
            )
            SELECT sh.municipality_code, sh.year,
                   100 * sh.registered_unemployed / (p.population * (100 - sh.outside_working_age_pct) / 100) AS rate
            FROM shares AS sh
            JOIN fact_demographics AS p ON p.municipality_code = sh.municipality_code AND p.year = sh.year
            WHERE p.population > 0 AND sh.outside_working_age_pct < 100
        ) AS estimate
        WHERE estimate.municipality_code = d.municipality_code AND estimate.year = d.year
        """
    )
    connection.execute(
        """
        UPDATE fact_socioeconomic AS c
        SET companies_per_1000_inhabitants = ROUND(1000.0 * c.companies / d.population, 2)
        FROM fact_demographics AS d
        WHERE d.municipality_code = c.municipality_code AND d.year = c.year AND d.population > 0
        """
    )
    for column in ("aging_rate_pct", "higher_education_pct", "unemployment_rate_pct"):
        filled = connection.execute(f"SELECT COUNT(*) FROM fact_demographics WHERE {column} IS NOT NULL").fetchone()[0]
        logger.info("Derived %s for %d rows", column, filled)


def _remove_database(path: Path) -> None:
    """Delete a DuckDB file and its write-ahead log, if they exist."""
    for file in (path, path.with_name(path.name + ".wal")):
        file.unlink(missing_ok=True)


def build(warehouse_path: Path = WAREHOUSE_PATH) -> Path:
    """Rebuild the warehouse file and load all available data into it.

    The new warehouse is built in a separate file that replaces the old one
    only when every table has loaded, so a failed build keeps the previous
    warehouse and a running application never reads a half-built one.
    """
    municipalities_path = PROCESSED_DIR / "dim_municipality.parquet"
    if not municipalities_path.exists():
        raise FileNotFoundError(
            f"{municipalities_path} not found. Run the INE municipalities ETL first."
        )

    warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    building_path = warehouse_path.with_name(f"{warehouse_path.stem}.building{warehouse_path.suffix}")
    _remove_database(building_path)
    try:
        with duckdb.connect(str(building_path)) as connection:
            create_schema(connection)
            load_dimensions(connection, attach_geography(pd.read_parquet(municipalities_path)))
            load_facts(connection)
            derive_metrics(connection)
            connection.execute("CHECKPOINT")
    except BaseException:
        _remove_database(building_path)
        raise
    warehouse_path.with_name(warehouse_path.name + ".wal").unlink(missing_ok=True)
    os.replace(building_path, warehouse_path)
    logger.info("Warehouse ready at %s", warehouse_path)
    return warehouse_path


if __name__ == "__main__":
    build()
