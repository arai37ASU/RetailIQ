"""Paths and settings, each overridable with an environment variable."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("RETAILIQ_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
# Point this at data/spark to load what the Spark jobs cleaned instead.
CLEAN_DIR = Path(os.environ.get("RETAILIQ_CLEAN_DIR", DATA_DIR / "clean"))
DUCKDB_PATH = Path(os.environ.get("RETAILIQ_DUCKDB", DATA_DIR / "retailiq.duckdb"))

# Every store is in Arizona, which has no daylight saving time.
STORE_TIMEZONE = "America/Phoenix"

# The optional Spark and HDFS cluster (docs/spark.md).
SPARK_URL = os.environ.get("RETAILIQ_SPARK_URL", "sc://spark-driver:15002")
HDFS_HOST = os.environ.get("RETAILIQ_HDFS_HOST", "namenode")
HDFS_ROOT = os.environ.get("RETAILIQ_HDFS_ROOT", "/retailiq")
SPARK_CLEAN_DIR = DATA_DIR / "spark"
