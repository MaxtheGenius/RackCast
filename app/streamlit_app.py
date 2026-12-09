"""RackCast: interactive dashboards and the scenario simulator.

Run from the repository root, after the pipeline has built the Data
Warehouse:

    python -m streamlit run app/streamlit_app.py

Four pages share the data loaded once from the warehouse:

- Overview: the key figures of the platform and the viability map.
- Municipality: one municipality's scores, the drivers of its market fit
  (SHAP), its profile and its electricity demand forecast.
- Simulator: describe a data center and see where it fits best, its
  impact on local resources, its costs, emissions and return.
- Forecasts: the ten-year forecasts with their intervals and backtests.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from app import charts
from app import data as store
from models import simulator as sim
from models.viability import DOMAIN_WEIGHTS, SUITABILITY_WEIGHT

LOGO = ROOT / "docs" / "assets" / "RackCastLogoGreen.svg"
LOGO_WITH_TAGLINE = ROOT / "docs" / "assets" / "RackCastLogoAndTaglineGreen.svg"
DEFAULT_MUNICIPALITY = "24089"  # León, first in the default ranking


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------


def number(value, digits: int = 0, unit: str = "") -> str:
    """A number with thousands separators, or a dash when it is missing."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return "-"
    text = f"{value:,.{digits}f}"
    return f"{text} {unit}".strip()


def money(value: float) -> str:
    """EUR in millions (or thousands for small amounts)."""
    if value is None or pd.isna(value):
        return "-"
    if abs(value) >= 1e6:
        return f"{value / 1e6:,.1f} M EUR"
    return f"{value / 1e3:,.0f} k EUR"


def municipality_label(towns: pd.DataFrame, code: str) -> str:
    return f"{towns.at[code, 'municipality']} ({code})"


def selected_municipality(towns: pd.DataFrame, key: str, default: str | None = None) -> str:
    """Searchable municipality picker; the choice is shared between pages."""
    codes = list(towns.sort_values("viability_rank").index)
    current = st.session_state.get("municipality", default or DEFAULT_MUNICIPALITY)
    if current not in towns.index:
        current = codes[0]
    choice = st.selectbox(
        "Municipality", codes, index=codes.index(current), key=key,
        format_func=lambda code: f"{towns.at[code, 'municipality']} · rank {towns.at[code, 'viability_rank']}",
    )
    st.session_state["municipality"] = choice
    return choice


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------


