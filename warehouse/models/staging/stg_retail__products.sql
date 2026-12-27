select product_id, sku, product_name, category_id, list_price
from {{ source('retail', 'products') }}
