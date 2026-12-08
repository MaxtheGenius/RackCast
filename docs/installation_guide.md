# Installation and Deployment Guide

> To be completed as the project progresses.

## Requirements

- Python 3.10 or later
- Git
- An Internet connection for the first pipeline run (the sources are downloaded from official open data portals)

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

| Script | Source | Output |
|---|---|---|
| `extract_ine_municipalities.py` | INE, list of municipalities and their codes on 1 January | `data/processed/dim_municipality.parquet` |
| `extract_ine_population.py` | INE table 29005, official Municipal Register population by municipality, 1996 onwards | `data/processed/fact_demographics.parquet` |
| `extract_gisco_geography.py` | Eurostat GISCO, Local Administrative Units 2024 (municipal boundaries and areas) | `data/processed/municipality_geography.parquet`, `data/processed/municipalities.geojson` |
| `extract_aemet_climate.py` | AEMET OpenData, station inventory and validated daily climatological values, 2016-2025 | `data/processed/fact_climate.parquet` |

The first run downloads the AEMET climate data in about 250 requests of 15 days each, which takes 10 to 20 minutes because AEMET limits the number of requests per minute. The download can be interrupted at any time: the next run resumes where it stopped. AEMET measures at about 900 stations, so each municipality receives the inverse-distance-weighted average of its four nearest stations, per year and variable. A station-year is used only if it has at least 300 valid days of that variable.

## Building the Data Warehouse

The Data Warehouse is a DuckDB file at `warehouse/rackcast.duckdb` with a star schema defined in `warehouse/schema.sql`. It is rebuilt from the processed zone at the end of every pipeline run, or on its own with:

```bash
python -m warehouse.build_warehouse
```

All tables use the 5-digit INE municipality code (`municipality_code`) as the join key.

Municipal coordinates (centroids) and areas are added to `dim_municipality` from `municipality_geography.parquet`. After loading, the build derives metrics that combine sources, such as population density (population divided by area).

The view `climate_normals` summarizes the reference period per municipality: the averages of the annual values and the record maximum temperature.

Every fact table `fact_<domain>` is loaded automatically from `data/processed/fact_<domain>.parquet` when that file exists. A new ETL step only has to write its Parquet file with column names that match `warehouse/schema.sql`; a column the schema does not define stops the build with an error.

## Training the models
## Running the application
## Deployment
## Maintenance
