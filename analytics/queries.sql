-- 1. All purchases, including canceled and unavailable orders.
SELECT COUNT(*) AS total_orders FROM orders;

-- 2. All recorded payments in BRL, including split payments. No refund adjustment.
-- Round each payment to integer cents before summing.
SELECT SUM(CAST(ROUND(payment_value * 100) AS INTEGER)) / 100.0 AS total_brl
FROM order_payments;

-- 3. Orders by purchase month. Only months with purchases are shown.
SELECT substr(order_purchase_timestamp, 1, 7) AS month, COUNT(*) AS orders
FROM orders GROUP BY month ORDER BY month;

-- 4. All orders by recorded status.
SELECT order_status, COUNT(*) AS orders
FROM orders GROUP BY order_status ORDER BY orders DESC, order_status;

-- 5. Average recorded payment total per order with at least one payment.
WITH paid AS (
    SELECT order_id, SUM(CAST(ROUND(payment_value * 100) AS INTEGER)) AS cents
    FROM order_payments GROUP BY order_id
)
SELECT COUNT(*) AS orders_with_payments, ROUND(AVG(cents) / 100.0, 2) AS average_brl
FROM paid;

-- 6. Top ten categories by item units on delivered orders. One item row = one unit.
-- Keep untranslated category names and label missing categories.
SELECT COALESCE(t.product_category_name_english, p.product_category_name, 'Unknown') AS category,
       COUNT(*) AS units
FROM order_items i
JOIN orders o USING (order_id)
JOIN products p USING (product_id)
LEFT JOIN category_translation t USING (product_category_name)
WHERE o.order_status = 'delivered'
GROUP BY category ORDER BY units DESC, category LIMIT 10;

-- 7. Repeat buyers placed at least two orders across all statuses.
WITH buyers AS (
    SELECT customer_unique_id, COUNT(*) AS purchases
    FROM orders JOIN customers USING (customer_id)
    GROUP BY customer_unique_id
)
SELECT COUNT(*) AS buyers, SUM(purchases >= 2) AS repeat_buyers,
       ROUND(100.0 * SUM(purchases >= 2) / COUNT(*), 2) AS repeat_pct
FROM buyers;

-- 8. Delivered orders with actual and estimated dates. Same calendar day is on time.
-- Duration measures fractional days from purchase to customer receipt.
WITH deliveries AS (
    SELECT date(order_delivered_customer_date) <= date(order_estimated_delivery_date) AS on_time,
           julianday(order_delivered_customer_date) - julianday(order_purchase_timestamp) AS days
    FROM orders
    WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL
      AND order_estimated_delivery_date IS NOT NULL
)
SELECT COUNT(*) AS measured, SUM(on_time) AS on_time_orders, SUM(NOT on_time) AS late_orders,
       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct, ROUND(AVG(days), 2) AS avg_days
FROM deliveries;
