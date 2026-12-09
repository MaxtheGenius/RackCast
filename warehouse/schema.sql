-- RackCast Data Warehouse (DuckDB) - star schema
--
-- Grain: one row per municipality (5-digit INE code), and per year in the
-- facts that are time series; regional and national facts are keyed by region
-- code or scope instead.
-- Dimensions describe the territory; each fact holds one domain, so every
-- ETL step writes its own tables and teammates never write to the same one.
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
    aging_rate_pct          DOUBLE,   -- share of residents aged 65 or over (INE ADRH)
    unemployment_rate_pct   DOUBLE,   -- registered unemployed over the population aged 18 to 64
    higher_education_pct    DOUBLE,   -- share of residents aged 15 or over with higher education (2021 census)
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

-- Final price of wholesale electricity per month (REE): the components
-- add up to the final price; "other" is what REE does not break down.
CREATE TABLE IF NOT EXISTS fact_electricity_price (
    year                          INTEGER    NOT NULL,
    month                         INTEGER    NOT NULL,
    day_ahead_price_eur_mwh       DOUBLE,
    intraday_price_eur_mwh        DOUBLE,
    adjustment_services_eur_mwh   DOUBLE,
    capacity_payments_eur_mwh     DOUBLE,
    gas_cap_adjustment_eur_mwh    DOUBLE,   -- Royal Decree-Law 10/2022, June 2022 to 2024
    other_components_eur_mwh      DOUBLE,
    final_price_eur_mwh           DOUBLE     NOT NULL,
    closing_energy_mwh            DOUBLE,
    PRIMARY KEY (year, month)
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

-- Water reserve of each municipality per year (MITECO reservoir bulletin),
-- and its estimated public water use (INE rates x population, filled in by
-- the warehouse build).
CREATE TABLE IF NOT EXISTS fact_water (
    municipality_code          VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                       INTEGER    NOT NULL,
    water_availability_hm3     DOUBLE,
    reservoir_fill_pct         DOUBLE,
    hydrological_drought       BOOLEAN,
    municipal_water_use_hm3    DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

-- Reservoirs within reach of each municipality (MITECO).
CREATE TABLE IF NOT EXISTS fact_reservoir_access (
    municipality_code             VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    nearest_reservoir_km          DOUBLE,
    nearest_reservoir_name        VARCHAR,
    reservoirs_within_100km       INTEGER,
    reservoir_capacity_100km_hm3  DOUBLE
);

-- Status of the water bodies around each municipality (MITECO, river basin
-- management plans 2022-2027).
CREATE TABLE IF NOT EXISTS fact_water_status (
    municipality_code           VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    river_basin_district        VARCHAR,
    surface_water_bodies_25km   INTEGER,
    surface_water_good_pct      DOUBLE,
    groundwater_bodies          INTEGER,
    aquifer_overexploited       BOOLEAN,
    groundwater_good_status     BOOLEAN
);

-- Public water supply per region, in liters per inhabitant and day (INE).
CREATE TABLE IF NOT EXISTS fact_water_supply_region (
    region_code                        VARCHAR(2) NOT NULL REFERENCES dim_region (region_code),
    year                               INTEGER    NOT NULL,
    supplied_l_per_inhabitant_day      DOUBLE,
    distributed_l_per_inhabitant_day   DOUBLE,
    households_l_per_inhabitant_day    DOUBLE,
    real_losses_pct                    DOUBLE,
    PRIMARY KEY (region_code, year)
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

-- Share of households covered by each fixed and mobile broadband technology
-- in June of each year (SETELECO), in % (0-100).
CREATE TABLE IF NOT EXISTS fact_broadband_coverage (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    ftth_coverage_pct       DOUBLE,   -- fiber to the home
    coverage_100mbps_pct    DOUBLE,   -- fixed networks of at least 100 Mbps
    coverage_1gbps_pct      DOUBLE,   -- fixed networks of at least 1 Gbps
    coverage_4g_pct         DOUBLE,
    coverage_5g_pct         DOUBLE,
    coverage_5g_35ghz_pct   DOUBLE,   -- 5G in the 3.5 GHz band
    PRIMARY KEY (municipality_code, year)
);

-- Distances from each municipality to the digital infrastructure: the
-- long-haul fiber backbone (electrified railways, IGN), Internet exchange
-- points and data centers (PeeringDB) and international submarine cable
-- landings (TeleGeography).
CREATE TABLE IF NOT EXISTS fact_telecom (
    municipality_code           VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    nearest_backbone_km         DOUBLE,   -- nearest electrified railway, a fiber backbone corridor
    nearest_ixp_km              DOUBLE,   -- nearest Internet exchange point
    nearest_ixp_name            VARCHAR,
    nearest_major_hub_km        DOUBLE,   -- nearest IXP with at least 50 networks
    nearest_major_hub_name      VARCHAR,
    nearest_data_center_km      DOUBLE,   -- nearest colocation facility
    nearest_data_center_name    VARCHAR,
    data_centers_50km           INTEGER,
    network_presences_50km      INTEGER,  -- networks present in the data centers within 50 km
    nearest_cable_landing_km    DOUBLE,   -- nearest international submarine cable landing
    nearest_cable_landing_name  VARCHAR
);

-- Distances from each municipality to the high-capacity road network,
-- commercial airports and ports of general interest (IGN).
CREATE TABLE IF NOT EXISTS fact_transport (
    municipality_code       VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    nearest_highway_km      DOUBLE,
    nearest_airport_km      DOUBLE,
    nearest_airport_name    VARCHAR,
    nearest_port_km         DOUBLE,
    nearest_port_name       VARCHAR,
    logistics_access_index  DOUBLE
);

-- Urban land of each municipality in the Catastro's municipal statistics:
-- plots, vacant plots by size, industrial use and cadastral land value.
-- The Basque Country and Navarre keep their own cadastres and have no rows.
CREATE TABLE IF NOT EXISTS fact_land (
    municipality_code           VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    cadastre_year               INTEGER,  -- register on 31 December of the previous year
    urban_land_km2              DOUBLE,
    urban_plots                 INTEGER,
    vacant_plots                INTEGER,  -- urban plots without buildings (solares)
    vacant_land_ha              DOUBLE,
    vacant_plots_1000_10000m2   INTEGER,
    vacant_plots_over_1ha       INTEGER,
    industrial_properties       INTEGER,
    industrial_share_pct        DOUBLE,   -- share of all urban properties
    land_cadastral_value_eur_m2 DOUBLE,   -- cadastral (tax) value of urban land, below market price
    cadastral_valuation_year    INTEGER   -- year of the municipality's last cadastral valuation
);

-- River flood risk (MITECO SNCZI, 100-year and 500-year floods) and seismic
-- hazard (ESHM20 peak ground acceleration, 475-year return period).
CREATE TABLE IF NOT EXISTS fact_natural_hazards (
    municipality_code           VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    flood_risk_areas            INTEGER,  -- areas of potential significant flood risk (ARPSI)
    flood_population_t100       INTEGER,  -- inhabitants in the 100-year flood zone
    flood_population_t100_pct   DOUBLE,
    flood_risk_area_t100_km2    DOUBLE,
    flood_population_t500       INTEGER,
    flood_population_t500_pct   DOUBLE,
    seismic_pga_475_g           DOUBLE,   -- peak ground acceleration on rock, in g
    seismic_hazard_band         VARCHAR   -- low, moderate, high or very high (NCSE-02 limits)
);

-- Household income (INE ADRH) and active companies (INE DIRCE) per
-- municipality and year. INE publishes no municipal GDP; the gross income per
-- person is the closest official measure of the municipal economy.
CREATE TABLE IF NOT EXISTS fact_socioeconomic (
    municipality_code               VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                            INTEGER    NOT NULL,
    net_income_per_person_eur       DOUBLE,
    gross_income_per_person_eur     DOUBLE,
    net_income_per_household_eur    DOUBLE,
    median_income_per_unit_eur      DOUBLE,   -- median income per consumption unit
    companies                       INTEGER,  -- active companies on 1 January, by head office
    industry_companies              INTEGER,
    ict_companies                   INTEGER,  -- information and communications (CNAE section J)
    companies_per_1000_inhabitants  DOUBLE,   -- derived in the warehouse build
    PRIMARY KEY (municipality_code, year)
);

-- Age and household structure of the population (INE ADRH).
CREATE TABLE IF NOT EXISTS fact_population_structure (
    municipality_code               VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                            INTEGER    NOT NULL,
    mean_age                        DOUBLE,
    under_18_pct                    DOUBLE,
    aged_65_plus_pct                DOUBLE,
    household_size                  DOUBLE,
    single_person_households_pct    DOUBLE,
    PRIMARY KEY (municipality_code, year)
);

-- Highest level of education completed by residents aged 15 or over
-- (Population and Housing Census 2021), in %.
CREATE TABLE IF NOT EXISTS fact_education (
    municipality_code       VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    census_year             INTEGER,
    primary_or_less_pct     DOUBLE,
    lower_secondary_pct     DOUBLE,
    upper_secondary_pct     DOUBLE,
    higher_education_pct    DOUBLE
);

-- Registered unemployment (SEPE): mean of the monthly figures each file
-- publishes (11 in 2020). Months that SEPE hides as "<5" count as 2.5.
CREATE TABLE IF NOT EXISTS fact_unemployment (
    municipality_code       VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    year                    INTEGER    NOT NULL,
    registered_unemployed   DOUBLE,
    months_below_five       INTEGER,  -- months hidden as "<5" and estimated
    PRIMARY KEY (municipality_code, year)
);

-- Protected land (MITECO): share and area of each municipality inside the
-- Natura 2000 network and inside protected natural areas, sampled on a grid,
-- and the distance from its centroid to the nearest Natura 2000 site.
CREATE TABLE IF NOT EXISTS fact_environment (
    municipality_code           VARCHAR(5) PRIMARY KEY REFERENCES dim_municipality (municipality_code),
    natura2000_share_pct        DOUBLE,
    natura2000_area_km2         DOUBLE,
    nearest_natura2000_km       DOUBLE,   -- 0 when the centroid lies inside a site
    nearest_natura2000_name     VARCHAR,
    protected_area_share_pct    DOUBLE,
    protected_area_km2          DOUBLE
);

-- Carbon footprint of electricity generation per region and year (REE).
-- Emissions apply each technology's national emission factor to the
-- region's generation; the system intensity is that of the electricity
-- system the region belongs to (peninsular, Balearic, Canary, Ceuta, Melilla).
CREATE TABLE IF NOT EXISTS fact_emissions_region (
    region_code                     VARCHAR(2) NOT NULL REFERENCES dim_region (region_code),
    year                            INTEGER    NOT NULL,
    low_carbon_share_pct            DOUBLE,   -- generation without CO2-equivalent emissions
    co2_emissions_t                 DOUBLE,
    co2_intensity_t_per_mwh         DOUBLE,
    system_co2_intensity_t_per_mwh  DOUBLE,
    PRIMARY KEY (region_code, year)
);

-- ---------------------------------------------------------------------------
-- Facts: model outputs
-- ---------------------------------------------------------------------------

-- Viability of each municipality for a data center (models/viability.py).
-- The domain scores (0-100) rank each municipality against all others; the
-- suitability score is their weighted mean; the market-fit score is the
-- percentile of the LightGBM model trained on where data centers already
-- are; the viability score blends the two.
CREATE TABLE IF NOT EXISTS fact_viability_score (
    municipality_code   VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    model_version       VARCHAR    NOT NULL,
    scored_at           TIMESTAMP  NOT NULL,
    viability_score     DOUBLE     NOT NULL,  -- 0 to 100
    viability_rank      INTEGER,              -- 1 = most viable
    suitability_score   DOUBLE,
    market_fit_score    DOUBLE,
    market_probability  DOUBLE,               -- model output, 0 to 1
    energy_score        DOUBLE,
    water_score         DOUBLE,
    climate_score       DOUBLE,
    connectivity_score  DOUBLE,
    land_score          DOUBLE,
    risk_score          DOUBLE,
    socioeconomic_score DOUBLE,
    environmental_score DOUBLE,
    data_centers        INTEGER,              -- PeeringDB facilities in the municipality
    PRIMARY KEY (municipality_code, model_version)
);

-- Why the model scores each municipality as it does: the SHAP contribution
-- of every feature to the model's log-odds (positive raises the market fit).
CREATE TABLE IF NOT EXISTS fact_viability_drivers (
    municipality_code   VARCHAR(5) NOT NULL REFERENCES dim_municipality (municipality_code),
    model_version       VARCHAR    NOT NULL,
    feature             VARCHAR    NOT NULL,
    domain              VARCHAR    NOT NULL,
    feature_value       DOUBLE,
    shap_value          DOUBLE     NOT NULL,
    PRIMARY KEY (municipality_code, model_version, feature)
);

-- Ten-year forecasts of the variables that drive a data center's operation
-- (models/forecast.py). period is the first day of the month or year;
-- scope_code is 'ES' (Spain), a region code or 'PEN' (the peninsular
-- electricity system). value is the median forecast, with the bounds of
-- its 80 % and 95 % prediction intervals.
CREATE TABLE IF NOT EXISTS fact_forecast (
    variable            VARCHAR    NOT NULL,  -- e.g. electricity_demand_mwh, population
    scope_code          VARCHAR    NOT NULL,
    frequency           VARCHAR    NOT NULL,  -- 'month' or 'year'
    period              DATE       NOT NULL,
    model_version       VARCHAR    NOT NULL,
    method              VARCHAR    NOT NULL,  -- the method kept by the backtest
    specification       VARCHAR,              -- e.g. ETS(A,Ad,A) or SARIMA(1, 0, 1)(0, 1, 1)[12]
    value               DOUBLE     NOT NULL,
    lower_80            DOUBLE,
    upper_80            DOUBLE,
    lower_95            DOUBLE,
    upper_95            DOUBLE,
    PRIMARY KEY (variable, scope_code, frequency, period, model_version)
);

-- Rolling-origin backtest of every candidate method: mean absolute
-- percentage error and how often the intervals contained the actual value.
CREATE TABLE IF NOT EXISTS fact_forecast_accuracy (
    series_group        VARCHAR    NOT NULL,
    variable            VARCHAR    NOT NULL,
    frequency           VARCHAR    NOT NULL,
    method              VARCHAR    NOT NULL,
    mape_pct            DOUBLE,               -- NULL when the method failed
    coverage_80_pct     DOUBLE,
    coverage_95_pct     DOUBLE,
    forecasts           INTEGER    NOT NULL,  -- forecasts compared with actual values
    selected            BOOLEAN    NOT NULL,
    model_version       VARCHAR    NOT NULL,
    PRIMARY KEY (series_group, method, model_version)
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

-- Water situation of each municipality: averages of the last ten years of
-- reservoir data, drought frequency, latest estimated use and water bodies.
-- water_stress_index is the share of nearby reservoir capacity that is empty
-- on average (0 = always full, 1 = always empty).
CREATE OR REPLACE VIEW water_profile AS
WITH reserve AS (
    SELECT
        municipality_code,
        MIN(year)                                    AS period_start,
        MAX(year)                                    AS period_end,
        ROUND(AVG(water_availability_hm3), 1)        AS water_availability_hm3,
        ROUND(AVG(reservoir_fill_pct), 1)            AS reservoir_fill_pct,
        ROUND(1 - AVG(reservoir_fill_pct) / 100, 3)  AS water_stress_index,
        CAST(SUM(CASE WHEN hydrological_drought THEN 1 ELSE 0 END) AS INTEGER) AS drought_years_10y
    FROM fact_water
    WHERE reservoir_fill_pct IS NOT NULL
    GROUP BY municipality_code
),
latest_use AS (
    SELECT municipality_code, municipal_water_use_hm3
    FROM fact_water
    WHERE municipal_water_use_hm3 IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
)
SELECT
    m.municipality_code,
    r.period_start,
    r.period_end,
    r.water_availability_hm3,
    r.reservoir_fill_pct,
    r.water_stress_index,
    r.drought_years_10y,
    u.municipal_water_use_hm3,
    a.nearest_reservoir_km,
    a.nearest_reservoir_name,
    a.reservoir_capacity_100km_hm3,
    s.river_basin_district,
    s.surface_water_good_pct,
    s.aquifer_overexploited,
    s.groundwater_good_status
FROM dim_municipality AS m
LEFT JOIN reserve AS r ON r.municipality_code = m.municipality_code
LEFT JOIN latest_use AS u ON u.municipality_code = m.municipality_code
LEFT JOIN fact_reservoir_access AS a ON a.municipality_code = m.municipality_code
LEFT JOIN fact_water_status AS s ON s.municipality_code = m.municipality_code;


-- Connectivity of each municipality: coverage in the latest year with data
-- and access to the digital infrastructure.
CREATE OR REPLACE VIEW telecom_profile AS
WITH latest AS (SELECT MAX(year) AS year FROM fact_broadband_coverage)
SELECT
    m.municipality_code,
    latest.year                 AS coverage_year,
    c.ftth_coverage_pct,
    c.coverage_100mbps_pct,
    c.coverage_1gbps_pct,
    c.coverage_4g_pct,
    c.coverage_5g_pct,
    c.coverage_5g_35ghz_pct,
    t.nearest_backbone_km,
    t.nearest_ixp_km,
    t.nearest_ixp_name,
    t.nearest_major_hub_km,
    t.nearest_major_hub_name,
    t.nearest_data_center_km,
    t.nearest_data_center_name,
    t.data_centers_50km,
    t.network_presences_50km,
    t.nearest_cable_landing_km,
    t.nearest_cable_landing_name
FROM dim_municipality AS m
CROSS JOIN latest
LEFT JOIN fact_broadband_coverage AS c
    ON c.municipality_code = m.municipality_code AND c.year = latest.year
LEFT JOIN fact_telecom AS t
    ON t.municipality_code = m.municipality_code;

-- Land and natural hazards of each municipality, for the models and the
-- simulator.
CREATE OR REPLACE VIEW land_profile AS
SELECT
    m.municipality_code,
    l.cadastre_year,
    l.urban_land_km2,
    l.vacant_plots,
    l.vacant_land_ha,
    l.vacant_plots_over_1ha,
    l.industrial_properties,
    l.industrial_share_pct,
    l.land_cadastral_value_eur_m2,
    h.flood_risk_areas,
    h.flood_population_t100,
    h.flood_population_t100_pct,
    h.flood_population_t500_pct,
    h.seismic_pga_475_g,
    h.seismic_hazard_band
FROM dim_municipality AS m
LEFT JOIN fact_land AS l ON l.municipality_code = m.municipality_code
LEFT JOIN fact_natural_hazards AS h ON h.municipality_code = m.municipality_code;

-- Demographic and socioeconomic situation of each municipality in the latest
-- year with data for each source.
CREATE OR REPLACE VIEW socioeconomic_profile AS
WITH latest_income AS (
    SELECT * FROM fact_socioeconomic WHERE net_income_per_person_eur IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
),
latest_companies AS (
    SELECT * FROM fact_socioeconomic WHERE companies IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
),
latest_demographics AS (
    SELECT * FROM fact_demographics WHERE population IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
),
latest_unemployment AS (
    SELECT * FROM fact_demographics WHERE unemployment_rate_pct IS NOT NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
),
latest_structure AS (
    SELECT * FROM fact_population_structure
    QUALIFY ROW_NUMBER() OVER (PARTITION BY municipality_code ORDER BY year DESC) = 1
)
SELECT
    m.municipality_code,
    d.year                              AS population_year,
    d.population,
    d.population_change_pct,
    s.mean_age,
    s.aged_65_plus_pct,
    u.year                              AS unemployment_year,
    u.unemployment_rate_pct,
    e.higher_education_pct,
    i.year                              AS income_year,
    i.net_income_per_person_eur,
    i.gross_income_per_person_eur,
    c.year                              AS companies_year,
    c.companies,
    c.ict_companies,
    c.companies_per_1000_inhabitants
FROM dim_municipality AS m
LEFT JOIN latest_demographics AS d ON d.municipality_code = m.municipality_code
LEFT JOIN latest_structure AS s ON s.municipality_code = m.municipality_code
LEFT JOIN latest_unemployment AS u ON u.municipality_code = m.municipality_code
LEFT JOIN fact_education AS e ON e.municipality_code = m.municipality_code
LEFT JOIN latest_income AS i ON i.municipality_code = m.municipality_code
LEFT JOIN latest_companies AS c ON c.municipality_code = m.municipality_code;

-- Environmental constraints and carbon footprint of each municipality:
-- protected land, the share of urban land, and the carbon intensity of its
-- region's generation and electricity system in the latest year.
CREATE OR REPLACE VIEW environmental_profile AS
WITH latest AS (SELECT MAX(year) AS year FROM fact_emissions_region)
SELECT
    m.municipality_code,
    latest.year                         AS carbon_year,
    e.natura2000_share_pct,
    e.natura2000_area_km2,
    e.nearest_natura2000_km,
    e.nearest_natura2000_name,
    e.protected_area_share_pct,
    e.protected_area_km2,
    -- Capped at 100: the cadastral and the official areas differ slightly.
    CASE WHEN m.area_km2 > 0 AND l.urban_land_km2 IS NOT NULL
        THEN ROUND(LEAST(100.0, 100 * l.urban_land_km2 / m.area_km2), 2) END
                                        AS urban_land_share_pct,
    c.low_carbon_share_pct              AS region_low_carbon_share_pct,
    c.co2_intensity_t_per_mwh           AS region_co2_intensity_t_per_mwh,
    c.system_co2_intensity_t_per_mwh
FROM dim_municipality AS m
CROSS JOIN latest
LEFT JOIN fact_environment AS e ON e.municipality_code = m.municipality_code
LEFT JOIN fact_land AS l ON l.municipality_code = m.municipality_code
LEFT JOIN fact_emissions_region AS c ON c.region_code = m.region_code AND c.year = latest.year;

-- Ten-year electricity demand of each municipality: its region's yearly
-- forecast times the municipality's share of the regional consumption in
-- the latest year (the same population-based split as fact_energy).
CREATE OR REPLACE VIEW municipal_demand_forecast AS
WITH latest AS (SELECT MAX(year) AS year FROM fact_energy),
shares AS (
    SELECT
        e.municipality_code,
        m.region_code,
        e.electricity_consumption_mwh
            / SUM(e.electricity_consumption_mwh) OVER (PARTITION BY m.region_code) AS regional_share
    FROM fact_energy AS e
    JOIN latest ON e.year = latest.year
    JOIN dim_municipality AS m ON m.municipality_code = e.municipality_code
    WHERE e.electricity_consumption_mwh IS NOT NULL
)
SELECT
    s.municipality_code,
    YEAR(f.period)                      AS year,
    f.model_version,
    f.value * s.regional_share          AS demand_mwh,
    f.lower_80 * s.regional_share       AS lower_80_mwh,
    f.upper_80 * s.regional_share       AS upper_80_mwh,
    f.lower_95 * s.regional_share       AS lower_95_mwh,
    f.upper_95 * s.regional_share       AS upper_95_mwh
FROM shares AS s
JOIN fact_forecast AS f
    ON f.scope_code = s.region_code
    AND f.variable = 'electricity_demand_mwh'
    AND f.frequency = 'year';
