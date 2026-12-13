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
