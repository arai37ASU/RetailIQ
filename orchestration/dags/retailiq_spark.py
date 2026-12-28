"""Build the same warehouse with Spark and HDFS doing the cleaning.

The dbt models are the ones retailiq_pipeline uses. The last step checks the daily totals
that Spark made from HDFS against the ones dbt made from DuckDB.

Needs the Spark cluster to be running (docs/spark.md). It works in data/airflow_spark, so
it can't get in the way of the other workflow or its dashboards' files.
"""

from datetime import timedelta

import pendulum
from airflow.sdk import Param, dag
from retailiq_steps import BUILD_WAREHOUSE, HOME, PYTHON, step

DATA = "data/airflow_spark"


@dag(
    schedule=None,
    start_date=pendulum.datetime(2026, 12, 1, tz="America/Phoenix"),
    catchup=False,
    max_active_runs=1,  # one HDFS staging folder, one DuckDB file
    default_args={"execution_timeout": timedelta(minutes=20)},
    params={
        "days": Param(90, type="integer", minimum=1, maximum=365),
        "seed": Param(42, type="integer", minimum=0),
    },
    tags=["retailiq", "spark"],
    doc_md=__doc__,
)
def retailiq_spark():
    def job(name: str, **options):
        return step(name, f"{PYTHON} -m retailiq.spark.job {name}", data=DATA, **options)

    generate = step(
        "generate", f'{PYTHON} -m retailiq.generate --days "$DAYS" --seed "$SEED"', data=DATA,
        DAYS="{{ params.days }}", SEED="{{ params.seed }}",
    )
    # These repeat safely: each replaces its own output. A retry helps if a worker or the
    # network dropped out. The clean step isn't retried, because its checks fail on bad data.
    upload = job("upload", retries=2)
    clean = job("clean")
    summarize = job("summarize", retries=2)
    download = job("download", retries=2)
    load = step("load", f"{PYTHON} -m retailiq.load", retries=2, data=DATA,
                RETAILIQ_CLEAN_DIR=f"{HOME}/{DATA}/spark")
    build_warehouse = step("build_warehouse", BUILD_WAREHOUSE, data=DATA)
    compare_totals = step("compare_totals", f"{PYTHON} -m retailiq.spark.compare totals", data=DATA)

    (generate >> upload >> clean >> summarize >> download >> load >> build_warehouse
     >> compare_totals)


retailiq_spark()
