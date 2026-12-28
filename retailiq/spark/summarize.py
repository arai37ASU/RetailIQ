"""Daily totals per store and category, in Spark SQL.

dbt builds the same numbers in its own way, and compare.py checks that they agree.
"""

from retailiq.spark import hdfs

SUMMARY_SQL = """
with daily_sales as (
    select store_id, product_id, cast(sold_at as date) as day,
           sum(quantity) as units_sold,
           sum(quantity * unit_price) as revenue
    from sales
    group by store_id, product_id, cast(sold_at as date)
),

looks as (
    select store_id, product_id, cast(observed_at as date) as day, observed_units,
           row_number() over (
               partition by store_id, product_id, cast(observed_at as date)
               order by observed_at desc, observation_id desc
           ) as looks_from_last
    from shelf_observations
),

daily_shelf as (
    select store_id, product_id, day,
           count(*) as observations,
           count_if(observed_units > 0) as on_shelf_observations,
           count_if(looks_from_last = 1 and observed_units = 0) as empty_at_last_look
    from looks
    group by store_id, product_id, day
)

select /*+ broadcast(products), broadcast(categories) */
    cast(stock.snapshot_date as date) as calendar_date,
    stock.store_id,
    categories.category_name,
    coalesce(sum(daily_sales.units_sold), 0) as units_sold,
    round(coalesce(sum(daily_sales.revenue), 0), 2) as revenue,
    coalesce(sum(daily_shelf.observations), 0) as observations,
    coalesce(sum(daily_shelf.on_shelf_observations), 0) as on_shelf_observations,
    coalesce(sum(daily_shelf.empty_at_last_look), 0) as empty_at_last_look
from all_days as stock
inner join products on stock.product_id = products.product_id
inner join categories on products.category_id = categories.category_id
left join daily_sales
    on stock.store_id = daily_sales.store_id
    and stock.product_id = daily_sales.product_id
    and cast(stock.snapshot_date as date) = daily_sales.day
left join daily_shelf
    on stock.store_id = daily_shelf.store_id
    and stock.product_id = daily_shelf.product_id
    and cast(stock.snapshot_date as date) = daily_shelf.day
group by calendar_date, stock.store_id, categories.category_name
"""

# Some stock records are rejected, so inventory alone would lose their sales. This has
# every store, product and day, like int_store_product_days in dbt.
ALL_DAYS_SQL = """
select days.snapshot_date, stores.store_id, products.product_id
from (select distinct snapshot_date from inventory) as days
cross join stores
cross join products
"""


def summarize(spark, source: str = hdfs.CLEAN, target: str = hdfs.SUMMARY) -> int:
    for name in ("stores", "products", "categories", "inventory", "sales", "shelf_observations"):
        spark.read.parquet(f"{source}/{name}").createOrReplaceTempView(name)
    spark.sql(ALL_DAYS_SQL).createOrReplaceTempView("all_days")
    rows = spark.sql(SUMMARY_SQL)
    rows.coalesce(1).write.parquet(f"{target}/daily_store_category", mode="overwrite")
    return spark.read.parquet(f"{target}/daily_store_category").count()
