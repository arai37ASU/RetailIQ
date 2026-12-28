"""The parts of the Spark work that need no cluster: loading its files, comparing results."""

import duckdb
import pandas as pd

from retailiq import config, load
from retailiq.spark.compare import compare_warehouses


def test_month_folders_load_as_one_table_without_a_month_column(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "clean")
    monkeypatch.setattr(config, "DUCKDB_PATH", tmp_path / "test.duckdb")
    monkeypatch.setattr(load, "TABLES", ["sales", "stores"])
    for month, sale in (("2026-09", 1), ("2026-10", 2)):
        folder = tmp_path / "clean" / "sales" / f"month={month}"
        folder.mkdir(parents=True)
        pd.DataFrame({"sale_line_id": [sale]}).to_parquet(folder / "part-0.parquet", index=False)
    pd.DataFrame({"store_id": [1]}).to_parquet(tmp_path / "clean" / "stores.parquet", index=False)

    assert load.load_duckdb() == {"sales": 2, "stores": 1}
    with duckdb.connect(str(tmp_path / "test.duckdb")) as conn:
        assert conn.execute("from raw.sales order by all").fetchall() == [(1,), (2,)]


def warehouse(path, revenue, units=5):
    with duckdb.connect(str(path)) as conn:
        conn.execute("create schema analytics_marts")
        conn.execute("create table analytics_marts.fct_sales as "
                     f"select {units} as units, {revenue}::double as revenue")
    return path


def test_warehouses_are_compared_to_six_decimals(tmp_path):
    first = warehouse(tmp_path / "a.duckdb", "0.3")
    assert compare_warehouses(first, warehouse(tmp_path / "b.duckdb", "0.30000000000000004")) == {}
    changed = {"analytics_marts.fct_sales": "2 different row(s)"}
    assert compare_warehouses(first, warehouse(tmp_path / "c.duckdb", "0.301")) == changed
    assert compare_warehouses(first, warehouse(tmp_path / "d.duckdb", "0.3", units=6)) == changed
    duckdb.connect(str(tmp_path / "e.duckdb")).close()
    assert "tables" in compare_warehouses(first, tmp_path / "e.duckdb")
