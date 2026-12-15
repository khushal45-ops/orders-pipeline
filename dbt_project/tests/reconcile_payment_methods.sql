-- An order can have several entries of the same type or use multiple methods.
with expected as (
    select payment_type, count(*) as entries, count(distinct order_id) as orders,
           sum(recorded_payment_brl) as amount
    from {{ ref('fct_order_payments') }}
    group by payment_type
)
select payment_type
from expected e
full join {{ ref('mart_payment_summary') }} m using (payment_type)
where e.entries is distinct from m.payment_entries
   or e.orders is distinct from m.orders_using_method
   or e.amount is distinct from m.recorded_payment_brl
