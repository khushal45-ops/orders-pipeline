-- name: total_orders
SELECT count(*) AS total_orders FROM raw.orders;

-- name: recorded_payments
SELECT sum(payment_value) AS total_brl FROM raw.order_payments;

-- name: monthly_orders
SELECT to_char(date_trunc('month', order_purchase_timestamp), 'YYYY-MM') AS month,
       count(*) AS orders
FROM raw.orders GROUP BY 1 ORDER BY 1;

-- name: order_status
SELECT order_status, count(*) AS orders
FROM raw.orders GROUP BY order_status ORDER BY orders DESC, order_status COLLATE "C";

-- name: average_order_value
WITH paid AS (
    SELECT order_id, sum(payment_value) AS amount
    FROM raw.order_payments GROUP BY order_id
)
SELECT count(*) AS orders_with_payments, round(avg(amount), 2) AS average_brl
FROM paid;

-- name: top_categories
SELECT coalesce(t.product_category_name_english, p.product_category_name, 'Unknown')
           COLLATE "C" AS category, count(*) AS units
FROM raw.order_items i
JOIN raw.orders o USING (order_id)
JOIN raw.products p USING (product_id)
LEFT JOIN raw.category_translation t USING (product_category_name)
WHERE o.order_status = 'delivered'
GROUP BY 1 ORDER BY units DESC, category LIMIT 10;

-- name: repeat_buyers
WITH buyers AS (
    SELECT customer_unique_id, count(*) AS purchases
    FROM raw.orders JOIN raw.customers USING (customer_id)
    GROUP BY customer_unique_id
)
SELECT count(*) AS buyers, sum((purchases >= 2)::int) AS repeat_buyers,
       round(100 * avg((purchases >= 2)::int), 2) AS repeat_pct
FROM buyers;

-- name: delivery
WITH deliveries AS (
    SELECT order_delivered_customer_date::date <= order_estimated_delivery_date::date AS on_time,
           extract(epoch FROM order_delivered_customer_date - order_purchase_timestamp) / 86400 AS days
    FROM raw.orders
    WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL
      AND order_estimated_delivery_date IS NOT NULL
)
SELECT count(*) AS measured, sum(on_time::int) AS on_time_orders,
       sum((NOT on_time)::int) AS late_orders, round(100 * avg(on_time::int), 2) AS on_time_pct,
       round(avg(days), 2) AS avg_days
FROM deliveries;

-- name: monthly_growth
-- Keep observed months but suppress comparisons across gaps or sparse coverage.
WITH monthly AS (
    SELECT date_trunc('month', order_purchase_timestamp) AS period,
           count(*) AS orders, count(DISTINCT order_purchase_timestamp::date) AS active_days
    FROM raw.orders GROUP BY 1
), coverage AS (
    SELECT *, active_days = extract(day FROM period + interval '1 month - 1 day') AS all_days
    FROM monthly
), previous AS (
    SELECT *, lag(period) OVER w AS prior_period, lag(orders) OVER w AS prior_orders,
           lag(all_days) OVER w AS prior_all_days
    FROM coverage WINDOW w AS (ORDER BY period)
)
SELECT to_char(period, 'YYYY-MM') AS month, orders, active_days, all_days,
       CASE WHEN all_days AND prior_all_days AND period = prior_period + interval '1 month'
            THEN round(100.0 * (orders - prior_orders) / nullif(prior_orders, 0), 2)
       END AS growth_pct
FROM previous ORDER BY period;

-- name: monthly_payments
-- Attribute payments to purchase month. Keep orders without a payment.
WITH paid AS (
    SELECT order_id, sum(payment_value) AS amount FROM raw.order_payments GROUP BY order_id
)
SELECT to_char(date_trunc('month', o.order_purchase_timestamp), 'YYYY-MM') AS month,
       count(p.amount) AS orders_with_payments, coalesce(sum(p.amount), 0) AS total_brl
FROM raw.orders o LEFT JOIN paid p USING (order_id)
GROUP BY 1 ORDER BY 1;

-- name: category_ranking
WITH sales AS (
    SELECT coalesce(t.product_category_name_english, p.product_category_name, 'Unknown')
               COLLATE "C" AS category, count(*) AS units, sum(i.price) AS item_value_brl
    FROM raw.order_items i
    JOIN raw.orders o USING (order_id)
    JOIN raw.products p USING (product_id)
    LEFT JOIN raw.category_translation t USING (product_category_name)
    WHERE o.order_status = 'delivered'
    GROUP BY 1
)
SELECT dense_rank() OVER (ORDER BY units DESC) AS unit_rank, category, units,
       item_value_brl, round(100.0 * units / sum(units) OVER (), 2) AS unit_share_pct
FROM sales ORDER BY unit_rank, category;

-- name: seller_delivery
-- The delivery timestamp belongs to the order. Count each seller once per order.
WITH seller_orders AS (
    SELECT DISTINCT seller_id, order_id FROM raw.order_items
), measured AS (
    SELECT seller_id, order_delivered_customer_date::date <= order_estimated_delivery_date::date AS on_time,
           extract(epoch FROM order_delivered_customer_date - order_purchase_timestamp) / 86400 AS days
    FROM seller_orders JOIN raw.orders USING (order_id)
    WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL
      AND order_estimated_delivery_date IS NOT NULL
)
SELECT seller_id, count(*) AS measured, count(*) FILTER (WHERE on_time) AS on_time_orders,
       round(100 * avg(on_time::int), 2) AS on_time_pct, round(avg(days), 2) AS avg_days
FROM measured GROUP BY seller_id ORDER BY measured DESC, seller_id COLLATE "C";
