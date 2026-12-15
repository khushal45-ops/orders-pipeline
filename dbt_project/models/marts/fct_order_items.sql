select
    i.order_id,
    i.order_item_id,
    o.customer_id,
    i.product_id,
    i.seller_id,
    o.purchased_at::date as purchase_date,
    o.order_status,
    i.shipping_deadline_at::date as shipping_deadline_date,
    i.shipping_deadline_at,
    i.price as product_value_brl,
    i.freight_value as freight_brl
from {{ ref('stg_olist_order_items') }} i
left join {{ ref('stg_olist_orders') }} o using (order_id)
