select
    c.customer_unique_id,
    min(o.purchase_date) as first_purchase_date,
    max(o.purchase_date) as last_purchase_date,
    count(*) as order_count,
    count(*) >= 2 as is_repeat_buyer,
    count(o.recorded_payment_brl) as paid_orders,
    sum(o.recorded_payment_brl) as recorded_payment_brl,
    round(avg(o.recorded_payment_brl), 2) as average_order_value_brl
from {{ ref('fct_orders') }} o
join {{ ref('dim_customers') }} c using (customer_id)
group by c.customer_unique_id
