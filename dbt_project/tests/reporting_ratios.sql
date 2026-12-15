select 'sales' as metric from {{ ref('mart_sales_monthly') }}
where paid_orders > order_count or (not all_days and growth_pct is not null)
   or average_order_value_brl is distinct from round(recorded_payment_brl / nullif(paid_orders, 0), 2)
union all
select 'buyer' from {{ ref('mart_customer_summary') }}
where is_repeat_buyer <> (order_count >= 2) or paid_orders > order_count
   or (paid_orders = 0) <> (recorded_payment_brl is null)
{% for model in ['mart_delivery_monthly', 'mart_seller_performance'] %}
union all
select '{{ model }}' from {{ ref(model) }}
where measured_orders > delivered_orders or on_time_orders > measured_orders
   or on_time_pct is distinct from round(100.0 * on_time_orders / nullif(measured_orders, 0), 2)
   or (measured_orders = 0) <> (average_delivery_days is null)
{% endfor %}
union all
select 'method' from {{ ref('mart_payment_summary') }}
where contribution_pct is distinct from round(100 * recorded_payment_brl /
    nullif((select sum(recorded_payment_brl) from {{ ref('fct_order_payments') }}), 0), 2)
