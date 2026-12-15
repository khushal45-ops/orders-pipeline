select
    order_id,
    count(*) as payment_count,
    sum(payment_value) as recorded_payment_brl
from {{ ref('stg_olist_order_payments') }}
group by order_id
