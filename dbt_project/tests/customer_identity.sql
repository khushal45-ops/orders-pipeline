-- A reassigned registration can change repeat rates without changing sales.
select customer_id
from {{ ref('stg_olist_customers') }} s
full join {{ ref('dim_customers') }} d using (customer_id)
where s.customer_unique_id is distinct from d.customer_unique_id
