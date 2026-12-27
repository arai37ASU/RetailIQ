"""Check the BigQuery version of the models without a Google Cloud account.

    docker compose --profile bigquery up -d bigquery-emulator
    python warehouse/run_on_emulator.py

Makes a small dataset in a temporary folder and builds it twice: with dbt on
DuckDB, and by running dbt's compiled BigQuery SQL on the emulator. Every data test
runs on both, and the results are compared.

dbt can't drive the emulator itself, because the emulator lacks some of the
bookkeeping calls dbt makes. Joins are slow on it, which is why the data is small.
dbt unit tests run on DuckDB only. With a real BigQuery project, use
`dbt build --target bigquery` instead.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
import pandas as pd
from google.auth.credentials import AnonymousCredentials
from google.cloud import bigquery

WAREHOUSE = Path(__file__).resolve().parent
PROJECT = "retailiq-test"
TESTS_PER_QUERY = 12

# Totals that must agree between the two databases.
COMPARISONS = {
    "marts.fct_sales": "count(*), sum(revenue)",
    "marts.fct_inventory_daily": "count(*), sum(units_sold), sum(observations), "
                                 "sum(case when record_check = 'consistent' then 1 else 0 end)",
    "marts.fct_stockouts": "count(*), sum(open_hours_out), sum(hours_to_report), "
                           "sum(estimated_lost_revenue)",
    "marts.fct_restocks": "count(*), sum(hours_to_complete)",
    "marts.fct_data_quality_daily": "count(*), sum(received_rows), sum(rejected_rows)",
    "marts.dim_date": "count(*), sum(weekday_number)",
    "reporting.rpt_operations_daily": "count(*), sum(revenue), sum(transactions)",
    "reporting.rpt_attention": "count(*), sum(estimated_lost_revenue), sum(shelf_availability)",
}


def command(*arguments, env):
    subprocess.run([str(a) for a in arguments], check=True, env=env, cwd=WAREHOUSE.parent,
                   stdout=subprocess.DEVNULL)


def shrink(raw: Path):
    """Keep three stores, one per time format, and a quarter of the products."""
    for path in raw.glob("*.csv"):
        table = pd.read_csv(path)
        if "store_id" in table:
            table = table[table["store_id"].isin([1, 5, 7])]
        if "product_id" in table:  # 9999 is the planted unknown product
            table = table[(table["product_id"] % 4 == 0) | (table["product_id"] == 9999)]
        table.to_csv(path, index=False)


def in_dependency_order(nodes: dict) -> list[dict]:
    done, ordered = set(), []

    def visit(node_id):
        if node_id in done or node_id not in nodes:
            return
        done.add(node_id)
        for parent in nodes[node_id]["depends_on"].get("nodes", []):
            visit(parent)
        ordered.append(nodes[node_id])

    for node_id in nodes:
        visit(node_id)
    return ordered


def run_on_bigquery(client, nodes) -> list[str]:
    datasets = {d.dataset_id for d in client.list_datasets()}
    models = [n for n in nodes if n["resource_type"] == "model"]
    for node in models:
        if node["schema"] not in datasets:
            client.create_dataset(node["schema"])
            datasets.add(node["schema"])
        # Views are built as tables here, or each query would recompute them all.
        table = f"{PROJECT}.{node['schema']}.{node['alias']}"
        client.delete_table(table, not_found_ok=True)
        client.query(f"create table `{table}` as {node['compiled_code']}").result()
    print(f"built {len(models)} models")

    problems = []
    tests = [n for n in nodes if n["resource_type"] == "test"]
    # Several tests per query, because each round trip to the emulator is slow.
    for i in range(0, len(tests), TESTS_PER_QUERY):
        counts = [f"select '{n['name']}' as name, (select count(*) from ({n['compiled_code']}\n)) as n"
                  for n in tests[i:i + TESTS_PER_QUERY]]
        rows = list(client.query("\nunion all\n".join(counts)).result(timeout=60))
        if len(rows) != len(counts):
            raise RuntimeError(f"asked for {len(counts)} test results, got {len(rows)}")
        problems += [f"test {row.name}: {row.n} failing row(s)" for row in rows if row.n]
    print(f"ran {len(tests)} data tests")
    return problems


def compare(client, conn) -> list[str]:
    problems = []
    for table, measures in COMPARISONS.items():
        in_duckdb = conn.execute(f"select {measures} from analytics_{table}").fetchone()
        rows = client.query(f"select {measures} from `{PROJECT}.retailiq_{table}`").result()
        in_bigquery = next(iter(rows)).values()
        if any(abs(float(a) - float(b)) > 1e-6 * max(1, abs(float(a)))
               for a, b in zip(in_duckdb, in_bigquery, strict=True)):
            problems.append(f"{table}: DuckDB {in_duckdb}, BigQuery {in_bigquery}")
    print(f"compared {len(COMPARISONS)} tables")
    return problems


def main() -> int:
    python = sys.executable
    dbt = Path(python).with_name("dbt")
    with tempfile.TemporaryDirectory() as folder:
        env = os.environ | {
            "RETAILIQ_DATA_DIR": folder, "RETAILIQ_DUCKDB": f"{folder}/retailiq.duckdb",
            "BIGQUERY_EMULATOR_HOST": os.environ.get("BIGQUERY_EMULATOR_HOST",
                                                     "http://localhost:9050"),
            "DBT_TARGET_PATH": f"{folder}/target", "DBT_LOG_PATH": f"{folder}/logs",
        }
        os.environ["BIGQUERY_EMULATOR_HOST"] = env["BIGQUERY_EMULATOR_HOST"]
        command(python, "-m", "retailiq.generate", "--days", "4", env=env)
        shrink(Path(folder, "raw"))
        command(python, "-m", "retailiq.clean", env=env)
        command(python, "-m", "retailiq.load", env=env)
        command(python, "-m", "retailiq.load", "--to", "bigquery", env=env)
        project = ["--project-dir", WAREHOUSE, "--profiles-dir", WAREHOUSE]
        command(dbt, "build", *project, env=env)
        command(dbt, "compile", *project, "--target", "emulator", "--no-introspect",
                "--no-populate-cache", env=env)
        nodes = json.loads(Path(folder, "target", "manifest.json").read_text())["nodes"]

        client = bigquery.Client(project=PROJECT, credentials=AnonymousCredentials())
        problems = run_on_bigquery(client, in_dependency_order(nodes))
        with duckdb.connect(f"{folder}/retailiq.duckdb", read_only=True) as conn:
            problems += compare(client, conn)

    print("\n".join(problems) if problems else "BigQuery SQL matches DuckDB")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
