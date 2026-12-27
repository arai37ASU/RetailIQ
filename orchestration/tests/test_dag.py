"""Check the workflow's structure. Runs inside the Airflow image, needs no database."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))

from retailiq_pipeline import retailiq_pipeline  # noqa: E402

dag = retailiq_pipeline()


def test_steps_run_in_order():
    order = ["generate", "clean", "load", "build_warehouse", "export"]
    assert [task.task_id for task in dag.topological_sort()] == order
    for before, after in zip(order, order[1:]):
        assert dag.get_task(after).upstream_task_ids == {before}


def test_nothing_is_exported_after_a_failed_step():
    assert all(task.trigger_rule == "all_success" for task in dag.tasks)


def test_runs_do_not_overlap():
    assert dag.max_active_runs == 1
    assert dag.catchup is False


def test_failed_data_tests_are_not_retried():
    assert dag.get_task("build_warehouse").retries == 0
    assert dag.get_task("load").retries == 2


def test_settings_are_not_pasted_into_the_shell_command():
    assert all("{{" not in task.bash_command for task in dag.tasks)
