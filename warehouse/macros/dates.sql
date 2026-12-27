{# Integer key for dim_date, e.g. 2026-11-29 -> 20261129. #}
{% macro date_key(column) -%}
    cast(extract(year from {{ column }}) * 10000
         + extract(month from {{ column }}) * 100
         + extract(day from {{ column }}) as {{ dbt.type_int() }})
{%- endmacro %}

{# ISO weekday: Monday = 1 ... Sunday = 7. The databases number days differently. #}
{% macro iso_weekday(column) -%}
    {{ return(adapter.dispatch('iso_weekday')(column)) }}
{%- endmacro %}

{% macro default__iso_weekday(column) -%}
    cast(extract(isodow from {{ column }}) as {{ dbt.type_int() }})
{%- endmacro %}

{% macro bigquery__iso_weekday(column) -%}
    cast(mod(extract(dayofweek from {{ column }}) + 5, 7) + 1 as {{ dbt.type_int() }})
{%- endmacro %}

{# One row per day in a column called calendar_date. The end date is exclusive. #}
{% macro calendar_days(start_date, end_date) -%}
    {{ return(adapter.dispatch('calendar_days')(start_date, end_date)) }}
{%- endmacro %}

{% macro default__calendar_days(start_date, end_date) -%}
    select cast(day as date) as calendar_date
    from unnest(generate_series(
        date '{{ start_date }}', date '{{ end_date }}' - interval 1 day, interval 1 day
    )) as days(day)
{%- endmacro %}

{% macro bigquery__calendar_days(start_date, end_date) -%}
    select calendar_date
    from unnest(generate_date_array(
        date '{{ start_date }}', date_sub(date '{{ end_date }}', interval 1 day)
    )) as calendar_date
{%- endmacro %}

{# Hours between two times, with decimals. #}
{% macro hours_between(start_time, end_time) -%}
    {{ dbt.datediff(start_time, end_time, 'second') }} / 3600.0
{%- endmacro %}

{# Open hours from the start of the calendar up to a moment. Subtracting two of
   these gives the open hours between them, leaving out the nights. #}
{% macro open_hours_until(moment) -%}
    ({{ dbt.datediff("cast('" ~ var('calendar_start') ~ "' as date)", "cast(" ~ moment ~ " as date)", 'day') }}
        * ({{ var('close_hour') }} - {{ var('open_hour') }})
     + least(greatest(
            extract(hour from {{ moment }}) + extract(minute from {{ moment }}) / 60.0
            - {{ var('open_hour') }}, 0),
         {{ var('close_hour') }} - {{ var('open_hour') }}))
{%- endmacro %}

{% macro median(column) -%}
    {{ return(adapter.dispatch('median')(column)) }}
{%- endmacro %}

{% macro default__median(column) -%} median({{ column }}) {%- endmacro %}

{% macro bigquery__median(column) -%} approx_quantiles({{ column }}, 2)[offset(1)] {%- endmacro %}
