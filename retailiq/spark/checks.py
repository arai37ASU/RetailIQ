"""Check the staged tables before they replace the current ones.

Everything is read back from HDFS, so this tests what was written and not what the
cleaning job meant to write. All problems are collected and reported together.
"""

from pyspark.sql import functions as F

from retailiq.spark import hdfs
from retailiq.spark.tables import TABLES, Table

# Every value in these columns must exist in the table named here.
PARENTS = {"store_id": "stores", "product_id": "products", "category_id": "categories"}

# The planted errors come to 1.2% at most in one table. More than this means the
# export itself is broken, and publishing what is left would hide that.
MAX_REJECTED_SHARE = 0.05


class QualityError(RuntimeError):
    """The staged data failed a check and was not published."""


def check_table(spark, table: Table, folder: str) -> list[str]:
    name = table.name
    # Counted from the file's lines, independently of the CSV reader.
    lines = spark.read.text(f"{hdfs.LANDING}/{name}.csv").where("trim(value) <> ''").count() - 1
    refused = spark.read.parquet(f"{folder}/rejected_rows/file={name}").count()

    rows = spark.read.parquet(f"{folder}/{name}")
    parents = {key: parent for key, parent in PARENTS.items()
               if key in table.columns and key not in table.key}
    orphans = []
    for key, parent in parents.items():
        known = spark.read.parquet(f"{folder}/{parent}").select(key, F.lit(True).alias(f"has_{key}"))
        rows = rows.join(F.broadcast(known), key, "left")
        orphans.append(F.count_if(F.col(f"has_{key}").isNull()).alias(f"orphan_{key}"))
    # One pass over the table for all of its checks.
    found = rows.agg(
        F.count("*").alias("accepted"),
        F.count_distinct(F.struct(*table.key)).alias("keys"),
        F.count_if(F.expr(" or ".join(f"{column} is null" for column in table.key))).alias("no_key"),
        *orphans).first().asDict()

    problems = []
    if lines != found["accepted"] + refused:
        problems.append(f"{name}: the file has {lines:,} rows, but {found['accepted']:,} were "
                        f"accepted and {refused:,} rejected")
    if found["accepted"] == 0:
        problems.append(f"{name}: no usable rows")
    if found["keys"] != found["accepted"]:
        problems.append(f"{name}: {found['accepted'] - found['keys']:,} repeated key(s)")
    if found["no_key"]:
        problems.append(f"{name}: {found['no_key']:,} row(s) without a key")
    if lines and refused / lines > MAX_REJECTED_SHARE:
        problems.append(f"{name}: {refused / lines:.1%} of rows were rejected, "
                        f"the limit is {MAX_REJECTED_SHARE:.0%}")
    for key, parent in parents.items():
        if found[f"orphan_{key}"]:
            problems.append(f"{name}: {found[f'orphan_{key}']:,} row(s) with a {key} "
                            f"that isn't in {parent}")
    return problems


def find_problems(spark, folder: str = hdfs.STAGING) -> list[str]:
    return [problem for table in TABLES.values() for problem in check_table(spark, table, folder)]


def check(spark, folder: str = hdfs.STAGING) -> None:
    problems = find_problems(spark, folder)
    if problems:
        raise QualityError("the new data was not published:\n  " + "\n  ".join(problems))
