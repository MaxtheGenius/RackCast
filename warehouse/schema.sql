-- RackCast Data Warehouse (DuckDB) - star schema
--
-- Grain: one row per municipality (5-digit INE code) and year in every fact
-- table. Dimensions describe the territory; facts hold one domain each so
-- that every ETL script loads exactly one table and teammates never write to
-- the same table.
--
-- Naming: snake_case, units as suffixes (_km, _mw, _mwh, _pct, _eur, _c).

-- ---------------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dim_region (
    region_code           VARCHAR(2)  PRIMARY KEY,
    region_name           VARCHAR     NOT NULL,  -- official INE name
    region_display_name   VARCHAR     NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_province (
    province_code         VARCHAR(2)  PRIMARY KEY,
    province_name         VARCHAR     NOT NULL,  -- official INE name
    province_display_name VARCHAR     NOT NULL,
    region_code           VARCHAR(2)  NOT NULL REFERENCES dim_region (region_code)
);

CREATE TABLE IF NOT EXISTS dim_municipality (
    municipality_code         VARCHAR(5)  PRIMARY KEY,  -- INE code: province (2) + municipality (3)
    municipality_name         VARCHAR     NOT NULL,     -- official INE name
    municipality_display_name VARCHAR     NOT NULL,
    check_digit               VARCHAR(1),
    province_code             VARCHAR(2)  NOT NULL REFERENCES dim_province (province_code),
    region_code               VARCHAR(2)  NOT NULL REFERENCES dim_region (region_code),
    latitude                  DOUBLE,                   -- filled by the geography ETL
    longitude                 DOUBLE,
    area_km2                  DOUBLE,
    reference_year            INTEGER     NOT NULL
);

-- ---------------------------------------------------------------------------
-- Facts: territorial variables (one table per domain)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS fact_demographics (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    population              INTEGER,
    population_density_km2  DOUBLE,
    population_change_pct   DOUBLE,   -- change versus 10 years earlier
    aging_rate_pct          DOUBLE,   -- share of residents aged 65 or over
    unemployment_rate_pct   DOUBLE,
    higher_education_pct    DOUBLE,   -- share of adults with tertiary education
    PRIMARY KEY (municipality_code, year)
);

-- Electricity consumption per municipality, estimated by the warehouse build
-- from the regional demand and the municipality's share of the regional
-- population (REE does not publish municipal consumption).
CREATE TABLE IF NOT EXISTS fact_energy (
    municipality_code             VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                          INTEGER    NOT NULL,
    electricity_consumption_mwh   DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

-- Demand and generation per region and year (REE).
CREATE TABLE IF NOT EXISTS fact_electricity_region (
    region_code               VARCHAR(2) NOT NULL REFERENCES dim_region (region_code),
    year                      INTEGER    NOT NULL,
    demand_mwh                DOUBLE,
    generation_mwh            DOUBLE,
    renewable_generation_mwh  DOUBLE,
    renewable_share_pct       DOUBLE,
    generation_demand_ratio   DOUBLE,
    PRIMARY KEY (region_code, year)
);

-- Monthly demand and generation; scope_code "ES" is the whole country.
CREATE TABLE IF NOT EXISTS fact_electricity_monthly (
    scope_code                    VARCHAR(2) NOT NULL,
    year                          INTEGER    NOT NULL,
    month                         INTEGER    NOT NULL,
    demand_mwh                    DOUBLE,
    renewable_generation_mwh      DOUBLE,
    non_renewable_generation_mwh  DOUBLE,
    PRIMARY KEY (scope_code, year, month)
);

-- Access to the transmission network (REE node list and OpenStreetMap).
CREATE TABLE IF NOT EXISTS fact_grid_access (
    municipality_code            VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    nearest_substation_km        DOUBLE,
    nearest_substation_name      VARCHAR,
    nearest_substation_kv        INTEGER,
    nearest_400kv_substation_km  DOUBLE,
    substations_within_25km      INTEGER,
    max_voltage_within_25km_kv   INTEGER
);

CREATE TABLE IF NOT EXISTS fact_water (
    municipality_code          VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                       INTEGER    NOT NULL,
    water_availability_hm3     DOUBLE,
    municipal_water_use_hm3    DOUBLE,
    nearest_reservoir_km       DOUBLE,
    water_stress_index         DOUBLE,
    drought_events_10y         INTEGER,
    water_quality_index        DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

CREATE TABLE IF NOT EXISTS fact_climate (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    mean_temperature_c      DOUBLE,
    max_temperature_c       DOUBLE,
    relative_humidity_pct   DOUBLE,
    extreme_heat_days       INTEGER,
    mean_wind_speed_ms      DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

-- Climate of the whole reference period per municipality: averages of the
-- annual values and the highest temperature recorded in any year.
CREATE OR REPLACE VIEW climate_normals AS
SELECT
    municipality_code,
    MIN(year)                              AS period_start,
    MAX(year)                              AS period_end,
    ROUND(AVG(mean_temperature_c), 1)      AS mean_temperature_c,
    MAX(max_temperature_c)                 AS record_max_temperature_c,
    ROUND(AVG(relative_humidity_pct), 1)   AS relative_humidity_pct,
    ROUND(AVG(extreme_heat_days), 1)       AS extreme_heat_days,
    ROUND(AVG(mean_wind_speed_ms), 2)      AS mean_wind_speed_ms
FROM fact_climate
GROUP BY municipality_code;

CREATE TABLE IF NOT EXISTS fact_telecom (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    fiber_coverage_pct      DOUBLE,
    coverage_5g_pct         DOUBLE,
    backbone_links          INTEGER,
    nearest_ixp_km          DOUBLE,   -- distance to the nearest Internet exchange point
    nearest_major_node_km   DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

CREATE TABLE IF NOT EXISTS fact_transport (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    nearest_highway_km      DOUBLE,
    nearest_port_km         DOUBLE,
    nearest_airport_km      DOUBLE,
    logistics_access_index  DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

CREATE TABLE IF NOT EXISTS fact_land (
    municipality_code          VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                       INTEGER    NOT NULL,
    industrial_land_price_eur_m2 DOUBLE,
    available_industrial_plots INTEGER,
    industrial_zoning          BOOLEAN,
    flood_risk_index           DOUBLE,
    seismic_risk_index         DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

CREATE TABLE IF NOT EXISTS fact_socioeconomic (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    gdp_eur                 DOUBLE,
    gdp_per_capita_eur      DOUBLE,
    registered_companies    INTEGER,
    PRIMARY KEY (municipality_code, year)
);

-- ---------------------------------------------------------------------------
-- Facts: model outputs
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS fact_viability_score (
    municipality_code   VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    model_version       VARCHAR    NOT NULL,
    scored_at           TIMESTAMP  NOT NULL,
    viability_score     DOUBLE     NOT NULL,  -- 0 to 100
    energy_score        DOUBLE,
    water_score         DOUBLE,
    climate_score       DOUBLE,
    connectivity_score  DOUBLE,
    land_score          DOUBLE,
    risk_score          DOUBLE,
    socioeconomic_score DOUBLE,
    PRIMARY KEY (municipality_code, model_version)
);

CREATE TABLE IF NOT EXISTS fact_demand_forecast (
    scope_code          VARCHAR    NOT NULL,  -- 'ES', a region code or a province code
    forecast_year       INTEGER    NOT NULL,
    model_version       VARCHAR    NOT NULL,
    demand_gwh          DOUBLE     NOT NULL,
    lower_bound_gwh     DOUBLE,
    upper_bound_gwh     DOUBLE,
    PRIMARY KEY (scope_code, forecast_year, model_version)
);

-- Energy situation of each municipality in the latest year with data:
-- estimated consumption, its region's electricity balance and grid access.
CREATE OR REPLACE VIEW energy_profile AS
WITH latest AS (SELECT MAX(year) AS year FROM fact_electricity_region)
SELECT
    m.municipality_code,
    latest.year,
    e.electricity_consumption_mwh,
    r.demand_mwh                AS region_demand_mwh,
    r.generation_mwh            AS region_generation_mwh,
    r.renewable_share_pct       AS region_renewable_share_pct,
    r.generation_demand_ratio   AS region_generation_demand_ratio,
    g.nearest_substation_km,
    g.nearest_substation_name,
    g.nearest_substation_kv,
    g.nearest_400kv_substation_km,
    g.substations_within_25km,
    g.max_voltage_within_25km_kv
FROM dim_municipality AS m
CROSS JOIN latest
LEFT JOIN fact_electricity_region AS r
    ON r.region_code = m.region_code AND r.year = latest.year
LEFT JOIN fact_energy AS e
    ON e.municipality_code = m.municipality_code AND e.year = latest.year
LEFT JOIN fact_grid_access AS g
    ON g.municipality_code = m.municipality_code;
