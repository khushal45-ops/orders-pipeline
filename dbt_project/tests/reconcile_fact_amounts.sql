-- Compare exact BRL sums per order. Never join unaggregated detail facts.
with items as (
    select order_id, count(*) as lines, sum(product_value_brl) as products,
           sum(freight_brl) as freight
    from {{ ref('fct_order_items') }}
    group by order_id
), payments as (
    select order_id, count(*) as entries, sum(recorded_payment_brl) as paid
    from {{ ref('fct_order_payments') }}
    group by order_id
), raw_items as (
    select order_id, sum(price) as products, sum(freight_value) as freight
    from {{ source('olist', 'order_items') }}
    group by order_id
), raw_payments as (
    select order_id, sum(payment_value) as paid
    from {{ source('olist', 'order_payments') }}
    group by order_id
)
select o.order_id
from {{ ref('fct_orders') }} o
full join {{ ref('int_orders_enriched') }} e using (order_id)
left join items i using (order_id)
left join payments p using (order_id)
left join raw_items ri using (order_id)
left join raw_payments rp using (order_id)
where o.order_id is null or e.order_id is null
   or o.item_count <> coalesce(i.lines, 0)
   or o.payment_count <> coalesce(p.entries, 0)
   or o.product_value_brl is distinct from i.products
   or o.freight_brl is distinct from i.freight
   or o.recorded_payment_brl is distinct from p.paid
   or i.products is distinct from ri.products
   or i.freight is distinct from ri.freight
   or p.paid is distinct from rp.paid
   or o.product_value_brl is distinct from e.product_value_brl
   or o.freight_brl is distinct from e.freight_brl
   or o.recorded_payment_brl is distinct from e.recorded_payment_brl
