"""Project-wide paths and settings shared by every RackCast pipeline step."""

from pathlib import Path

# Repository root: this file lives in <root>/etl/config.py.
ROOT_DIR = Path(__file__).resolve().parents[1]

# Data Lake zones.
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

# Data Warehouse.
WAREHOUSE_DIR = ROOT_DIR / "warehouse"
WAREHOUSE_PATH = WAREHOUSE_DIR / "rackcast.duckdb"
SCHEMA_PATH = WAREHOUSE_DIR / "schema.sql"

# Reference date of the INE municipality list (1 January of this year).
REFERENCE_YEAR = 2026

# Network settings for downloads.
HTTP_TIMEOUT_SECONDS = 60
HTTP_RETRIES = 3
