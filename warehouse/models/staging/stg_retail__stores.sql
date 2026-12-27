select store_id, store_name, city, state
from {{ source('retail', 'stores') }}
