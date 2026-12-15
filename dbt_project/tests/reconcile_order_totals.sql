-- Aggregate each source independently. Null-safe comparisons preserve missing totals.
with items as (
    select sum(price) as products, sum(freight_value) as freight, count(*) as lines
    from {{ source('olist', 'order_items') }}
), payments as (
    select sum(payment_value) as amount, count(*) as entries
    from {{ source('olist', 'order_payments') }}
), enriched as (
    select sum(product_value_brl) as products, sum(freight_brl) as freight,
           sum(recorded_payment_brl) as amount, sum(item_count) as lines,
           sum(payment_count) as entries, sum(review_count) as reviews
    from {{ ref('int_orders_enriched') }}
)
select 1 as totals_mismatch
from enriched e cross join items i cross join payments p
where e.products is distinct from i.products
   or e.freight is distinct from i.freight
   or e.amount is distinct from p.amount
   or e.lines is distinct from i.lines
   or e.entries is distinct from p.entries
   or e.reviews is distinct from (select count(*) from {{ source('olist', 'order_reviews') }})
