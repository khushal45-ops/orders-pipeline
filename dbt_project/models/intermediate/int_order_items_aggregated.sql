select
    order_id,
    count(*) as item_count,
    sum(price) as product_value_brl,
    sum(freight_value) as freight_brl
from {{ ref('stg_olist_order_items') }}
group by order_id
