"""Check the structure of the Spark workflow. Needs no cluster."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))

from retailiq_pipeline import retailiq_pipeline  # noqa: E402
from retailiq_spark import retailiq_spark  # noqa: E402

dag = retailiq_spark()


def test_steps_run_in_order():
    order = ["generate", "upload", "clean", "summarize", "download", "load", "build_warehouse",
             "compare_totals"]
    assert [task.task_id for task in dag.topological_sort()] == order
    for before, after in zip(order, order[1:]):
        assert dag.get_task(after).upstream_task_ids == {before}
    assert all(task.trigger_rule == "all_success" for task in dag.tasks)


def test_bad_data_is_not_retried():
    assert dag.get_task("clean").retries == 0
    assert dag.get_task("build_warehouse").retries == 0


def test_the_two_workflows_use_different_files():
    other = {task.env["RETAILIQ_DUCKDB"] for task in retailiq_pipeline().tasks}
    mine = {task.env["RETAILIQ_DUCKDB"] for task in dag.tasks}
    assert len(mine) == 1 and not mine & other


def test_the_warehouse_is_loaded_from_the_spark_output():
    assert dag.get_task("load").env["RETAILIQ_CLEAN_DIR"].endswith("/airflow_spark/spark")
