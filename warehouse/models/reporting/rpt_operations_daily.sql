-- Dashboard 1. One row per store and day.
with activity as (
    select store_key, date_key,
           sum(revenue)                as revenue,
           sum(units_sold)             as units_sold,
           sum(observations)           as observations,
           sum(on_shelf_observations)  as on_shelf_observations
    from {{ ref('fct_inventory_daily') }}
    group by store_key, date_key
),

baskets as (
    select store_key, date_key, count(distinct transaction_id) as transactions
    from {{ ref('fct_sales') }}
    group by store_key, date_key
),

stockouts as (
    select store_key, date_key,
           count(*)                    as stockouts_started,
           sum(estimated_lost_revenue) as estimated_lost_revenue
    from {{ ref('fct_stockouts') }}
    group by store_key, date_key
),

scans as (
    select store_key, date_key,
           count(*)                                                    as scheduled_scans,
           sum(case when scan_status = 'completed' then 1 else 0 end)  as completed_scans
    from {{ ref('fct_robot_scans') }}
    group by store_key, date_key
)

select
    dates.calendar_date,
    dates.is_weekend,
    stores.store_name,
    stores.city,
    activity.revenue,
    activity.units_sold,
    coalesce(baskets.transactions, 0)             as transactions,
    activity.observations,
    activity.on_shelf_observations,
    coalesce(stockouts.stockouts_started, 0)      as stockouts_started,
    coalesce(stockouts.estimated_lost_revenue, 0) as estimated_lost_revenue,
    coalesce(scans.scheduled_scans, 0)            as scheduled_scans,
    coalesce(scans.completed_scans, 0)            as completed_scans
from activity
inner join {{ ref('dim_date') }} as dates on activity.date_key = dates.date_key
inner join {{ ref('dim_store') }} as stores on activity.store_key = stores.store_key
left join baskets
    on activity.store_key = baskets.store_key and activity.date_key = baskets.date_key
left join stockouts
    on activity.store_key = stockouts.store_key and activity.date_key = stockouts.date_key
left join scans
    on activity.store_key = scans.store_key and activity.date_key = scans.date_key
