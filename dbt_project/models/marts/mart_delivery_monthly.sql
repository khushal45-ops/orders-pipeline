select
    d.month_start,
    count(distinct o.purchase_date) = extract(day from d.month_start + interval '1 month - 1 day') as all_days,
    count(*) filter (where o.order_status = 'delivered') as delivered_orders,
    count(o.delivered_on_time) as measured_orders,
    count(*) filter (where o.delivered_on_time) as on_time_orders,
    count(*) filter (where not o.delivered_on_time) as late_orders,
    round(100 * avg(o.delivered_on_time::int), 2) as on_time_pct,
    sum(o.delivery_days) as total_delivery_days,
    round(avg(o.delivery_days), 2) as average_delivery_days
from {{ ref('fct_orders') }} o
join {{ ref('dim_date') }} d on o.purchase_date = d.date_key
group by d.month_start
