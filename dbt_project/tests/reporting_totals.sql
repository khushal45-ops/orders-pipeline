-- Compare additive measures at the same grain and under identical status filters.
with expected as (
    select count(*)::numeric as orders, count(recorded_payment_brl)::numeric as paid,
           sum(recorded_payment_brl) as amount,
           count(delivered_on_time)::numeric as measured,
           count(*) filter (where delivered_on_time)::numeric as on_time
    from {{ ref('fct_orders') }}
), delivered as (
    select count(*)::numeric as units, sum(product_value_brl) as item_value
    from {{ ref('fct_order_items') }} where order_status = 'delivered'
)
select 1 as mismatch
from expected e cross join delivered d
where
{% for model in ['mart_sales_monthly', 'mart_customer_summary'] %}
    (e.orders, e.paid, e.amount) is distinct from
    (select row(sum(order_count), sum(paid_orders), sum(recorded_payment_brl)) from {{ ref(model) }}) or
{% endfor %}
{% for model in ['mart_product_performance', 'mart_seller_performance'] %}
    (d.units, d.item_value) is distinct from
    (select row(sum(units), sum(item_value_brl)) from {{ ref(model) }}) or
{% endfor %}
    e.amount is distinct from (select sum(recorded_payment_brl) from {{ ref('mart_payment_summary') }})
    or (e.measured, e.on_time) is distinct from
       (select row(sum(measured_orders), sum(on_time_orders)) from {{ ref('mart_delivery_monthly') }})
