"""Tests for the Data Warehouse schema and dimension loading."""

from __future__ import annotations

import pandas as pd
import pytest

duckdb = pytest.importorskip("duckdb")

from warehouse import build_warehouse  # noqa: E402

FACT_TABLES = {
    "fact_demographics",
    "fact_energy",
    "fact_water",
    "fact_climate",
    "fact_telecom",
    "fact_transport",
    "fact_land",
    "fact_socioeconomic",
    "fact_viability_score",
    "fact_demand_forecast",
}


def _sample_municipalities() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "municipality_code": ["28079", "08019"],
            "municipality_name": ["Madrid", "Barcelona"],
            "municipality_display_name": ["Madrid", "Barcelona"],
            "check_digit": ["6", "3"],
            "province_code": ["28", "08"],
            "region_code": ["13", "09"],
            "reference_year": [2026, 2026],
        }
    )


def test_schema_creates_every_table() -> None:
    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
    assert {"dim_region", "dim_province", "dim_municipality"} | FACT_TABLES <= tables


def test_dimensions_load_and_join() -> None:
    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())

    assert connection.execute("SELECT COUNT(*) FROM dim_region").fetchone()[0] == 19
    assert connection.execute("SELECT COUNT(*) FROM dim_province").fetchone()[0] == 52
    region = connection.execute(
        """
        SELECT r.region_display_name
        FROM dim_municipality m
        JOIN dim_province p USING (province_code)
        JOIN dim_region r ON r.region_code = p.region_code
        WHERE m.municipality_code = '08019'
        """
    ).fetchone()[0]
    assert region == "Cataluña"


def test_fact_rejects_unknown_municipality() -> None:
    """Foreign keys stop facts that do not match the master table."""
    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    with pytest.raises(duckdb.ConstraintException):
        connection.execute("INSERT INTO fact_climate (municipality_code, year) VALUES ('99999', 2025)")
