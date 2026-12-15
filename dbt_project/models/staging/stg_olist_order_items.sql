select
    order_id,
    order_item_id,
    product_id,
    seller_id,
    shipping_limit_date as shipping_deadline_at,
    price,
    freight_value
from {{ source('olist', 'order_items') }}
