-- Dashboard 4. One row per stockout.
select
    facts.stockout_id,
    dates.calendar_date as stockout_date,
    stores.store_name,
    stores.city,
    products.sku,
    products.product_name,
    products.category_name,
    facts.started_at,
    facts.requested_at,
    facts.resolved_at,
    facts.is_open,
    facts.cause,
    facts.requested_by,
    facts.hours_out,
    facts.open_hours_out,
    facts.hours_to_report,
    facts.hours_to_refill,
    facts.estimated_lost_units,
    facts.estimated_lost_revenue
from {{ ref('fct_stockouts') }} as facts
inner join {{ ref('dim_date') }} as dates on facts.date_key = dates.date_key
inner join {{ ref('dim_store') }} as stores on facts.store_key = stores.store_key
inner join {{ ref('dim_product') }} as products on facts.product_key = products.product_key
