select
    cast(snapshot_date as date) as snapshot_date,
    store_id,
    product_id,
    recorded_on_hand
from {{ source('retail', 'inventory') }}
