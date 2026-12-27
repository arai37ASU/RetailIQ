-- Grain: one product in one store on one day. Compares the stock record made after
-- closing with what the robot last saw that day.
with compared as (
    select
        days.calendar_date,
        days.store_id,
        days.product_id,
        inventory.recorded_on_hand,
        shelf.observations,
        shelf.on_shelf_observations,
        shelf.last_observed_units,
        coalesce(sales.units_sold, 0)                 as units_sold,
        coalesce(sales.revenue, 0)                    as revenue,
        coalesce(sales.units_sold_after_last_scan, 0) as units_sold_after_last_scan
    from {{ ref('int_store_product_days') }} as days
    left join {{ ref('stg_retail__inventory') }} as inventory
        on days.calendar_date = inventory.snapshot_date
        and days.store_id = inventory.store_id
        and days.product_id = inventory.product_id
    left join {{ ref('int_daily_shelf') }} as shelf
        on days.calendar_date = shelf.observation_date
        and days.store_id = shelf.store_id
        and days.product_id = shelf.product_id
    left join {{ ref('int_daily_sales') }} as sales
        on days.calendar_date = sales.sale_date
        and days.store_id = sales.store_id
        and days.product_id = sales.product_id
)

select
    {{ dbt_utils.generate_surrogate_key(['calendar_date', 'store_id', 'product_id']) }}
        as inventory_daily_key,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }}   as store_key,
    {{ dbt_utils.generate_surrogate_key(['product_id']) }} as product_key,
    {{ date_key('calendar_date') }}                        as date_key,
    recorded_on_hand,
    coalesce(observations, 0)                              as observations,
    coalesce(on_shelf_observations, 0)                     as on_shelf_observations,
    last_observed_units,
    units_sold,
    revenue,
    case
        when recorded_on_hand is null or last_observed_units is null then 'cannot compare'
        when last_observed_units = 0 and recorded_on_hand > 0 then 'empty shelf, stock on record'
        -- The robot can be off by one, so only a bigger gap counts.
        when recorded_on_hand + units_sold_after_last_scan < last_observed_units - 1
            then 'record below shelf count'
        else 'consistent'
    end                                                    as record_check
from compared
