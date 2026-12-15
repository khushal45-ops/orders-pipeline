-- Roll up lines before attaching the order's delivery outcome.
with seller_orders as (
    select seller_id, order_id, count(*) as units, sum(product_value_brl) as item_value_brl
    from {{ ref('fct_order_items') }}
    where order_status = 'delivered'
    group by seller_id, order_id
)
select
    s.seller_id,
    s.seller_state,
    sum(i.units) as units,
    sum(i.item_value_brl) as item_value_brl,
    count(*) as delivered_orders,
    count(o.delivered_on_time) as measured_orders,
    count(*) filter (where o.delivered_on_time) as on_time_orders,
    round(100 * avg(o.delivered_on_time::int), 2) as on_time_pct,
    round(avg(o.delivery_days), 2) as average_delivery_days
from seller_orders i
join {{ ref('fct_orders') }} o using (order_id)
join {{ ref('dim_sellers') }} s using (seller_id)
group by s.seller_id, s.seller_state
