select
    source_table,
    reason,
    cast(store_id as {{ dbt.type_bigint() }}) as store_id,
    cast(event_date as date)                 as event_date,
    original_row
from {{ source('retail', 'rejected_rows') }}
