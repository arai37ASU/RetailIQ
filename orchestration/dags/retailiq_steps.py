"""How both workflows run a step: a shell command in the pipeline's own virtualenv."""

from datetime import timedelta

from airflow.providers.standard.operators.bash import BashOperator

HOME = "/opt/retailiq"
PYTHON = f"{HOME}/venv/bin/python"
DBT = f"{HOME}/venv/bin/dbt"
BUILD_WAREHOUSE = f"{DBT} build --project-dir warehouse --profiles-dir warehouse"


def step(name: str, command: str, retries: int = 0, data: str = "data", **env) -> BashOperator:
    return BashOperator(
        task_id=name,
        bash_command=command,
        cwd=HOME,
        env={
            "PYTHONPATH": HOME,
            "RETAILIQ_DATA_DIR": f"{HOME}/{data}",
            "RETAILIQ_DUCKDB": f"{HOME}/{data}/retailiq.duckdb",
            "DBT_TARGET_PATH": "/tmp/dbt-target",
            "DBT_LOG_PATH": "/tmp/dbt-logs",
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            **env,
        },
        append_env=True,
        retries=retries,
        retry_delay=timedelta(seconds=30),
    )
