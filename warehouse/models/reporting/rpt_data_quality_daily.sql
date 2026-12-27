-- Dashboard 5. One row per source table, store and day.
select
    dates.calendar_date,
    stores.store_name,
    facts.source_table,
    facts.received_rows,
    facts.accepted_rows,
    facts.repaired_rows,
    facts.rejected_rows,
    facts.duplicate_rows,
    facts.missing_value_rows,
    facts.bad_time_rows,
    facts.impossible_value_rows
from {{ ref('fct_data_quality_daily') }} as facts
inner join {{ ref('dim_store') }} as stores on facts.store_key = stores.store_key
left join {{ ref('dim_date') }} as dates on facts.date_key = dates.date_key
