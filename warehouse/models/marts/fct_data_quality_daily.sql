-- Grain: one source table, store and day. Every received row is either accepted or
-- rejected. Rejected rows with an unusable date have no date_key.
with accepted as (
    select 'sales' as source_table, store_id, sale_date as event_date,
           count(*) as accepted_rows,
           sum(case when quality_issue is not null then 1 else 0 end) as repaired_rows
    from {{ ref('stg_retail__sales') }} group by store_id, sale_date
    union all
    select 'inventory', store_id, snapshot_date, count(*), 0
    from {{ ref('stg_retail__inventory') }} group by store_id, snapshot_date
    union all
    select 'shelf_observations', store_id, observation_date, count(*), 0
    from {{ ref('stg_retail__shelf_observations') }} group by store_id, observation_date
    union all
    select 'robot_scans', store_id, scan_date, count(*), 0
    from {{ ref('stg_retail__robot_scans') }} group by store_id, scan_date
    union all
    select 'stockouts', store_id, stockout_date, count(*), 0
    from {{ ref('stg_retail__stockouts') }} group by store_id, stockout_date
    union all
    select 'restocks', store_id, request_date, count(*), 0
    from {{ ref('stg_retail__restocks') }} group by store_id, request_date
),

rejected as (
    select source_table, store_id, event_date,
           count(*) as rejected_rows,
           sum(case when reason = 'duplicate' then 1 else 0 end)       as duplicate_rows,
           sum(case when reason = 'missing_quantity' then 1 else 0 end) as missing_value_rows,
           sum(case when reason in ('invalid_timestamp', 'future_timestamp',
                                    'completed_before_requested') then 1 else 0 end) as bad_time_rows,
           sum(case when reason in ('negative_quantity', 'invalid_quantity',
                                    'unknown_product', 'malformed_row') then 1 else 0 end)            as impossible_value_rows
    from {{ ref('stg_retail__rejected_rows') }}
    group by source_table, store_id, event_date
),

-- Stacked and summed instead of a full join, which would lose rows with no date.
combined as (
    select source_table, store_id, event_date, accepted_rows, repaired_rows,
           0 as rejected_rows, 0 as duplicate_rows, 0 as missing_value_rows,
           0 as bad_time_rows, 0 as impossible_value_rows
    from accepted
    union all
    select source_table, store_id, event_date, 0, 0,
           rejected_rows, duplicate_rows, missing_value_rows, bad_time_rows, impossible_value_rows
    from rejected
)

select
    {{ dbt_utils.generate_surrogate_key(['source_table', 'store_id', 'event_date']) }}
        as data_quality_key,
    source_table,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }} as store_key,
    {{ date_key('event_date') }}                         as date_key,
    sum(accepted_rows) + sum(rejected_rows)              as received_rows,
    sum(accepted_rows)                                   as accepted_rows,
    sum(repaired_rows)                                   as repaired_rows,
    sum(rejected_rows)                                   as rejected_rows,
    sum(duplicate_rows)                                  as duplicate_rows,
    sum(missing_value_rows)                              as missing_value_rows,
    sum(bad_time_rows)                                   as bad_time_rows,
    sum(impossible_value_rows)                           as impossible_value_rows
from combined
group by source_table, store_id, event_date
