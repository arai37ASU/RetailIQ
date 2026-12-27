-- Sales per store, product and day. Units sold after the last robot scan are kept
-- apart, because they explain part of the gap between shelf and stock record.
select
    sales.store_id,
    sales.product_id,
    sales.sale_date,
    sum(sales.quantity)                                  as units_sold,
    sum(sales.revenue)                                   as revenue,
    count(distinct sales.transaction_id)                 as transactions,
    sum(case when sales.sold_at > shelf.last_observed_at
             then sales.quantity else 0 end)             as units_sold_after_last_scan
from {{ ref('stg_retail__sales') }} as sales
left join {{ ref('int_daily_shelf') }} as shelf
    on sales.store_id = shelf.store_id
    and sales.product_id = shelf.product_id
    and sales.sale_date = shelf.observation_date
group by sales.store_id, sales.product_id, sales.sale_date
