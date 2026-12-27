-- Grain: one product line in one transaction.
select
    sale_line_id,
    transaction_id,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }}   as store_key,
    {{ dbt_utils.generate_surrogate_key(['product_id']) }} as product_key,
    {{ date_key('sale_date') }} as date_key,
    sold_at,
    quantity,
    unit_price,
    revenue,
    is_price_estimated
from {{ ref('stg_retail__sales') }}
