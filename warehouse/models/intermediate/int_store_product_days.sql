-- Every store, product and day, whether or not any data arrived for it. Without
-- this, a missing stock record would just vanish instead of showing as missing.
with days as (
    select distinct snapshot_date as calendar_date
    from {{ ref('stg_retail__inventory') }}
)

select
    days.calendar_date,
    stores.store_id,
    products.product_id
from days
cross join {{ ref('stg_retail__stores') }} as stores
cross join {{ ref('stg_retail__products') }} as products
