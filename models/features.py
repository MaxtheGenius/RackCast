"""Feature table: one row per municipality with every indicator the models use.

The table is read from the Data Warehouse views (energy, water, climate,
telecommunications, land and risks, socioeconomic and environmental
profiles) plus the transport facts, so the models always use the same
cleaned figures as the dashboards.

``FEATURES`` is the catalogue of indicators: the domain each belongs to,
whether a higher value is better for a data center, its weight inside its
domain for the suitability score, and whether the machine learning model
uses it. Indicators derived from where data centers and Internet exchanges
already are (PeeringDB) describe the outcome the model learns, so the model
leaves them out to avoid target leakage; the suitability score keeps them,
because being close to that ecosystem does make a site more viable.

Usage:
    python -m models.features   # writes data/processed/model_features.parquet and .csv
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from etl.config import PROCESSED_DIR, WAREHOUSE_PATH
from etl.utils import get_logger, write_parquet

logger = get_logger("features")

FEATURES_PARQUET_PATH = PROCESSED_DIR / "model_features.parquet"
FEATURES_CSV_PATH = PROCESSED_DIR / "model_features.csv"


@dataclass(frozen=True)
class Feature:
    """One indicator of the feature table."""

    name: str
    domain: str
    label: str
    higher_is_better: bool | None  # None: not scored, only used by the model
    index_weight: float = 0.0  # weight inside its domain for the suitability score
    in_model: bool = True


DOMAINS = (
    "energy",
    "connectivity",
    "water",
    "climate",
    "land",
    "risk",
    "socioeconomic",
    "environmental",
)

FEATURES: tuple[Feature, ...] = (
    # Energy: access to the transmission grid and the regional power balance.
    Feature("nearest_400kv_substation_km", "energy", "Distance to a 400 kV substation (km)", False, 0.35),
    Feature("nearest_substation_km", "energy", "Distance to a transmission substation (km)", False, 0.20),
    Feature("substations_within_25km", "energy", "Transmission substations within 25 km", True, 0.15),
    Feature("max_voltage_within_25km_kv", "energy", "Highest voltage within 25 km (kV)", True, 0.10),
    Feature("region_renewable_share_pct", "energy", "Renewable share of regional generation (%)", True, 0.10),
    Feature("region_generation_demand_ratio", "energy", "Regional generation over demand", True, 0.10),
    # Connectivity and access.
    Feature("nearest_ixp_km", "connectivity", "Distance to an Internet exchange (km)", False, 0.20, in_model=False),
    Feature("data_centers_50km", "connectivity", "Data centers within 50 km", True, 0.10, in_model=False),
    Feature("nearest_backbone_km", "connectivity", "Distance to the fiber backbone (km)", False, 0.15),
    Feature("ftth_coverage_pct", "connectivity", "Fiber to the home coverage (%)", True, 0.15),
    Feature("coverage_1gbps_pct", "connectivity", "1 Gbps coverage (%)", True, 0.10),
    Feature("coverage_5g_pct", "connectivity", "5G coverage (%)", True, 0.05),
    Feature("nearest_cable_landing_km", "connectivity", "Distance to a submarine cable landing (km)", False, 0.10),
    Feature("nearest_highway_km", "connectivity", "Distance to a motorway (km)", False, 0.10),
    Feature("nearest_airport_km", "connectivity", "Distance to an airport (km)", False, 0.05),
    # Water availability and stress.
    Feature("water_stress_index", "water", "Water stress index (0-1)", False, 0.30),
    Feature("drought_years_10y", "water", "Years in hydrological drought (of 10)", False, 0.20),
    Feature("reservoir_capacity_100km_hm3", "water", "Reservoir capacity within 100 km (hm³)", True, 0.20),
    Feature("surface_water_good_pct", "water", "Nearby surface water in good status (%)", True, 0.15),
    Feature("aquifer_overexploited", "water", "Over an overexploited aquifer", False, 0.15),
    # Climate: cooling needs.
    Feature("mean_temperature_c", "climate", "Mean temperature (°C)", False, 0.60),
    Feature("extreme_heat_days", "climate", "Days reaching 35 °C per year", False, 0.40),
    Feature("relative_humidity_pct", "climate", "Relative humidity (%)", None),
    # Land: available, industrial and affordable plots.
    Feature("vacant_plots_over_1ha", "land", "Vacant urban plots over 1 ha", True, 0.35),
    Feature("vacant_land_ha", "land", "Vacant urban land (ha)", True, 0.15),
    Feature("industrial_share_pct", "land", "Industrial share of urban properties (%)", True, 0.25),
    Feature("land_cadastral_value_eur_m2", "land", "Cadastral land value (EUR/m²)", False, 0.25),
    Feature("urban_land_share_pct", "land", "Urban share of the municipal area (%)", None),
    # Natural risks.
    Feature("flood_population_t100_pct", "risk", "Population in the 100-year flood zone (%)", False, 0.30),
    Feature("flood_population_t500_pct", "risk", "Population in the 500-year flood zone (%)", False, 0.20),
    Feature("seismic_pga_475_g", "risk", "Seismic peak ground acceleration, 475 years (g)", False, 0.50),
    # Socioeconomic context: talent, demand and economic fabric.
    Feature("population", "socioeconomic", "Population", True, 0.20),
    Feature("population_density_km2", "socioeconomic", "Population density (inhabitants/km²)", None),
    Feature("population_change_pct", "socioeconomic", "Population change over 10 years (%)", None),
    Feature("higher_education_pct", "socioeconomic", "Residents with higher education (%)", True, 0.25),
    Feature("ict_companies", "socioeconomic", "Information and communications companies", True, 0.20),
    Feature("companies_per_1000_inhabitants", "socioeconomic", "Companies per 1,000 inhabitants", True, 0.20),
    Feature("net_income_per_person_eur", "socioeconomic", "Net income per person (EUR)", True, 0.15),
    Feature("unemployment_rate_pct", "socioeconomic", "Registered unemployment rate (%)", None),
    # Environmental constraints and carbon footprint.
    Feature("natura2000_share_pct", "environmental", "Area in the Natura 2000 network (%)", False, 0.35),
    Feature("protected_area_share_pct", "environmental", "Area in protected natural areas (%)", False, 0.15),
    Feature("nearest_natura2000_km", "environmental", "Distance to a Natura 2000 site (km)", True, 0.20),
    Feature("system_co2_intensity_t_per_mwh", "environmental", "Carbon intensity of the grid (t CO2/MWh)", False, 0.30),
)

FEATURE_NAMES = [feature.name for feature in FEATURES]
MODEL_FEATURES = [feature.name for feature in FEATURES if feature.in_model]
INDEX_FEATURES = [feature for feature in FEATURES if feature.index_weight > 0]
DOMAIN_OF = {feature.name: feature.domain for feature in FEATURES}
LABEL_OF = {feature.name: feature.label for feature in FEATURES}

# Identification columns kept next to the features.
ID_COLUMNS = [
    "municipality_code",
    "municipality_name",
    "province_code",
    "region_code",
    "latitude",
    "longitude",
    "area_km2",
]

# Population band whose ICT share of companies estimates the share of the
# smaller municipalities, where INE does not publish companies by sector.
ICT_REFERENCE_POPULATION = (5_000, 10_000)

PROFILES_QUERY = """
SELECT
    m.municipality_code,
    m.municipality_display_name AS municipality_name,
    m.province_code,
    m.region_code,
    m.latitude,
    m.longitude,
    m.area_km2,
    e.nearest_400kv_substation_km,
    e.nearest_substation_km,
    e.substations_within_25km,
    e.max_voltage_within_25km_kv,
    e.region_renewable_share_pct,
    e.region_generation_demand_ratio,
    t.nearest_ixp_km,
    t.data_centers_50km,
    t.nearest_backbone_km,
    t.ftth_coverage_pct,
    t.coverage_1gbps_pct,
    t.coverage_5g_pct,
    t.nearest_cable_landing_km,
    tr.nearest_highway_km,
    tr.nearest_airport_km,
    w.water_stress_index,
    w.drought_years_10y,
    w.reservoir_capacity_100km_hm3,
    w.surface_water_good_pct,
    w.aquifer_overexploited,
    c.mean_temperature_c,
    c.extreme_heat_days,
    c.relative_humidity_pct,
    l.vacant_plots_over_1ha,
    l.vacant_land_ha,
    l.industrial_share_pct,
    l.land_cadastral_value_eur_m2,
    v.urban_land_share_pct,
    l.flood_population_t100_pct,
    l.flood_population_t500_pct,
    l.seismic_pga_475_g,
    s.population,
    s.population_change_pct,
    s.higher_education_pct,
    s.companies,
    s.ict_companies,
    s.companies_per_1000_inhabitants,
    s.net_income_per_person_eur,
    s.unemployment_rate_pct,
    v.natura2000_share_pct,
    v.protected_area_share_pct,
    v.nearest_natura2000_km,
    v.system_co2_intensity_t_per_mwh
