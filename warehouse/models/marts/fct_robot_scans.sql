-- Grain: one scheduled robot scan of one store, including the ones that failed.
select
    scan_id,
    {{ dbt_utils.generate_surrogate_key(['store_id']) }} as store_key,
    {{ date_key('scan_date') }} as date_key,
    started_at,
    scan_status,
    {{ hours_between('started_at', 'finished_at') }} * 60 as scan_minutes
from {{ ref('stg_retail__robot_scans') }}
