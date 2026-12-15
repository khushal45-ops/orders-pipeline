select
    payment_type,
    count(*) as payment_entries,
    count(distinct order_id) as orders_using_method,
    sum(recorded_payment_brl) as recorded_payment_brl,
    round(100 * sum(recorded_payment_brl)
          / nullif(sum(sum(recorded_payment_brl)) over (), 0), 2) as contribution_pct
from {{ ref('fct_order_payments') }}
group by payment_type
