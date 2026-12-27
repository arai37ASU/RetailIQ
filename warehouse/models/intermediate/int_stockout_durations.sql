-- One row per stockout with how long it lasted. A stockout that is still open is
-- measured up to the last moment in the data.
with period as (
    select max(sold_at) as data_until from {{ ref('stg_retail__sales') }}
),

ended as (
    select
        stockouts.*,
        coalesce(stockouts.resolved_at, period.data_until) as measured_until,
        restocks.requested_at,
        restocks.requested_by
    from {{ ref('stg_retail__stockouts') }} as stockouts
    cross join period
    left join {{ ref('stg_retail__restocks') }} as restocks
        on stockouts.stockout_id = restocks.stockout_id
)

select
    stockout_id,
    store_id,
    product_id,
    stockout_date,
    started_at,
    requested_at,
    resolved_at,
    cause,
    requested_by,
    resolved_at is null                                   as is_open,
    greatest({{ hours_between('started_at', 'measured_until') }}, 0) as hours_out,
    greatest({{ open_hours_until('measured_until') }}
             - {{ open_hours_until('started_at') }}, 0)   as open_hours_out,
    -- A shelf that was already low can be reported before it is empty: 0 hours. Not
    -- written with greatest(), which ignores nulls in DuckDB but not in BigQuery.
    case
        when requested_at is null then null
        when requested_at <= started_at then 0
        else {{ hours_between('started_at', 'requested_at') }}
    end                                                   as hours_to_report,
    {{ hours_between('requested_at', 'resolved_at') }}    as hours_to_refill
from ended
