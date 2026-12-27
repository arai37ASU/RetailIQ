select category_id, category_name, supplier_lead_days
from {{ source('retail', 'categories') }}
