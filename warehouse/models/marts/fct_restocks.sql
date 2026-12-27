-- Grain: one shelf refill. Most happen before the shelf is empty.
select
    restock_id,
    stockout_id,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }}   as store_key,
    {{ dbt_utils.generate_surrogate_key(['product_id']) }} as product_key,
    {{ date_key('request_date') }} as date_key,
    requested_at,
    completed_at,
    requested_by,
    units_restocked,
    {{ hours_between('requested_at', 'completed_at') }} as hours_to_complete
from {{ ref('stg_retail__restocks') }}
