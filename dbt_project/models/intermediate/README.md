# Intermediate views

All five views live in staging. See [columns and tests](intermediate.yml).

| View | Grain | Rows |
|---|---|---:|
| int_order_items_aggregated | One order with at least one item | 98,666 |
| int_order_payments_aggregated | One order with at least one payment | 99,440 |
| int_order_reviews_aggregated | One order with at least one review | 98,673 |
| int_orders_enriched | One order across all statuses | 99,441 |
| int_products_enriched | One product across all categories | 32,951 |

Item rows count units. Sum line prices and freight separately. Sum all payment entries, including split tenders, without multiplying by installments. Each review has equal weight, including ratings without comments. For an overall review mean, weight each order mean by its review count.

Left joins preserve orders with missing children. Only counts default to zero. Financial amounts and mean scores stay NULL without observations. Delivery requires delivered status and both actual and promised timestamps. Elapsed days include fractional days since purchase. Receipt on the promised local calendar day counts as on time.

The product view retains both category names. Its display label prefers English, falls back to Portuguese, then uses Unknown. Inspect the original fields to distinguish missing from untranslated categories.
