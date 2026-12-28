"""Load the cleaned files into the warehouse: python -m retailiq.load [--to bigquery]

DuckDB is the default: one local file, no server and no account. BigQuery uses
load jobs, which are free. It needs GCP_PROJECT and a login from
`gcloud auth application-default login`. Both replace each table in full.
"""

import argparse
import io
import os

import duckdb
import pandas as pd
from pandas.api import types

from retailiq import config

TABLES = ["stores", "categories", "products", "sales", "inventory", "robot_scans",
          "shelf_observations", "stockouts", "restocks", "rejected_rows", "load_audit"]


def parquet_path(table: str):
    """One file from the pandas step, or a folder of files from the Spark one."""
    folder = config.CLEAN_DIR / table
    return folder if folder.is_dir() else config.CLEAN_DIR / f"{table}.parquet"


def load_duckdb() -> dict[str, int]:
    counts = {}
    with duckdb.connect(str(config.DUCKDB_PATH)) as conn:
        conn.execute("create schema if not exists raw")
        for table in TABLES:
            path = parquet_path(table)
            # Spark's month folders are only a way of storing the rows, not a column.
            conn.execute(f"create or replace table raw.{table} as "
                         "select * from read_parquet(?, hive_partitioning = false)",
                         [f"{path}/**/*.parquet" if path.is_dir() else str(path)])
            counts[table] = conn.execute(f"select count(*) from raw.{table}").fetchone()[0]
    return counts


def bigquery_type(column: pd.Series) -> str:
    if types.is_datetime64_any_dtype(column):
        return "DATETIME"  # local store time, so no time zone
    if types.is_integer_dtype(column):
        return "INT64"
    return "FLOAT64" if types.is_float_dtype(column) else "STRING"


def load_bigquery() -> dict[str, int]:
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import bigquery

    if os.environ.get("BIGQUERY_EMULATOR_HOST"):
        client = bigquery.Client(project="retailiq-test", credentials=AnonymousCredentials())
    else:
        client = bigquery.Client(project=os.environ["GCP_PROJECT"])
    if "retailiq_raw" not in {d.dataset_id for d in client.list_datasets()}:
        dataset = bigquery.Dataset(f"{client.project}.retailiq_raw")
        dataset.location = "US"
        client.create_dataset(dataset)

    counts = {}
    for table in TABLES:
        name = f"{client.project}.retailiq_raw.{table}"
        frame = pd.read_parquet(parquet_path(table), partitioning=None)
        options = bigquery.LoadJobConfig(
            schema=[bigquery.SchemaField(c, bigquery_type(frame[c])) for c in frame],
            source_format=bigquery.SourceFormat.CSV, skip_leading_rows=1,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
        file = io.BytesIO(frame.to_csv(index=False, date_format="%Y-%m-%d %H:%M:%S").encode())
        client.load_table_from_file(file, name, job_config=options).result()
        counts[table] = next(iter(client.query(f"select count(*) as n from `{name}`").result())).n
    return counts


def main():
    parser = argparse.ArgumentParser(description="Load cleaned files into the warehouse.")
    parser.add_argument("--to", choices=["duckdb", "bigquery"], default="duckdb")
    counts = load_bigquery() if parser.parse_args().to == "bigquery" else load_duckdb()
    for table, count in counts.items():
        print(f"raw.{table}: {count:,} rows")


if __name__ == "__main__":
    main()
