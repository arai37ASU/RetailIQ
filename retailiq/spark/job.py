"""Run the Spark jobs: python -m retailiq.spark.job all

    upload      raw CSV files into HDFS
    clean       clean them, check the result, and publish it only if it passes
    summarize   daily totals per store and category
    download    cleaned tables and totals to data/spark, for the warehouse
    all         the four above, in order

Exits with code 1 and a short message if something is wrong with the data or the
cluster can't be reached. The last good version in HDFS then stays as it was.
"""

import argparse
import sys
import time

from retailiq import config
from retailiq.spark import hdfs
from retailiq.spark.tables import TABLES


def upload() -> None:
    sizes = hdfs.upload(hdfs.connect(), config.RAW_DIR, list(TABLES))
    print(f"uploaded {len(sizes)} files, {sum(sizes.values()) / 1e6:.1f} MB")


def clean() -> None:
    from retailiq.spark import checks
    from retailiq.spark.clean import clean_all
    from retailiq.spark.session import connect
    fs = hdfs.connect()
    spark = connect()
    try:
        hdfs.remove(fs, hdfs.STAGING)  # left behind if an earlier run failed
        for name, c in clean_all(spark).items():
            print(f"{name}: received {c['received']:,}, accepted {c['accepted']:,} "
                  f"({c['repaired']:,} repaired), rejected {c['rejected']:,}")
        checks.check(spark)
        hdfs.promote(fs)
        print("checks passed, published")
    finally:
        spark.stop()


def summarize() -> None:
    from retailiq.spark.session import connect
    from retailiq.spark.summarize import summarize as run
    spark = connect()
    try:
        print(f"daily_store_category: {run(spark):,} rows")
    finally:
        spark.stop()


def download() -> None:
    fs = hdfs.connect()
    files = hdfs.download(fs, hdfs.CLEAN, config.SPARK_CLEAN_DIR)
    files += hdfs.download(fs, hdfs.SUMMARY, config.SPARK_CLEAN_DIR / "summary")
    print(f"downloaded {files} files to {config.SPARK_CLEAN_DIR}")


STEPS = {"upload": upload, "clean": clean, "summarize": summarize, "download": download}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Spark jobs.")
    parser.add_argument("step", choices=[*STEPS, "all"])
    chosen = parser.parse_args().step
    for name in STEPS if chosen == "all" else [chosen]:
        started = time.perf_counter()
        try:
            STEPS[name]()
        except Exception as exc:
            # Spark's messages carry the whole Java stack trace. The first lines say what happened.
            reason = "\n".join(str(exc).split("\n\nJVM stacktrace")[0].splitlines()[:15])
            print(f"{name} failed: {type(exc).__name__}: {reason}", file=sys.stderr)
            return 1
        print(f"{name} took {time.perf_counter() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
