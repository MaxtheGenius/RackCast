# User Guide

Created by Maxime Pol Marcet.

RackCast helps decide where to build a data center in Spain. It scores every one of the 8,132 Spanish municipalities, simulates the data center you describe in each of them, and forecasts the next ten years of electricity demand, prices, emissions and population. This guide explains every page of the web application, every input and result of the simulator, and how to read them. To install and start the application, see the [installation guide](installation_guide.md). To see it in use first, watch the [system demo](https://drive.google.com/file/d/1Um5Mtnte5tJC4L2C9P_9EmrIJsyLi1e0/view?usp=sharing): eight test cases on the running application, with an English narration.

- [Accessing the application](#accessing-the-application)
- [How the viability score works](#how-the-viability-score-works)
- [Overview](#overview)
- [Explore municipalities](#explore-municipalities)
- [Scenario simulator](#scenario-simulator)
- [Ten-year forecasts](#ten-year-forecasts)
- [Where each question of the brief is answered](#where-each-question-of-the-brief-is-answered)
- [Frequently asked questions](#frequently-asked-questions)
- [Limitations](#limitations)

## Accessing the application

Start the application with `python -m app` and open http://127.0.0.1:8000 in a browser released since 2020 (Chrome, Edge, Firefox or Safari). It needs no Internet connection: the fonts, charts and maps are served by the application itself.

Every page has the same frame:

- **Utility bar** (top): *Municipality profiles* opens the Explore page, *API* the interactive documentation of the API, and *GitHub* the source code.
- **Header**: the RackCast logo returns to the Overview; *Overview*, *Explore*, *Simulator* and *Forecasts* open the four pages; the round button switches between the dark and the light theme; *Run a simulation* opens the simulator. On phones, the pages are behind the menu button.
- **Footer**: links to the four pages, the open data sources and the author.

**Themes.** The dark theme uses the petrol green of the RackCast logo and the light theme its lime green. The first visit follows the theme of your system; the theme you choose afterwards is remembered.

**Addresses.** Every view has its own address, so it can be bookmarked or shared:

| Address | Opens |
|---|---|
| `#/explore/24089` | The profile of León (any 5-digit INE municipality code works) |
| `#/simulator?it_power_mw=50&cooling_type=air` | The simulator with those inputs |
| `#/simulator?municipality=28079` | The simulator, with the impact detailed in Madrid |
| `#/forecasts?variable=population&scope=ES` | The population forecast of Spain |

**Keyboard.** Every control can be used with the keyboard; *Skip to content*, the first link of every page, jumps over the header.

## How the viability score works

Every municipality has a **viability score** from 0 to 100, which blends two views:

- **Suitability (70 %)**: 43 territorial indicators in eight domains. Each indicator ranks the municipalities from 0 (the worst in Spain) to 100 (the best), in the direction that favors a data center; the indicators are averaged within their domain, and the domains are weighted:

  | Domain | Weight | What it measures |
  |---|---|---|
  | Energy | 25 | Grid access, voltage and the regional energy mix |
  | Connectivity | 20 | Fiber, 5G, Internet exchanges and submarine cables |
  | Water | 12 | Reservoir stress, droughts and the state of aquifers |
  | Climate | 10 | Temperature, heat waves and humidity for free cooling |
  | Land | 10 | Vacant urban plots, industrial land and land value |
  | Natural risk | 10 | Flood exposure and seismic hazard |
  | Socioeconomic | 8 | Talent, companies, income and population |
  | Environmental | 5 | Protected areas and the grid's carbon intensity |

- **Market fit (30 %)**: how much the municipality resembles the 34 municipalities that host Spain's 69 data centers today (PeeringDB), learned by a machine learning model.

The scores are **relative**: 80 means better than about 80 % of Spain's municipalities on that measure, not 80 % of an ideal site. The simulator lets you change the weights of the domains and of the two views.

## Overview

The home page sums up the platform.

- **Hero.** The most viable municipality today (León, 83.5/100), the number of municipalities where a 20 MW IT data center passes the checks (2,006) and the data centers in Spain today (69).
- **Size your data center.** Enter the IT power, the cooling type and the share of renewable energy, then *Simulate*: the simulator opens with those values.
- **RackCast in numbers.** The municipalities scored (8,132), the open-data pipelines (18), the territorial indicators (43), the municipalities with a data center (34), the sites that fit 20 MW IT (2,006) and the ten-year forecasts stored (710).
- **Viability map.** The score of every municipality, from dark (lower) to bright (higher); the Canary Islands are in the inset at the bottom left. Hover over a municipality to read its score, click it to open its profile. Beside the map, the ten most viable municipalities.
- **The next ten years.** Four forecast cards for 2035: electricity demand, the wholesale electricity price, the renewable share and the carbon intensity of the peninsular system, each with its change since 2025, a small chart (observed line, dashed forecast, shaded interval) and its 95 % interval. Click a card to open the full forecast.
- **Methodology.** The eight domains and their weights.

## Explore municipalities

The profile of any municipality.

**Search.** Type part of a name; accents are optional ("cadiz" finds Cádiz). The suggestions show the province and the rank. Use the arrow keys to move through them, Enter to open one and Escape to close the list.

**Profile.**

- **Header.** The name, the rank ("1st of 8,132"), the province, the region and the INE code. *Simulate here* opens the simulator with the impact detailed in this municipality.
- **Four figures.** The viability score, the suitability, the market fit and the population, with the data centers it hosts today.
- **Score of each domain.** The eight domain scores, from 0 (the worst municipality in Spain) to 100 (the best).
- **What drives its market fit.** The eight indicators that move the market fit most (SHAP contributions): bars to the right raise it, bars to the left lower it. Hover over a bar to read the indicator's value.
- **Estimated electricity consumption.** The municipality's consumption in GWh, observed and forecast to 2035 with its 80 % and 95 % intervals. Red Eléctrica does not publish municipal consumption, so it is the region's demand shared by population.
- **Location.** The municipality on the map of Spain; click another one to open its profile.
- **Indicators.** The values behind the scores, domain by domain (distances in km, shares in %, Yes or No). A dash means that the source does not cover the municipality (see the FAQ).

## Scenario simulator

Describe a data center in the panel on the left (*Your data center*): every change re-evaluates all 8,132 municipalities a moment later. The status under the title reads *Updating* while it runs, *Up to date* when the results match the inputs, *Check the inputs* when a value is not valid, with an explanation above the results, and *Not updated* when the simulation could not run (for example when the server is busy), with the reason. *Reset* restores every input to its default; the municipality being detailed stays.

### Inputs

The inputs are grouped as in the brief. Sliders also show their value; inputs marked *Auto* are derived from the others when left empty.

| Group | Input | Default | What it changes |
|---|---|---|---|
| Infrastructure | IT power | 20 MW | Energy, peak, water, investment, revenue, jobs (slider up to 300 MW; the box accepts up to 1,000 MW) |
| | Built area | 20,000 m² | Land used and its cost; power per m² |
| | Technical rooms | 4 | Racks per room (design check) |
| | Racks | 2,000 | Power per rack against the cooling type (design check) |
| | Servers | 20,000 | Power per server, servers per rack (design checks) |
| | Storage | 50 PB | Storage per MW (reported) |
| | Computing capacity | 500,000 TFLOPS | Computing efficiency (reported) |
| | Tier | III | Construction cost (I 0.65, II 0.8, III 1.0, IV 1.3 times the Tier III cost); Tier III and IV need two grid feeds |
| Energy | PUE | 1.30 | Total energy = IT energy × PUE; peak = IT power × PUE |
| | Average IT load | 80 % | Energy, water and revenue (share of the IT power used and sold) |
| | Renewable energy required | 50 % | Share of the grid energy covered by renewable purchases (lowers the carbon footprint) |
| | Own solar PV / Own wind | 0 MW | On-site generation (about 1,750 and 2,100 full-load hours a year), taken off the grid energy |
| | Annual consumption | Auto | Replaces IT power × PUE × 8,760 h × load |
| | Peak power | Auto | Replaces IT power × PUE in the grid check |
| Water | Cooling | Adiabatic | Water per kWh of IT energy (air 0.1, adiabatic 0.5, evaporative 1.8, immersion 0.05 L/kWh) and the rack power it can handle |
| | WUE | Auto | Replaces the water per kWh of the cooling type |
| | Water use | Auto | Replaces the yearly water use with a daily figure in liters |
| Connectivity | Average traffic | 100 Gbps | Data transferred in a year |
| | Peak traffic | 400 Gbps | IP transit cost |
| | Network operators within 50 km | 2 | Compared with the networks present within 50 km (reported) |
| | Maximum latency to a major hub | 10 ms | Municipalities farther away fail the connectivity check |
| Economics | Initial investment | Auto | Replaces 9 M EUR per MW of IT power × the tier factor (180 M EUR by default) |
| | Other operating costs | Auto | Replaces 2 % of the investment a year (maintenance, insurance, security) |
| | Useful life | 15 years | Years of the outlook, the ROI and the NPV |
| | Staff | 50 people | Staff cost and direct jobs |

**Ranking weights.** One slider per domain (0 to 50, defaults as in the table above), the balance between suitability and market fit (70 / 30), and *Exclude a high regulatory or environmental risk*, which also removes the municipalities with a high regulatory risk from the recommendations.

**Assumptions.** Values that the brief does not ask for, with defaults from public benchmarks:

| Assumption | Default |
|---|---|
| Network tolls and charges | 20 EUR/MWh |
| Colocation price | 130 EUR per kW per month |
| Cost per employee | 55,000 EUR a year |
| Construction cost | 9,000,000 EUR per MW of IT power (Tier III) |
| Discount rate | 7 % |
| IP transit price | 0.30 EUR per Mbps per month |
| Customers pay the electricity at cost | On |
| First year of operation | 2026 (up to 2041) |

The water use of each cooling type, the solar and wind yields, the electricity tax (5.11 %), the local jobs per MW (2.74) and the share of the investment spent locally (20 %) keep their documented defaults.

### Results

The results column reads from the data center itself to the municipality chosen.

1. **Your data center in figures.** The yearly consumption, the peak power, the energy taken from the grid (and the energy generated on site), the water use with its WUE, and the investment with the rent it earns a year.
2. **Design checks.** The inputs checked against each other, before any location: power per rack against the limit of the cooling type (air 20 kW, adiabatic 30, evaporative 35, immersion 100), power per server (150-2,000 W is typical), servers per 42U rack, racks per technical room, IT power per m² built (5 kW/m² at most), and, only reported, the grid feeds the tier requires, the storage per MW and the computing efficiency (GFLOPS per watt). Each row reads *Within range*, *Check* or *Out of range*.
3. **Where it fits.** How many municipalities pass the checks, and the map: the ones that pass, colored by viability; the ones that fail, in grey. Click a municipality to detail it.
4. **Recommended municipalities.** The 25 most viable municipalities that pass the checks, with the viability re-weighted by your weights, the grid, water and regulatory status, the latency and the share of the local electricity. Click a row, or press Enter on it, to detail that municipality. On phones the ranking is a list of cards.
5. **Impact at the municipality chosen** (the first recommended one until you choose another):
   - whether it passes the checks, its province, region and electricity system, and *Municipality profile*, which opens its profile;
   - the four checks (grid connection, water risk, regulatory risk and connectivity), each with its status and the figures behind it;
   - **Municipal electricity**: the data center's consumption as a share of the municipality's forecast consumption in the first year, and of its region's demand;
   - **Operating cost, first year**, with the total over the useful life;
   - **Return on investment**, with the payback year;
   - **Net present value** at the discount rate;
   - **Operating cost and revenue**: million EUR a year over the useful life, with the 80 % range that the price forecast gives the cost;
   - **Emissions**: the carbon footprint and the indirect emissions, in t CO2-eq a year;
   - **Territorial impact**: direct jobs, indirect and induced jobs, jobs per 1,000 inhabitants (a sign of business attraction), induced investment, local spending against the municipal income, vacant urban land used, land at cadastral value and the carbon footprint over the useful life.

The years after 2035, the forecast horizon, keep the values of 2035; the charts shade them as *Beyond the forecast*.

### How the checks are decided

| Check | Rule |
|---|---|
| Grid connection | The highest voltage within 25 km gives the load one connection usually supports: 500 MW at 400 kV, 250 MW at 220 kV, 50 MW at 132 kV, 40 MW at 110 kV and 20 MW at 66 kV. *Enough* when it covers the peak power, *Limited* when it covers at least half of it, *Insufficient* otherwise. Tier III and IV need two independent feeds: with fewer than two transmission substations within 25 km, *Enough* becomes *Limited*. |
| Water risk | Points: emptiness of the nearby reservoirs (1 at 35 %, 2 at 50 %), drought years in the last ten (1 from 3, 2 from 5), an overexploited aquifer (1), and the data center's share of the municipal water use (1 from 2 %, 2 from 10 %). 0-1 points is *Low*, 2-3 *Medium*, 4 or more *High*. |
| Regulatory risk | Points: land in the Natura 2000 network (1 from 25 % of the municipality, 2 from 50 %), protected natural areas (1 from 10 %, 2 from 50 %), a Natura 2000 site within 1 km (1), population in 100-year flood zones (1 from 1 %, 2 from 5 %), and seismic hazard (1 if high, 2 if very high). Same levels as the water risk. |
| Connectivity | Round-trip latency to the nearest major Internet exchange (in Madrid or Barcelona): twice the straight-line distance × 1.5 (fiber routes are longer than the straight line), at 200 km per millisecond. *Within reach* when it does not exceed the maximum latency. The network operators within 50 km are reported but do not exclude a municipality, because PeeringDB lists only the networks present in interconnection facilities. |

A municipality **passes the checks** when its grid is *Enough*, its water risk is not *High* and its latency is within the maximum; with *Exclude a high regulatory or environmental risk*, its regulatory risk must not be *High* either. The regulatory risk does not exclude by default because it is measured on the whole municipality: one mostly covered by Natura 2000 may still have suitable plots outside it.

### How the money and the emissions are calculated

- **Electricity cost** = grid energy × (forecast wholesale price + network tolls) × (1 + electricity tax). Its range uses the 80 % interval of the price forecast.
- **Operating cost** = electricity + staff + other operating costs + IP transit (peak traffic × transit price × 12).
- **Revenue** = IT power × average load × colocation price × 12, plus the electricity refunded by the customers when *Customers pay the electricity at cost* is on (the usual wholesale colocation contract).
- **Return on investment** = (cash flow over the useful life − investment) / investment. The **payback year** is the first year in which the cumulative cash flow covers the investment; the **net present value** discounts every year's cash flow at the discount rate, with the investment at year 0.
- **Carbon footprint** (market-based) = grid energy not covered by renewable purchases × the forecast carbon intensity of the municipality's electricity system (peninsular, Balearic, Canary, Ceuta or Melilla). **Indirect emissions** (location-based) count all the grid energy.
- **Jobs.** Direct jobs are the staff; the local total is 2.74 jobs per MW of IT power, or the staff if larger, and the indirect and induced jobs are the difference. The local total per 1,000 inhabitants is a sign of business attraction.
- **Induced investment** = 20 % of the investment, spent in the area during construction. **Local spending against the municipal income** = (staff cost + other operating costs) / (population × gross income per person), the closest official measure of the municipality's GDP.
- **Land.** The built area as a share of the municipality's vacant urban land, and its cost at the average cadastral value of urban land (a tax value, below the market price).

### Example: the default data center

A 20 MW IT data center with a PUE of 1.3, an 80 % average load, adiabatic cooling and Tier III redundancy:

- uses 182,208 MWh (182.2 GWh) a year with a 26 MW peak, and 70,080 m³ of water (0.5 L per kWh of IT energy);
- costs 180 M EUR to build and earns 25.0 M EUR a year in rent;
- passes the checks in 2,006 of the 8,132 municipalities.

The first recommended municipality is **León**:

- **Checks.** The grid is *Enough*: 400 kV within 25 km, three transmission substations for the two feeds of Tier III. The water risk is *Low*: the data center would use 0.64 % of the municipal water. The regulatory risk is *Low*, and Madrid's major exchange is 4.2 ms away.
- **Electricity.** The data center would use 27 % of León's forecast electricity and 1.4 % of the demand of Castile and León.
- **Money.** The first year costs 28.2 M EUR to run. Over 15 years the return on investment is 43.1 % and the investment is paid back in 2036, but the net present value at 7 % is −23.6 M EUR: at the default colocation price the project does not cover a 7 % cost of capital.
- **Emissions.** The carbon footprint over its life is about 123,000 t CO2-eq, half of the indirect emissions, since half of the grid energy is covered by renewable purchases.

## Ten-year forecasts

The forecasts that the simulator uses, with their history and how reliable each one is.

- **Tabs.** Electricity demand, wholesale electricity price, renewable share of generation, carbon intensity of electricity and population.
- **Scope.** Spain or one of its 19 regions (demand and population), or one of the five electricity systems (carbon intensity).
- **Frequency.** Yearly or monthly. Monthly forecasts exist for the electricity demand and the price of Spain only, so *Monthly* is disabled elsewhere, and choosing a region switches back to *Yearly*.

For each forecast the page shows:

- **Chart.** The observed values (solid line), the forecast median (dashed line) and the 80 % and 95 % intervals (shaded bands), with the start of the forecast marked.
- **Four figures.** The last observed value, the forecast for 2035 with its 95 % interval, the backtest error (MAPE) and the share of past values that fell inside the 95 % interval.
- **Selected model.** The method, its specification, the coverage of its 80 % and 95 % intervals, and the 1,000 simulated paths behind the intervals.
- **Backtest of every candidate.** The error of every method tried; the selected one is highlighted.
- **Forecast values.** The table of every forecast period with its intervals.

The address keeps the forecast on screen (`#/forecasts?variable=...&scope=...&frequency=...`), so it can be shared.

## Where each question of the brief is answered

| Question | Where in the application |
|---|---|
| Which municipalities are the most suitable? | Overview map and top 10; simulator: *Recommended municipalities* and *Where it fits* |
| What impact will the data center have on local resources? | Simulator: *Municipal electricity*, the water risk card (share of the municipal water use) and *Territorial impact* (land, jobs, investment, emissions) |
| Is there enough energy available? | Simulator: the *Grid connection* card and the *Grid* column |
| Is there a water risk? | Simulator: the *Water risk* card and the *Water* column |
| How will electricity demand evolve over the next 10 years? | Forecasts: electricity demand of Spain and each region; Explore: *Estimated electricity consumption* of the municipality |
| What will the expected operating cost be? | Simulator: *Operating cost, first year* and the *Operating cost and revenue* chart |
| What will the estimated return on investment be? | Simulator: *Return on investment* and *Net present value* |
| Which areas have the lowest regulatory or environmental risk? | Simulator: the *Regulatory* column and *Exclude a high regulatory or environmental risk*; Explore: the natural risk and environmental indicators |

## Frequently asked questions

**Why do some indicators show a dash?**
The source does not cover that municipality, and RackCast never invents a value. For example, the Basque Country and Navarre keep their own cadastres (no land data), the reservoir bulletin covers only the mainland, and the seismic model does not cover the Canary Islands or Melilla. A missing indicator is left out of its domain's average.

**Why does a municipality fail the checks?**
Its detail says which check fails: usually a grid connection that cannot carry the peak power within 25 km, a latency above the maximum, or a high water risk. A smaller IT power, a higher maximum latency or a single-feed tier (I or II) may let it pass.

**Why are Madrid and Barcelona not at the top?**
The scores weigh climate, water stress, land value and natural risks as well as connectivity: Madrid and Barcelona are hotter, more water-stressed and more expensive than León or Segovia, which have almost the same grid and network access. Raise the connectivity weight in the simulator to see them climb.

**Are the scores percentages of an ideal site?**
No. They rank the municipalities against each other: a domain score of 80 means better than about 80 % of the municipalities on that domain.

**How reliable are the forecasts?**
Each one shows its backtest error and the coverage of its intervals. Electricity demand and population are reliable (MAPE 3.2 % and 0.6 %); the wholesale price is not (MAPE 38 %), which is why the simulator shows the operating cost as a range.

**Why do the last years of the outlook look flat?**
The forecasts end in 2035; when the useful life goes beyond it, the later years keep the 2035 values and the charts shade them.

**Why is the electricity consumption of a municipality an estimate?**
No open source publishes municipal electricity consumption for the whole country, so RackCast shares the region's demand by population.

**Why is the network operators check not used to exclude municipalities?**
PeeringDB, its source, lists only the networks present in interconnection facilities, not every carrier's fiber, so a municipality without listed networks may still be well served.

**Can I share a scenario?**
Copy the address: it keeps the page, the municipality and, in the simulator, the inputs you set in the address. The ranking weights and assumptions return to their defaults.

**Can I use the data from another program?**
Yes: the same JSON API that the pages use is documented at http://127.0.0.1:8000/api/docs.

**How current is the data?**
The data is downloaded from the official sources each time the pipeline runs (December 2026 for this version). The specification document lists every source with its coverage and license.

## Limitations

- **Relative scores.** The scores compare municipalities with each other; they do not replace a site survey, a grid connection study or an environmental assessment.
- **Market fit.** It learns from today's interconnection and colocation facilities in PeeringDB, not from planned hyperscale campuses.
- **Grid capacity.** It is estimated from the voltage and the number of the nearby substations. Red Eléctrica's maps of the capacity available for new demand were withdrawn in November 2026 and will be republished in January 2027.
- **Indicative economics.** The costs, prices and multipliers are public benchmarks that can be changed under *Assumptions*. The colocation price and the construction cost decide most of the return.
- **Forecasts.** They extrapolate the past decade: they cannot foresee new policies, the electrification of transport or the data centers themselves.
