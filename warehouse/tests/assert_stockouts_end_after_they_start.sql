select stockout_id, started_at, resolved_at
from {{ ref('fct_stockouts') }}
where resolved_at < started_at