def overview_page() -> None:
    context = store.context()
    towns = context.municipalities
    st.title("Where to build a data center in Spain")
    st.caption(
        "Viability of every Spanish municipality for a data center, scored from open data on energy, "
        "connectivity, water, climate, land, natural risk, socioeconomics and the environment."
    )

    metrics = store.forecast_metrics().get("headline", {})
    best = towns.sort_values("viability_rank").iloc[0]
    columns = st.columns(4)
    columns[0].metric("Municipalities scored", number(len(towns)))
    columns[1].metric("Most viable", best["municipality"], f"{best['viability_score']:.1f} / 100", delta_color="off", delta_arrow="off")
    columns[2].metric("With a data center today", number(int((towns["data_centers"] > 0).sum())),
                      f"{int(towns['data_centers'].sum())} facilities", delta_color="off", delta_arrow="off")
    feasible = sim.simulate(sim.DataCenter(), context)["feasible"].sum()
    columns[3].metric("Feasible for 20 MW IT", number(int(feasible)), "grid, water and latency checks",
                      delta_color="off", delta_arrow="off")

    if metrics:
        columns = st.columns(4)
        for column, (variable, label, scale, unit, digits) in zip(columns, [
            ("electricity_demand_mwh", "Electricity demand", 1e6, "TWh", 1),
            ("electricity_price_eur_mwh", "Wholesale price", 1.0, "EUR/MWh", 1),
            ("renewable_share_pct", "Renewable share", 1.0, "%", 1),
            ("co2_intensity_t_per_mwh", "Peninsular CO2 intensity", 1e-3, "g/kWh", 0),
        ], strict=True):
            item = metrics.get(variable)
            if not item:
                continue
            first, last = item["first_year"], item["last_year"]
            change = 100 * (last["value"] / first["value"] - 1)
            column.metric(
                f"{label}, {last['year']} forecast",
                number(last["value"] / scale, digits, unit),
                f"{change:+.1f} % from {first['year']}",
                delta_color="off", delta_arrow="off",
            )

    left, right = st.columns([3, 2])
    with left:
        st.plotly_chart(
            charts.score_map(towns, "viability_score", "Viability score of every municipality"),
            width="stretch",
        )
    with right:
        st.subheader("Top 25 municipalities")
        top = towns.sort_values("viability_rank").head(25)
        table = pd.DataFrame(
            {
                "Rank": top["viability_rank"],
                "Municipality": top["municipality"],
                "Viability": top["viability_score"],
                "Suitability": top["suitability_score"],
                "Market fit": top["market_fit_score"],
                "Data centers": top["data_centers"],
            }
        )
        st.dataframe(
            table, hide_index=True, width="stretch", height=560,
            column_config={
                "Viability": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f"),
                "Suitability": st.column_config.NumberColumn(format="%.1f"),
                "Market fit": st.column_config.NumberColumn(format="%.1f"),
            },
        )
    with st.expander("How the viability score is calculated"):
        st.markdown(
            "**Viability = 70 % suitability + 30 % market fit.** Suitability ranks every municipality from 0 "
            "(worst in Spain) to 100 (best) on each indicator, averages them within eight domains and weights "
            "the domains: "
            + ", ".join(f"{store.DOMAIN_LABELS[d].lower()} {w}" for d, w in DOMAIN_WEIGHTS.items())
            + ". Market fit is the percentile of the probability that a municipality hosts a data center, from a "
            "sparse logistic regression trained on the 34 municipalities that have one (PeeringDB) and validated "
            "by province. Change the weights in the Simulator page."
        )


def municipality_page() -> None:
    context = store.context()
    towns = context.municipalities
    st.title("Municipality profile")
    code = selected_municipality(towns, key="profile_municipality")
    town = towns.loc[code]
    names = store.region_names()
    st.caption(f"{names.get(town['region_code'], town['region_code'])} · INE code {code}")

    columns = st.columns(4)
    columns[0].metric("Viability score", f"{town['viability_score']:.1f}", f"rank {town['viability_rank']} of {len(towns)}",
                      delta_color="off", delta_arrow="off")
    columns[1].metric("Suitability", f"{town['suitability_score']:.1f}")
    columns[2].metric("Market fit", f"{town['market_fit_score']:.1f}")
    columns[3].metric("Population", number(town["population"]))

    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.domain_bars(town, store.DOMAIN_LABELS, "Score of each domain"), width="stretch")
    with right:
        drivers = store.drivers(code)
        if drivers["shap_value"].abs().sum() > 0:
            st.plotly_chart(charts.shap_bars(drivers, "What drives its market fit (SHAP)"), width="stretch")
        else:
            st.info("The market-fit model gives this municipality no contribution from its indicators.")

    demand = store.query(
        "SELECT year, demand_mwh, lower_80_mwh, upper_80_mwh, lower_95_mwh, upper_95_mwh "
        "FROM municipal_demand_forecast WHERE municipality_code = ? ORDER BY year", [code]
    )
    observed = store.query(
        "SELECT year, electricity_consumption_mwh FROM fact_energy WHERE municipality_code = ? ORDER BY year", [code]
    )
    if not demand.empty:
        future = demand.rename(columns=lambda c: c.replace("_mwh", "").replace("demand", "value"))
        future["period"] = pd.to_datetime(future["year"].astype(str) + "-01-01")
        history = observed.set_index(pd.to_datetime(observed["year"].astype(str) + "-01-01"))[
            "electricity_consumption_mwh"]
        st.plotly_chart(
            charts.fan_chart(history, future, "Estimated electricity consumption (GWh): history and forecast",
                             "GWh", scale=1e3),
            width="stretch",
        )
        st.caption("REE does not publish municipal consumption: it is estimated from the region's demand, "
                   "shared by population, and forecast with the regional forecast.")

    st.subheader("Profile")
    sections = store.profile(code)
    tabs = st.tabs(list(sections))
    for tab, (title, values) in zip(tabs, sections.items(), strict=True):
        with tab:
            frame = pd.DataFrame({"Indicator": [k.replace("_", " ") for k in values],
                                  "Value": [_format_value(v) for v in values.values()]})
            st.dataframe(frame, hide_index=True, width="stretch")


