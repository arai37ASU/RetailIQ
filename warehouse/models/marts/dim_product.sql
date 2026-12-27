-- Category is a column here, not its own dimension: that is what makes this a star
-- rather than a snowflake, and it saves every query a join.
select
    {{ dbt_utils.generate_surrogate_key(['products.product_id']) }} as product_key,
    products.product_id,
    products.sku,
    products.product_name,
    categories.category_name,
    categories.supplier_lead_days,
    products.list_price
from {{ ref('stg_retail__products') }} as products
inner join {{ ref('stg_retail__categories') }} as categories
    on products.category_id = categories.category_id
