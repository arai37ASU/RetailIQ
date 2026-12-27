select
    {{ dbt_utils.generate_surrogate_key(['store_id']) }} as store_key,
    store_id,
    store_name,
    city,
    state
from {{ ref('stg_retail__stores') }}
