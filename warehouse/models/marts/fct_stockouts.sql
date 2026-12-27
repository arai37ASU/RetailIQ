-- Grain: one stockout, from the shelf emptying to being refilled.
-- Lost sales are an estimate: open hours without stock times the usual sales rate.
select
    stockouts.stockout_id,
    {{ dbt_utils.generate_surrogate_key(['stockouts.store_id']) }}   as store_key,
    {{ dbt_utils.generate_surrogate_key(['stockouts.product_id']) }} as product_key,
    {{ date_key('stockouts.stockout_date') }} as date_key,
    stockouts.started_at,
    stockouts.requested_at,
    stockouts.resolved_at,
    stockouts.cause,
    stockouts.requested_by,
    stockouts.is_open,
    stockouts.hours_out,
    stockouts.open_hours_out,
    stockouts.hours_to_report,
    stockouts.hours_to_refill,
    stockouts.open_hours_out * coalesce(rates.units_per_open_hour, 0) as estimated_lost_units,
    stockouts.open_hours_out * coalesce(rates.units_per_open_hour, 0)
        * products.list_price                                       as estimated_lost_revenue
from {{ ref('int_stockout_durations') }} as stockouts
inner join {{ ref('stg_retail__products') }} as products
    on stockouts.product_id = products.product_id
left join {{ ref('int_sales_rate') }} as rates
    on stockouts.store_id = rates.store_id
    and stockouts.product_id = rates.product_id
