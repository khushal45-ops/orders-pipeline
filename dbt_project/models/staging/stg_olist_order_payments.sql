select
    order_id,
    payment_sequential as payment_sequence,
    lower(trim(payment_type)) as payment_type,
    payment_installments,
    payment_value
from {{ source('olist', 'order_payments') }}
