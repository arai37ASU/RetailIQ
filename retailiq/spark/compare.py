"""Check that Spark and pandas give the same answer.

    python -m retailiq.spark.compare tables      cleaned files, value by value
    python -m retailiq.spark.compare totals      Spark's daily totals against dbt's
    python -m retailiq.spark.compare warehouse OTHER.duckdb
                                                 every mart and reporting table of two
                                                 finished warehouses

`tables` needs data/clean (from pandas) and data/spark (from Spark), made from the same
raw files. Exits with code 1 if anything differs.
"""

import argparse
import json
import sys
from pathlib import Path

import duckdb

from retailiq import config
from retailiq.load import TABLES

# The reporting table has the store's name, the summary its number.
DBT_TOTALS = """
select rpt.calendar_date, stores.store_id, rpt.category_name,
       sum(rpt.units_sold) as units_sold, round(sum(rpt.revenue), 2) as revenue,
       sum(rpt.observations) as observations,
       sum(rpt.on_shelf_observations) as on_shelf_observations,
       count(*) filter (where rpt.last_observed_units = 0) as empty_at_last_look
from warehouse.analytics_reporting.rpt_store_product_daily as rpt
join warehouse.raw.stores as stores on rpt.store_name = stores.store_name
group by all
"""


def columns(conn, query: str) -> dict[str, str]:
    return {name: kind for name, kind, *_ in conn.execute(f"describe {query}").fetchall()}


def same_values(row: str) -> str:
    """A rejected row in one fixed form. Spark keeps the file's text ("2"), pandas a number (2)."""
    values = {}
    for name, value in json.loads(row).items():
        try:
            number = float(value)
            values[name] = None if number != number else number
        except (TypeError, ValueError):
            values[name] = value
    return json.dumps(values, sort_keys=True)


def differences(conn, first: str, second: str) -> int:
    """Rows that are in one result and not the other, counting repeats."""
    return conn.execute(f"select count(*) from ((from ({first}) except all from ({second})) "
                        f"union all (from ({second}) except all from ({first})))").fetchone()[0]


def compare_tables(pandas_dir: Path, spark_dir: Path) -> dict[str, str]:
    """What differs per table. An empty dictionary means the two are identical."""
    problems = {}
    with duckdb.connect() as conn:
        conn.create_function("same_values", same_values, ["VARCHAR"], "VARCHAR")
        for table in TABLES:
            pandas_rows = f"select * from read_parquet('{pandas_dir}/{table}.parquet')"
            spark_rows = (f"select * from read_parquet('{spark_dir}/{table}/**/*.parquet', "
                          "hive_partitioning = false)")
            names = columns(conn, pandas_rows)
            if list(names) != list(columns(conn, spark_rows)):
                problems[table] = "different columns"
                continue
            if table == "rejected_rows":
                pandas_rows, spark_rows = (
                    q.replace("*", "* replace (same_values(original_row) as original_row)", 1)
                    for q in (pandas_rows, spark_rows))
            if count := differences(conn, pandas_rows, spark_rows):
                problems[table] = f"{count:,} different row(s)"
    return problems


def compare_totals(warehouse: Path, spark_dir: Path) -> int:
    with duckdb.connect() as conn:
        conn.execute(f"attach '{warehouse}' as warehouse (read_only)")
        totals = f"select * from read_parquet('{spark_dir}/summary/**/*.parquet')"
        return differences(conn, DBT_TOTALS, totals)


def compare_warehouses(first: Path, second: Path) -> dict[str, str]:
    """What differs in the finished tables, per table.

    Adding the same decimals in another order changes about the 13th digit, so decimals
    are compared to six places. Everything else has to be equal.
    """
    problems = {}
    with duckdb.connect() as conn:
        conn.execute(f"attach '{first}' as first (read_only)")
        conn.execute(f"attach '{second}' as second (read_only)")
        found = {name: conn.execute(
            "select schema_name || '.' || table_name from duckdb_tables() where database_name = ? "
            "and schema_name in ('analytics_marts', 'analytics_reporting') order by all", [name]
        ).fetchall() for name in ("first", "second")}
        if not found["first"] or found["first"] != found["second"]:
            return {"tables": "the two warehouses don't have the same tables"}
        for (table,) in found["first"]:
            shown = ", ".join(f"round({name}, 6)" if kind == "DOUBLE" else name for name, kind
                              in columns(conn, f"from first.{table}").items())
            if count := differences(conn, f"select {shown} from first.{table}",
                                    f"select {shown} from second.{table}"):
                problems[table] = f"{count:,} different row(s)"
        print(f"compared {len(found['first'])} tables")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare the Spark and pandas results.")
    parser.add_argument("what", choices=["tables", "totals", "warehouse"])
    parser.add_argument("other", nargs="?", type=Path, help="the second warehouse file")
    args = parser.parse_args()
    if args.what == "warehouse":
        if args.other is None or not args.other.exists():
            parser.error("name an existing warehouse file to compare with")
        problems = compare_warehouses(config.DUCKDB_PATH, args.other)
    elif args.what == "tables":
        problems = compare_tables(config.CLEAN_DIR, config.SPARK_CLEAN_DIR)
        print(f"compared {len(TABLES)} tables")
    else:
        count = compare_totals(config.DUCKDB_PATH, config.SPARK_CLEAN_DIR)
        problems = {"daily totals": f"{count:,} different row(s)"} if count else {}
    for name, problem in problems.items():
        print(f"{name}: {problem}")
    print("different" if problems else "identical")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
