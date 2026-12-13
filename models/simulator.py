"""Scenario simulator: what a given data center would mean in every municipality.

The user describes a data center (the variables listed in the brief:
infrastructure, energy, water, connectivity and economics) and the
simulator answers, for every one of Spain's 8,132 municipalities:

- Which municipalities are most suitable: the viability score, re-weighted
  with the user's domain weights, combined with feasibility checks.
- The impact on local resources: electricity and water use against the
  municipality's own consumption, land occupation against its vacant land.
- Whether there is enough energy: the grid voltage within reach and the
  share of municipal and regional demand.
- Whether there is a water risk: reservoir stress, drought frequency,
  overexploited aquifers and the data center's share of municipal water use.
- Electricity demand over the next ten years, operating costs, emissions
  and the return on investment, from the forecasts of ``models/forecast.py``.
- The areas with the least regulatory or environmental risk: protected
  land (Natura 2000 and natural areas), flood exposure and seismic hazard.
- The territorial impact: jobs, induced investment, the weight of the
  payroll in the local economy, carbon footprint and indirect emissions.

Everything is computed by pure functions on pandas objects, so the
web application only calls them and the tests need no warehouse.
``load_context`` reads what they need from the Data Warehouse once.

Assumptions are collected in ``Assumptions`` with their source or the
reason for their value; every one can be changed by the user.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

import numpy as np
import pandas as pd

from etl.config import WAREHOUSE_PATH
from models.viability import DOMAIN_WEIGHTS, SUITABILITY_WEIGHT

HOURS_PER_YEAR = 8760
COOLING_TYPES = ("air", "adiabatic", "evaporative", "immersion")
TIERS = ("I", "II", "III", "IV")

# Electricity systems with their own carbon intensity forecast: the
# Balearic Islands, the Canary Islands, Ceuta and Melilla are isolated
# from the peninsular grid.
NON_PENINSULAR_REGIONS = ("04", "05", "18", "19")
PENINSULAR_SYSTEM = "PEN"

# Grid connection guide: the largest peak load (MW) a single connection is
# usually designed for at each voltage (kV) of the nearest substations.
# Loads above about 50 MW connect to the transmission grid (220 or 400 kV);
# distribution substations (66-132 kV) serve smaller loads.
CONNECTION_CAPACITY_MW = {400: 500.0, 220: 250.0, 132: 50.0, 110: 40.0, 66: 20.0}

# Limits that keep every computation finite and fast: a useful life is
# simulated year by year, and operation may start at most this many years
# after the first forecast year (later years keep the last forecast).
MAX_USEFUL_LIFE_YEARS = 50
START_YEAR_SPAN = 15

# Inputs that are counts (whole numbers), text choices or derived when empty.
INTEGER_INPUTS = ("technical_rooms", "racks", "servers", "operators_required", "useful_life_years", "staff")
TEXT_INPUTS = ("tier", "cooling_type")
OPTIONAL_INPUTS = (
    "annual_consumption_mwh", "peak_power_mw", "water_liters_per_day", "wue_l_per_kwh",
    "initial_investment_eur", "operating_costs_eur_year",
)


class SimulationError(ValueError):
    """Raised when the data center description is not valid."""


def check_number(name: str, value: object, *, integer: bool = False) -> None:
    """Raise ``SimulationError`` unless ``value`` is a finite number.

    Booleans are refused although Python counts them as integers, and with
    ``integer`` the number must be whole. Inputs arrive from JSON, so this
    guards every computation against text, lists, NaN and infinity.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SimulationError(f"{name} must be a number")
    if not math.isfinite(value):
        raise SimulationError(f"{name} must be a finite number")
    if integer and not float(value).is_integer():
        raise SimulationError(f"{name} must be a whole number")


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DataCenter:
    """The data center to simulate: the variables listed in the brief.

    Defaults describe a mid-size colocation data center of 20 MW IT. Values
    left as ``None`` are derived from the others (for example the annual
    consumption from the IT power, PUE and utilization).
    """

    # Infrastructure
    built_area_m2: float = 20_000.0
    technical_rooms: int = 4
    racks: int = 2_000
    servers: int = 20_000
    it_power_mw: float = 20.0
    storage_pb: float = 50.0
    compute_tflops: float = 500_000.0
    tier: str = "III"
    # Energy
    annual_consumption_mwh: float | None = None
    peak_power_mw: float | None = None
    pue: float = 1.3
    utilization: float = 0.8  # average IT load as a share of the IT power
    renewable_required_pct: float = 50.0  # covered by PPAs or guarantees of origin
    own_solar_mw: float = 0.0
    own_wind_mw: float = 0.0
    # Water
    water_liters_per_day: float | None = None
    cooling_type: str = "adiabatic"
    wue_l_per_kwh: float | None = None  # liters per kWh of IT energy
    # Connectivity
    traffic_average_gbps: float = 100.0
    traffic_peak_gbps: float = 400.0
    operators_required: int = 2
    max_latency_ms: float = 10.0
    # Economics
    initial_investment_eur: float | None = None
    operating_costs_eur_year: float | None = None  # other than electricity and staff
    useful_life_years: int = 15
    staff: int = 50

    def validate(self) -> None:
        """Raise ``SimulationError`` if a value has the wrong type or is out of range."""
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name in TEXT_INPUTS:
                if not isinstance(value, str):
                    raise SimulationError(f"{item.name} must be text")
            elif not (value is None and item.name in OPTIONAL_INPUTS):
                check_number(item.name, value, integer=item.name in INTEGER_INPUTS)
        if self.useful_life_years > MAX_USEFUL_LIFE_YEARS:
            raise SimulationError(f"useful_life_years cannot exceed {MAX_USEFUL_LIFE_YEARS}")
        positive = ("built_area_m2", "it_power_mw", "pue", "utilization", "useful_life_years")
        for name in positive:
            if not getattr(self, name) > 0:
                raise SimulationError(f"{name} must be positive")
        if self.pue < 1:
            raise SimulationError("pue cannot be below 1 (the IT load itself)")
        if self.utilization > 1:
            raise SimulationError("utilization is a share of the IT power: at most 1")
        if not 0 <= self.renewable_required_pct <= 100:
            raise SimulationError("renewable_required_pct must be between 0 and 100")
        if self.cooling_type not in COOLING_TYPES:
            raise SimulationError(f"cooling_type must be one of {', '.join(COOLING_TYPES)}")
        if self.tier not in TIERS:
            raise SimulationError(f"tier must be one of {', '.join(TIERS)}")
        non_negative = (
            "own_solar_mw", "own_wind_mw", "staff", "operators_required", "traffic_average_gbps",
            "traffic_peak_gbps", "max_latency_ms", "technical_rooms", "racks", "servers",
            "storage_pb", "compute_tflops",
        )
        for name in non_negative:
            if getattr(self, name) < 0:
                raise SimulationError(f"{name} cannot be negative")
        for name in ("annual_consumption_mwh", "peak_power_mw", "water_liters_per_day", "wue_l_per_kwh",
                     "initial_investment_eur", "operating_costs_eur_year"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise SimulationError(f"{name} cannot be negative")
        if self.peak_power_mw is not None and self.peak_power_mw < self.it_power_mw:
            raise SimulationError("peak_power_mw cannot be below the IT power")
        if self.traffic_peak_gbps < self.traffic_average_gbps:
            raise SimulationError("traffic_peak_gbps cannot be below the average traffic")


@dataclass(frozen=True)
class Assumptions:
    """Values the simulator needs that the brief does not ask the user for.

    Each one can be changed in the app. The defaults and their sources:

    - ``wue_by_cooling``: water used per kWh of IT energy. Air-cooled
      chillers use almost none (Amazon reported 0.15 L/kWh on average in
      2024, Meta 0.18 in 2023); the Climate Neutral Data Centre Pact targets
      0.4 L/kWh for new sites in cool climates; evaporative systems reach
      2.5 L/kWh in hot ones; closed-loop immersion needs only make-up water.
    - ``solar_capacity_factor`` and ``wind_capacity_factor``: typical
      Spanish yields, about 1,750 and 2,100 equivalent full-load hours.
    - ``access_toll_eur_mwh``: network access tolls and system charges of a
      high-voltage consumer, added to the wholesale price.
    - ``electricity_tax_pct``: the Spanish special tax on electricity
      (Impuesto Especial sobre la Electricidad, 5.11269632 %).
    - ``investment_eur_per_mw``: construction cost per MW of IT power,
      between KPMG's benchmark for Spain (6.7 M USD) and Gleeds' Madrid
      range (9.5-12 M USD).
    - ``other_opex_pct_of_investment``: maintenance, insurance, security and
      other costs that are neither electricity nor staff, per year.
    - ``revenue_eur_per_kw_month``: colocation price per kW of IT load sold,
      excluding electricity.
    - ``electricity_pass_through``: customers pay the electricity they use at
      cost on top of the rent, the usual contract in wholesale colocation;
      the operator then bears only the electricity price risk of its unsold
      capacity. Turn it off for an all-in price.
    - ``local_jobs_per_mw``: direct, indirect and induced jobs in the host
      area five years after opening, about 2.74 per MW (IESE research on
      United States counties; no Spanish estimate per MW is published).
    - ``local_spending_share``: share of the investment spent in the host
      area during construction (works, local suppliers): the induced
      investment.
    - ``tier_investment_factor``: construction cost of each Uptime tier
      relative to Tier III, the level ``investment_eur_per_mw`` refers to
      (more redundancy costs more). Approximate relative values.
    - ``max_rack_density_kw``: the highest average power per rack each
      cooling type usually handles; denser racks need liquid or immersion
      cooling. Approximate values.
    - ``transit_eur_per_mbps_month``: price of IP transit, paid on the peak
      traffic (the committed capacity). Approximate value.
    """

    wue_by_cooling: dict = field(
        default_factory=lambda: {"air": 0.1, "adiabatic": 0.5, "evaporative": 1.8, "immersion": 0.05}
    )
    solar_capacity_factor: float = 0.20
    wind_capacity_factor: float = 0.24
    access_toll_eur_mwh: float = 20.0
    electricity_tax_pct: float = 5.11269632
    investment_eur_per_mw: float = 9_000_000.0
    other_opex_pct_of_investment: float = 2.0
    revenue_eur_per_kw_month: float = 130.0
    electricity_pass_through: bool = True
    staff_cost_eur: float = 55_000.0
    local_jobs_per_mw: float = 2.74
    local_spending_share: float = 0.20
    discount_rate_pct: float = 7.0
    tier_investment_factor: dict = field(default_factory=lambda: {"I": 0.65, "II": 0.8, "III": 1.0, "IV": 1.3})
    max_rack_density_kw: dict = field(
        default_factory=lambda: {"air": 20.0, "adiabatic": 30.0, "evaporative": 35.0, "immersion": 100.0}
    )
    transit_eur_per_mbps_month: float = 0.3
    fiber_route_factor: float = 1.5  # fiber routes are longer than the straight line
    fiber_km_per_ms: float = 200.0  # light in fiber travels about 200 km per millisecond

    def validate(self) -> None:
        """Raise ``SimulationError`` if a value has the wrong type or is out of range.

        Shares and capacity factors lie between 0 and 1, percentages between
        0 and 100, the per-type tables must keep their keys, and the values
        that divide (fiber speed, route factor, tier cost, rack density) must
        be positive.
        """
        defaults = Assumptions()
        for item in fields(self):
            value = getattr(self, item.name)
            if isinstance(getattr(defaults, item.name), dict):
                expected = set(getattr(defaults, item.name))
                if not isinstance(value, dict) or set(value) != expected:
                    raise SimulationError(f"{item.name} must give a value for each of: {', '.join(sorted(expected))}")
                for key, number in value.items():
                    check_number(f"{item.name}[{key}]", number)
                    if number < 0 or (item.name != "wue_by_cooling" and number == 0):
                        raise SimulationError(f"{item.name}[{key}] must be positive")
            elif item.name == "electricity_pass_through":
                if not isinstance(value, bool):
                    raise SimulationError("electricity_pass_through must be true or false")
            else:
                check_number(item.name, value)
                if value < 0:
                    raise SimulationError(f"{item.name} cannot be negative")
        for name in ("solar_capacity_factor", "wind_capacity_factor", "local_spending_share"):
            if getattr(self, name) > 1:
                raise SimulationError(f"{name} is a share: at most 1")
        for name in ("electricity_tax_pct", "other_opex_pct_of_investment", "discount_rate_pct"):
            if getattr(self, name) > 100:
                raise SimulationError(f"{name} is a percentage: at most 100")
        if self.fiber_route_factor < 1:
            raise SimulationError("fiber_route_factor cannot be below 1 (the straight line)")
        if self.fiber_km_per_ms <= 0:
            raise SimulationError("fiber_km_per_ms must be positive")


# The assumptions every function uses unless it is given others.
DEFAULT_ASSUMPTIONS = Assumptions()


# --------------------------------------------------------------------------
# Data center balance (independent of the location)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Balance:
    """Yearly energy and water balance of the data center itself."""

    energy_mwh: float
    it_energy_mwh: float
    peak_mw: float
    own_generation_mwh: float
    grid_energy_mwh: float
    renewable_covered_mwh: float
    wue_l_per_kwh: float
    water_m3: float
    investment_eur: float
    other_opex_eur: float
    staff_cost_eur: float
    network_cost_eur: float
    data_transferred_pb: float
    revenue_eur: float


def balance(center: DataCenter, assumptions: Assumptions = DEFAULT_ASSUMPTIONS) -> Balance:
    """Energy, water and money flows of one year of operation.

    Energy is the IT power × PUE × 8,760 hours × utilization unless the
    annual consumption is given. Own solar and wind generation is consumed
    on site; the rest comes from the grid, and the required renewable share
    of it is covered by PPAs or guarantees of origin. Water is the IT energy
    × WUE unless liters per day are given. The derived investment depends on
    the tier; IP transit is paid on the peak traffic, and the average
    traffic gives the data transferred in a year.
    """
    center.validate()
    assumptions.validate()
    energy = (
        center.annual_consumption_mwh
        if center.annual_consumption_mwh is not None
        else center.it_power_mw * center.pue * HOURS_PER_YEAR * center.utilization
    )
    it_energy = energy / center.pue
    peak = center.peak_power_mw if center.peak_power_mw is not None else center.it_power_mw * center.pue
    own = HOURS_PER_YEAR * (
        center.own_solar_mw * assumptions.solar_capacity_factor
        + center.own_wind_mw * assumptions.wind_capacity_factor
    )
    own = min(own, energy)  # surplus generation is not counted as the data center's
    grid = energy - own
    wue = center.wue_l_per_kwh if center.wue_l_per_kwh is not None else assumptions.wue_by_cooling[center.cooling_type]
    water = (
        center.water_liters_per_day * 365 / 1000
        if center.water_liters_per_day is not None
        else it_energy * 1000 * wue / 1000
    )
    investment = (
        center.initial_investment_eur
        if center.initial_investment_eur is not None
        else center.it_power_mw * assumptions.investment_eur_per_mw * assumptions.tier_investment_factor[center.tier]
    )
    other_opex = (
        center.operating_costs_eur_year
        if center.operating_costs_eur_year is not None
        else investment * assumptions.other_opex_pct_of_investment / 100
    )
    revenue = center.it_power_mw * 1000 * center.utilization * assumptions.revenue_eur_per_kw_month * 12
    return Balance(
        energy_mwh=energy,
        it_energy_mwh=it_energy,
        peak_mw=peak,
        own_generation_mwh=own,
        grid_energy_mwh=grid,
        renewable_covered_mwh=grid * center.renewable_required_pct / 100,
        wue_l_per_kwh=wue,
        water_m3=water,
        investment_eur=investment,
        other_opex_eur=other_opex,
        staff_cost_eur=center.staff * assumptions.staff_cost_eur,
        network_cost_eur=center.traffic_peak_gbps * 1000 * assumptions.transit_eur_per_mbps_month * 12,
        # Gbps → bytes per second (÷ 8) × seconds in a year → petabytes.
        data_transferred_pb=center.traffic_average_gbps * 1e9 / 8 * HOURS_PER_YEAR * 3600 / 1e15,
        revenue_eur=revenue,
    )


def design_checks(center: DataCenter, assumptions: Assumptions = DEFAULT_ASSUMPTIONS) -> list[dict]:
    """Consistency of the infrastructure inputs, independent of the location.

    Each check has a label, a value, a ``status`` (``good``, ``warning``,
    ``critical``, or ``info`` for figures that are only reported) and a note: the average power per rack against the limit of
    the cooling type, the power per server, servers per rack (a 42U rack
    holds about 42 one-unit servers), racks per technical room, the IT power
    per square meter, the power redundancy the tier requires, and the
    storage and computing capacity per MW.
    """
    center.validate()
    it_kw = center.it_power_mw * 1000
    checks = []
    if center.racks:
        density = it_kw / center.racks
        limit = assumptions.max_rack_density_kw[center.cooling_type]
        status = "good" if density <= limit else "warning" if density <= 1.5 * limit else "critical"
        note = (f"within the {limit:g} kW a rack usually handles with {center.cooling_type} cooling"
                if status == "good" else f"above the {limit:g} kW of {center.cooling_type} cooling: consider immersion")
        checks.append({"key": "rack_density", "label": "Power per rack", "value": density, "unit": "kW",
                       "status": status, "note": note})
    if center.servers:
        watts = it_kw * 1000 / center.servers
        status = "good" if 150 <= watts <= 2000 else "warning"
        note = "a typical server draws 150-2,000 W" if status == "good" else "outside the 150-2,000 W of a typical server"
        checks.append({"key": "server_power", "label": "Power per server", "value": watts, "unit": "W",
                       "status": status, "note": note})
    if center.servers and center.racks:
        per_rack = center.servers / center.racks
        status = "good" if per_rack <= 42 else "critical"
        note = "fits in 42U racks" if status == "good" else "more servers than 42U racks can hold"
        checks.append({"key": "servers_per_rack", "label": "Servers per rack", "value": per_rack, "unit": "",
                       "status": status, "note": note})
    if center.racks and center.technical_rooms:
        per_room = center.racks / center.technical_rooms
        checks.append({"key": "racks_per_room", "label": "Racks per technical room", "value": per_room, "unit": "",
                       "status": "good" if per_room <= 1000 else "warning",
                       "note": "rooms of a usual size" if per_room <= 1000 else "very large rooms: add technical rooms"})
    density_m2 = it_kw / center.built_area_m2
    checks.append({"key": "area_density", "label": "IT power per m² built", "value": density_m2, "unit": "kW/m²",
                   "status": "good" if density_m2 <= 5 else "warning",
                   "note": "room for plant and offices" if density_m2 <= 5 else "a very compact building for this power"})
    redundant = center.tier in ("III", "IV")
    checks.append({"key": "redundancy", "label": "Power redundancy", "value": 2 if redundant else 1,
                   "unit": "grid feeds", "status": "info",
                   "note": (f"Tier {center.tier}: two independent grid feeds required, checked in every municipality"
                            if redundant else f"Tier {center.tier}: a single grid feed is enough")})
    checks.append({"key": "storage", "label": "Storage per MW of IT", "value": center.storage_pb / center.it_power_mw,
                   "unit": "PB/MW", "status": "info", "note": f"{center.storage_pb:g} PB in total"})
    checks.append({"key": "compute", "label": "Computing efficiency",
                   "value": center.compute_tflops * 1e3 / (it_kw * 1000), "unit": "GFLOPS/W", "status": "info",
                   "note": f"{center.compute_tflops:,.0f} TFLOPS on {center.it_power_mw:g} MW of IT"})
    return checks


def operating_years(start_year: int, useful_life_years: int) -> list[int]:
    """The calendar years of operation."""
    return list(range(start_year, start_year + useful_life_years))


def check_start_year(start_year: object, first_year: int) -> int:
    """The first year of operation, validated against the forecasts.

    It cannot come before the first forecast year, nor more than
    ``START_YEAR_SPAN`` years after it (the forecasts end ten years ahead;
    later years keep their last value).
    """
    check_number("start_year", start_year, integer=True)
    year = int(start_year)
    if not first_year <= year <= first_year + START_YEAR_SPAN:
        raise SimulationError(f"start_year must be between {first_year} and {first_year + START_YEAR_SPAN}")
    return year


def extend_forecast(table: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    """Reindex a yearly forecast (index = year) to ``years``.

    Years after the forecast horizon keep the last forecast year's values
    (the column ``extrapolated`` marks them); years before it are not
    allowed.
    """
    if years[0] < table.index.min():
        raise SimulationError(f"operation cannot start before {table.index.min()}, the first forecast year")
    extended = table.reindex(years).ffill()
    extended["extrapolated"] = [year > table.index.max() for year in years]
    return extended


def yearly_outlook(
    center: DataCenter,
    price: pd.DataFrame,
    intensity: pd.DataFrame,
    start_year: int,
    assumptions: Assumptions = DEFAULT_ASSUMPTIONS,
) -> pd.DataFrame:
    """Year-by-year operating cost, emissions and cash flow at one location.

    ``price`` is the yearly forecast of the wholesale price (EUR/MWh) and
    ``intensity`` the yearly carbon intensity of the location's electricity
    system (t CO2-eq/MWh), both indexed by year with the columns ``value``,
    ``lower_80`` and ``upper_80``. The cost range uses the 80 % interval of
    the price.

    Columns: energy, grid energy, electricity cost (central, low, high),
    staff and other costs, revenue, cash flow, indirect emissions
    (location-based: all grid energy × intensity) and carbon footprint
    (market-based: grid energy not covered by renewable purchases).
    """
    flows = balance(center, assumptions)
    years = operating_years(start_year, center.useful_life_years)
    prices = extend_forecast(price, years)
    carbon = extend_forecast(intensity, years)
    tax = 1 + assumptions.electricity_tax_pct / 100

    def electricity_cost(wholesale: pd.Series) -> pd.Series:
        """Cost of the grid energy at a wholesale price, with the tolls and the electricity tax."""
        return flows.grid_energy_mwh * (wholesale + assumptions.access_toll_eur_mwh) * tax

    outlook = pd.DataFrame(index=pd.Index(years, name="year"))
    outlook["energy_mwh"] = flows.energy_mwh
    outlook["grid_energy_mwh"] = flows.grid_energy_mwh
    outlook["price_eur_mwh"] = prices["value"]
    outlook["electricity_cost_eur"] = electricity_cost(prices["value"])
    outlook["electricity_cost_low_eur"] = electricity_cost(prices["lower_80"])
    outlook["electricity_cost_high_eur"] = electricity_cost(prices["upper_80"])
    outlook["staff_cost_eur"] = flows.staff_cost_eur
    outlook["other_cost_eur"] = flows.other_opex_eur
    outlook["network_cost_eur"] = flows.network_cost_eur
    outlook["operating_cost_eur"] = outlook[
        ["electricity_cost_eur", "staff_cost_eur", "other_cost_eur", "network_cost_eur"]
    ].sum(axis=1)
    # With pass-through, customers refund the electricity at cost.
    recharge = outlook["electricity_cost_eur"] if assumptions.electricity_pass_through else 0.0
    outlook["revenue_eur"] = flows.revenue_eur + recharge
    outlook["cash_flow_eur"] = outlook["revenue_eur"] - outlook["operating_cost_eur"]
    outlook["co2_intensity_t_per_mwh"] = carbon["value"]
    outlook["indirect_emissions_t"] = flows.grid_energy_mwh * carbon["value"]
    outlook["carbon_footprint_t"] = (flows.grid_energy_mwh - flows.renewable_covered_mwh) * carbon["value"]
    outlook["carbon_footprint_low_t"] = (flows.grid_energy_mwh - flows.renewable_covered_mwh) * carbon["lower_80"]
    outlook["carbon_footprint_high_t"] = (flows.grid_energy_mwh - flows.renewable_covered_mwh) * carbon["upper_80"]
    outlook["extrapolated"] = prices["extrapolated"] | carbon["extrapolated"]
    return outlook


def financials(outlook: pd.DataFrame, investment_eur: float, discount_rate_pct: float) -> dict:
    """Return on investment, payback year and net present value.

    ROI is the total cash flow over the useful life minus the investment,
    divided by the investment. The payback year is the first year in which
    the cumulative cash flow covers the investment (``None`` if never).
    The NPV discounts every year's cash flow, with the investment at year 0.
    """
    cash = outlook["cash_flow_eur"].to_numpy()
    cumulative = np.cumsum(cash)
    paid_back = np.flatnonzero(cumulative >= investment_eur)
    rate = discount_rate_pct / 100
    discount = (1 + rate) ** -np.arange(1, len(cash) + 1)
    return {
        "investment_eur": investment_eur,
        "total_cash_flow_eur": float(cash.sum()),
        "roi_pct": float(100 * (cash.sum() - investment_eur) / investment_eur) if investment_eur else math.nan,
        "payback_year": int(outlook.index[paid_back[0]]) if paid_back.size else None,
        "payback_years": int(paid_back[0] + 1) if paid_back.size else None,
        "npv_eur": float((cash * discount).sum() - investment_eur),
    }


# --------------------------------------------------------------------------
# Location: checks and impact in every municipality
# --------------------------------------------------------------------------


def reweighted_viability(
    scores: pd.DataFrame,
    weights: dict[str, float] | None = None,
    suitability_weight: float = SUITABILITY_WEIGHT,
) -> pd.DataFrame:
    """Viability score with the user's domain weights.

    ``scores`` holds the domain scores (``<domain>_score``) and the
    ``market_fit_score`` of ``fact_viability_score``. Suitability is the
    weighted mean of the domain scores, as in ``models/viability.py``; the
    viability score blends it with the market fit. With the default weights
    the stored scores are returned unchanged.
    """
    weights = dict(DOMAIN_WEIGHTS if weights is None else weights)
    unknown = set(weights) - set(DOMAIN_WEIGHTS)
    if unknown:
        raise SimulationError(f"unknown domains: {', '.join(sorted(unknown))}")
    for domain, weight in weights.items():
        check_number(f"weight of {domain}", weight)
    if any(weight < 0 for weight in weights.values()) or sum(weights.values()) <= 0:
        raise SimulationError("domain weights must be non-negative and not all zero")
    check_number("suitability_weight", suitability_weight)
    if not 0 <= suitability_weight <= 1:
        raise SimulationError("suitability_weight must be between 0 and 1")
    if (
        weights == DOMAIN_WEIGHTS
        and suitability_weight == SUITABILITY_WEIGHT
        and {"viability_score", "viability_rank", "suitability_score"} <= set(scores.columns)
    ):
        # The stored scores, computed from unrounded market fit values.
        return scores[["suitability_score", "viability_score", "viability_rank"]].copy()
    total = sum(weights.values())
    # Rounded as in models/viability.py, so the default weights reproduce
    # the stored scores exactly.
    suitability = (sum(scores[f"{domain}_score"] * weight for domain, weight in weights.items()) / total).round(2)
    viability = suitability_weight * suitability + (1 - suitability_weight) * scores["market_fit_score"]
    return pd.DataFrame(
        {
            "suitability_score": suitability.round(2),
            "viability_score": viability.round(2),
            "viability_rank": viability.rank(method="min", ascending=False).astype(int),
        },
        index=scores.index,
    )


def grid_capacity_mw(voltage_kv: pd.Series) -> pd.Series:
    """Largest peak load a connection at each voltage usually supports."""
    def capacity(kv) -> float:
        """The largest usual connection at or below this voltage (0 without a substation)."""
        if pd.isna(kv) or kv <= 0:
            return 0.0
        eligible = [mw for level, mw in CONNECTION_CAPACITY_MW.items() if kv >= level]
        return max(eligible) if eligible else 0.0

    return voltage_kv.map(capacity).astype(float)


def grid_check(peak_mw: float, municipalities: pd.DataFrame, tier: str = "I") -> pd.DataFrame:
    """Is there enough grid capacity within reach for the peak load?

    Uses the highest voltage within 25 km (``max_voltage_within_25km_kv``).
    ``enough`` when one connection at that voltage usually supports the
    peak; ``limited`` when it supports at least half of it (a reinforcement
    or a second line would be needed); ``insufficient`` otherwise. Tiers III
    and IV need two independent feeds: with fewer than two transmission
    substations within 25 km an ``enough`` grid becomes ``limited``.
    """
    capacity = grid_capacity_mw(municipalities["max_voltage_within_25km_kv"])
    status = np.select(
        [capacity >= peak_mw, capacity >= peak_mw / 2],
        ["enough", "limited"],
        default="insufficient",
    )
    if "substations_within_25km" in municipalities:
        feeds = pd.to_numeric(municipalities["substations_within_25km"], errors="coerce").fillna(0).to_numpy()
    else:
        feeds = np.full(len(municipalities), np.inf)
    dual_feed = feeds >= 2
    if tier in ("III", "IV"):
        status = np.where((status == "enough") & ~dual_feed, "limited", status)
    return pd.DataFrame(
        {"grid_capacity_mw": capacity, "grid_status": status, "dual_feed": dual_feed},
        index=municipalities.index,
    )


def _flag(condition: pd.Series) -> pd.Series:
    """1 where ``condition`` holds, 0 where it does not or the data is missing."""
    return condition.astype("boolean").fillna(False).astype(int)


def level_from_points(points: pd.Series, medium: int, high: int) -> pd.Series:
    """low / medium / high from a points total and two thresholds."""
    return pd.Series(
        np.select([points >= high, points >= medium], ["high", "medium"], default="low"),
        index=points.index,
    )


def water_risk(water_m3: float, municipalities: pd.DataFrame) -> pd.DataFrame:
    """Water risk of the data center in every municipality.

    Points: average empty share of nearby reservoirs (1 at 35 %, 2 at
    50 %); drought years in the last ten (1 from 3, 2 from 5); an
    overexploited aquifer (1); the data center's share of the municipal
    water use (1 from 2 %, 2 from 10 %). 0-1 points is a low risk, 2-3
    medium and 4 or more high. Missing data adds no points.
    """
    use_hm3 = municipalities["municipal_water_use_hm3"]
    share = 100 * (water_m3 / 1e6) / use_hm3.where(use_hm3 > 0)
    stress = municipalities["water_stress_index"]
    drought = municipalities["drought_years_10y"]
    points = (
        _flag(stress >= 0.35) + _flag(stress >= 0.5)
        + _flag(drought >= 3) + _flag(drought >= 5)
        + _flag(municipalities["aquifer_overexploited"].astype("boolean"))
        + _flag(share >= 2) + _flag(share >= 10)
    )
    return pd.DataFrame(
        {"water_share_of_municipal_use_pct": share, "water_risk_points": points,
         "water_risk": level_from_points(points, 2, 4)},
        index=municipalities.index,
    )


def regulatory_risk(municipalities: pd.DataFrame) -> pd.DataFrame:
    """Regulatory and environmental risk of building in every municipality.

    Points: Natura 2000 land (1 from 25 % of the municipality, 2 from
    50 %); protected natural areas (1 from 10 %, 2 from 50 %); a Natura
    2000 site within 1 km (1); population in 100-year flood zones (1 from
    1 %, 2 from 5 %); seismic hazard (1 if high, 2 if very high). 0-1
    points is a low risk, 2-3 medium and 4 or more high.
    """
    natura = pd.to_numeric(municipalities["natura2000_share_pct"], errors="coerce").fillna(0)
    protected = pd.to_numeric(municipalities["protected_area_share_pct"], errors="coerce").fillna(0)
    flood = pd.to_numeric(municipalities["flood_population_t100_pct"], errors="coerce").fillna(0)
    seismic = municipalities["seismic_hazard_band"]
    points = (
        _flag(natura >= 25) + _flag(natura >= 50)
        + _flag(protected >= 10) + _flag(protected >= 50)
        + _flag(municipalities["nearest_natura2000_km"] < 1)
        + _flag(flood >= 1) + _flag(flood >= 5)
        + _flag(seismic.isin(["high", "very high"])) + _flag(seismic == "very high")
    )
    return pd.DataFrame(
        {"regulatory_risk_points": points, "regulatory_risk": level_from_points(points, 2, 4)},
        index=municipalities.index,
    )


def connectivity_check(
    center: DataCenter, municipalities: pd.DataFrame, assumptions: Assumptions = DEFAULT_ASSUMPTIONS
) -> pd.DataFrame:
    """Latency to the nearest major Internet hub and network operators nearby.

    The round-trip latency is estimated from the straight-line distance to
    the nearest major hub (an exchange with at least 50 networks: today
    Madrid and Barcelona) × a route factor, at about 200 km per millisecond
    in fiber. Operators are the network presences (PeeringDB) within 50 km.
    """
    distance = municipalities["nearest_major_hub_km"]
    latency = 2 * distance * assumptions.fiber_route_factor / assumptions.fiber_km_per_ms
    operators = pd.to_numeric(municipalities["network_presences_50km"], errors="coerce").fillna(0)
    return pd.DataFrame(
        {
            "latency_ms": latency.round(2),
            "latency_ok": latency <= center.max_latency_ms,
            "operators_ok": operators >= center.operators_required,
        },
        index=municipalities.index,
    )


def territorial_impact(
    center: DataCenter, flows: Balance, municipalities: pd.DataFrame, assumptions: Assumptions = DEFAULT_ASSUMPTIONS
) -> pd.DataFrame:
    """Local impact of the data center in every municipality.

    - Energy: the data center's consumption as a share of the municipality's
      forecast consumption in its first year, and of its region's demand.
    - Land: built area as a share of the municipality's vacant urban land,
      and its indicative cost at the average cadastral value.
    - Jobs: direct staff, plus indirect and induced jobs up to the local
      total per MW; induced investment (local share of the investment).
    - Economy: payroll plus other local costs as a share of the
      municipality's gross income (population × gross income per person),
      a proxy for its GDP; jobs per 1,000 inhabitants as a sign of business
      attraction.
    """
    energy_share = 100 * flows.energy_mwh / municipalities["municipal_demand_mwh"].where(
        municipalities["municipal_demand_mwh"] > 0
    )
    region_share = 100 * flows.energy_mwh / municipalities["region_demand_mwh"]
    built_ha = center.built_area_m2 / 10_000
    vacant = municipalities["vacant_land_ha"]
    local_jobs = max(assumptions.local_jobs_per_mw * center.it_power_mw, center.staff)
    income = municipalities["population"] * municipalities["gross_income_per_person_eur"]
    local_spending = flows.staff_cost_eur + flows.other_opex_eur
    return pd.DataFrame(
        {
            "energy_share_of_municipal_pct": energy_share,
            "energy_share_of_region_pct": region_share,
            "land_share_of_vacant_pct": 100 * built_ha / vacant.where(vacant > 0),
            "land_cost_eur": center.built_area_m2 * municipalities["land_cadastral_value_eur_m2"],
            "direct_jobs": center.staff,
            "indirect_jobs": local_jobs - center.staff,
            "induced_investment_eur": flows.investment_eur * assumptions.local_spending_share,
            "local_spending_share_of_income_pct": 100 * local_spending / income.where(income > 0),
            "jobs_per_1000_inhabitants": 1000 * local_jobs / municipalities["population"].where(
                municipalities["population"] > 0
            ),
        },
        index=municipalities.index,
    )


def electricity_system(region_code: pd.Series) -> pd.Series:
    """Electricity system code (PEN, 04, 05, 18 or 19) of every region."""
    return region_code.where(region_code.isin(NON_PENINSULAR_REGIONS), PENINSULAR_SYSTEM)


# --------------------------------------------------------------------------
# Whole-country simulation
# --------------------------------------------------------------------------


@dataclass
class Context:
    """Everything the simulator reads from the Data Warehouse.

    ``municipalities``: one row per municipality (index ``municipality_code``)
    with names, viability scores and the profile columns the checks use;
    ``municipal_demand``: municipality × year forecast of consumption (MWh);
    ``price``: yearly price forecast; ``intensity``: carbon intensity
    forecast per electricity system (columns ``system``, ``year``, ...);
    ``regional_demand``: region × year forecast of demand (MWh).
    """

    municipalities: pd.DataFrame
    municipal_demand: pd.DataFrame
    price: pd.DataFrame
    intensity: pd.DataFrame
    regional_demand: pd.DataFrame

    @property
    def first_year(self) -> int:
        """The first year with a price forecast: operation cannot start earlier."""
        return int(self.price.index.min())

    def intensity_for(self, system: str) -> pd.DataFrame:
        """The yearly carbon intensity forecast of one electricity system (PEN, 04, 05, 18 or 19)."""
        table = self.intensity[self.intensity["system"] == system]
        return table.set_index("year")[["value", "lower_80", "upper_80", "lower_95", "upper_95"]]


MUNICIPALITY_QUERY = """
SELECT
    m.municipality_code, m.municipality_display_name AS municipality, m.province_code, m.region_code,
    m.latitude, m.longitude,
    s.viability_score, s.viability_rank, s.suitability_score, s.market_fit_score, s.data_centers,
    s.energy_score, s.connectivity_score, s.water_score, s.climate_score, s.land_score,
    s.risk_score, s.socioeconomic_score, s.environmental_score,
    e.region_demand_mwh, e.region_generation_demand_ratio, e.nearest_substation_km,
    e.nearest_substation_kv, e.max_voltage_within_25km_kv, e.substations_within_25km,
    w.water_stress_index, w.drought_years_10y, w.aquifer_overexploited, w.municipal_water_use_hm3,
    l.vacant_land_ha, l.vacant_plots_over_1ha, l.land_cadastral_value_eur_m2,
    l.flood_population_t100_pct, l.seismic_hazard_band,
    v.natura2000_share_pct, v.protected_area_share_pct, v.nearest_natura2000_km,
    t.nearest_major_hub_km, t.nearest_major_hub_name, t.network_presences_50km, t.ftth_coverage_pct,
    p.population, p.gross_income_per_person_eur, p.unemployment_rate_pct
FROM dim_municipality AS m
JOIN fact_viability_score AS s USING (municipality_code)
LEFT JOIN energy_profile AS e
    ON e.municipality_code = m.municipality_code AND e.year = (SELECT MAX(year) FROM energy_profile)
LEFT JOIN water_profile AS w USING (municipality_code)
LEFT JOIN land_profile AS l USING (municipality_code)
LEFT JOIN environmental_profile AS v USING (municipality_code)
LEFT JOIN telecom_profile AS t USING (municipality_code)
LEFT JOIN socioeconomic_profile AS p USING (municipality_code)
ORDER BY s.viability_rank
"""

FORECAST_QUERY = """
SELECT scope_code, YEAR(period) AS year, value, lower_80, upper_80, lower_95, upper_95
FROM fact_forecast
WHERE variable = ? AND frequency = 'year'
ORDER BY scope_code, year
"""


def load_context(warehouse_path: Path = WAREHOUSE_PATH) -> Context:
    """Read the municipalities, scores, profiles and forecasts once."""
    import duckdb

    with duckdb.connect(str(warehouse_path), read_only=True) as connection:
        municipalities = connection.execute(MUNICIPALITY_QUERY).df().set_index("municipality_code")
        municipal_demand = connection.execute(
            "SELECT municipality_code, year, demand_mwh, lower_95_mwh, upper_95_mwh "
            "FROM municipal_demand_forecast ORDER BY municipality_code, year"
        ).df()
        price = connection.execute(FORECAST_QUERY, ["electricity_price_eur_mwh"]).df()
        intensity = connection.execute(FORECAST_QUERY, ["co2_intensity_t_per_mwh"]).df()
        demand = connection.execute(FORECAST_QUERY, ["electricity_demand_mwh"]).df()
    if municipalities.empty or price.empty or intensity.empty:
        raise FileNotFoundError("The warehouse has no scores or forecasts. Run python -m etl.run_pipeline first.")
    return Context(
        municipalities=municipalities,
        municipal_demand=municipal_demand,
        price=price.drop(columns="scope_code").set_index("year"),
        intensity=intensity.rename(columns={"scope_code": "system"}),
        regional_demand=demand[demand["scope_code"] != "ES"].rename(columns={"scope_code": "region_code"}),
    )


def simulate(
    center: DataCenter,
    context: Context,
    weights: dict[str, float] | None = None,
    suitability_weight: float = SUITABILITY_WEIGHT,
    start_year: int | None = None,
    assumptions: Assumptions = DEFAULT_ASSUMPTIONS,
    exclude_high_regulatory_risk: bool = False,
) -> pd.DataFrame:
    """Simulate the data center in every municipality.

    Returns one row per municipality, sorted from the most to the least
    suitable, with the re-weighted viability score, the grid, water,
    regulatory and connectivity checks, the territorial impact and the
    first-year operating cost and carbon footprint of its electricity
    system. ``feasible`` is true when the grid is enough, the latency is
    within the maximum and the water risk is not high;
    ``recommended_rank`` ranks the feasible municipalities by viability
    (the others come after them).

    Two checks are reported without filtering by default. The regulatory
    risk is measured on the whole municipality: a municipality mostly
    covered by Natura 2000 may still have suitable plots outside it, so it
    only excludes when ``exclude_high_regulatory_risk`` is set. Network
    operators (``operators_ok``) come from PeeringDB, which lists only the
    networks present in interconnection facilities, not every carrier's
    fiber.
    """
    flows = balance(center, assumptions)
    start_year = context.first_year if start_year is None else check_start_year(start_year, context.first_year)
    towns = context.municipalities.copy()

    first_demand = context.municipal_demand[context.municipal_demand["year"] == min(
        max(start_year, int(context.municipal_demand["year"].min())), int(context.municipal_demand["year"].max())
    )].set_index("municipality_code")["demand_mwh"]
    towns["municipal_demand_mwh"] = first_demand.reindex(towns.index)
    regional = context.regional_demand
    regional_year = min(max(start_year, int(regional["year"].min())), int(regional["year"].max()))
    towns["region_demand_mwh"] = towns["region_code"].map(
        regional[regional["year"] == regional_year].set_index("region_code")["value"]
    ).fillna(towns["region_demand_mwh"])

    result = towns[["municipality", "province_code", "region_code", "latitude", "longitude", "data_centers",
                    "population"]].copy()
    result = result.join(reweighted_viability(towns, weights, suitability_weight))
    result = result.join(grid_check(flows.peak_mw, towns, center.tier))
    result = result.join(water_risk(flows.water_m3, towns))
    result = result.join(regulatory_risk(towns))
    result = result.join(connectivity_check(center, towns, assumptions))
    result = result.join(territorial_impact(center, flows, towns, assumptions))

    # First-year cost and footprint depend on the electricity system only.
    result["electricity_system"] = electricity_system(towns["region_code"])
    tax = 1 + assumptions.electricity_tax_pct / 100
    price = extend_forecast(context.price, [start_year])["value"].iloc[0]
    result["first_year_operating_cost_eur"] = (
        flows.grid_energy_mwh * (price + assumptions.access_toll_eur_mwh) * tax
        + flows.staff_cost_eur + flows.other_opex_eur + flows.network_cost_eur
    )
    footprint = {}
    for system in result["electricity_system"].unique():
        intensity = extend_forecast(context.intensity_for(system), [start_year])["value"].iloc[0]
        footprint[system] = (flows.grid_energy_mwh - flows.renewable_covered_mwh) * intensity
    result["first_year_carbon_footprint_t"] = result["electricity_system"].map(footprint)

    result["feasible"] = (
        (result["grid_status"] == "enough")
        & (result["water_risk"] != "high")
        & result["latency_ok"]
    )
    if exclude_high_regulatory_risk:
        result["feasible"] &= result["regulatory_risk"] != "high"
    result = result.sort_values(["feasible", "viability_score"], ascending=[False, False])
    result["recommended_rank"] = np.arange(1, len(result) + 1)
    return result


def municipality_outlook(
    center: DataCenter,
    context: Context,
    municipality_code: str,
    start_year: int | None = None,
    assumptions: Assumptions = DEFAULT_ASSUMPTIONS,
) -> tuple[pd.DataFrame, dict]:
    """Year-by-year outlook and financial summary at one municipality.

    Adds to ``yearly_outlook`` the municipality's own forecast consumption
    and the data center's share of it.
    """
    if municipality_code not in context.municipalities.index:
        raise SimulationError(f"unknown municipality {municipality_code}")
    start_year = context.first_year if start_year is None else check_start_year(start_year, context.first_year)
    system = electricity_system(pd.Series([context.municipalities.at[municipality_code, "region_code"]])).iloc[0]
    outlook = yearly_outlook(center, context.price, context.intensity_for(system), start_year, assumptions)
    local = context.municipal_demand[context.municipal_demand["municipality_code"] == municipality_code]
    local = extend_forecast(local.set_index("year")[["demand_mwh"]], list(outlook.index)) if not local.empty else None
    if local is not None:
        outlook["municipal_demand_mwh"] = local["demand_mwh"]
        outlook["share_of_municipal_demand_pct"] = 100 * outlook["energy_mwh"] / outlook["municipal_demand_mwh"]
    flows = balance(center, assumptions)
    summary = financials(outlook, flows.investment_eur, assumptions.discount_rate_pct)
    summary.update(
        {
            "electricity_system": system,
            "energy_mwh": flows.energy_mwh,
            "grid_energy_mwh": flows.grid_energy_mwh,
            "own_generation_mwh": flows.own_generation_mwh,
            "peak_mw": flows.peak_mw,
            "water_m3": flows.water_m3,
            "wue_l_per_kwh": flows.wue_l_per_kwh,
            "operating_cost_total_eur": float(outlook["operating_cost_eur"].sum()),
            "carbon_footprint_total_t": float(outlook["carbon_footprint_t"].sum()),
            "indirect_emissions_total_t": float(outlook["indirect_emissions_t"].sum()),
        }
    )
    return outlook, summary


def with_values(center: DataCenter, **changes) -> DataCenter:
    """A copy of ``center`` with some inputs changed (validated).

    Counts given as whole floats (4.0, as JSON may send them) become integers.
    """
    known = {item.name for item in fields(DataCenter)}
    unknown = set(changes) - known
    if unknown:
        raise SimulationError(f"unknown inputs: {', '.join(sorted(unknown))}")
    changes = {
        name: int(value)
        if name in INTEGER_INPUTS and isinstance(value, float) and math.isfinite(value) and value.is_integer()
        else value
        for name, value in changes.items()
    }
    changed = replace(center, **changes)
    changed.validate()
    return changed
