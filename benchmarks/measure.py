"""One measurement at a time, printed as a line of JSON. benchmarks/run.sh calls this.

    clean pandas|spark    raw CSV files to cleaned Parquet files
    summary duckdb|spark  the daily totals, from cleaned Parquet
    tuning                Spark choices against their alternatives
"""

import json
import os
import resource
import sys
import time

from retailiq import config

REPEATS = 3
SIZE = os.environ.get("BENCH_SIZE", "1x")


def report(**values) -> None:
    print(json.dumps({"size": SIZE, **values}), flush=True)


def seconds(work) -> float:
    started = time.perf_counter()
    work()
    return round(time.perf_counter() - started, 2)


def clean_pandas() -> None:
    from retailiq import clean
    taken = seconds(clean.main)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    report(test="clean", engine="pandas", seconds=taken, peak_mb=peak)


def clean_spark() -> None:
    from retailiq.spark import checks, clean, hdfs
    from retailiq.spark.session import connect
    from retailiq.spark.tables import TABLES
    fs = hdfs.connect()
    hdfs.remove(fs, config.HDFS_ROOT)
    report(test="upload", engine="spark",
           seconds=seconds(lambda: hdfs.upload(fs, config.RAW_DIR, list(TABLES))))
    spark = connect()
    counts = {}
    report(test="clean", engine="spark", seconds=seconds(lambda: counts.update(clean.clean_all(spark))),
           rows=sum(c["received"] for c in counts.values()))
    report(test="checks", engine="spark", seconds=seconds(lambda: checks.check(spark)))
    hdfs.promote(fs)
    spark.stop()


def summary_duckdb() -> None:
    import duckdb

    from retailiq.spark import summarize
    # The same query, with Spark's two spellings changed to DuckDB's.
    query = summarize.SUMMARY_SQL.replace("/*+ broadcast(products), broadcast(categories) */", "")
    for _ in range(REPEATS):
        with duckdb.connect() as conn:
            conn.execute("set threads = 4")  # as many as Spark has task slots
            for name in ("stores", "products", "categories", "inventory", "sales",
                         "shelf_observations"):
                conn.execute(f"create view {name} as from read_parquet("
                             f"'{config.CLEAN_DIR}/{name}.parquet')")
            conn.execute(f"create view all_days as {summarize.ALL_DAYS_SQL}")
            report(test="summary", engine="duckdb",
                   seconds=seconds(lambda: conn.execute(query).fetchall()))


def summary_spark() -> None:
    from retailiq.spark import summarize
    from retailiq.spark.session import connect
    spark = connect()
    for _ in range(REPEATS):
        report(test="summary", engine="spark", seconds=seconds(lambda: summarize.summarize(spark)))
    spark.stop()


def tuning() -> None:
    """Each choice and its alternative, taking turns so that both see the same conditions."""
    from pyspark.sql import functions as F

    from retailiq.spark import clean, hdfs
    from retailiq.spark.session import connect
    from retailiq.spark.tables import TABLES
    fs, spark = hdfs.connect(), connect()
    work = f"{config.HDFS_ROOT}/tuning"
    sales = spark.read.parquet(f"{hdfs.CLEAN}/sales")
    products = spark.read.parquet(f"{hdfs.CLEAN}/products").select("product_id", "category_id")

    def finish(rows):
        """Work out every row and throw the result away, so storage isn't part of the time."""
        rows.write.format("noop").mode("overwrite").save()

    def sales_per_day(partitions, adaptive):
        spark.conf.set("spark.sql.shuffle.partitions", str(partitions))
        spark.conf.set("spark.sql.adaptive.enabled", adaptive)
        finish(sales.groupBy("store_id", "product_id", F.to_date("sold_at").alias("day"))
               .agg(F.sum("quantity")))
        spark.conf.unset("spark.sql.shuffle.partitions")
        spark.conf.unset("spark.sql.adaptive.enabled")

    def clean_sales(cache):
        price_list = spark.read.parquet(f"{hdfs.CLEAN}/products")
        clean.clean_table(clean.read_landing(spark, TABLES["sales"]), TABLES["sales"], price_list,
                          None, f"{work}/cache", cache)

    by_day = sales.drop("month").withColumn("day", F.to_date("sold_at"))
    layouts = {
        "one file": lambda: clean.write(sales.drop("month"), f"{work}/one"),
        "by month": lambda: clean.write(sales.drop("month"), f"{work}/month", "sold_at"),
        "by day": lambda: by_day.repartition("day").write.partitionBy("day")
        .parquet(f"{work}/day", mode="overwrite"),
    }
    for name, write in layouts.items():
        write()
    files = {name: len([p for p in fs.find(f"{work}/{folder}") if p.endswith(".parquet")])
             for name, folder in (("one file", "one"), ("by month", "month"), ("by day", "day"))}

    def read(folder, where="true"):
        spark.read.parquet(f"{work}/{folder}").where(where).agg(F.sum("quantity")).collect()

    november = "sold_at >= '2026-11-01'"
    tests = {
        ("join", "broadcast"): lambda: finish(sales.join(F.broadcast(products), "product_id")),
        ("join", "sort-merge"): lambda: finish(sales.join(products.hint("merge"), "product_id")),
        ("clean sales", "cached"): lambda: clean_sales(True),
        ("clean sales", "not cached"): lambda: clean_sales(False),
        ("shuffle", "8 partitions"): lambda: sales_per_day(8, "true"),
        ("shuffle", "200 partitions"): lambda: sales_per_day(200, "false"),
        ("shuffle", "200, adaptive"): lambda: sales_per_day(200, "true"),
        ("one month", "one file"): lambda: read("one", november),
        ("one month", "by month"): lambda: read("month", f"month = '2026-11' and {november}"),
        ("one month", "by day"): lambda: read("day", f"day >= '2026-11-01' and {november}"),
        ("all months", "one file"): lambda: read("one"),
        ("all months", "by month"): lambda: read("month"),
        ("all months", "by day"): lambda: read("day"),
    }
    for run in tests.values():  # once unmeasured, to warm up
        run()
    for turn in range(REPEATS):
        for (test, choice), run in tests.items():
            report(test=test, choice=choice, seconds=seconds(run),
                   **({"files": files[choice]} if choice in files else {}))
    hdfs.remove(fs, work)
    spark.stop()


if __name__ == "__main__":
    globals()["_".join(sys.argv[1:])]()
