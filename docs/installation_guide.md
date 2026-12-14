# Installation and Deployment Guide

Created by Maxime Pol Marcet.

## Requirements

- Python 3.10 or later
- Git
- An Internet connection for the first pipeline run (the sources are downloaded from official open data portals)
- Only to change the frontend: Node.js 20 or later (running the application does not need it)

## Installation

```bash
git clone https://github.com/MaxtheGenius/RackCast.git
cd RackCast
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate      # Linux / macOS
pip install -r requirements.txt
```

## AEMET API key

Climate data comes from AEMET OpenData, which requires a free API key:

1. Request it at https://opendata.aemet.es/centrodedescargas/altaUsuario. The key arrives by email.
2. Save it as the `AEMET_API_KEY` environment variable, then open a new terminal:

```bash
setx AEMET_API_KEY "your-key"          # Windows (PowerShell)
export AEMET_API_KEY="your-key"        # Linux / macOS (add it to ~/.bashrc to keep it)
```

The key is never written to the repository. It is only needed to download the climate data: once the files are in `data/raw/aemet/`, the pipeline runs without it, and the application never needs it.

## Loading the data (ETL)

Each data source has its own script in `etl/` with `extract()`, `transform()` and `load()` functions:

- `extract()` downloads the original file into `data/raw/` (the raw zone of the Data Lake). Files already downloaded are reused; pass `--force` to download them again.
- `transform()` cleans, standardizes and validates the data. A step stops with an error if its validation rules fail.
- `load()` writes the clean table as Parquet into `data/processed/` (the processed zone).

Run every step in order with:

```bash
python -m etl.run_pipeline
```

or a single source, for example:

```bash
python -m etl.extract_ine_municipalities --year 2026
```

Add `--check` to run the test suite after the build. Each run is also written to `logs/pipeline.log`, including the test results and the full error if a step fails.

| Script | Source | Output |
|---|---|---|
| `extract_ine_municipalities.py` | INE, list of municipalities and their codes on 1 January | `data/processed/dim_municipality.parquet` |
| `extract_ine_population.py` | INE table 29005, official Municipal Register population by municipality, 1996 onwards | `data/processed/fact_demographics.parquet` |
| `extract_gisco_geography.py` | Eurostat GISCO, Local Administrative Units 2024 (municipal boundaries and areas) | `data/processed/municipality_geography.parquet`, `data/processed/municipalities.geojson` |
| `extract_aemet_climate.py` | AEMET OpenData, station inventory and validated daily climatological values, 2016-2025 | `data/processed/fact_climate.parquet` |
| `extract_ree_electricity.py` | Red Eléctrica (REData API), electricity demand and renewable and non-renewable generation per region and year, and for Spain per month, 2015-2025 | `data/processed/fact_electricity_region.parquet`, `data/processed/fact_electricity_monthly.parquet` |
| `extract_ree_prices.py` | Red Eléctrica (REData API), components of the final price of wholesale electricity per month, 2015-2025 | `data/processed/fact_electricity_price.parquet` |
| `extract_grid_substations.py` | Red Eléctrica, official list of transmission network nodes; OpenStreetMap (Overpass API), substation locations | `data/processed/substations.parquet`, `data/processed/fact_grid_access.parquet` |
| `extract_miteco_reservoirs.py` | MITECO, weekly hydrological bulletin: peninsular reservoirs over 5 hm³ and their weekly stored volume since 1988 | `data/processed/reservoirs.parquet`, `data/processed/fact_water.parquet`, `data/processed/fact_reservoir_access.parquet` |
| `extract_miteco_water_status.py` | MITECO, status of surface and groundwater bodies in the river basin management plans 2022-2027 | `data/processed/fact_water_status.parquet` |
| `extract_ine_water.py` | INE table 48779, public water supply per region in liters per inhabitant and day | `data/processed/fact_water_supply_region.parquet` |
| `extract_ign_transport.py` | IGN national transport networks (IDEE OGC API Features): motorways and dual carriageways, airports and ports of general interest | `data/processed/fact_transport.parquet` |
| `extract_telecom.py` | SETELECO, broadband and mobile coverage per municipality, 2023-2025; PeeringDB, Internet exchange points and data centers; TeleGeography Submarine Cable Map, cable landings; IGN, electrified railways | `data/processed/fact_broadband_coverage.parquet`, `data/processed/fact_telecom.parquet` |
| `extract_catastro_land.py` | Catastro, municipal statistics of the urban real estate cadastre: plots, vacant plots, properties by use and land value | `data/processed/fact_land.parquet` |
| `extract_natural_hazards.py` | MITECO SNCZI, population at risk in the 100-year and 500-year flood zones; EFEHR, 2020 European Seismic Hazard Model | `data/processed/fact_natural_hazards.parquet` |
| `extract_ine_socioeconomic.py` | INE, Household Income Distribution Atlas (table 30824), income per person and household, 2015 onwards; INE, Central Business Directory (table 4721), active companies, 2012 onwards | `data/processed/fact_socioeconomic.parquet` |
| `extract_ine_population_structure.py` | INE, Household Income Distribution Atlas (table 30832), age and household structure, 2015 onwards; INE, Population and Housing Census 2021 (table 55249), level of education | `data/processed/fact_population_structure.parquet`, `data/processed/fact_education.parquet` |
| `extract_sepe_unemployment.py` | SEPE, registered unemployment by municipality and month, 2016 onwards | `data/processed/fact_unemployment.parquet` |
| `extract_environment.py` | MITECO, Natura 2000 network and Spanish Inventory of Protected Natural Areas; Red Eléctrica (REData API), generation by technology per region and national CO2 emissions by technology, 2015-2025 | `data/processed/fact_environment.parquet`, `data/processed/fact_emissions_region.parquet` |

