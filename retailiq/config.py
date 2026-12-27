"""Paths and settings, each overridable with an environment variable."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("RETAILIQ_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
DUCKDB_PATH = Path(os.environ.get("RETAILIQ_DUCKDB", DATA_DIR / "retailiq.duckdb"))

# Every store is in Arizona, which has no daylight saving time.
STORE_TIMEZONE = "America/Phoenix"
