# Validating the Olist snapshot

Run `venv/Scripts/python.exe ingestion/validate.py` from the project root. It opens SQLite read-only and writes the local report `data/processed/quality_report.json`. No refresh is required.

## Snapshot contract

[dataset_baseline.json](dataset_baseline.json) represents the local 2026-12-13 snapshot. Counts come from [exploration](data_dictionary.md). SHA-256 covers every byte of each uncompressed CSV, including its header, quoting and line endings. Repacking a ZIP without changing the CSV is safe. This is a local reference, not independent proof of the publisher's original data.

Never regenerate the baseline automatically during ingestion. For an intentional new snapshot, verify provenance and counts, review differences and update the reference hashes and counts together in a separate reviewed change.

## Reading the report

- PASS means the check matched its expectation.
- WARNING identifies missing cells or repeated rows. These observations are acceptable when the hash, row counts and contents match. A change to the underlying data still fails validation.
- FAIL means a required check failed or could not run. The command exits with code 1. PASS and WARNING return 0.

The validator creates a reference schema in memory from schema.sql and compares columns, types, nullability, primary keys and foreign keys. It checks SQLite integrity, key uniqueness and orphaned records. Missing counts are by column. Duplicates count extra occurrences beyond the first.

For each source row, empty fields become NULL and numeric fields become integers or floating point values. Text remains unchanged. The validator counts SHA-256 fingerprints of typed row tuples, then subtracts counts for the same fields in SQLite. All counts must reach zero. This ignores order and generated geolocation IDs while retaining repeated rows. A second comparison checks text identifiers and postal prefixes directly.

A refresh runs these checks inside the write transaction before commit. A failure rolls back the whole refresh. Run standalone validation to save a fresh JSON report for the committed database. The validator holds one CSV and comparison data in memory at a time, so large snapshots require more memory than batch loading alone.

## Analytics

Run [queries.sql](../analytics/queries.sql) against data/processed/orders.db. Each statement includes its metric definition. Monthly and status counts include all orders. Compare both totals with the overall order count. Months without orders are omitted. Sparse boundary months may be incomplete.

Payments are recorded amounts in Brazilian reais, not net revenue. Round each payment to cents before summing. Average order value includes only orders with payments and sums split payments before averaging. Count delivered item rows for category rankings. Joining items directly to payments would multiply rows for orders with multiple items and payment methods.

Group customers by customer_unique_id across all statuses. Two or more orders qualify as repeat purchases. Delivery performance uses delivered orders with both dates. Compare calendar dates for lateness and timestamps for elapsed days.

## PostgreSQL refresh

The loader takes a transaction-level advisory lock, sets a five-second lock timeout, then truncates the nine named tables together with RESTART IDENTITY and no CASCADE. A failure rolls back both the data changes and the identity restart. Other sessions may wait for access throughout the refresh.

For each plain or zipped source, the loader checks the uncompressed SHA-256 against the baseline and parses those same bytes. COPY sends typed rows from Python. Empty fields become NULL. Text retains leading zeros and embedded newlines. Decimal amounts must fit NUMERIC(14,2) without rounding. Timestamps have no time zone and allow up to six fractional digits. Coordinates and measurements use finite double precision values, so decimal inputs may acquire normal binary floating-point rounding.

Before commit, all six foreign key relationships are checked for orphan rows. The loader reads each destination table using a server-side cursor. It compares row counts and hashes of sorted SHA-256 row fingerprints in column order, excluding generated identity values. Sorting retains duplicate occurrences and ignores physical row order. Fingerprints use the Python representation of typed tuples and are intended for comparisons within the same runtime. Memory scales with one CSV and its row hashes. A failed command returns a nonzero status without printing server COPY record details.

## Cross-database reconciliation

Run `venv/Scripts/python.exe ingestion/reconcile.py` with both databases populated. SQLite uses read-only file mode and query_only. PostgreSQL uses a read-only repeatable-read transaction. Each engine has its own snapshot. There is no shared transaction across engines, so schedule this check between refreshes.

The report at `data/processed/reconciliation_report.json` is ignored by Git. Each table includes baseline and observed CSV hashes, column lists, three profiles and check statuses. Each profile compares to the same source, so identical damage to both databases also fails. The baseline pins uncompressed bytes and counts. Source parsing shares the PostgreSQL loader's conversions.

