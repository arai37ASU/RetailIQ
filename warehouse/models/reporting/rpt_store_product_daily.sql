-- Dashboards 2 and 3. One row per store, product and day.
-- Shelf availability = sum(on_shelf_observations) / sum(observations). Always divide
-- the sums: averaging daily percentages gives days with one scan too much weight.
select
    dates.calendar_date,
    stores.store_name,
    stores.city,
    products.sku,
    products.product_name,
    products.category_name,
    facts.recorded_on_hand,
    facts.last_observed_units,
    facts.observations,
    facts.on_shelf_observations,
    facts.units_sold,
    facts.revenue,
    facts.record_check
from {{ ref('fct_inventory_daily') }} as facts
inner join {{ ref('dim_date') }} as dates on facts.date_key = dates.date_key
inner join {{ ref('dim_store') }} as stores on facts.store_key = stores.store_key
inner join {{ ref('dim_product') }} as products on facts.product_key = products.product_key
