select
    i.product_id,
    p.category_label,
    count(*) as units,
    count(distinct i.order_id) as delivered_orders,
    sum(i.product_value_brl) as item_value_brl
from {{ ref('fct_order_items') }} i
join {{ ref('dim_products') }} p using (product_id)
where i.order_status = 'delivered'
group by i.product_id, p.category_label