def _format_value(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _data_center_form() -> tuple[sim.DataCenter, sim.Assumptions, dict, float, int, bool]:
    """Sidebar inputs: the data center, the assumptions and the weights."""
    defaults = sim.DataCenter()
    base = sim.Assumptions()
    with st.sidebar:
        st.header("Data center")
        with st.expander("Infrastructure", expanded=True):
            it_power = st.number_input("IT power (MW)", 0.5, 1000.0, defaults.it_power_mw, 0.5)
            area = st.number_input("Built area (m²)", 100.0, 1_000_000.0, defaults.built_area_m2, 500.0)
            rooms = st.number_input("Technical rooms", 0, 200, defaults.technical_rooms)
            racks = st.number_input("Racks", 0, 100_000, defaults.racks, 100)
            servers = st.number_input("Servers", 0, 2_000_000, defaults.servers, 1000)
            storage = st.number_input("Storage (PB)", 0.0, 100_000.0, defaults.storage_pb, 5.0)
            tflops = st.number_input("Computing capacity (TFLOPS)", 0.0, 1e9, defaults.compute_tflops, 10_000.0)
            tier = st.selectbox("Tier", sim.TIERS, index=sim.TIERS.index(defaults.tier))
        with st.expander("Energy", expanded=True):
            pue = st.slider("PUE", 1.0, 2.5, defaults.pue, 0.05)
            utilisation = st.slider("Average IT load (%)", 10, 100, int(defaults.utilisation * 100), 5) / 100
            set_consumption = st.checkbox("Set the annual consumption", False)
            consumption = (st.number_input("Annual consumption (MWh)", 0.0, 1e8, it_power * pue * 8760 * utilisation,
                                           1000.0) if set_consumption else None)
            set_peak = st.checkbox("Set the peak power", False)
            peak = st.number_input("Peak power (MW)", it_power, 5000.0, it_power * pue, 0.5) if set_peak else None
            renewable = st.slider("Renewable energy required (%)", 0, 100, int(defaults.renewable_required_pct), 5)
            solar = st.number_input("Own solar PV (MW)", 0.0, 1000.0, 0.0, 1.0)
            wind = st.number_input("Own wind (MW)", 0.0, 1000.0, 0.0, 1.0)
        with st.expander("Water"):
            cooling = st.selectbox("Cooling type", sim.COOLING_TYPES, index=sim.COOLING_TYPES.index(defaults.cooling_type))
            set_wue = st.checkbox("Set the WUE", False)
            wue = (st.number_input("WUE (L/kWh of IT energy)", 0.0, 5.0, base.wue_by_cooling[cooling], 0.05)
                   if set_wue else None)
            set_water = st.checkbox("Set the water use (litres per day)", False)
            water = st.number_input("Water use (litres per day)", 0.0, 1e8, 200_000.0, 1000.0) if set_water else None
        with st.expander("Connectivity"):
            average = st.number_input("Average traffic (Gbps)", 0.0, 100_000.0, defaults.traffic_average_gbps, 10.0)
            peak_traffic = st.number_input("Peak traffic (Gbps)", average, 400_000.0,
                                           max(defaults.traffic_peak_gbps, average), 10.0)
            operators = st.number_input("Network operators required within 50 km", 0, 100, defaults.operators_required)
            latency = st.slider("Maximum round-trip latency to a major hub (ms)", 1.0, 50.0, defaults.max_latency_ms, 0.5)
        with st.expander("Economics"):
            set_investment = st.checkbox("Set the initial investment", False)
            investment = (st.number_input("Initial investment (M EUR)", 0.0, 100_000.0,
                                          it_power * base.investment_eur_per_mw / 1e6, 10.0) * 1e6
                          if set_investment else None)
            set_opex = st.checkbox("Set other operating costs", False)
            opex = (st.number_input("Other operating costs (M EUR per year)", 0.0, 10_000.0, 3.6, 0.1) * 1e6
                    if set_opex else None)
            life = st.slider("Useful life (years)", 5, 30, defaults.useful_life_years)
            staff = st.number_input("Staff", 0, 10_000, defaults.staff, 5)

        st.header("Ranking weights")
        weights = {domain: st.slider(store.DOMAIN_LABELS[domain], 0, 50, weight, 1, key=f"weight_{domain}")
                   for domain, weight in DOMAIN_WEIGHTS.items()}
        suitability_weight = st.slider("Suitability vs market fit (% suitability)", 0, 100,
                                       int(SUITABILITY_WEIGHT * 100), 5) / 100
        exclude_regulatory = st.checkbox("Exclude a high regulatory risk", False,
                                         help="Municipalities mostly covered by Natura 2000 or protected areas, in "
                                              "flood zones or with a high seismic hazard.")

        with st.expander("Assumptions"):
            toll = st.number_input("Access tolls and charges (EUR/MWh)", 0.0, 200.0, base.access_toll_eur_mwh, 1.0)
            revenue = st.number_input("Colocation price (EUR per kW per month)", 0.0, 1000.0,
                                      base.revenue_eur_per_kw_month, 5.0)
            pass_through = st.checkbox("Customers pay the electricity at cost", base.electricity_pass_through)
            staff_cost = st.number_input("Cost per employee (EUR per year)", 0.0, 500_000.0, base.staff_cost_eur, 1000.0)
            discount = st.slider("Discount rate (%)", 0.0, 15.0, base.discount_rate_pct, 0.5)
            start_year = st.number_input("First year of operation", store.context().first_year, 2040,
                                         store.context().first_year)
            st.caption("Other defaults and their sources are documented in models/simulator.py (Assumptions).")

    center = sim.DataCenter(
        built_area_m2=area, technical_rooms=int(rooms), racks=int(racks), servers=int(servers), it_power_mw=it_power,
        storage_pb=storage, compute_tflops=tflops, tier=tier, annual_consumption_mwh=consumption,
        peak_power_mw=peak, pue=pue, utilisation=utilisation, renewable_required_pct=renewable,
        own_solar_mw=solar, own_wind_mw=wind, water_litres_per_day=water, cooling_type=cooling,
        wue_l_per_kwh=wue, traffic_average_gbps=average, traffic_peak_gbps=peak_traffic,
        operators_required=int(operators), max_latency_ms=latency, initial_investment_eur=investment,
        operating_costs_eur_year=opex, useful_life_years=int(life), staff=int(staff),
    )
    assumptions = sim.Assumptions(access_toll_eur_mwh=toll, revenue_eur_per_kw_month=revenue,
                                  electricity_pass_through=pass_through, staff_cost_eur=staff_cost,
                                  discount_rate_pct=discount)
    return center, assumptions, weights, suitability_weight, int(start_year), exclude_regulatory


def simulator_page() -> None:
    context = store.context()
    st.title("Scenario simulator")
    st.caption("Describe the data center in the sidebar: every municipality is re-evaluated at once.")
    try:
        center, assumptions, weights, suitability_weight, start_year, exclude = _data_center_form()
        if sum(weights.values()) == 0:
            st.warning("Give at least one domain a weight above zero.")
            return
        result = sim.simulate(center, context, weights, suitability_weight, start_year, assumptions, exclude)
    except sim.SimulationError as error:
        st.error(f"Check the inputs: {error}")
        return
    flows = sim.balance(center, assumptions)

    st.subheader("The data center")
    columns = st.columns(5)
    columns[0].metric("Annual consumption", number(flows.energy_mwh / 1e3, 1, "GWh"))
    columns[1].metric("Peak power", number(flows.peak_mw, 1, "MW"))
    columns[2].metric("From the grid", number(flows.grid_energy_mwh / 1e3, 1, "GWh"),
                      f"{number(flows.own_generation_mwh / 1e3, 1)} GWh own generation", delta_color="off", delta_arrow="off")
    columns[3].metric("Water per year", number(flows.water_m3 / 1e3, 1, "thousand m³"), f"WUE {flows.wue_l_per_kwh:.2f} L/kWh",
                      delta_color="off", delta_arrow="off")
    columns[4].metric("Investment", money(flows.investment_eur))

    st.subheader("Most suitable municipalities")
    feasible = int(result["feasible"].sum())
    st.caption(
        f"{feasible:,} of {len(result):,} municipalities pass the checks: enough grid capacity within 25 km, a "
        f"round-trip latency of at most {center.max_latency_ms:g} ms to a major hub and no high water risk"
        + (", and no high regulatory risk" if exclude else "") + ". They are ranked by the re-weighted viability."
    )
    left, right = st.columns([2, 3])
    shown = result[result["feasible"]] if feasible else result
    with left:
        st.plotly_chart(
            charts.score_map(shown, "viability_score", "Feasible municipalities by viability",
                             highlight=shown.index[0] if len(shown) else None),
            width="stretch",
        )
    with right:
        top = shown.head(30)
        table = pd.DataFrame(
            {
                "Rank": top["recommended_rank"],
                "Municipality": top["municipality"],
                "Viability": top["viability_score"],
                "Grid": top["grid_status"].map(charts.status_label),
                "Water risk": top["water_risk"].map(charts.status_label),
                "Regulatory risk": top["regulatory_risk"].map(charts.status_label),
                "Latency (ms)": top["latency_ms"],
                "Share of local electricity (%)": top["energy_share_of_municipal_pct"],
                "Share of local water (%)": top["water_share_of_municipal_use_pct"],
            }
        )
        st.dataframe(
            table, hide_index=True, width="stretch", height=560,
            column_config={
                "Viability": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f"),
                "Share of local electricity (%)": st.column_config.NumberColumn(format="%.1f"),
                "Share of local water (%)": st.column_config.NumberColumn(format="%.1f"),
            },
        )
        st.download_button("Download all municipalities (CSV)", result.to_csv().encode("utf-8"),
                           "rackcast_simulation.csv", "text/csv")

    st.subheader("Impact at one municipality")
    default = result.index[0]
    code = selected_municipality(context.municipalities, key="simulator_municipality",
                                 default=st.session_state.get("municipality", default))
    row = result.loc[code]
    outlook, summary = sim.municipality_outlook(center, context, code, start_year, assumptions)

    columns = st.columns(4)
    columns[0].metric("Grid", charts.status_label(row["grid_status"]),
                      f"{row['grid_capacity_mw']:.0f} MW usual connection within 25 km", delta_color="off", delta_arrow="off")
    columns[1].metric("Water risk", charts.status_label(row["water_risk"]),
                      f"{number(row['water_share_of_municipal_use_pct'], 1)} % of municipal water use", delta_color="off", delta_arrow="off")
    columns[2].metric("Regulatory risk", charts.status_label(row["regulatory_risk"]),
                      f"{row['regulatory_risk_points']} risk points", delta_color="off", delta_arrow="off")
    columns[3].metric("Latency to a major hub", number(row["latency_ms"], 1, "ms"),
                      "operators nearby" if row["operators_ok"] else "fewer operators than required", delta_color="off", delta_arrow="off")

    columns = st.columns(4)
    columns[0].metric("Share of municipal electricity", number(row["energy_share_of_municipal_pct"], 1, "%"),
                      f"{number(row['energy_share_of_region_pct'], 2)} % of the region", delta_color="off", delta_arrow="off")
    columns[1].metric("Operating cost, first year", money(outlook["operating_cost_eur"].iloc[0]),
                      f"{money(summary['operating_cost_total_eur'])} over {center.useful_life_years} years",
                      delta_color="off", delta_arrow="off")
    roi = summary["roi_pct"]
    columns[2].metric("Return on investment", number(roi, 1, "%"),
                      f"payback {summary['payback_year']}" if summary["payback_year"] else "no payback in its life",
                      delta_color="off", delta_arrow="off")
    columns[3].metric("Net present value", money(summary["npv_eur"]),
                      f"at {assumptions.discount_rate_pct:g} %", delta_color="off", delta_arrow="off")

    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.cost_range_chart(outlook, "Operating cost and revenue (million EUR per year)"),
                        width="stretch")
    with right:
        st.plotly_chart(charts.emissions_chart(outlook, "Emissions (t CO2-eq per year)"), width="stretch")

    st.markdown("**Territorial impact**")
    impact = pd.DataFrame(
        {
            "Indicator": [
                "Direct jobs", "Indirect and induced jobs", "Jobs per 1,000 inhabitants",
                "Induced investment (local spending during construction)",
                "Local spending as a share of municipal gross income",
                "Electricity: share of municipal consumption", "Electricity: share of regional demand",
                "Water: share of municipal water use", "Land: share of vacant urban land",
                "Land: indicative cost at the cadastral value",
                f"Carbon footprint over {center.useful_life_years} years (after renewable purchases)",
                f"Indirect emissions over {center.useful_life_years} years (all grid energy)",
            ],
            "Value": [
                number(row["direct_jobs"]), number(row["indirect_jobs"]),
                number(row["jobs_per_1000_inhabitants"], 1), money(row["induced_investment_eur"]),
                number(row["local_spending_share_of_income_pct"], 2, "%"),
                number(row["energy_share_of_municipal_pct"], 1, "%"), number(row["energy_share_of_region_pct"], 2, "%"),
                number(row["water_share_of_municipal_use_pct"], 1, "%"), number(row["land_share_of_vacant_pct"], 1, "%"),
                money(row["land_cost_eur"]),
                number(summary["carbon_footprint_total_t"], 0, "t CO2-eq"),
                number(summary["indirect_emissions_total_t"], 0, "t CO2-eq"),
            ],
        }
    )
    st.dataframe(impact, hide_index=True, width="stretch", height=35 * (len(impact) + 1) + 3)
    st.caption(
        "Assumptions: indirect jobs from 2.74 local jobs per MW (IESE, United States counties); induced investment "
        f"{assumptions.local_spending_share:.0%} of the investment; electricity cost = grid energy × (forecast price + "
        f"{assumptions.access_toll_eur_mwh:g} EUR/MWh tolls) × (1 + {assumptions.electricity_tax_pct:.2f} % electricity "
        "tax). Years after the forecast horizon keep its last value."
    )


