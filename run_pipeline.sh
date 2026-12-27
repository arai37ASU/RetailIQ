#!/bin/sh
# Run every step once, stopping at the first failure. The Airflow workflow runs the
# same commands as separate tasks.
set -eu
cd "$(dirname "$0")"
export RETAILIQ_DUCKDB="${RETAILIQ_DUCKDB:-$PWD/data/retailiq.duckdb}"

python -m retailiq.generate "$@"
python -m retailiq.clean
python -m retailiq.load
dbt build --project-dir warehouse --profiles-dir warehouse
python -m retailiq.export
