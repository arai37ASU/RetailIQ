-- Revenue takes two routes to the reports. Both must add up to the sales lines.
with totals as (
    select
        (select sum(revenue) from {{ ref('fct_sales') }})              as from_sales,
        (select sum(revenue) from {{ ref('rpt_store_product_daily') }}) as from_products,
        (select sum(revenue) from {{ ref('rpt_operations_daily') }})    as from_operations
)

select * from totals
where abs(from_sales - from_products) > 0.01 or abs(from_sales - from_operations) > 0.01
