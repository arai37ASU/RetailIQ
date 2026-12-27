select
    restock_id,
    store_id,
    product_id,
    cast(stockout_id as {{ dbt.type_bigint() }}) as stockout_id,
    requested_at,
    cast(requested_at as date)                  as request_date,
    completed_at,
    units_restocked,
    requested_by
from {{ source('retail', 'restocks') }}
