"""Tests for the Data Warehouse schema and dimension loading."""

from __future__ import annotations

import pandas as pd
import pytest

duckdb = pytest.importorskip("duckdb")

from warehouse import build_warehouse

FACT_TABLES = {
    "fact_demographics",
    "fact_energy",
    "fact_electricity_region",
    "fact_electricity_monthly",
    "fact_grid_access",
    "fact_water",
    "fact_reservoir_access",
    "fact_water_status",
    "fact_water_supply_region",
    "fact_climate",
    "fact_broadband_coverage",
    "fact_telecom",
    "fact_transport",
    "fact_land",
    "fact_natural_hazards",
    "fact_socioeconomic",
    "fact_population_structure",
    "fact_education",
    "fact_unemployment",
    "fact_environment",
    "fact_emissions_region",
    "fact_viability_score",
    "fact_viability_drivers",
    "fact_electricity_price",
    "fact_forecast",
    "fact_forecast_accuracy",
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


def test_load_facts_from_processed_zone(tmp_path) -> None:
    """A fact Parquet file in the processed zone is loaded into its table."""
    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    pd.DataFrame(
        {
            "municipality_code": ["28079", "08019"],
            "year": [2026, 2026],
            "population": [3_486_621, 1_700_000],
            "population_change_pct": [10.14, None],
        }
    ).to_parquet(tmp_path / "fact_demographics.parquet", index=False)

    build_warehouse.load_facts(connection, processed_dir=tmp_path)

    row = connection.execute(
        "SELECT population, population_density_km2 FROM fact_demographics WHERE municipality_code = '28079'"
    ).fetchone()
    assert row == (3_486_621, None)


def test_load_facts_rejects_unknown_columns(tmp_path) -> None:
    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    pd.DataFrame({"municipality_code": ["28079"], "year": [2026], "typo_column": [1]}).to_parquet(
        tmp_path / "fact_demographics.parquet", index=False
    )
    with pytest.raises(ValueError, match="typo_column"):
        build_warehouse.load_facts(connection, processed_dir=tmp_path)


def test_geography_and_density(tmp_path) -> None:
    """Coordinates reach dim_municipality and density is derived from the area."""
    pd.DataFrame(
        {
            "municipality_code": ["28079", "08019"],
            "latitude": [40.4653, 41.4009],
            "longitude": [-3.6965, 2.1511],
            "area_km2": [605.0, 101.3],
        }
    ).to_parquet(tmp_path / "municipality_geography.parquet", index=False)
    pd.DataFrame(
        {"municipality_code": ["28079"], "year": [2026], "population": [3_025_000]}
    ).to_parquet(tmp_path / "fact_demographics.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    municipalities = build_warehouse.attach_geography(_sample_municipalities(), processed_dir=tmp_path)
    build_warehouse.load_dimensions(connection, municipalities)
    build_warehouse.load_facts(connection, processed_dir=tmp_path)
    build_warehouse.derive_metrics(connection)

    latitude = connection.execute(
        "SELECT latitude FROM dim_municipality WHERE municipality_code = '28079'"
    ).fetchone()[0]
    density = connection.execute(
        "SELECT population_density_km2 FROM fact_demographics WHERE municipality_code = '28079'"
    ).fetchone()[0]
    assert latitude == pytest.approx(40.4653)
    assert density == pytest.approx(5000.0)


def test_climate_normals_view(tmp_path) -> None:
    """The view averages the annual climate and keeps the record maximum."""
    pd.DataFrame(
        {
            "municipality_code": ["28079", "28079"],
            "year": [2024, 2025],
            "mean_temperature_c": [15.0, 16.0],
            "max_temperature_c": [40.1, 41.5],
            "relative_humidity_pct": [55.0, 57.0],
            "extreme_heat_days": [20, 30],
            "mean_wind_speed_ms": [2.0, 3.0],
        }
    ).to_parquet(tmp_path / "fact_climate.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)

    row = connection.execute(
        "SELECT period_start, period_end, mean_temperature_c, record_max_temperature_c, extreme_heat_days "
        "FROM climate_normals WHERE municipality_code = '28079'"
    ).fetchone()
    assert row == (2024, 2025, 15.5, 41.5, 25.0)


def test_municipal_consumption_and_energy_profile(tmp_path) -> None:
    """Regional demand is shared out by population; the view joins the grid."""
    pd.DataFrame(
        {
            "municipality_code": ["28079", "08019"],
            "year": [2025, 2025],
            "population": [3_000_000, 1_600_000],
        }
    ).to_parquet(tmp_path / "fact_demographics.parquet", index=False)
    pd.DataFrame(
        {
            "region_code": ["13", "09"],
            "year": [2025, 2025],
            "demand_mwh": [28_000_000.0, 45_000_000.0],
            "generation_mwh": [1_400_000.0, 38_000_000.0],
            "renewable_generation_mwh": [600_000.0, 7_000_000.0],
            "renewable_share_pct": [42.9, 18.4],
            "generation_demand_ratio": [0.05, 0.84],
        }
    ).to_parquet(tmp_path / "fact_electricity_region.parquet", index=False)
    pd.DataFrame(
        {
            "municipality_code": ["28079"],
            "nearest_substation_km": [4.1],
            "nearest_substation_name": ["Fuencarral"],
            "nearest_substation_kv": [220],
            "nearest_400kv_substation_km": [30.4],
            "substations_within_25km": [12],
            "max_voltage_within_25km_kv": [400],
        }
    ).to_parquet(tmp_path / "fact_grid_access.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)
    build_warehouse.derive_metrics(connection)

    # Each sample municipality is the only one of its region, so it takes all its demand.
    consumption = dict(connection.execute("SELECT municipality_code, electricity_consumption_mwh FROM fact_energy").fetchall())
    assert consumption == {"28079": 28_000_000.0, "08019": 45_000_000.0}
    row = connection.execute(
        "SELECT year, region_generation_demand_ratio, nearest_substation_km FROM energy_profile "
        "WHERE municipality_code = '28079'"
    ).fetchone()
    assert row == (2025, 0.05, 4.1)


def test_municipal_water_use_and_water_profile(tmp_path) -> None:
    """Water use comes from the latest survey up to each year; the view summarizes it."""
    pd.DataFrame(
        {"municipality_code": ["28079", "28079"], "year": [2023, 2025], "population": [3_000_000, 3_100_000]}
    ).to_parquet(tmp_path / "fact_demographics.parquet", index=False)
    pd.DataFrame(
        {
            "region_code": ["13", "13"],
            "year": [2022, 2024],
            "supplied_l_per_inhabitant_day": [205.0, 200.0],
            "distributed_l_per_inhabitant_day": [177.0, 170.0],
            "households_l_per_inhabitant_day": [125.0, 120.0],
            "real_losses_pct": [1.9, 2.0],
        }
    ).to_parquet(tmp_path / "fact_water_supply_region.parquet", index=False)
    water = pd.DataFrame(
        {
            "municipality_code": ["28079", "28079"],
            "year": [2023, 2025],
            "water_availability_hm3": [500.0, 700.0],
            "reservoir_fill_pct": [40.0, 60.0],
            "hydrological_drought": pd.array([True, False], dtype="boolean"),
        }
    )
    water.to_parquet(tmp_path / "fact_water.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)
    build_warehouse.derive_metrics(connection)

    use = dict(connection.execute("SELECT year, municipal_water_use_hm3 FROM fact_water").fetchall())
    assert use[2023] == pytest.approx(3_000_000 * 177 * 365 / 1e9, abs=1e-4)  # 2022 survey
    assert use[2025] == pytest.approx(3_100_000 * 170 * 365 / 1e9, abs=1e-4)  # 2024 survey
    row = connection.execute(
        "SELECT reservoir_fill_pct, water_stress_index, drought_years_10y, municipal_water_use_hm3 "
        "FROM water_profile WHERE municipality_code = '28079'"
    ).fetchone()
    assert row[:3] == (50.0, 0.5, 1)
    assert row[3] == pytest.approx(use[2025], abs=1e-4)


def test_telecom_profile_uses_latest_coverage(tmp_path) -> None:
    """The view joins the latest coverage year with the infrastructure distances."""
    pd.DataFrame(
        {
            "municipality_code": ["28079", "28079"],
            "year": [2024, 2025],
            "ftth_coverage_pct": [99.0, 99.4],
            "coverage_5g_pct": [98.0, 100.0],
        }
    ).to_parquet(tmp_path / "fact_broadband_coverage.parquet", index=False)
    pd.DataFrame(
        {
            "municipality_code": ["28079"],
            "nearest_ixp_km": [7.5],
            "nearest_ixp_name": ["DE-CIX Madrid"],
            "data_centers_50km": [25],
        }
    ).to_parquet(tmp_path / "fact_telecom.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)

    row = connection.execute(
        "SELECT coverage_year, ftth_coverage_pct, coverage_5g_pct, nearest_ixp_name, data_centers_50km "
        "FROM telecom_profile WHERE municipality_code = '28079'"
    ).fetchone()
    assert row == (2025, 99.4, 100.0, "DE-CIX Madrid", 25)


def test_land_profile_joins_land_and_hazards(tmp_path) -> None:
    pd.DataFrame(
        {"municipality_code": ["28079"], "cadastre_year": [2026], "vacant_plots_over_1ha": [120], "industrial_properties": [11718]}
    ).to_parquet(tmp_path / "fact_land.parquet", index=False)
    pd.DataFrame(
        {"municipality_code": ["28079", "08019"], "seismic_pga_475_g": [0.0105, 0.0318], "seismic_hazard_band": ["low", "low"]}
    ).to_parquet(tmp_path / "fact_natural_hazards.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)

    rows = {
        code: (plots, band)
        for code, plots, band in connection.execute(
            "SELECT municipality_code, vacant_plots_over_1ha, seismic_hazard_band FROM land_profile"
        ).fetchall()
    }
    assert rows["28079"] == (120, "low")
    assert rows["08019"] == (None, "low")  # no cadastre row: land stays empty


def test_environmental_profile_joins_protected_land_and_carbon(tmp_path) -> None:
    pd.DataFrame(
        {
            "municipality_code": ["28079", "08019"],
            "natura2000_share_pct": [24.5, 0.0],
            "natura2000_area_km2": [148.0, 0.0],
            "nearest_natura2000_km": [0.0, 6.2],
            "nearest_natura2000_name": ["Monte de El Pardo", "Serra de Collserola"],
            "protected_area_share_pct": [30.0, 0.0],
            "protected_area_km2": [181.0, 0.0],
        }
    ).to_parquet(tmp_path / "fact_environment.parquet", index=False)
    pd.DataFrame(
        {
            "region_code": ["13", "13", "09"],
            "year": [2024, 2025, 2025],
            "low_carbon_share_pct": [40.0, 46.4, 78.2],
            "co2_emissions_t": [250_000.0, 233_000.0, 3_150_000.0],
            "co2_intensity_t_per_mwh": [0.21, 0.193, 0.084],
            "system_co2_intensity_t_per_mwh": [0.09, 0.08, 0.08],
        }
    ).to_parquet(tmp_path / "fact_emissions_region.parquet", index=False)
    pd.DataFrame({"municipality_code": ["28079"], "urban_land_km2": [302.4]}).to_parquet(
        tmp_path / "fact_land.parquet", index=False
    )
    municipalities = _sample_municipalities().assign(area_km2=[604.3, 101.3])

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, municipalities)
    build_warehouse.load_facts(connection, processed_dir=tmp_path)

    rows = {
        row[0]: row[1:]
        for row in connection.execute(
            """
            SELECT municipality_code, carbon_year, natura2000_share_pct, urban_land_share_pct,
                   region_co2_intensity_t_per_mwh, system_co2_intensity_t_per_mwh
            FROM environmental_profile
            """
        ).fetchall()
    }
    assert rows["28079"] == (2025, 24.5, 50.04, 0.193, 0.08)  # the latest year, not 2024
    assert rows["08019"] == (2025, 0.0, None, 0.084, 0.08)  # no cadastre row: no urban share


def test_socioeconomic_metrics_and_profile(tmp_path) -> None:
    """Aging, education, unemployment rate and company density are derived in the build."""
    pd.DataFrame(
        {"municipality_code": ["28079"] * 4, "year": [2018, 2020, 2022, 2025], "population": [3_200_000, 3_300_000, 3_300_000, 3_400_000]}
    ).to_parquet(tmp_path / "fact_demographics.parquet", index=False)
    pd.DataFrame(
        {
            "municipality_code": ["28079", "28079"],
            "year": [2020, 2022],
            "mean_age": [44.0, 44.5],
            "under_18_pct": [16.0, 15.0],
            "aged_65_plus_pct": [20.0, 21.0],
        }
    ).to_parquet(tmp_path / "fact_population_structure.parquet", index=False)
    pd.DataFrame({"municipality_code": ["28079"], "census_year": [2021], "higher_education_pct": [44.8]}).to_parquet(
        tmp_path / "fact_education.parquet", index=False
    )
    pd.DataFrame(
        {"municipality_code": ["28079"] * 3, "year": [2018, 2022, 2025], "registered_unemployed": [160_000.0, 150_000.0, 130_000.0], "months_below_five": [0, 0, 0]}
    ).to_parquet(tmp_path / "fact_unemployment.parquet", index=False)
    pd.DataFrame(
        {"municipality_code": ["28079"], "year": [2025], "companies": [340_000], "net_income_per_person_eur": [None]}
    ).to_parquet(tmp_path / "fact_socioeconomic.parquet", index=False)

    connection = duckdb.connect()
    build_warehouse.create_schema(connection)
    build_warehouse.load_dimensions(connection, _sample_municipalities())
    build_warehouse.load_facts(connection, processed_dir=tmp_path)
    build_warehouse.derive_metrics(connection)

    rows = {
        year: (aging, education, unemployment)
        for year, aging, education, unemployment in connection.execute(
            "SELECT year, aging_rate_pct, higher_education_pct, unemployment_rate_pct FROM fact_demographics"
        ).fetchall()
    }
    assert rows[2020] == (20.0, None, None)  # before the 2021 census, no unemployment data
    # 2018 is earlier than any age structure: the earliest one (2020) is used.
    assert rows[2018][2] == pytest.approx(100 * 160_000 / (3_200_000 * 0.64), abs=0.01)
    assert rows[2022][:2] == (21.0, 44.8)
    assert rows[2022][2] == pytest.approx(100 * 150_000 / (3_300_000 * 0.64), abs=0.01)
    # 2025 uses the latest age structure (2022), and has no ADRH aging rate of its own.
    assert rows[2025][0] is None
    assert rows[2025][2] == pytest.approx(100 * 130_000 / (3_400_000 * 0.64), abs=0.01)
    density = connection.execute("SELECT companies_per_1000_inhabitants FROM fact_socioeconomic").fetchone()[0]
    assert density == pytest.approx(100.0)
    profile = connection.execute(
        "SELECT unemployment_year, companies_year, higher_education_pct, mean_age FROM socioeconomic_profile "
        "WHERE municipality_code = '28079'"
    ).fetchone()
    assert profile == (2025, 2025, 44.8, 44.5)


def test_viability_results_replace_the_previous_run(tmp_path) -> None:
    from models import viability

    path = tmp_path / "rackcast.duckdb"
    with duckdb.connect(str(path)) as connection:
        build_warehouse.create_schema(connection)
        build_warehouse.load_dimensions(connection, _sample_municipalities())

    def results(score: float) -> tuple[pd.DataFrame, pd.DataFrame]:
        table = pd.DataFrame(
            {
                "municipality_code": ["28079", "08019"],
                "model_version": viability.MODEL_VERSION,
                "scored_at": pd.Timestamp("2026-12-09 16:00"),
                "viability_score": [score, 70.0],
                "viability_rank": [1, 2],
                "environmental_score": [40.0, 55.0],
                "data_centers": [18, 5],
            }
        )
        drivers = pd.DataFrame(
            {
                "municipality_code": ["28079", "08019"],
                "model_version": viability.MODEL_VERSION,
                "feature": "population",
                "domain": "socioeconomic",
                "feature_value": [3.4e6, None],
                "shap_value": [2.5, 1.9],
            }
        )
        return table, drivers

    viability.load_into_warehouse(*results(80.0), warehouse_path=path)
    viability.load_into_warehouse(*results(85.0), warehouse_path=path)
    with duckdb.connect(str(path), read_only=True) as connection:
        rows = connection.execute(
            "SELECT municipality_code, viability_score, data_centers FROM fact_viability_score ORDER BY 1"
        ).fetchall()
        drivers = connection.execute("SELECT COUNT(*), COUNT(feature_value) FROM fact_viability_drivers").fetchone()
    assert rows == [("08019", 70.0, 5), ("28079", 85.0, 18)]
    assert drivers == (2, 1)



def test_forecasts_replace_the_previous_run_and_split_by_municipality(tmp_path) -> None:
    from models import forecast

    municipalities = pd.concat(
        [
            _sample_municipalities(),
            pd.DataFrame(
                {
                    "municipality_code": ["28006"],
                    "municipality_name": ["Alcobendas"],
                    "municipality_display_name": ["Alcobendas"],
                    "check_digit": ["8"],
                    "province_code": ["28"],
                    "region_code": ["13"],
                    "reference_year": [2026],
                }
            ),
        ],
        ignore_index=True,
    )
    path = tmp_path / "rackcast.duckdb"
    with duckdb.connect(str(path)) as connection:
        build_warehouse.create_schema(connection)
        build_warehouse.load_dimensions(connection, municipalities)
        connection.execute(
            "INSERT INTO fact_energy VALUES ('28079', 2025, 27000000), ('28006', 2025, 1000000), "
            "('08019', 2025, 45000000), ('28079', 2024, 1)"
        )

    def results(madrid: float) -> tuple[pd.DataFrame, pd.DataFrame]:
        periods = [pd.Timestamp("2026-01-01").date(), pd.Timestamp("2027-01-01").date()]
        table = pd.DataFrame(
            {
                "variable": "electricity_demand_mwh",
                "scope_code": ["13", "13", "09", "09"],
                "frequency": "year",
                "period": periods * 2,
                "model_version": forecast.MODEL_VERSION,
                "method": "drift",
                "specification": "random walk with drift",
                "value": [madrid, madrid, 45e6, 46e6],
                "lower_80": [madrid * 0.9, madrid * 0.9, 44e6, 44e6],
                "upper_80": [madrid * 1.1, madrid * 1.1, 46e6, 48e6],
                "lower_95": [madrid * 0.8, madrid * 0.8, 43e6, 43e6],
                "upper_95": [madrid * 1.2, madrid * 1.2, 47e6, 49e6],
            }
        )
        accuracy = pd.DataFrame(
            {
                "series_group": "electricity_demand_regional",
                "variable": "electricity_demand_mwh",
                "frequency": "year",
                "method": ["naive", "drift"],
                "mape_pct": [3.1, 2.4],
                "coverage_80_pct": [70.0, 80.0],
                "coverage_95_pct": [90.0, 95.0],
                "forecasts": [57, 57],
                "selected": [False, True],
                "model_version": forecast.MODEL_VERSION,
            }
        )
        return table, accuracy

    forecast.load_into_warehouse(*results(28e6), warehouse_path=path)
    forecast.load_into_warehouse(*results(30e6), warehouse_path=path)
    with duckdb.connect(str(path), read_only=True) as connection:
        counts = connection.execute(
            "SELECT (SELECT COUNT(*) FROM fact_forecast), (SELECT COUNT(*) FROM fact_forecast_accuracy)"
        ).fetchone()
        split = dict(
            connection.execute(
                "SELECT municipality_code, demand_mwh FROM municipal_demand_forecast WHERE year = 2026"
            ).fetchall()
        )
        upper = connection.execute(
            "SELECT upper_95_mwh FROM municipal_demand_forecast WHERE municipality_code = '28006' AND year = 2027"
        ).fetchone()[0]
    assert counts == (4, 2)
    # Madrid's region forecast is shared 27:1 between its two municipalities,
    # using the latest year only.
    assert split["28079"] == pytest.approx(30e6 * 27 / 28)
    assert split["28006"] == pytest.approx(30e6 / 28)
    assert split["08019"] == pytest.approx(45e6)
    assert upper == pytest.approx(36e6 / 28)


needs_processed = pytest.mark.skipif(
    not (build_warehouse.PROCESSED_DIR / "dim_municipality.parquet").exists(),
    reason="the processed zone has not been built",
)


@needs_processed
def test_a_failed_build_keeps_the_previous_warehouse(tmp_path, monkeypatch) -> None:
    """The build writes a separate file and replaces the warehouse only when it succeeds."""
    target = tmp_path / "rackcast.duckdb"
    with duckdb.connect(str(target)) as connection:
        connection.execute("CREATE TABLE marker AS SELECT 1 AS previous")

    def broken(connection) -> None:
        raise RuntimeError("a fact table failed its validation")

    monkeypatch.setattr(build_warehouse, "load_facts", broken)
    with pytest.raises(RuntimeError, match="failed its validation"):
        build_warehouse.build(target)
    with duckdb.connect(str(target), read_only=True) as connection:
        assert connection.execute("SELECT previous FROM marker").fetchone() == (1,)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["rackcast.duckdb"]


@needs_processed
def test_a_successful_build_replaces_the_warehouse(tmp_path, monkeypatch) -> None:
    target = tmp_path / "rackcast.duckdb"
    with duckdb.connect(str(target)) as connection:
        connection.execute("CREATE TABLE marker AS SELECT 1 AS previous")
    monkeypatch.setattr(build_warehouse, "load_facts", lambda connection: None)
    monkeypatch.setattr(build_warehouse, "derive_metrics", lambda connection: None)
    assert build_warehouse.build(target) == target
    with duckdb.connect(str(target), read_only=True) as connection:
        tables = {row[0] for row in connection.execute("SELECT table_name FROM information_schema.tables").fetchall()}
        assert "marker" not in tables
        assert connection.execute("SELECT COUNT(*) FROM dim_municipality").fetchone()[0] > 8000
    assert sorted(path.name for path in tmp_path.iterdir()) == ["rackcast.duckdb"]