def forecasts_page() -> None:
    store.context()
    st.title("Ten-year forecasts")
    st.caption("Statistical forecasts with 80 % and 95 % intervals, chosen by a rolling-origin backtest.")
    table = store.forecasts()
    history = store.history()
    names = store.region_names()
    labels = {variable: label for variable, (label, _, _) in store.FORECAST_VARIABLES.items()}
    variable = st.selectbox("Variable", list(labels), format_func=labels.get)
    label, unit, scale = store.FORECAST_VARIABLES[variable]
    scopes = sorted(table.loc[table["variable"] == variable, "scope_code"].unique())
    systems = {"PEN": "Peninsular system", "04": "Balearic Islands", "05": "Canary Islands", "18": "Ceuta",
               "19": "Melilla"}

    def scope_name(code: str) -> str:
        if variable == "co2_intensity_t_per_mwh":
            return systems.get(code, code)
        return "Spain" if code == "ES" else names.get(code, code)

    default = "PEN" if "PEN" in scopes else "ES"
    scope = st.selectbox("Scope", scopes, index=scopes.index(default), format_func=scope_name)
    frequencies = sorted(table.loc[(table["variable"] == variable) & (table["scope_code"] == scope), "frequency"].unique())
    frequency = st.radio("Frequency", frequencies, horizontal=True, index=frequencies.index("year"),
                         format_func={"year": "Yearly", "month": "Monthly"}.get)

    if variable == "co2_intensity_t_per_mwh":
        group = store.HISTORY_GROUP[(variable, "system")]
    else:
        group = store.HISTORY_GROUP[(variable, "national" if scope == "ES" else "regional")]
    observed = history[group][scope]
    if frequency == "year" and group == "electricity_demand_national":
        observed = observed.groupby(observed.index.year).sum()
        observed.index = pd.to_datetime([f"{year}-01-01" for year in observed.index])
    elif frequency == "year" and group == "electricity_price":
        observed = observed.groupby(observed.index.year).mean()
        observed.index = pd.to_datetime([f"{year}-01-01" for year in observed.index])
    future = table[(table["variable"] == variable) & (table["scope_code"] == scope) & (table["frequency"] == frequency)]

    st.plotly_chart(charts.fan_chart(observed, future, f"{label}, {scope_name(scope)} ({unit})", unit, scale),
                    width="stretch")
    method = future["specification"].iloc[0]
    yearly = future.copy()
    yearly["Year"] = yearly["period"].dt.year if frequency == "year" else yearly["period"].dt.strftime("%Y-%m")
    shown = yearly.set_index("Year")[["value", "lower_80", "upper_80", "lower_95", "upper_95"]] / scale
    shown.columns = ["Forecast", "80 % low", "80 % high", "95 % low", "95 % high"]
    left, right = st.columns([3, 2])
    with left:
        st.markdown(f"**Model:** {method}")
        st.dataframe(shown.round(3 if scale == 1e-3 else 2), width="stretch")
    with right:
        accuracy = store.accuracy()
        backtest = accuracy[accuracy["series_group"] == group]
        if not backtest.empty:
            st.plotly_chart(charts.accuracy_bars(backtest, "Backtest error of every candidate"), width="stretch")
            chosen = backtest[backtest["selected"]].iloc[0]
            st.caption(f"The selected method's 95 % interval contained {chosen['coverage_95_pct']:.0f} % of the "
                       f"actual values in the backtest ({int(chosen['forecasts'])} forecasts).")


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------


def main() -> None:
    st.set_page_config(page_title="RackCast", page_icon=str(LOGO), layout="wide")
    st.logo(str(LOGO_WITH_TAGLINE), icon_image=str(LOGO), size="large")
    if not store.warehouse_ready():
        st.error("The Data Warehouse has not been built yet. Run `python -m etl.run_pipeline` first.")
        st.stop()
    pages = [
        st.Page(overview_page, title="Overview", icon=":material/map:", default=True),
        st.Page(municipality_page, title="Municipality", icon=":material/location_city:", url_path="municipality"),
        st.Page(simulator_page, title="Simulator", icon=":material/tune:", url_path="simulator"),
        st.Page(forecasts_page, title="Forecasts", icon=":material/trending_up:", url_path="forecasts"),
    ]
    try:
        st.navigation(pages).run()
    except store.WarehouseMissing as error:
        st.error(f"{error} Run `python -m etl.run_pipeline` to build it.")


if __name__ == "__main__":
    main()
