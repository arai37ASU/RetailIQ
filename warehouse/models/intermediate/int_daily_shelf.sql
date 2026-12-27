-- Shelf observations summarized per store, product and day, keeping the last look.
with numbered as (
    select
        *,
        row_number() over (
            partition by store_id, product_id, observation_date
            order by observed_at desc, observation_id desc
        ) as looks_from_last
    from {{ ref('stg_retail__shelf_observations') }}
)

select
    store_id,
    product_id,
    observation_date,
    count(*)                                                    as observations,
    sum(case when is_on_shelf then 1 else 0 end)                as on_shelf_observations,
    max(case when looks_from_last = 1 then observed_units end)  as last_observed_units,
    max(case when looks_from_last = 1 then observed_at end)     as last_observed_at
from numbered
group by store_id, product_id, observation_date