The first run downloads the AEMET climate data in about 250 requests of 15 days each, which takes 10 to 20 minutes because AEMET limits the number of requests per minute. The download can be interrupted at any time: the next run resumes where it stopped. AEMET measures at about 900 stations, so each municipality receives the inverse-distance-weighted average of its four nearest stations, per year and variable. A station-year is used only if it has at least 300 valid days of that variable.

The REE step makes about 180 short requests, because the API limits the period of each request; it takes a few minutes the first time and resumes if interrupted.

The price step makes one request per year. The final price adds up the day-ahead and intraday markets, the adjustment services, the capacity payments and, from June 2022 to 2024, the adjustment that financed the gas price cap; the small remainder REE does not break down (the interruptibility service until 2020, for example) is kept as "other components". The step stops with an error if a month is missing, if that remainder exceeds 5 EUR/MWh, if a monthly price falls outside 15-400 EUR/MWh or if the 2022 energy crisis does not show (a yearly mean over 150 EUR/MWh).

The grid step locates the substations of the transmission network: those of 220 kV or more in OpenStreetMap that are not part of a power plant, railway or factory, plus the island nodes of 66 and 132 kV that match REE's official node list. REE does not publish coordinates, so OpenStreetMap provides them (data © OpenStreetMap contributors, under the Open Database License). The query uses public Overpass servers, which are sometimes overloaded: the step tries several servers and retries. If none answers, run the query shown in `etl/extract_grid_substations.py` at https://overpass-turbo.eu, export the result as raw JSON to `data/raw/osm/substations.json` and run the pipeline again.

REE's maps of the grid capacity available for new demand are not used: REE withdrew them on 26 November 2026, when the new transmission plan was approved, and will publish recalculated values from 27 January 2027. Until then, grid access is measured by the distance to the nearest substation and to the nearest 400 kV substation, and by the substations within 25 km.

The water steps read MITECO's public ArcGIS layers, the same data behind its hydrological bulletin and river basin plan viewers. Each municipality's water reserve is the reservoirs within 100 km: their stored volume, their fill and, as a hydrological drought, any year whose fill is below the 25th percentile of the same reservoirs since 1990. The bulletin covers the mainland only, so the Balearic and Canary Islands, Ceuta and Melilla have no reservoir indicators. Water quality is the share of rivers and lakes within 25 km in good status, and water stress includes whether the municipality lies over an aquifer in poor quantitative status (more water abstracted than recharged).

The transport step measures, from each municipality's centroid, the straight-line distance to the interurban high-capacity road network (motorways and dual carriageways of the main road network; urban roads have no road class in the IGN data), to the nearest airport with an IATA code and to the nearest of the 46 ports of general interest of the State. The logistics access index combines them from 0 to 100: each distance becomes a proximity score `exp(-distance / scale)`, with scales of 10 km for motorways, 50 km for airports and 100 km for ports, weighted 50 %, 25 % and 25 %.

The telecom step takes each municipality's share of households covered by fiber to the home (FTTH), by fixed networks of at least 100 Mbps and 1 Gbps, and by 4G, 5G and 5G in the 3.5 GHz band, in June of each year, from the coverage data that SETELECO publishes for reuse. It also measures, from each municipality's centroid, the distance to:

