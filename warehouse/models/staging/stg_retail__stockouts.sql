select
    stockout_id,
    store_id,
    product_id,
    started_at,
    cast(started_at as date) as stockout_date,
    resolved_at,
    cause
from {{ source('retail', 'stockouts') }}
