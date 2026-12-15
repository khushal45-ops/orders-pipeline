-- Uniqueness is checked separately. Ensure even review-only dates are covered.
with calendar as (
    select min(date_key) as first_day, max(date_key) as last_day, count(*) as days
    from {{ ref('dim_date') }}
), reviews as (
    select min(least(review_created_at, review_answered_at))::date as first_review,
           max(greatest(review_created_at, review_answered_at))::date as last_review
    from {{ ref('stg_olist_order_reviews') }}
)
select 1 as invalid_range
from calendar cross join reviews
where days = 0 or days <> last_day - first_day + 1
   or first_review < first_day or last_review > last_day
