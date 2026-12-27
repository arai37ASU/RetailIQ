select
    scan_id,
    store_id,
    started_at,
    cast(started_at as date) as scan_date,
    finished_at,
    scan_status
from {{ source('retail', 'robot_scans') }}