- Convert money to exact integer cents through Decimal using the decimal string of each SQLite number. Reject fractional cents and out-of-range amounts. Sum each monetary column separately. The three totals are compared across systems, not against each other.
- Represent finite measurements as binary64 hexadecimal strings. Absolute and relative tolerances are both zero after binary64 conversion. Treat signed zero as zero. Distinct source decimals that map to the same binary64 value cannot be distinguished.
- Convert local timestamps to ISO 8601 with six fractional digits and no timezone shift. Keep integers as numbers, text unchanged and NULL as JSON null. Compare leading-zero counts for each ID and postal prefix and include exact text in each row.
- Serialize rows as compact UTF-8 JSON arrays in schema column order. Sort the fixed-width SHA-256 row digests and hash their concatenation. Equal rows contribute once per occurrence. The duplicate count is the number of occurrences beyond the first. The generated geolocation ID is checked for uniqueness within each database and excluded from content comparison.
- Count missing or repeated primary key groups and check each of the six expected parent relationships for unmatched rows. These checks measure data integrity, not constraint definitions.
- PASS indicates agreement. WARNING flags source NULLs or duplicates even when faithfully preserved. FAIL takes precedence for any mismatch or execution error and returns exit code 1. An unreadable table or conversion error can stop the scan early. Completed tables remain in the report.

The verified snapshot had 2,448 missing product cells, 4,908 missing order cells, 145,903 missing review cells and 261,831 repeated geographic observations. Matching records are summarized by table without exposing individual rows. Sorting fingerprints requires memory proportional to the largest table.

## dbt source checks

The [source definitions](../dbt_project/models/staging/sources.yml) mirror the PostgreSQL constraints. The 40 required fields have not-null tests. The 13 nullable fields allow missing values. Six single-column keys have uniqueness checks, including the generated geolocation ID. Coordinates and postal prefixes may repeat.

The [pair test](../dbt_project/macros/unique_pair.sql) groups by the two original columns for each composite key. It checks item sequence within order, payment sequence within order and review ID with order ID. Six relationship checks enforce the declared foreign keys. Incomplete category translations and nonunique postal lookups are excluded.

The historical snapshot has no freshness schedule. Run reconciliation separately to detect missing records or changed values that still satisfy the constraints.

## PostgreSQL analytics

[The runner](../analytics/run_postgres_queries.py) opens PostgreSQL in read-only repeatable-read mode and SQLite in read-only file mode with an explicit transaction. Run between refreshes since their snapshots are independent. PostgreSQL NUMERIC values are saved as decimal strings in the local JSON report to preserve precision. Comparison uses decimal values for SQLite floats and checks every ordered row, including labels, counts and NULLs. No extra tolerance is applied after SQL rounding. Each comparison is PASS or FAIL. The four advanced analyses are PostgreSQL-only.

### Shared definitions

1. **Orders** counts all statuses, including canceled and unavailable orders.
2. **Recorded payments** sums each payment row once in BRL. Values have two decimal places. There is no refund adjustment.
3. **Monthly orders** counts purchases in the recorded local calendar month. Include every observed month. A missing month has unknown coverage.
4. **Status distribution** counts each order under its recorded status. The sum must equal total orders.
5. **Average order value** sums payments per order before averaging across orders with a payment record. Split payments count once in the denominator. One snapshot order has no payment record.
6. **Top categories** counts item rows on delivered orders. Use English labels where available, original category names otherwise, and Unknown for missing names. Return ten rows with a deterministic category tie-break. Never join payments to items for these totals.
7. **Repeat rate** counts buyers with at least two orders divided by all buyers, grouped by customer_unique_id across all statuses.
8. **Delivery** includes delivered orders with actual and estimated delivery dates. Receipt on the promised calendar date qualifies as on time. Elapsed days use the full purchase and receipt timestamps. Eight delivered orders lack usable dates.

### Advanced definitions

- **Month-over-month order growth** uses LAG and 100 times the change divided by the previous count. Only consecutive calendar months with orders on every day in both months qualify. Otherwise growth is NULL. This conservative proxy can exclude genuine zero-order days and cannot detect every partial export. The snapshot has 25 observed months and 18 eligible comparisons. November 2016 is absent. Growth is suppressed through February 2017 and after August 2018.
- **Monthly recorded payments** attributes split payments to the order's purchase month because the dataset has no payment timestamp. Include all observed months, even those flagged by the coverage check. An observed month with no payments reports zero. Read the growth query's active_days and all_days alongside totals. These amounts describe purchases, not cash settlement dates.
- **Category ranking** applies DENSE_RANK to delivered units. Ties share a rank. The denominator for unit share is all delivered item rows, including Unknown. Item value sums prices without freight. It is separate from recorded payments.
- **Seller delivery** counts one observation per distinct seller and measurable delivered order. Multiple items from one seller count once. A shared order contributes to each participating seller. The order's delivery outcome cannot identify which seller caused a delay. Results are ordered by sample size with no minimum volume filter.

## Staging validation

The nine views in staging use explicit columns without joins, filters or deduplication. Product length aliases fix the source spelling. Timestamp names ending in _at retain the full local timestamp. Payment sequence and coordinates have readable aliases. IDs, postal prefixes, category labels, NUMERIC(14,2) amounts and generated location IDs pass through unchanged.

