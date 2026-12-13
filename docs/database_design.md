# SQLite database design

Run `venv/Scripts/python.exe ingestion/database.py` from the project root. The initializer reads [schema.sql](../ingestion/schema.sql) and creates missing tables in data/processed/orders.db in one transaction. It never clears or alters existing tables. A later schema change will need a migration. Use `connect_database()` for every connection and close it after use. SQLite foreign key enforcement is connection-specific, so external clients must enable it separately.

## Keys and relationships

The [data dictionary](data_dictionary.md) lists the original fields and observed gaps. Each row below describes one record. Comma-separated keys must be unique together. References use the same column name on both sides.

| Table | Record | Primary key | Enforced parent references |
|---|---|---|---|
| customers | Customer record for a purchase | customer_id | None |
| sellers | Seller | seller_id | None |
| products | Product | product_id | None |
| category_translation | Portuguese category and English label | product_category_name | None |
| geolocation | Geographic observation | geolocation_id (generated) | None |
| orders | Purchase | order_id | customer_id to customers |
| order_items | Line in an order | order_id, order_item_id | order_id to orders, product_id to products, seller_id to sellers |
| order_payments | Payment within an order | order_id, payment_sequential | order_id to orders |
| order_reviews | Review associated with an order | review_id, order_id | order_id to orders |

Load independent tables first, then orders, then the three order detail tables. A parent can have zero or many children. For example, 775 orders have no items. A review ID can occur on multiple orders. Use customer_unique_id to count distinct buyers. Aggregate payments and items separately by order before joining them.

## Storage rules

- TEXT keeps identifiers (including order_item_id), postal prefixes, labels, comments and original timestamps. The loader must read IDs and prefixes as strings before SQLite receives them.
- INTEGER stores counts, name and description lengths, payment sequence, installments and scores. Omit geolocation_id during loading so SQLite assigns a different integer to every observation.
- REAL stores coordinates, measurements and monetary amounts. Floating point can introduce rounding errors. For exact financial reporting, validate decimal precision against source values and derive integer cents in a later model.
- Allow NULL for approval and both actual delivery dates, both review comment fields and every product attribute except product_id. Other source columns were complete and require values. Preserve product_name_lenght and product_description_lenght as supplied.
- Keep foreign keys on verified links only. No cascading deletes. No hard-coded status lists or date ordering rules.

## Future cleaning plan

Keep the nine source tables intact. Apply these rules in separate views or models after validation.

1. Check missing approvals and delivery dates against order status. Retain ratings when comment text is missing.
2. Left join products to translations by product_category_name. Flag 610 missing categories separately from 13 products with untranslated categories. Preserve the Portuguese label.
3. Profile the 261,831 repeated location rows. Build a lookup with one reviewed location per postal prefix before joining. Preserve the 278 customer and 7 seller rows with no matching prefix. Prefixes are neither unique nor complete, so they cannot serve as foreign keys here.
4. Introduce readable aliases for misspelled fields and validate measurement units. Reconcile counts and payment totals before publishing reports.
