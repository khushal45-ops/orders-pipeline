# Orders database design

## Level 1 SQLite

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

## SQLite storage rules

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

## Level 2 PostgreSQL

The [PostgreSQL DDL](../ingestion/postgres_schema.sql) mirrors the nine tables above in orders_analytics.raw. It preserves 52 source names, the same nullable fields, nine primary keys (three composite) and six foreign keys. There are no category or postal prefix constraints. SQLite and PostgreSQL initialization are independent.

| Fields | PostgreSQL type | Reason |
|---|---|---|
| Identifiers, including order_item_id, and postal prefixes | TEXT | Preserve leading zeros |
| Price, freight and payment value | NUMERIC(14,2) | Exact cents with up to 12 digits before the decimal point |
| Eight order, shipping and review timestamps | TIMESTAMP WITHOUT TIME ZONE | Preserve local time without inventing a time zone |
| Coordinates, dimensions and weight | DOUBLE PRECISION | Retain floating point measurements |
| Counts, lengths, installments, scores and payment sequence | INTEGER | Whole numbers |
| geolocation_id | BIGINT GENERATED ALWAYS AS IDENTITY | Each observation gets a separate key, even for identical source rows |

The administrator owns the database and creates raw once. The application gets USAGE and CREATE in raw and owns the tables it creates. It can change its own tables. It does not need database-wide CREATE, role management or superuser privileges.

[Initialization](../ingestion/postgres_schema.py) uses a single Psycopg transaction with a five-second lock timeout. Exceptions roll back the changes. CREATE TABLE IF NOT EXISTS preserves rows and does not repair an incompatible existing table. Run the live schema tests to detect drift. Future changes to existing columns require explicit migrations. No source records are copied in this step.

### Verified PostgreSQL catalog

The live schema has 29 text columns, eight timestamps without time zones, six integers, six double precision measurements, three numeric(14,2) amounts and one generated bigint identity. Of these 53 columns, 40 require values and 13 accept NULL. PostgreSQL reported all nine primary keys, six foreign keys and 40 NOT NULL constraints as validated and enforced. Live tests checked column order, names, types, identity generation, nullability and exact key definitions against the Level 1 contract.
