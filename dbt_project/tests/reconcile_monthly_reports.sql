-- Grand totals can still match when amounts or deliveries move between months.
with expected as (
    select date_trunc('month', purchased_at)::date as month_start,
           count(*) as orders, count(recorded_payment_brl) as paid,
           coalesce(sum(recorded_payment_brl), 0) as amount,
           count(delivered_on_time) as measured,
           count(*) filter (where delivered_on_time) as on_time,
           sum(delivery_days) as elapsed
    from {{ ref('fct_orders') }}
    group by 1
)
select month_start
from expected e
full join {{ ref('mart_sales_monthly') }} s using (month_start)
full join {{ ref('mart_delivery_monthly') }} d using (month_start)
where e.orders is distinct from s.order_count
   or e.paid is distinct from s.paid_orders
   or e.amount is distinct from s.recorded_payment_brl
   or e.measured is distinct from d.measured_orders
   or e.on_time is distinct from d.on_time_orders
   or e.elapsed is distinct from d.total_delivery_days
   or s.all_days is distinct from d.all_days
