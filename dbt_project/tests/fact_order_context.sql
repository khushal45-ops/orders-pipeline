with detail as (
    select order_id, customer_id, purchase_date from {{ ref('fct_order_items') }}
    union all
    select order_id, customer_id, purchase_date from {{ ref('fct_order_payments') }}
)
select d.order_id
from detail d
join {{ ref('fct_orders') }} o using (order_id)
where d.customer_id is distinct from o.customer_id
   or d.purchase_date is distinct from o.purchase_date
