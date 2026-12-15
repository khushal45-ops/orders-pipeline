select
    o.order_id,
    o.customer_id,
    o.order_status,
    o.purchased_at,
    o.approved_at,
    o.handed_to_carrier_at,
    o.delivered_at,
    o.estimated_delivery_at,
    coalesce(i.item_count, 0) as item_count,
    i.product_value_brl,
    i.freight_brl,
    coalesce(p.payment_count, 0) as payment_count,
    p.recorded_payment_brl,
    coalesce(r.review_count, 0) as review_count,
    r.average_review_score,
    case when o.order_status = 'delivered' and o.estimated_delivery_at is not null
        then extract(epoch from o.delivered_at - o.purchased_at) / 86400
    end as delivery_days,
    case when o.order_status = 'delivered'
        then o.delivered_at::date <= o.estimated_delivery_at::date
    end as delivered_on_time
from {{ ref('stg_olist_orders') }} o
left join {{ ref('int_order_items_aggregated') }} i using (order_id)
left join {{ ref('int_order_payments_aggregated') }} p using (order_id)
left join {{ ref('int_order_reviews_aggregated') }} r using (order_id)
