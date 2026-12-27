-- Dashboard 1. One row per store and category, ranked by what empty shelves are
-- estimated to have cost. A single money figure is used instead of a weighted
-- score, because nobody has to argue about the weights.
with shelves as (
    select store_name, category_name,
           sum(revenue)                                             as revenue,
           sum(on_shelf_observations) * 1.0 / nullif(sum(observations), 0) as shelf_availability,
           sum(case when record_check in ('empty shelf, stock on record',
                                          'record below shelf count') then 1 else 0 end) * 1.0
               / nullif(sum(case when record_check <> 'cannot compare' then 1 else 0 end), 0)
                                                                    as record_mismatch_share
    from {{ ref('rpt_store_product_daily') }}
    group by store_name, category_name
),

stockouts as (
    select store_name, category_name,
           count(*)                                                 as stockouts,
           {{ median('hours_to_refill') }}                          as median_hours_to_refill,
           sum(case when cause = 'no_stock_in_store' then estimated_lost_revenue else 0 end)
                                                                    as lost_revenue_no_stock,
           sum(estimated_lost_revenue)                              as estimated_lost_revenue
    from {{ ref('rpt_stockouts') }}
    group by store_name, category_name
)

select
    shelves.store_name,
    shelves.category_name,
    shelves.revenue,
    shelves.shelf_availability,
    shelves.record_mismatch_share,
    coalesce(stockouts.stockouts, 0)                      as stockouts,
    stockouts.median_hours_to_refill,
    coalesce(stockouts.estimated_lost_revenue, 0)         as estimated_lost_revenue,
    coalesce(stockouts.estimated_lost_revenue, 0)
        / nullif(shelves.revenue + coalesce(stockouts.estimated_lost_revenue, 0), 0)
                                                          as lost_revenue_share,
    case
        when stockouts.lost_revenue_no_stock > 0.5 * stockouts.estimated_lost_revenue
            then 'ordering: store ran out'
        else 'refilling: stock was in the back room'
    end                                                   as main_cause,
    row_number() over (order by coalesce(stockouts.estimated_lost_revenue, 0) desc,
                       shelves.store_name, shelves.category_name) as attention_rank
from shelves
left join stockouts
    on shelves.store_name = stockouts.store_name
    and shelves.category_name = stockouts.category_name
