-- Python counted the rows it received and accepted. The warehouse must agree.
with facts as (
    select source_table, sum(received_rows) as received, sum(accepted_rows) as accepted
    from {{ ref('fct_data_quality_daily') }}
    group by source_table
)

select audit.source_table, audit.rows_received, facts.received, audit.rows_accepted, facts.accepted
from {{ source('retail', 'load_audit') }} as audit
inner join facts on audit.source_table = facts.source_table
where audit.rows_received <> facts.received or audit.rows_accepted <> facts.accepted
