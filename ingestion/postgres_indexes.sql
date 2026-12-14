-- Monthly growth groups by purchase month and counts distinct calendar days.
CREATE INDEX IF NOT EXISTS orders_month_day_idx ON raw.orders USING btree (date_trunc('month'::text, order_purchase_timestamp), ((order_purchase_timestamp)::date)) INCLUDE (order_purchase_timestamp);

-- Seller delivery deduplicates seller/order pairs before joining orders.
CREATE INDEX IF NOT EXISTS items_seller_order_idx ON raw.order_items USING btree (seller_id, order_id);

-- Both payment rollups group by order and need only the amount.
CREATE INDEX IF NOT EXISTS payments_order_value_idx ON raw.order_payments USING btree (order_id) INCLUDE (payment_value);
