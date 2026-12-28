"""Clean the landed files with Spark and write Parquet to HDFS.

The result has the same tables and columns as retailiq/clean.py, so the warehouse can
be built from either. Every row is accepted, repaired or rejected with a reason.
"""

from pyspark.sql import DataFrame, functions as F, types as T
from pyspark.sql.window import Window

from retailiq.spark import hdfs
from retailiq.spark.tables import DAY, DECIMAL, PARTITIONED, TABLES, TEXT, TIME, Table

BROKEN = "_broken_line"
TIME_FORMATS = ["yyyy-MM-dd HH:mm:ss", "MM/dd/yyyy hh:mm:ss a", "yyyy-MM-dd'T'HH:mm:ssX"]


def read_landing(spark, table: Table) -> DataFrame:
    """Every value as text, so nothing is lost before the rules have seen it."""
    names = [*table.columns, BROKEN]
    schema = T.StructType([T.StructField(name, T.StringType()) for name in names])
    return spark.read.csv(
        f"{hdfs.LANDING}/{table.name}.csv", schema=schema, header=True,
        enforceSchema=False,  # stop if the file's header isn't the expected one
        mode="PERMISSIVE", columnNameOfCorruptRecord=BROKEN)


def parse(column: str, kind: str):
    text = F.col(column)
    if kind == TEXT:
        return text
    if kind == TIME:
        parsed = F.coalesce(*[F.try_to_timestamp(text, F.lit(f)) for f in TIME_FORMATS])
        return parsed.cast("timestamp_ntz")
    if kind == DAY:
        return F.try_to_timestamp(text, F.lit("yyyy-MM-dd")).cast("timestamp_ntz")
    # Whole numbers with gaps are exported as 22.0, which doesn't convert to one directly.
    number = text.try_cast("double")
    return number if kind == DECIMAL else number.cast("bigint")


def check_rows(raw: DataFrame, table: Table, products: DataFrame | None, last_day) -> DataFrame:
    """Parsed rows, with `reason` set on the ones to reject and the original text kept."""
    # Find repeated keys first, while a row is only its text. Sorting moves every row
    # between workers, so it pays to carry as little as possible.
    # The position says which of two copies came first in the file. That one stays.
    position = F.struct("_metadata.file_block_start", F.monotonically_increasing_id())
    keys = [parse(name, table.columns[name]) for name in table.key]
    rows = raw.select("*", position.alias("position"),
                      *[key.alias(f"key_{i}") for i, key in enumerate(keys)])
    first = Window.partitionBy(*[f"key_{i}" for i in range(len(keys))]).orderBy("position")
    rows = rows.withColumn("copy", F.row_number().over(first)).select(
        F.struct(*table.columns).alias("original"), BROKEN, "copy",
        *[parse(name, kind).alias(name) for name, kind in table.columns.items()])
    if table.name == "sales":
        # 96 products against every sale: send the small table to each worker instead of
        # moving the sales between workers.
        prices = products.select("product_id", "list_price")
        rows = rows.join(F.broadcast(prices), "product_id", "left")

    rows = rows.withColumn("last_day", F.lit(last_day).cast("timestamp_ntz"))
    reasons = [("malformed_row", f"{BROKEN} is not null"), ("duplicate", "copy > 1"), *table.rules]
    rows = rows.withColumn("reason", F.coalesce(*[F.when(F.expr(sql), reason)
                                                  for reason, sql in reasons]))
    rows = rows.withColumn("quality_issue", F.lit(None).cast("string"))
    if table.name == "sales":  # a missing price is filled in from the price list
        rows = rows.withColumn("quality_issue", F.when(F.col("unit_price").isNull(), "missing_price"))
        rows = rows.withColumn("unit_price", F.coalesce("unit_price", "list_price"))
    if table.name == "categories":
        rows = rows.withColumn("category_name", F.initcap(F.trim("category_name")))
    # Only rejected rows need their original text. Keeping it for all of them would fill
    # the cache and keep the garbage collector busy (measured in docs/spark.md).
    original = F.when(F.col("reason").isNotNull(), F.col("original")).alias("original")
    return rows.select(*table.columns, "quality_issue", "reason", "last_day", original)


def rejected_rows(rows: DataFrame, table: Table) -> DataFrame:
    event = F.col(table.event_time) if table.event_time else F.lit(None)
    day = F.date_trunc("day", event).cast("timestamp_ntz")
    return rows.where("reason is not null").select(
        F.lit(table.name).alias("source_table"), "reason",
        (F.col("store_id") if "store_id" in table.columns else F.lit(None)).cast("bigint")
        .alias("store_id"),
        # A row with an unusable date can't be placed on a day.
        F.when(day < F.col("last_day"), day).alias("event_date"),
        F.to_json("original", {"ignoreNullFields": "false"}).alias("original_row"))


def write(rows: DataFrame, path: str, by_month: str | None = None) -> None:
    """One file per month for the large tables, one file for the rest."""
    if by_month:
        rows = rows.withColumn("month", F.date_format(by_month, "yyyy-MM"))
        rows.repartition("month").write.partitionBy("month").parquet(path, mode="overwrite")
    else:
        rows.coalesce(1).write.parquet(path, mode="overwrite")


def clean_table(raw: DataFrame, table: Table, products: DataFrame, last_day,
                target: str, cache: bool) -> dict[str, int]:
    rows = check_rows(raw, table, products, last_day)
    if cache:  # read three times: for the counts, the accepted rows and the rejected ones
        rows.persist()
    try:
        totals = rows.agg(
            F.count("*").alias("received"),
            F.count("reason").alias("rejected"),
            F.count(F.when(F.col("reason").isNull(), F.col("quality_issue"))).alias("repaired"),
        ).first()
        write(rows.where("reason is null").select(*table.columns, "quality_issue"),
              f"{target}/{table.name}", table.event_time if table.name in PARTITIONED else None)
        write(rejected_rows(rows, table), f"{target}/rejected_rows/file={table.name}")
    finally:
        if cache:
            rows.unpersist()
    return {"received": totals.received, "accepted": totals.received - totals.rejected,
            "repaired": totals.repaired, "rejected": totals.rejected}


def clean_all(spark, target: str = hdfs.STAGING, cache: bool = True) -> dict[str, dict[str, int]]:
    """Write every cleaned table under `target` and return the row counts per table."""
    raw = {name: read_landing(spark, table) for name, table in TABLES.items()}
    last_day = raw["inventory"].select(
        (F.max(F.to_date("snapshot_date")) + F.expr("interval 1 day")).alias("day")).first().day
    products = check_rows(raw["products"], TABLES["products"], None, last_day).where("reason is null")

    counts = {name: clean_table(raw[name], table, products, last_day, target, cache)
              for name, table in TABLES.items()}

    audit = [(name, c["received"], c["accepted"]) for name, c in counts.items()]
    write(spark.createDataFrame(
        audit, "source_table string, rows_received bigint, rows_accepted bigint"),
        f"{target}/load_audit")
    return counts