Cities, order statuses and payment methods use lowercase and trimmed outer spaces. State codes use uppercase and trimmed outer spaces. One geolocation city changed on this snapshot. Review text containing only whitespace becomes NULL (two titles and 27 messages). Existing NULLs and all nonblank feedback remain intact.

Each build checks 40 required fields, six single keys, three composite keys, six relationships between views and nine [source row counts](../dbt_project/macros/same_row_count.sql). Geolocation uniqueness applies only to its generated ID.

For Step 3 verification, read-only transactions streamed PostgreSQL binary rows ordered by the first two columns, which cover each primary key. SHA-256 digests of all view columns matched separate raw projections with the documented text rules after both builds. Raw hashes included the generated IDs. These one-time comparisons supplement the recurring dbt checks. Equal counts alone cannot detect changed values.

## Intermediate validation

The [37 intermediate checks](../dbt_project/models/intermediate/intermediate.yml) include required values, unique keys, relationships, five grain checks and an [independent totals comparison](../dbt_project/tests/reconcile_order_totals.sql). The three aggregate counts match distinct raw order IDs in their respective child tables. Enriched counts match the parent tables.

| Measure | Raw and enriched |
|---|---:|
| Item rows | 112,650 |
| Payment entries | 103,886 |
| Review rows | 99,224 |
| Product value | R$13,591,643.70 |
| Freight | R$2,251,909.54 |
| Recorded payments | R$16,008,872.12 |

Each monetary sum must match its own raw source exactly. There is no assumption that payments equal product value plus freight. The one order without payments is excluded from the R$160.99 average. Three orders have a recorded total of zero. Of 96,470 measurable deliveries, 89,936 were on time and mean duration was 12.56 days.

Totals cannot detect every offsetting error. [Synthetic tests](../tests/test_intermediate.py) bind the actual model SQL to read-only PostgreSQL fixtures with manually calculated expectations. These run with the live Python suite because the restricted dbt role lacks the temporary table privilege required by native dbt unit tests.

## Dimensional validation

The [dimensional tables](dimensional_model.md) add 77 checks to the 156 existing dbt tests. They cover non-null keys and required attributes, uniqueness at each grain, parent links, source counts, [calendar continuity](../dbt_project/tests/continuous_calendar.sql) and [customer and purchase date consistency](../dbt_project/tests/fact_order_context.sql).

[Per-order reconciliation](../dbt_project/tests/reconcile_fact_amounts.sql) separately sums raw and fact lines and payments, then compares the results to fct_orders and int_orders_enriched with NULL-safe comparisons. The verified product, freight and recorded payment totals matched the intermediate amounts above to the cent. Counts by business key and NULL-aware comparisons distinguish orders without payments from genuine zero values.

[Independent synthetic tests](../tests/test_dimensional.py) run the model SQL against read-only fixtures for repeat registrations, product and seller links, missing children, equal-price items, split payments and a leap day. Ordered binary SHA-256 comparisons across both builds were separate verification steps, outside the automated suite.

## Reporting validation

The [reporting definitions](../dbt_project/models/marts/reporting.yml) and two singular tests add 48 dbt checks. [Totals](../dbt_project/tests/reporting_totals.sql) compare order and payment counts, recorded BRL, delivered lines and item value, and measurable and on-time deliveries to the facts. [Ratios](../dbt_project/tests/reporting_ratios.sql) check denominator handling, buyer flags, AOV, delivery rates and payment contributions. Both month labels are checked against dim_date.month_start because the first observed month starts before the first daily key.

Eight [synthetic PostgreSQL tests](../tests/test_reporting.py) use hand-calculated outcomes for repeated registrations, split payments, identical prices, multi-seller orders, missing deliveries, zero totals, gaps and leap-year coverage.

Step 6 also compared all ordered analytical outputs separately from the recurring suite. The order status breakdown came from fct_orders. Reconstructed category rankings used product totals, and seller results included only measurable groups. The five payment methods matched fact-level entry counts, distinct orders and amounts. For deterministic verification, ordered binary SHA-256 fingerprints were compared between report builds and before and after for raw tables.

## Release verification

The 281 checks from Step 6 are supplemented by three cross-checks. [Registration mapping](../dbt_project/tests/customer_identity.sql) compares each customer registration with its staging buyer ID. [Monthly reconciliation](../dbt_project/tests/reconcile_monthly_reports.sql) checks the period keys, order and payment counts, recorded amounts, daily coverage agreement and delivery measures. [Payment methods](../dbt_project/tests/reconcile_payment_methods.sql) checks entry counts, distinct orders and amounts per method. Full joins detect missing groups on either side even when grand totals agree.

The dbt graph ends at the geolocation staging view for geographic observations. Joining postal prefixes directly would multiply rows. All other staging models feed one or more downstream models. See [local lineage](../README.md#local-dbt-documentation-and-lineage).
