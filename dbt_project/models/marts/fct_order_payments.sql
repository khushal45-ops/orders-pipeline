select
    p.order_id,
    p.payment_sequence,
    o.customer_id,
    o.purchased_at::date as purchase_date,
    p.payment_type,
    p.payment_installments,
    p.payment_value as recorded_payment_brl
from {{ ref('stg_olist_order_payments') }} p
left join {{ ref('stg_olist_orders') }} o using (order_id)
