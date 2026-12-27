with calendar as (
    {{ calendar_days(var('calendar_start'), var('calendar_end')) }}
)

select
    {{ date_key('calendar_date') }}                              as date_key,
    calendar_date,
    cast(extract(year from calendar_date) as {{ dbt.type_int() }})     as year_number,
    cast(extract(month from calendar_date) as {{ dbt.type_int() }})    as month_number,
    cast({{ dbt.date_trunc('month', 'calendar_date') }} as date)       as month_start,
    {{ iso_weekday('calendar_date') }}                           as weekday_number,
    {{ iso_weekday('calendar_date') }} >= 6                      as is_weekend
from calendar
