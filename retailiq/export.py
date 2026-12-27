"""Write the reporting tables as CSV for dashboards: python -m retailiq.export

Tableau, Looker Studio and Excel can all read these files. The faster Tableau format
is made separately by tableau/build_workbook.py, because Tableau's library crashes
in Docker on Macs with Apple chips.
"""

import duckdb

from retailiq import config

TABLES = ["rpt_operations_daily", "rpt_store_product_daily", "rpt_stockouts",
          "rpt_attention", "rpt_data_quality_daily"]


def main():
    folder = config.DATA_DIR / "tableau"
    folder.mkdir(exist_ok=True)
    with duckdb.connect(str(config.DUCKDB_PATH), read_only=True) as conn:
        for table in TABLES:
            path = folder / f"{table}.csv"
            conn.execute(f"copy analytics_reporting.{table} to '{path}' (header)")
            rows = conn.execute(f"select count(*) from analytics_reporting.{table}").fetchone()[0]
            print(f"{path.name}: {rows:,} rows")


if __name__ == "__main__":
    main()
