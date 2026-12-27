-- Grain: one product seen in one robot scan.
select
    observation_id,
    scan_id,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }}   as store_key,
    {{ dbt_utils.generate_surrogate_key(['product_id']) }} as product_key,
    {{ date_key('observation_date') }} as date_key,
    observed_at,
    observed_units,
    shelf_capacity,
    confidence,
    is_on_shelf
from {{ ref('stg_retail__shelf_observations') }}
