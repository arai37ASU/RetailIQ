select
    sale_line_id,
    transaction_id,
    store_id,
    product_id,
    sold_at,
    cast(sold_at as date)                    as sale_date,
    quantity,
    unit_price,
    quantity * unit_price                    as revenue,
    quality_issue is not null                as is_price_estimated,
    quality_issue
from {{ source('retail', 'sales') }}