- the long-haul fiber backbone: no open source publishes its routes, so the nearest electrified railway is used as a proxy, because ADIF leases the fiber laid along its rail network (REE's Reintel does the same along its high-voltage lines, which the grid step already covers);
- the nearest Internet exchange point (IXP) with at least 10 connected networks, and the nearest major hub, an IXP with at least 50 networks (today in Madrid and Barcelona);
- the nearest colocation data center, with the number of data centers and of network presences within 50 km, which measure the size of the local digital ecosystem;
- the nearest landing station of a submarine cable in service that reaches another country.

IXPs and data centers come from PeeringDB, where operators register them, and cable landings from TeleGeography's Submarine Cable Map (CC BY-NC-SA 3.0). Both list the current situation, so these distances have no history. If a source cannot be downloaded, the error shows its address and where to save it by hand; the next run uses the saved file.

The land step reads the Catastro's municipal statistics for the latest year published (each June, with the register on 31 December of the previous year). It keeps the urban land area, the vacant urban plots (solares) and their area, the vacant plots of more than 1 ha, which is the size a large data center needs, the industrial properties and their share of all urban properties, and the mean cadastral value of urban land per m². The cadastral value is a tax value, below the market price, and each municipality was last valued in a different year, which the table records. It is used because it covers almost every municipality. The Basque Country and Navarre keep their own cadastres, so their municipalities have no land indicators. The Catastro publishes these tables in the Excel 97-2003 format, which pandas reads with the `xlrd` package listed in `requirements.txt`.

The natural hazards step measures two risks:

- river floods: from MITECO's flood risk maps, the inhabitants of each municipality inside the 100-year and 500-year flood zones of the areas of potential significant flood risk (ARPSI), their share of the population and the area of the 100-year zone. The maps cover the river basin districts managed by the State and the islands; the internal basins of Catalonia and the Andalusian Mediterranean basins are mapped by their regional governments, so their municipalities have no flood indicators rather than a false zero;
- earthquakes: the peak ground acceleration on rock with a 10 % probability of being exceeded in 50 years (a 475-year return period) of the 2020 European Seismic Hazard Model (ESHM20, CC BY 4.0), interpolated from its 0.1° grid. Each value is placed in the bands of the Spanish seismic code NCSE-02: low below 0.04 g, where no seismic design is required, moderate up to 0.08 g, high up to 0.12 g and very high above. The model does not cover the Canary Islands or Melilla.

The socioeconomic steps describe the population and the local economy:

- income: the net and gross income per person and per household of the INE's Household Income Distribution Atlas. INE publishes no municipal GDP; the gross income per person, which comes from tax and social security records, is the closest official measure of a municipality's economy;
- companies: the active companies of the INE's Central Business Directory, in total, in industry and in information and communications, counted where their head office is. INE changed the definition of an active company in 2022, so the series has a break between 2021 and 2022, and it hides the count in about 1,200 very small municipalities to protect statistical confidentiality;
- age and households: the mean age, the shares of residents under 18 and aged 65 or over (the aging rate), the mean household size and the share of single-person households;
- education: the shares of residents aged 15 or over by highest level of education completed, from the 2021 census;
- unemployment: the people registered as unemployed with SEPE, averaged over the months of each year. SEPE hides monthly counts between one and four as "<5", which happens in about 2,400 small municipalities; those months count as 2.5, the middle of the range, and the table records how many months of each year were estimated this way. SEPE's 2020 file stops in November, so 2020 is the mean of 11 months. The warehouse build divides the yearly figure by the population aged 18 to 64, which gives a registered unemployment rate: lower than the survey-based (EPA) rate, but the only one published for every municipality. Before 2020 the Atlas misses about 1,300 small municipalities, which then take their earliest age structure, since it changes slowly.

The two Atlas tables also cover every census district and section, about 400 MB each. The pipeline reads them as a stream and keeps only the municipal rows, so the first download takes a few minutes and the raw zone keeps a much smaller file. If the SEPE server refuses a download, the error shows the address and where to save the file by hand.

The environmental impact step measures the constraints and the carbon footprint of a data center:

- protected land: the share and area of each municipality inside the land sites of the Natura 2000 network and inside the protected natural areas of the national inventory (national and natural parks, nature reserves, natural monuments and the other regional designations; the two marine protected areas are left out). Each municipality is sampled with a grid of 24 × 24 points over its bounding box, made finer for small or narrow municipalities so that at least 50 points fall inside it, and the share is the fraction of those points inside a protected site. Overlapping sites are counted once, and the outlines are simplified to about 100 m. The step also measures the distance from each municipality's centroid to the nearest Natura 2000 site, zero when the centroid lies inside one, with a point every 0.01° (about 1 km) along the outlines;
- carbon intensity: the CO2-equivalent emissions per MWh generated in each region and year. REE publishes the generation of every technology in each region, but its emissions only for Spain as a whole, so each technology's national emission factor (emissions divided by generation) is applied to the region's generation. The factors reproduce the national intensity that REE publishes, and the step checks it every year. A data center draws its electricity from the system its region belongs to, so the step also gives the intensity of that system: the peninsular system for the mainland regions, and the Balearic, Canary, Ceuta and Melilla systems for the rest. The low-carbon share counts the generation without emissions, nuclear included.

The first run downloads about 12,500 protected-area outlines (some 20 MB) and makes 80 REE requests, some of which take up to a minute while REE prepares the answer.

## Building the Data Warehouse

The Data Warehouse is a DuckDB file at `warehouse/rackcast.duckdb` with a star schema defined in `warehouse/schema.sql`. It is rebuilt from the processed zone at the end of every pipeline run, or on its own with:

```bash
python -m warehouse.build_warehouse
```

All tables use the 5-digit INE municipality code (`municipality_code`) as the join key.

Municipal coordinates (centroids) and areas are added to `dim_municipality` from `municipality_geography.parquet`. After loading, the build derives metrics that combine sources, such as population density (population divided by area).

The view `climate_normals` summarizes the reference period per municipality: the averages of the annual values and the record maximum temperature.

Municipal electricity consumption (`fact_energy`) is estimated during the build: each region's demand is shared out among its municipalities by population, because no open source publishes municipal consumption for the whole of Spain. The view `energy_profile` brings together, for the latest year, each municipality's estimated consumption, its region's electricity balance and its access to the grid.

Municipal water use (`fact_water.municipal_water_use_hm3`) is estimated the same way: the population multiplied by the water the public network distributes per inhabitant and day in the region, from the latest INE survey up to that year. The view `water_profile` summarizes each municipality's last ten years of reservoir data (mean fill, water stress index and number of drought years), its latest estimated water use and the status of its water bodies.

The view `telecom_profile` brings together each municipality's coverage in the latest year with data and its distances to the digital infrastructure.

The view `land_profile` brings together each municipality's land indicators and natural hazards.

The build also fills the aging rate, the share with higher education and the registered unemployment rate in `fact_demographics`, and the companies per 1,000 inhabitants in `fact_socioeconomic`. The view `socioeconomic_profile` brings together each municipality's latest population, age structure, unemployment, education, income and companies.

The view `environmental_profile` brings together each municipality's protected land, its share of urban land (the cadastral urban area divided by the official area) and the carbon intensity of its region's generation and electricity system in the latest year.

The view `municipal_demand_forecast` gives the ten-year electricity demand forecast of every municipality: its region's forecast times the municipality's share of the regional consumption in the latest year, the same population-based split as `fact_energy`.

Every fact table `fact_<domain>` is loaded automatically from `data/processed/fact_<domain>.parquet` when that file exists. A new ETL step only has to write its Parquet file with column names that match `warehouse/schema.sql`; a column the schema does not define stops the build with an error.

## Training the models

### Viability model

The viability model runs at the end of every pipeline run, after the warehouse build, or on its own with:

```bash
python -m models.viability
```

It reads one row per municipality from the warehouse views (`models/features.py` defines the 43 indicators, their domain and whether a higher value is better for a data center) and writes:

| Output | Content |
|---|---|
| `fact_viability_score` (warehouse and `data/processed/`) | The viability score (0-100) and rank of every municipality, its suitability and market-fit scores and its eight domain scores |
| `fact_viability_drivers` (warehouse and `data/processed/`) | The SHAP value of every model feature for every municipality |
| `data/processed/model_features.parquet` and `.csv` | The feature table the model used |
| `models/artifacts/` | The selected model (`viability_model.txt` for LightGBM, `viability_model.csv` with the coefficients for the logistic regression), its metrics and those of every candidate (`viability_metrics.json`), the feature importance and the cross-validated predictions (not versioned) |

The score blends two views of each municipality:

- the **suitability score** (70 %): every indicator is ranked from 0 (worst in Spain) to 100 (best), the indicators are averaged within their domain with fixed weights, and the domains are weighted: energy 25, connectivity 20, water 12, climate 10, land 10, risk 10, socioeconomic 8 and environmental 5. A missing indicator is left out of its domain's average; a domain without any indicator gets the neutral 50;
- the **market-fit score** (30 %): the percentile of a classifier trained on the municipalities that already host a data center (PeeringDB facilities located inside each municipality). It uses territorial indicators only: the two built from PeeringDB (distance to an Internet exchange and data centers within 50 km) stay out of the model so that it cannot recognize the answer. Two candidates compete, LightGBM and an L1-penalized (sparse) logistic regression on standardized, log-transformed indicators. Both are validated with cross-validation grouped by province, repeated with five seeds, and the one with the better average precision is kept; both are compared with two baselines, population and the suitability score alone. Their SHAP values are exact: TreeSHAP for LightGBM, the coefficient times the standardized value for the logistic regression.

INE publishes companies by sector only for municipalities over 5,000 inhabitants, so the information and communications companies of the smaller ones are estimated from their total companies and the share of the municipalities between 5,000 and 10,000 inhabitants (zero where even the total is hidden).

The step stops with an error if a score is missing or outside 0-100, if fewer than 25 municipalities host a data center, if the cross-validated ROC AUC falls below 0.75, if the SHAP values do not add up to the model output, or if Madrid or Barcelona fall outside the top 5 %.

### Time series forecasts

The forecasts run after the viability model in every pipeline run, or on their own with:

```bash
python -m models.forecast
```

They extrapolate ten years ahead the variables that drive a data center's operation: electricity demand (Spain month by month, and every region per year), the wholesale electricity price (month by month), the renewable share of generation, the carbon intensity of the five electricity systems (peninsular, Balearic, Canary, Ceuta and Melilla) and the population (Spain and every region). The step writes:

| Output | Content |
|---|---|
| `fact_forecast` (warehouse and `data/processed/`) | The median forecast of every variable, scope and month or year, with its 80 % and 95 % prediction intervals, the method kept and its specification |
| `fact_forecast_accuracy` (warehouse and `data/processed/`) | The backtest of every candidate method: mean absolute percentage error (MAPE) and how often the 80 % and 95 % intervals contained the actual value |
| `models/artifacts/` | `forecast_metrics.json` (the selected methods and the headline forecasts) and `forecast_backtest.csv` (not versioned) |

How they are made:

- every series is modeled on the logarithm (demand, price, population, carbon intensity) or the logit (shares), so forecasts stay positive and shares stay between 0 and 100 %;
- simple baselines compete with statsmodels models. Monthly demand: seasonal naive, ETS (exponential smoothing) and SARIMA. Yearly series: naive, drift, ETS and ARIMA. Inside ETS and (S)ARIMA the specification is chosen by AICc, and (S)ARIMA fits whose moving-average coefficient cannot be told apart from the invertibility boundary are discarded, because such a term turns the model into a fixed trend line with intervals that barely widen. Wholesale prices revert to the cost of the marginal technology, so only mean-reverting models compete for the price: the historical mean and a stationary SARIMA;
- rolling-origin backtesting picks the method of each group of series: every candidate is trained up to three past origins and forecasts what followed (24 months, or 3 years), and the lowest MAPE wins;
- the kept method is refitted on the full history and simulated 1,000 times; the intervals are quantiles of the simulated paths, and the yearly values of a monthly series come from the same paths;
- each year the regional forecasts are scaled to add up to the national one, as the historical series do.

The step takes a few minutes, because it fits about 1,400 small models. It stops with an error if a forecast is missing or negative, if an interval does not contain its forecast, if a share leaves 0-100 %, if the regions do not add up to Spain, if the first forecast year departs from the last observed one by more than 15 % (demand) or 5 % (population), if every statsmodels method fails on the national demand, or if the national demand backtest MAPE exceeds 5 %. Without statsmodels it falls back to the baseline methods and logs a warning.

### Scenario simulator

The simulator (`models/simulator.py`) needs no training: it reads the viability scores, the territorial profiles and the forecasts from the warehouse, and evaluates a data center described by the user in all 8,132 municipalities in under a tenth of a second. It is used by the application, and from Python:

```python
from models import simulator as sim

context = sim.load_context()
center = sim.DataCenter(it_power_mw=50, pue=1.25, cooling_type="air", renewable_required_pct=100)
ranking = sim.simulate(center, context)  # one row per municipality, most suitable first
outlook, summary = sim.municipality_outlook(center, context, ranking.index[0])  # year by year at the best site
```

Every assumption it needs beyond the brief's inputs (water use by cooling type, solar and wind yields, network tolls, the electricity tax, construction cost per MW and its factor for each Uptime tier, colocation price, IP transit price, jobs per MW, discount rate, the highest rack density each cooling type handles) is a field of `sim.Assumptions`, documented with its source and adjustable in the application.

Every input of the brief changes a result. The location-independent ones are checked by `sim.design_checks(center)`: the power per rack against the limit of the cooling type, the power per server, the servers per 42U rack, the racks per technical room, the IT power per square meter of built area, the redundancy of the tier, and the storage and computing capacity per MW. The tier also sets the construction cost and the grid check: Tier III and IV need two independent grid feeds, so a municipality with fewer than two substations within 25 km is rated "limited" for them. The peak traffic sets the IP transit cost, which is part of the operating cost.

### Notebooks

The exploratory analysis and the model evaluation are Jupyter notebooks in `notebooks/`, run on the warehouse that the pipeline builds:

| Notebook | Content |
|---|---|
| `01_exploratory_analysis.ipynb` | Data quality, distributions, maps, correlations, data center municipalities versus the rest, domain trade-offs |
| `02_viability_model.ipynb` | Cross-validation against baselines, SHAP explanations, the most viable municipalities |
| `03_forecasting.ipynb` | Backtest of the forecasting methods; ten-year forecasts of electricity demand (Spain, regions and municipalities), price, renewable share, carbon intensity and population |

Open them with `jupyter lab`, or run them from the command line, saving the results inside each notebook:

```bash
jupyter nbconvert --to notebook --execute --inplace notebooks/01_exploratory_analysis.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/02_viability_model.ipynb
jupyter nbconvert --to notebook --execute --inplace notebooks/03_forecasting.ipynb
```

## Running the application

The application (dashboards and scenario simulator) is a web application in `app/`: a JSON API built with FastAPI (`app/server.py`, on top of `app/services.py` and `models/simulator.py`) and a frontend of HTML, CSS and JavaScript (`app/static/`), served as a minified production build (`app/static/dist/`). Once the pipeline has built the warehouse, start it from the repository root:

```bash
python -m app
```

and open http://127.0.0.1:8000. Options: `--port 8080` to use another port, `--host 0.0.0.0` to open it to other computers on the network, and `--dev` to serve the frontend sources instead of their build (see below). Stop it with Ctrl+C.

It has four pages: Overview (key figures, viability map, the ten most viable municipalities, forecast highlights and the method), Explore (the profile of any municipality: scores, SHAP drivers, indicators, location and electricity forecast), Simulator and Forecasts. The light and dark themes follow the system setting and can be switched from the header; the choice is remembered.

Everything the browser needs is served by the application itself, so it works without Internet access: the DM Sans fonts of the RackCast logo (`app/static/fonts`, SIL Open Font License), the logos and favicon (`app/static/brand`), a partial plotly.js bundle (`app/static/vendor/plotly`, MIT License, with MapLibre GL, BSD License), and the Swagger UI of the API documentation (`app/static/vendor/swagger-ui`, Apache License 2.0). The maps are drawn from the municipal boundaries of the Data Lake, with no map tiles.

The pages load what they need when they need it: plotly.js comes with the first chart, holding only the four chart types RackCast draws (lines, bars and the two map types) instead of the whole library, and the map part (MapLibre GL, the largest) comes with the first map, which is drawn when it scrolls into view. The text and figures of a page therefore appear first, and the pages without a map never download it. Static files whose name holds a content hash are cached by the browser for good; the others are checked for changes on every visit.

The API is documented at http://127.0.0.1:8000/api/docs. Its main endpoints:

| Endpoint | Content |
|---|---|
| `GET /api/overview` | Key figures, the ten most viable municipalities and the forecast headlines |
| `GET /api/municipalities` and `GET /api/municipalities/{code}` | Every municipality, and the scores, SHAP drivers, indicators and demand forecast of one |
| `GET /api/geo/municipalities` | Municipal boundaries for the maps (GeoJSON, Canary Islands in an inset) |
| `GET /api/simulator/schema` and `POST /api/simulate` | Inputs and defaults of the simulator, and a simulation in every municipality |
| `GET /api/forecasts` and `GET /api/forecasts/series` | The forecast catalog, and one forecast with its history and backtest |

When the warehouse has not been built, the API answers 503 and the pages show how to build it. Invalid simulator inputs are answered with 422 and a message that names the field; the simulator page shows it with the label of that field. A chart or map that cannot be drawn says so in its place, and the rest of the page keeps working.

### Frontend build and checks

The frontend sources are plain JavaScript modules that run in the browser as they are, typed with JSDoc comments that TypeScript checks in strict mode (`app/static/js/types.d.ts` describes the JSON of the API). The build bundles and minifies them, and the outputs are committed, so running the application never needs Node.js. To change the frontend, install the tools once:

```bash
npm install
npx playwright install chromium
```

Then:

| Command | What it does |
|---|---|
| `python -m app --dev` | Serves the sources, so a change shows on reload without a build |
| `npm run check` | ESLint, the TypeScript type check and html-validate on the page |
| `npm run build` | Bundles and minifies the script and stylesheet into `app/static/dist` |
| `npm run build:plotly` | Rebuilds the partial plotly.js bundle (only after updating plotly.js) |
| `npm run test:e2e` | Browser tests (Playwright) on a phone and a desktop screen, described below |

Run `npm run build` after any change to `app/static` and commit the result: the Python test suite fails while the build is older than its sources.

The browser tests start the application on port 8765 with the Python of the active environment (activate `.venv` first, or set the `PYTHON` variable to its interpreter) and need the warehouse. On every page, in both themes, they check that nothing is logged as an error, that nothing scrolls sideways, that every chart and map is drawn, that axe finds no WCAG 2.1 AA violation, and that the rendered HTML passes html-validate; then they use the theme switch, the search, a click on the map (on a desktop screen), the simulator inputs, its error messages and its ranking, and the forecast tabs.

## Deployment

RackCast runs as one Python process that serves the API and the web pages from the Data Warehouse, which it opens read-only. A process uses about 300 MB of memory once its caches are loaded; the warehouse takes about 100 MB on disk and the processed zone about 20 MB. Each process runs one simulation at a time, about 15 a second, and queues the others while it keeps serving the pages: more simultaneous users need more processes (workers). Neither the application nor its pages need the Internet once the pipeline has run, and the application needs no secret: the AEMET key is only used by the pipeline.

### On one computer or a local network

For a demonstration or for a team on the same network, run the application on any computer with the warehouse:

```bash
python -m app --host 0.0.0.0 --port 8000
```

Other computers then open `http://<the computer's IP address>:8000`. On Windows, allow Python through the firewall when it asks; on Linux, open the port in the firewall if one is active (for example `sudo ufw allow 8000/tcp`).

### On a server

On a Linux server, run the application as a service behind a web server that provides HTTPS.

1. Install it as in [Installation](#installation), in a dedicated account (for example `rackcast`) and folder (for example `/opt/rackcast`), and copy the `warehouse/rackcast.duckdb` file built on another computer, or run the pipeline on the server (see [Maintenance](#maintenance)).
2. Run it with uvicorn on the local interface only, with one worker per CPU core; each worker loads its own caches:

   ```bash
   /opt/rackcast/.venv/bin/uvicorn app.server:app --host 127.0.0.1 --port 8000 --workers 2
   ```

3. Start it with the server, for example with a systemd service (`/etc/systemd/system/rackcast.service`):

   ```ini
   [Unit]
   Description=RackCast web application
   After=network.target

   [Service]
   User=rackcast
   WorkingDirectory=/opt/rackcast
   ExecStart=/opt/rackcast/.venv/bin/uvicorn app.server:app --host 127.0.0.1 --port 8000 --workers 2
   Restart=on-failure

   [Install]
   WantedBy=multi-user.target
   ```

   ```bash
   sudo systemctl enable --now rackcast
   ```

4. Publish it through a reverse proxy with HTTPS, for example nginx with a Let's Encrypt certificate:

   ```nginx
   # At most 5 simulations a second per visitor, with bursts of 10; more answer 429.
   limit_req_zone $binary_remote_addr zone=simulations:10m rate=5r/s;

   server {
       listen 443 ssl;
       server_name rackcast.example.org;
       ssl_certificate     /etc/letsencrypt/live/rackcast.example.org/fullchain.pem;
       ssl_certificate_key /etc/letsencrypt/live/rackcast.example.org/privkey.pem;
       client_max_body_size 64k;

       location = /api/simulate {
           limit_req zone=simulations burst=10;
           limit_req_status 429;
           proxy_pass http://127.0.0.1:8000;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-Proto $scheme;
       }

       location / {
           proxy_pass http://127.0.0.1:8000;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```

   The limit keeps one visitor from filling the simulation queue; a person changing inputs in the simulator stays well below it.

The application already compresses its answers and sends the cache headers of its static files: files whose name holds a content hash (`app/static/dist/`) are cached for a year, the others are checked for changes on every visit. The application has no user accounts, because it only reads public data; to restrict who can open it, add authentication in the reverse proxy (for example `auth_basic` in nginx).

To publish a new version, update the code (`git pull`), install any new requirements, and restart the service (`sudo systemctl restart rackcast`). The application reads the warehouse once per process, so a rebuilt warehouse also takes effect when the service restarts.

## Maintenance

### Refreshing the data

The sources publish on different calendars. Run the full pipeline at least once a year, in January, once INE has published the municipalities and register population of 1 January; the monthly sources (Red Eléctrica, AEMET, SEPE, the hydrological bulletin) can be refreshed more often:

| Source | Published | Refresh |
|---|---|---|
| INE list of municipalities, Municipal Register | Every year, data on 1 January | January |
| Red Eléctrica demand, generation, emissions and prices; AEMET; SEPE; hydrological bulletin | Every month or week | Every month or quarter, or yearly with the rest |
| INE income Atlas and Central Business Directory | Every year, in the autumn | Yearly |
| Catastro statistics | Every June | Yearly |
| SETELECO coverage | Every year, data of June | Yearly |
| PeeringDB, TeleGeography, OpenStreetMap substations | Continuously | Yearly, or before a siting decision |
| Natura 2000 and protected areas; IGN transport networks | When designations or networks change | Yearly |
| River basin plans; flood risk maps; seismic model; 2021 census | Six-year cycles (plans 2022-2027) or once | When a new edition appears |

To refresh, download every source again and rebuild everything (the warehouse, the viability scores and the forecasts), with the tests at the end:

```bash
python -m etl.run_pipeline --force --check
```

`--year` sets the reference year of every step: the municipality list of 1 January of that year and, for the yearly sources, the periods up to it (2026 by default, `REFERENCE_YEAR` in `etl/config.py`); for the refresh of January 2027, run with `--year 2027` or change `REFERENCE_YEAR`. Without `--force` the files already in the raw zone are reused, which rebuilds the warehouse, the scores and the forecasts from the same downloads, much faster.

The viability model and the forecasts are retrained by every run: there is no model to update by hand. After a refresh, check the run:

- the pipeline stops with an error if any validation rule fails, and `logs/pipeline.log` keeps the full output of the last run, test results included;
- re-run the three notebooks (see [Notebooks](#notebooks)) and compare the most viable municipalities, the cross-validated scores of the model and the backtest errors of the forecasts with the previous year;
- restart the application, so that it reads the new warehouse.

Keep a copy of `data/raw/` before downloading again: it holds the original files, so any earlier result can be rebuilt with `python -m etl.run_pipeline` (without `--force`).

### When a source changes

Official sources sometimes change a format, a table number or an address. The steps are written to fail loudly rather than load wrong data: each one validates its output, compares it with known figures and stops with a message that names the problem. Update the affected `etl/extract_<source>.py`, add the case to its test in `tests/`, and run the pipeline again. If a server refuses a download from your network, the error shows the address and where to save the file by hand.

### Updating the software

- Python packages: try new versions in a test environment first and run `python -m etl.run_pipeline --check`. scikit-learn 1.10 deprecates arguments that `models/viability.py` uses (`C` with the `liblinear` solver) and prints warnings, so `requirements.txt` keeps it below 1.10 until the model is adapted.
- Frontend: run `npm run check`, `npm run build` and `npm run test:e2e` after any change to `app/static` (see [Frontend build and checks](#frontend-build-and-checks)), and `npm run build:plotly` after updating plotly.js.
- Commits: the tests in `tests/` and `ruff check .` (settings in `ruff.toml`) must pass before every commit; `tests/test_server.py` also fails when the committed frontend build is older than its sources.
- Versions: the minimum versions in `requirements.txt` were checked on Python 3.10 (the warehouse build, the viability model, the forecasts and the tests), and the latest ones on Python 3.13.

### Troubleshooting

| Problem | Solution |
|---|---|
| The pages say the data has not been built yet | Run `python -m etl.run_pipeline`, then restart the application |
| The AEMET step stops without a key | Set `AEMET_API_KEY` (see [AEMET API key](#aemet-api-key)) and open a new terminal |
| The grid step cannot reach any Overpass server | Run the query of `etl/extract_grid_substations.py` at https://overpass-turbo.eu and save the result as `data/raw/osm/substations.json` |
| INE, Catastro or SEPE refuse a download | Download the file shown in the error with a browser and save it where the error says; the next run uses it |
| `python -m app` says the port is in use | Another program, or another RackCast, uses port 8000: stop it or add `--port 8080` |
| A page shows old content after an update | Reload it ignoring the cache (Ctrl+F5); if you changed `app/static`, run `npm run build` |
| `test_frontend_build_is_up_to_date` fails | The frontend sources changed without a build: run `npm run build` and commit `app/static/dist` |
