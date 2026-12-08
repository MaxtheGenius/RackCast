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

## Building the Data Warehouse

The Data Warehouse is a DuckDB file at `warehouse/rackcast.duckdb` with a star schema defined in `warehouse/schema.sql`. It is rebuilt from the processed zone at the end of every pipeline run, or on its own with:

```bash
python -m warehouse.build_warehouse
```

All tables use the 5-digit INE municipality code (`municipality_code`) as the join key.
## Training the models
## Running the application
## Deployment
## Maintenance
