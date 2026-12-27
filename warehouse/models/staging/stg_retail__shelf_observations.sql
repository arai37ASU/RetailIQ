select
    observation_id,
    scan_id,
    store_id,
    product_id,
    observed_at,
    cast(observed_at as date) as observation_date,
    observed_units,
    shelf_capacity,
    confidence,
    observed_units > 0        as is_on_shelf
from {{ source('retail', 'shelf_observations') }}
