with monthly as (
    select
        date_trunc('month', purchase_date::timestamp)::date as month_start,
        count(*) as order_count,
        count(distinct purchase_date) as active_days,
        count(recorded_payment_brl) as paid_orders,
        coalesce(sum(recorded_payment_brl), 0) as recorded_payment_brl,
        round(avg(recorded_payment_brl), 2) as average_order_value_brl
    from {{ ref('fct_orders') }}
    group by 1
), coverage as (
    select month_start, order_count, active_days, paid_orders,
           recorded_payment_brl, average_order_value_brl,
           active_days = extract(day from month_start + interval '1 month - 1 day') as all_days
    from monthly
)
select
    month_start, order_count, active_days, all_days, paid_orders,
    recorded_payment_brl, average_order_value_brl,
    case when all_days and lag(all_days) over w
              and month_start = lag(month_start) over w + interval '1 month'
         then round(100.0 * (order_count - lag(order_count) over w)
                    / nullif(lag(order_count) over w, 0), 2)
    end as growth_pct
from coverage
window w as (order by month_start)
