-- Units each product sells per open hour while it is on the shelf. Hours when the
-- shelf was empty are left out, or the rate would be too low exactly where
-- stockouts are worst.
with period as (
    select count(distinct sale_date) * ({{ var('close_hour') }} - {{ var('open_hour') }}) as open_hours
    from {{ ref('stg_retail__sales') }}
),

sold as (
    select store_id, product_id, sum(units_sold) as units_sold
    from {{ ref('int_daily_sales') }}
    group by store_id, product_id
),

empty as (
    select store_id, product_id, sum(open_hours_out) as open_hours_out
    from {{ ref('int_stockout_durations') }}
    group by store_id, product_id
)

select
    sold.store_id,
    sold.product_id,
    sold.units_sold / nullif(period.open_hours - coalesce(empty.open_hours_out, 0), 0)
        as units_per_open_hour
from sold
cross join period
left join empty
    on sold.store_id = empty.store_id
    and sold.product_id = empty.product_id
