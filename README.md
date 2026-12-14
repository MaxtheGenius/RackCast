<p align="center">
  <img src="docs/assets/RackCastLogoAndTaglineGreen.svg" alt="RackCast — Forecast your footprint" width="520">
</p>

# RackCast

**A Big Data platform that predicts how viable it is to build a data center in any municipality in Spain.**

Project 3 · Professional Training Master's Degree in Artificial Intelligence and Big Data (Stucom). Created by Maxime Pol Marcet.

---

## What it does

RackCast combines territorial data (demographics, energy, water, climate, telecommunications, transport, land, and socioeconomic and environmental impact) with the parameters of a data center (infrastructure, energy and water consumption, connectivity and economics) to:

- Calculate an **overall viability score** for each municipality.
- Simulate **scenarios** by changing the data center's characteristics.
- Forecast **short- and medium-term trends** (10-year electricity demand, operating costs, return on investment).
- Present the results in **interactive dashboards** for decision-making.

## Architecture

![RackCast data flow: open data sources, ETL, Data Lake, Data Warehouse, models and web application](docs/assets/architecture.png)

| Layer | Technology | Folder |
|---|---|---|
| Ingestion and ETL | Python, pandas, requests | `etl/` |
| Data Lake | Original files + Parquet | `data/raw`, `data/processed` |
| Data Warehouse | DuckDB (star schema) | `warehouse/` |
| Exploratory data analysis | Jupyter, pandas, matplotlib | `notebooks/` |
| Machine learning | scikit-learn, LightGBM, SHAP explanations | `models/` |
| Time series | statsmodels (ETS / SARIMA) with backtesting | `models/` |
| Simulator and dashboards | FastAPI API; HTML, CSS and JavaScript type-checked with TypeScript and bundled with esbuild; Plotly.js | `app/` |

## Repository structure

```
RackCast/
├── data/
│   ├── raw/            # Data Lake: original data as downloaded (not versioned)
│   └── processed/      # Data Lake: clean data in Parquet (not versioned)
├── warehouse/          # Data Warehouse schema and build scripts (DuckDB)
├── etl/                # One script per data source, plus the orchestrator
├── notebooks/          # Exploratory analysis, viability model and forecasts
├── models/             # Viability model and time series forecasts
├── app/                # Web application: API (FastAPI), frontend (static/, built into static/dist) and build scripts (build/)
├── tests/              # Tests (pytest; browser tests with Playwright in tests/e2e)
└── docs/               # Installation guide, user guide and assets
```

## Getting started

```bash
git clone https://github.com/MaxtheGenius/RackCast.git
cd RackCast

python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

Run the data pipeline (downloads the sources into the Data Lake and rebuilds the Data Warehouse), then the tests:

```bash
python -m etl.run_pipeline --check
```

The run is also saved to `logs/pipeline.log`.

Then start the web application (dashboards and scenario simulator) and open http://127.0.0.1:8000:

```bash
python -m app
```

The frontend is committed already built, so Node.js is only needed to change it (see "Frontend build and checks" in the guide). Full installation and deployment steps are in the [installation guide](docs/installation_guide.md).

## Deliverables

- [x] Project specification document (data sources, dashboard, data analysis, data visualization, data management and storage), delivered as the Google Doc "P3 | RackCast" ([read it on Google Docs](https://docs.google.com/document/d/10df77DduB-q2oKIQGKkc_XgohYs1ZA45wGu3i1cfZ8M/edit?usp=sharing))
- [x] Working prototype of the prediction platform: this repository, with the ETL pipeline (`etl/`), the Data Warehouse (`warehouse/`), the models and the simulator (`models/`), the analysis notebooks (`notebooks/`), the web application (`app/`) and the tests (`tests/`)
- [x] Video of the system running through eight test cases, recorded on the running application with an English narration ([watch it on Google Drive](https://drive.google.com/file/d/1Um5Mtnte5tJC4L2C9P_9EmrIJsyLi1e0/view?usp=sharing)):
  1. Score every municipality: the viability map and ranking, and the profile of León
  2. A 20 MW data center in León: energy, water, design checks, the municipalities that pass, cost, return, jobs and carbon
  3. 200 MW with evaporative cooling: the design checks flag the racks, then immersion cooling clears them
  4. 100 % renewable energy with 20 MW of own solar panels
  5. A maximum latency of 3 ms
  6. The least regulatory or environmental risk, and a new weighting of the domains
  7. Las Palmas de Gran Canaria, on the grid of the Canary Islands
  8. The ten-year forecasts, yearly and monthly
- [x] Promotional video: RackCast in two minutes, with real screens of the application ([watch it on Google Drive](https://drive.google.com/file/d/1LPTpNcl0Vz3VPXLRhv4ZryDmeBU6AlTF/view?usp=sharing))
- [x] [Installation and deployment guide](docs/installation_guide.md)
- [x] [End-user guide](docs/user_guide.md)

## Author

Created by Maxime Pol Marcet.
