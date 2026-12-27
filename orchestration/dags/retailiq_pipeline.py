"""Build the retail warehouse: generate, clean, load, transform and test, export.

Each step only starts if the one before it succeeded, so the dashboards' files are
never replaced by data that failed a test. The steps are the same commands as in
run_pipeline.sh.

There is no schedule. The data is synthetic and the same seed always gives the same
rows, so a nightly run would change nothing. With real store exports, the generate
step would become an extract step and the workflow would get a daily schedule.
"""

from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import Param, dag

HOME = "/opt/retailiq"
PYTHON = f"{HOME}/venv/bin/python"
DBT = f"{HOME}/venv/bin/dbt"


@dag(
    schedule=None,
    start_date=pendulum.datetime(2026, 12, 1, tz="America/Phoenix"),
    catchup=False,
    max_active_runs=1,  # DuckDB allows one writer at a time
    default_args={"execution_timeout": timedelta(minutes=10)},
    params={
        "days": Param(90, type="integer", minimum=1, maximum=365),
        "seed": Param(42, type="integer", minimum=0),
    },
    tags=["retailiq"],
    doc_md=__doc__,
)
def retailiq_pipeline():
    def step(name: str, command: str, retries: int = 0, **env) -> BashOperator:
        return BashOperator(
            task_id=name,
            bash_command=command,
            cwd=HOME,
            env={
                "PYTHONPATH": HOME,
                "RETAILIQ_DUCKDB": f"{HOME}/data/retailiq.duckdb",
                "DBT_TARGET_PATH": "/tmp/dbt-target",
                "DBT_LOG_PATH": "/tmp/dbt-logs",
                "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
                **env,
            },
            append_env=True,
            retries=retries,
            retry_delay=timedelta(seconds=30),
        )

    generate = step(
        "generate", f'{PYTHON} -m retailiq.generate --days "$DAYS" --seed "$SEED"',
        DAYS="{{ params.days }}", SEED="{{ params.seed }}",
    )
    clean = step("clean", f"{PYTHON} -m retailiq.clean")
    # The database file can be locked for a moment by someone reading it.
    load = step("load", f"{PYTHON} -m retailiq.load", retries=2)
    # Not retried: the same data would fail the same test again.
    build_warehouse = step("build_warehouse", f"{DBT} build --project-dir warehouse --profiles-dir warehouse")
    export = step("export", f"{PYTHON} -m retailiq.export", retries=2)

    generate >> clean >> load >> build_warehouse >> export


retailiq_pipeline()
