"""Tests for the scenario simulator (models/simulator.py).

Most tests use small synthetic tables, so they need no Data Warehouse; the
last one runs on the real warehouse when it has been built.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from etl.config import WAREHOUSE_PATH
from models import simulator as sim
from models.viability import DOMAIN_WEIGHTS

DOMAINS = list(DOMAIN_WEIGHTS)


def _forecast(years, value, spread=0.1) -> pd.DataFrame:
    """Yearly forecast table with a constant value and symmetric intervals."""
    index = pd.Index(list(years), name="year")
    return pd.DataFrame(
        {
            "value": float(value),
            "lower_80": value * (1 - spread),
            "upper_80": value * (1 + spread),
            "lower_95": value * (1 - 2 * spread),
            "upper_95": value * (1 + 2 * spread),
        },
        index=index,
    )


def _municipalities() -> pd.DataFrame:
    """Three municipalities: a good site, a dry one and an isolated one."""
    frame = pd.DataFrame(
        {
            "municipality": ["Good", "Dry", "Remote"],
            "province_code": ["01", "02", "03"],
            "region_code": ["07", "01", "05"],
            "latitude": [42.0, 37.0, 28.0],
            "longitude": [-5.0, -3.0, -15.0],
            "data_centers": [0, 0, 0],
            "population": [100_000, 20_000, 500],
            "market_fit_score": [80.0, 60.0, 10.0],
            "region_demand_mwh": [13e6, 41e6, 9e6],
            "max_voltage_within_25km_kv": [400, 220, 0],
            "water_stress_index": [0.2, 0.6, pd.NA],
            "drought_years_10y": [1, 6, pd.NA],
            "aquifer_overexploited": pd.array([False, True, pd.NA], dtype="boolean"),
            "municipal_water_use_hm3": [10.0, 0.5, 0.03],
            "vacant_land_ha": [100.0, 10.0, 0.0],
            "land_cadastral_value_eur_m2": [50.0, 20.0, 5.0],
            "flood_population_t100_pct": [0.0, 2.0, pd.NA],
            "seismic_hazard_band": ["low", "very high", pd.NA],
            "natura2000_share_pct": [5.0, 60.0, 0.0],
            "protected_area_share_pct": [0.0, 20.0, 0.0],
            "nearest_natura2000_km": [10.0, 0.5, 30.0],
            "nearest_major_hub_km": [100.0, 300.0, 1600.0],
            "network_presences_50km": [5, 0, 0],
            "gross_income_per_person_eur": [15_000.0, 11_000.0, 9_000.0],
        },
        index=pd.Index(["24089", "04013", "35001"], name="municipality_code"),
    )
    for number, domain in enumerate(DOMAINS):
        frame[f"{domain}_score"] = [90.0 - number, 50.0 + number, 10.0]
    return frame


def _context() -> sim.Context:
    years = range(2026, 2036)
    towns = _municipalities()
    demand = pd.DataFrame(
        [(code, year, value, value * 0.9, value * 1.1)
         for code, value in zip(towns.index, [700_000.0, 50_000.0, 1_000.0], strict=True) for year in years],
        columns=["municipality_code", "year", "demand_mwh", "lower_95_mwh", "upper_95_mwh"],
    )
    intensity = pd.concat(
        [_forecast(years, value).reset_index().assign(system=system)
         for system, value in [("PEN", 0.09), ("05", 0.44)]],
        ignore_index=True,
    )
    regional = pd.concat(
        [_forecast(years, value).reset_index().assign(region_code=code)
         for code, value in [("07", 13e6), ("01", 41e6), ("05", 9e6)]],
        ignore_index=True,
    )
    return sim.Context(
        municipalities=towns,
        municipal_demand=demand,
        price=_forecast(years, 80.0, spread=0.3),
        intensity=intensity,
        regional_demand=regional,
    )


# --------------------------------------------------------------------------
# Data center balance
# --------------------------------------------------------------------------


def test_balance_of_the_default_data_center() -> None:
    flows = sim.balance(sim.DataCenter())
    assert flows.energy_mwh == pytest.approx(20 * 1.3 * 8760 * 0.8)
    assert flows.it_energy_mwh == pytest.approx(20 * 8760 * 0.8)
    assert flows.peak_mw == pytest.approx(26.0)
    # Adiabatic cooling: 0.5 liters per kWh of IT energy.
    assert flows.water_m3 == pytest.approx(flows.it_energy_mwh * 0.5)
    assert flows.grid_energy_mwh == flows.energy_mwh
    assert flows.renewable_covered_mwh == pytest.approx(flows.grid_energy_mwh / 2)
    assert flows.investment_eur == pytest.approx(20 * 9e6)


def test_given_values_override_the_derived_ones() -> None:
    center = sim.DataCenter(
        annual_consumption_mwh=100_000, water_liters_per_day=10_000, initial_investment_eur=1e8,
        operating_costs_eur_year=1e6, peak_power_mw=30,
    )
    flows = sim.balance(center)
    assert flows.energy_mwh == 100_000
    assert flows.water_m3 == pytest.approx(3_650)
    assert flows.investment_eur == 1e8
    assert flows.other_opex_eur == 1e6
    assert flows.peak_mw == 30


def test_own_generation_reduces_grid_energy_but_not_below_zero() -> None:
    flows = sim.balance(sim.DataCenter(own_solar_mw=10))
    assert flows.own_generation_mwh == pytest.approx(10 * 8760 * 0.20)
    assert flows.grid_energy_mwh == pytest.approx(flows.energy_mwh - flows.own_generation_mwh)
    huge = sim.balance(sim.DataCenter(own_wind_mw=1_000))
    assert huge.grid_energy_mwh == 0
    assert huge.own_generation_mwh == huge.energy_mwh


def test_tier_sets_the_derived_investment() -> None:
    costs = {tier: sim.balance(sim.DataCenter(tier=tier)).investment_eur for tier in sim.TIERS}
    assert costs["I"] < costs["II"] < costs["III"] < costs["IV"]
    assert costs["III"] == pytest.approx(20 * 9e6)
    # A given investment is kept whatever the tier.
    assert sim.balance(sim.DataCenter(tier="IV", initial_investment_eur=1e8)).investment_eur == 1e8


def test_traffic_sets_the_network_cost_and_data_volume() -> None:
    flows = sim.balance(sim.DataCenter(traffic_average_gbps=10, traffic_peak_gbps=40))
    # Transit on the 40 Gbps peak at 0.30 EUR per Mbps and month.
    assert flows.network_cost_eur == pytest.approx(40 * 1000 * 0.3 * 12)
    # 10 Gbps all year is 1.25 GB/s, about 39.4 PB.
    assert flows.data_transferred_pb == pytest.approx(10 * 1e9 / 8 * 8760 * 3600 / 1e15)


def test_design_checks_flag_inconsistent_infrastructure() -> None:
    checks = {item["key"]: item for item in sim.design_checks(sim.DataCenter())}
    assert checks["rack_density"]["value"] == pytest.approx(10.0)  # 20 MW on 2,000 racks
    assert checks["rack_density"]["status"] == "good"
    assert checks["server_power"]["value"] == pytest.approx(1000.0)
    assert checks["servers_per_rack"]["status"] == "good"
    assert "two independent grid feeds" in checks["redundancy"]["note"]
    assert checks["redundancy"]["value"] == 2 and checks["redundancy"]["status"] == "info"
    dense = {item["key"]: item for item in sim.design_checks(sim.DataCenter(racks=400, servers=40_000, cooling_type="air"))}
    assert dense["rack_density"]["status"] == "critical"  # 50 kW per rack with air cooling
    assert dense["servers_per_rack"]["status"] == "critical"  # 100 servers per rack
    immersion = {item["key"]: item for item in sim.design_checks(sim.DataCenter(racks=400, cooling_type="immersion"))}
    assert immersion["rack_density"]["status"] == "good"
    assert "single grid feed" in {item["key"]: item for item in sim.design_checks(sim.DataCenter(tier="II"))}["redundancy"]["note"]


def test_cooling_type_sets_the_water_use() -> None:
    water = {kind: sim.balance(sim.DataCenter(cooling_type=kind)).water_m3 for kind in sim.COOLING_TYPES}
    assert water["immersion"] < water["air"] < water["adiabatic"] < water["evaporative"]
    assert sim.balance(sim.DataCenter(wue_l_per_kwh=1.0)).wue_l_per_kwh == 1.0


@pytest.mark.parametrize(
    "changes",
    [
        {"pue": 0.9},
        {"utilization": 1.5},
        {"renewable_required_pct": 120},
        {"cooling_type": "liquid nitrogen"},
        {"tier": "V"},
        {"it_power_mw": 0},
        {"staff": -1},
        {"peak_power_mw": 5},
        {"traffic_peak_gbps": 10, "traffic_average_gbps": 20},
    ],
)
def test_invalid_inputs_are_rejected(changes) -> None:
    with pytest.raises(sim.SimulationError):
        sim.DataCenter(**changes).validate()


def test_with_values_rejects_unknown_inputs() -> None:
    assert sim.with_values(sim.DataCenter(), it_power_mw=5).it_power_mw == 5
    with pytest.raises(sim.SimulationError, match="unknown inputs"):
        sim.with_values(sim.DataCenter(), megawatts=5)


def test_with_values_turns_whole_floats_into_counts() -> None:
    center = sim.with_values(sim.DataCenter(), racks=1500.0, useful_life_years=20.0)
    assert center.racks == 1500 and isinstance(center.racks, int)
    assert sim.operating_years(2026, center.useful_life_years)[-1] == 2045


@pytest.mark.parametrize(
    "value, message",
    [("20", "a number"), (True, "a number"), (None, "a number"), ([1], "a number"),
     (float("nan"), "finite"), (float("inf"), "finite")],
)
def test_check_number_refuses_what_is_not_a_finite_number(value, message) -> None:
    with pytest.raises(sim.SimulationError, match=message):
        sim.check_number("x", value)
    sim.check_number("x", 2.5)
    sim.check_number("x", 3, integer=True)
    with pytest.raises(sim.SimulationError, match="whole number"):
        sim.check_number("x", 2.5, integer=True)


@pytest.mark.parametrize(
    "changes",
    [{"it_power_mw": "20"}, {"pue": None}, {"tier": 3}, {"racks": 2.5}, {"useful_life_years": 51},
     {"annual_consumption_mwh": float("inf")}, {"staff": True}],
)
def test_wrong_types_are_rejected(changes) -> None:
    with pytest.raises(sim.SimulationError):
        sim.DataCenter(**changes).validate()


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"discount_rate_pct": "7"}, "a number"),
        ({"electricity_pass_through": 1}, "true or false"),
        ({"wue_by_cooling": {"air": 0.1}}, "a value for each of"),
        ({"tier_investment_factor": {"I": 0.65, "II": 0.8, "III": 0, "IV": 1.3}}, "positive"),
        ({"solar_capacity_factor": 1.5}, "at most 1"),
        ({"electricity_tax_pct": 101}, "at most 100"),
        ({"fiber_route_factor": 0.5}, "below 1"),
        ({"fiber_km_per_ms": 0}, "positive"),
        ({"staff_cost_eur": -1}, "negative"),
    ],
)
def test_invalid_assumptions_are_rejected(changes, message) -> None:
    with pytest.raises(sim.SimulationError, match=message):
        sim.balance(sim.DataCenter(), sim.Assumptions(**changes))


def test_start_year_must_lie_within_the_forecasts() -> None:
    assert sim.check_start_year(2030, 2026) == 2030
    assert sim.check_start_year(2041.0, 2026) == 2041
    for year in (2025, 2042, 2030.5, "2030", True):
        with pytest.raises(sim.SimulationError, match="start_year"):
            sim.check_start_year(year, 2026)


# --------------------------------------------------------------------------
# Yearly outlook and financials
# --------------------------------------------------------------------------


def test_extend_forecast_holds_the_last_year() -> None:
    table = _forecast(range(2026, 2028), 10.0)
    extended = sim.extend_forecast(table, [2027, 2028, 2029])
    assert extended["value"].tolist() == [10.0, 10.0, 10.0]
    assert extended["extrapolated"].tolist() == [False, True, True]
    with pytest.raises(sim.SimulationError, match="before 2026"):
        sim.extend_forecast(table, [2025])


def test_yearly_outlook_costs_and_emissions() -> None:
    center = sim.DataCenter(useful_life_years=12)
    assumptions = sim.Assumptions()
    outlook = sim.yearly_outlook(
        center, _forecast(range(2026, 2036), 80.0, 0.3), _forecast(range(2026, 2036), 0.1), 2026, assumptions
    )
    flows = sim.balance(center)
    assert list(outlook.index) == list(range(2026, 2038))
    assert outlook["extrapolated"].sum() == 2
    tax = 1 + assumptions.electricity_tax_pct / 100
    assert outlook["electricity_cost_eur"].iloc[0] == pytest.approx(flows.grid_energy_mwh * (80 + 20) * tax)
    assert (outlook["electricity_cost_low_eur"] < outlook["electricity_cost_eur"]).all()
    assert (outlook["electricity_cost_eur"] < outlook["electricity_cost_high_eur"]).all()
    # Location-based emissions count all grid energy; the footprint only the
    # part not covered by renewable purchases (50 % by default).
    assert outlook["indirect_emissions_t"].iloc[0] == pytest.approx(flows.grid_energy_mwh * 0.1)
    assert outlook["carbon_footprint_t"].iloc[0] == pytest.approx(flows.grid_energy_mwh * 0.5 * 0.1)
    # With pass-through, customers refund the electricity: the cash flow is
    # rent minus staff, network and other costs.
    expected = flows.revenue_eur - flows.staff_cost_eur - flows.other_opex_eur - flows.network_cost_eur
    assert outlook["cash_flow_eur"].iloc[0] == pytest.approx(expected)


def test_without_pass_through_the_price_lowers_the_cash_flow() -> None:
    price, carbon = _forecast(range(2026, 2036), 80.0), _forecast(range(2026, 2036), 0.1)
    through = sim.yearly_outlook(sim.DataCenter(), price, carbon, 2026)
    all_in = sim.yearly_outlook(sim.DataCenter(), price, carbon, 2026, sim.Assumptions(electricity_pass_through=False))
    gap = through["cash_flow_eur"] - all_in["cash_flow_eur"]
    np.testing.assert_allclose(gap, through["electricity_cost_eur"])


def test_financials() -> None:
    outlook = pd.DataFrame({"cash_flow_eur": [40.0, 40.0, 40.0, 40.0]}, index=pd.Index([2026, 2027, 2028, 2029]))
    result = sim.financials(outlook, 100.0, discount_rate_pct=0)
    assert result["roi_pct"] == pytest.approx(60.0)
    assert result["payback_year"] == 2028
    assert result["payback_years"] == 3
    assert result["npv_eur"] == pytest.approx(60.0)
    never = sim.financials(outlook, 1_000.0, discount_rate_pct=10)
    assert never["payback_year"] is None
    assert never["npv_eur"] < 0


# --------------------------------------------------------------------------
# Location checks
# --------------------------------------------------------------------------


def test_reweighting_with_the_default_weights_keeps_the_stored_scores() -> None:
    towns = _municipalities()
    computed = sim.reweighted_viability(towns.drop(columns=[c for c in towns if c.startswith("viability")]))
    towns = towns.join(computed)
    again = sim.reweighted_viability(towns)
    pd.testing.assert_frame_equal(again, towns[["suitability_score", "viability_score", "viability_rank"]])


def test_reweighting_follows_the_weights() -> None:
    towns = _municipalities()
    # Only the energy domain: suitability equals the energy score.
    energy_only = {domain: (1 if domain == "energy" else 0) for domain in DOMAINS}
    result = sim.reweighted_viability(towns, energy_only, suitability_weight=1.0)
    np.testing.assert_allclose(result["suitability_score"], towns["energy_score"])
    np.testing.assert_allclose(result["viability_score"], towns["energy_score"])
    # Only the market fit.
    market = sim.reweighted_viability(towns, suitability_weight=0.0)
    np.testing.assert_allclose(market["viability_score"], towns["market_fit_score"])
    assert market["viability_rank"].tolist() == [1, 2, 3]
    with pytest.raises(sim.SimulationError, match="unknown domains"):
        sim.reweighted_viability(towns, {"beauty": 1})
    with pytest.raises(sim.SimulationError):
        sim.reweighted_viability(towns, {domain: 0 for domain in DOMAINS})


def test_grid_check() -> None:
    towns = pd.DataFrame({"max_voltage_within_25km_kv": [400, 220, 132, 66, 0, None]})
    result = sim.grid_check(40.0, towns)
    assert result["grid_capacity_mw"].tolist() == [500, 250, 50, 20, 0, 0]
    assert result["grid_status"].tolist() == ["enough", "enough", "enough", "limited", "insufficient", "insufficient"]
    assert sim.grid_check(300.0, towns)["grid_status"].tolist()[:2] == ["enough", "limited"]


def test_grid_check_requires_two_feeds_for_tiers_three_and_four() -> None:
    towns = pd.DataFrame({"max_voltage_within_25km_kv": [400, 400], "substations_within_25km": [1, 3]})
    assert sim.grid_check(26.0, towns, "II")["grid_status"].tolist() == ["enough", "enough"]
    tier_three = sim.grid_check(26.0, towns, "III")
    assert tier_three["grid_status"].tolist() == ["limited", "enough"]
    assert tier_three["dual_feed"].tolist() == [False, True]


def test_water_and_regulatory_risk() -> None:
    towns = _municipalities()
    water = sim.water_risk(100_000.0, towns)
    # Good: no points. Dry: stress 2 + drought 2 + aquifer 1 + share (2 % of
    # 0.5 hm3 is 10,000 m3; 100,000 m3 is 20 %) 2 = 7. Remote: only its share.
    assert water["water_risk_points"].tolist() == [0, 7, 2]
    assert water["water_risk"].tolist() == ["low", "high", "medium"]
    assert water["water_share_of_municipal_use_pct"].iloc[0] == pytest.approx(1.0)
    regulatory = sim.regulatory_risk(towns)
    # Dry: Natura 2000 60 % (2) + protected 20 % (1) + Natura site at 0.5 km
    # (1) + flood 2 % (1) + very high seismic hazard (2) = 7.
    assert regulatory["regulatory_risk_points"].tolist() == [0, 7, 0]
    assert regulatory["regulatory_risk"].tolist() == ["low", "high", "low"]


def test_connectivity_check() -> None:
    result = sim.connectivity_check(sim.DataCenter(max_latency_ms=5, operators_required=2), _municipalities())
    # 2 × 100 km × 1.5 / 200 km per ms = 1.5 ms.
    assert result["latency_ms"].tolist() == [1.5, 4.5, 24.0]
    assert result["latency_ok"].tolist() == [True, True, False]
    assert result["operators_ok"].tolist() == [True, False, False]


def test_territorial_impact() -> None:
    towns = _municipalities()
    towns["municipal_demand_mwh"] = [700_000.0, 50_000.0, 0.0]
    center = sim.DataCenter()
    flows = sim.balance(center)
    impact = sim.territorial_impact(center, flows, towns)
    assert impact["energy_share_of_municipal_pct"].iloc[0] == pytest.approx(100 * flows.energy_mwh / 700_000)
    assert np.isnan(impact["energy_share_of_municipal_pct"].iloc[2])
    assert impact["land_share_of_vacant_pct"].iloc[0] == pytest.approx(2.0)  # 2 ha of 100
    assert np.isnan(impact["land_share_of_vacant_pct"].iloc[2])
    # 2.74 jobs per MW × 20 MW is about 55 local jobs; 50 of them are staff.
    assert impact["direct_jobs"].iloc[0] == 50
    assert impact["indirect_jobs"].iloc[0] == pytest.approx(2.74 * 20 - 50)
    assert impact["induced_investment_eur"].iloc[0] == pytest.approx(0.2 * flows.investment_eur)


def test_electricity_system() -> None:
    regions = pd.Series(["01", "04", "05", "13", "18", "19"])
    assert sim.electricity_system(regions).tolist() == ["PEN", "04", "05", "PEN", "18", "19"]


# --------------------------------------------------------------------------
# Whole simulation
# --------------------------------------------------------------------------


def test_simulate_ranks_feasible_municipalities_first() -> None:
    context = _context()
    result = sim.simulate(sim.DataCenter(), context)
    assert len(result) == 3
    # Good is feasible; Dry has a high water risk; Remote has no grid and is
    # too far for a 10 ms latency.
    assert result["feasible"].tolist() == [True, False, False]
    assert result.index[0] == "24089"
    assert result["recommended_rank"].tolist() == [1, 2, 3]
    # The Canary Islands use their own, more carbon-intensive system.
    footprint = result["first_year_carbon_footprint_t"]
    assert footprint["35001"] == pytest.approx(footprint["24089"] * 0.44 / 0.09)
    assert result.loc["24089", "energy_share_of_region_pct"] == pytest.approx(
        100 * sim.balance(sim.DataCenter()).energy_mwh / 13e6
    )


def test_simulate_can_exclude_high_regulatory_risk() -> None:
    context = _context()
    loose = sim.DataCenter(cooling_type="air", max_latency_ms=50)
    assert sim.simulate(loose, context).loc["04013", "regulatory_risk"] == "high"
    assert not sim.simulate(loose, context, exclude_high_regulatory_risk=True).loc["04013", "feasible"]


def test_municipality_outlook() -> None:
    context = _context()
    outlook, summary = sim.municipality_outlook(sim.DataCenter(), context, "35001", start_year=2030)
    assert outlook.index[0] == 2030
    assert summary["electricity_system"] == "05"
    assert outlook["co2_intensity_t_per_mwh"].iloc[0] == pytest.approx(0.44)
    assert outlook["share_of_municipal_demand_pct"].iloc[0] == pytest.approx(
        100 * summary["energy_mwh"] / 1_000.0
    )
    with pytest.raises(sim.SimulationError, match="unknown municipality"):
        sim.municipality_outlook(sim.DataCenter(), context, "99999")


def test_simulation_on_the_warehouse() -> None:
    if not WAREHOUSE_PATH.exists():
        pytest.skip("the Data Warehouse has not been built")
    try:
        context = sim.load_context()
    except Exception as error:  # noqa: BLE001 - an incomplete warehouse is skipped
        pytest.skip(f"the warehouse has no scores or forecasts yet ({error})")
    result = sim.simulate(sim.DataCenter(), context)
    assert len(result) == len(context.municipalities)
    # Default weights reproduce the stored ranking.
    stored = context.municipalities["viability_rank"]
    assert (result["viability_rank"] == stored.reindex(result.index)).all()
    assert result["feasible"].any()
    assert result["recommended_rank"].is_monotonic_increasing
    outlook, summary = sim.municipality_outlook(sim.DataCenter(), context, result.index[0])
    assert len(outlook) == sim.DataCenter().useful_life_years
    assert np.isfinite(summary["npv_eur"])