FROM dim_municipality AS m
LEFT JOIN energy_profile AS e ON e.municipality_code = m.municipality_code
LEFT JOIN telecom_profile AS t ON t.municipality_code = m.municipality_code
LEFT JOIN fact_transport AS tr ON tr.municipality_code = m.municipality_code
LEFT JOIN water_profile AS w ON w.municipality_code = m.municipality_code
LEFT JOIN climate_normals AS c ON c.municipality_code = m.municipality_code
LEFT JOIN land_profile AS l ON l.municipality_code = m.municipality_code
LEFT JOIN socioeconomic_profile AS s ON s.municipality_code = m.municipality_code
LEFT JOIN environmental_profile AS v ON v.municipality_code = m.municipality_code
ORDER BY m.municipality_code
"""


def load_profiles(connection) -> pd.DataFrame:
    """Read one row per municipality from the warehouse views."""
    return connection.execute(PROFILES_QUERY).df()


def estimate_ict_companies(frame: pd.DataFrame) -> pd.Series:
    """Information and communications companies, estimated where INE hides them.

    INE publishes companies by sector only for municipalities over 5,000
    inhabitants. Below that, the count is estimated as the municipality's
    total companies times the ICT share of the municipalities between 5,000
    and 10,000 inhabitants; where even the total is hidden (very small
    municipalities), it is taken as zero.
    """
    ict = frame["ict_companies"].astype(float)
    companies = frame["companies"].astype(float)
    reference = ict.notna() & companies.notna() & frame["population"].between(*ICT_REFERENCE_POPULATION)
    share = ict[reference].sum() / companies[reference].sum() if reference.any() else 0.0
    estimate = (companies * share).fillna(0.0)
    return ict.fillna(estimate)


def build_features(profiles: pd.DataFrame) -> pd.DataFrame:
    """Clean types and derive the indicators that combine several columns."""
    frame = profiles.copy()
    frame["ict_companies"] = estimate_ict_companies(frame)
    frame["population_density_km2"] = frame["population"] / frame["area_km2"].where(frame["area_km2"] > 0)
    # Booleans become 0/1 so that the models and the scores can use them.
    frame["aquifer_overexploited"] = frame["aquifer_overexploited"].astype("Float64").astype(float)
    for name in FEATURE_NAMES:
        frame[name] = pd.to_numeric(frame[name], errors="coerce").astype(float)
    return frame[ID_COLUMNS + FEATURE_NAMES].reset_index(drop=True)


def load_feature_table(warehouse_path: Path = WAREHOUSE_PATH) -> pd.DataFrame:
    """The feature table, read from the warehouse file."""
    if not warehouse_path.exists():
        raise FileNotFoundError(f"{warehouse_path} not found. Run python -m etl.run_pipeline first.")
    import duckdb

    with duckdb.connect(str(warehouse_path), read_only=True) as connection:
        return build_features(load_profiles(connection))


def missing_summary(features: pd.DataFrame) -> pd.DataFrame:
    """Share of municipalities without each indicator, by domain."""
    summary = pd.DataFrame(
        {
            "feature": FEATURE_NAMES,
            "domain": [DOMAIN_OF[name] for name in FEATURE_NAMES],
            "missing_pct": [round(100 * features[name].isna().mean(), 2) for name in FEATURE_NAMES],
        }
    )
    return summary.sort_values(["missing_pct", "feature"], ascending=[False, True], ignore_index=True)


def save_features(features: pd.DataFrame) -> tuple[Path, Path]:
    """Save the feature table as Parquet and as CSV (for spreadsheets)."""
    FEATURES_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    features.to_csv(FEATURES_CSV_PATH, index=False, encoding="utf-8")
    return write_parquet(features, FEATURES_PARQUET_PATH), FEATURES_CSV_PATH


if __name__ == "__main__":
    table = load_feature_table()
    save_features(table)
    logger.info("Feature table: %d municipalities, %d features", len(table), len(FEATURE_NAMES))
