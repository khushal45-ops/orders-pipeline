with events as (
    select unnest(array[purchased_at, approved_at, handed_to_carrier_at,
                        delivered_at, estimated_delivery_at])::date as event_date
    from {{ ref('stg_olist_orders') }}
    union all
    select shipping_deadline_at::date from {{ ref('stg_olist_order_items') }}
    union all
    select unnest(array[review_created_at, review_answered_at])::date
    from {{ ref('stg_olist_order_reviews') }}
), bounds as (
    select min(event_date) as first_day, max(event_date) as last_day
    from events
), calendar as (
    select first_day + day_number as date_key
    from bounds
    cross join lateral generate_series(0, last_day - first_day) as days(day_number)
)
select
    date_key,
    extract(year from date_key)::integer as calendar_year,
    extract(quarter from date_key)::integer as calendar_quarter,
    extract(month from date_key)::integer as month_number,
    date_trunc('month', date_key::timestamp)::date as month_start,
    extract(isodow from date_key)::integer as iso_weekday,
    extract(isodow from date_key) >= 6 as is_weekend
from calendar
