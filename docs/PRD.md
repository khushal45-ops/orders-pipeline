# Orders Analytics Data Pipeline | Product requirements

## Objective
Give analysts a reproducible local copy of the nine Olist datasets so they can trace orders from purchase through payment, delivery and review. Preserve the source evidence needed to investigate missing details and explain discrepancies in sales totals.

See the [development roadmap](../README.md#roadmap) for planned work.

## Level 1 requirements and acceptance

### Database design
- Initialize data/processed/orders.db from ingestion/schema.sql. A fresh run creates nine empty tables with all 52 original columns and one generated location key.
- Retain source spellings, text IDs, leading zeros, nullable fields and duplicate location observations. Enforce the six verified references on project connections.
- Repeat initialization without changing existing records. Verify metadata, integrity, Git exclusions and behavior with temporary test data.
- Keep raw inputs read-only. Exclude raw data, databases and secrets from version control.

### CSV loading
- Accept the nine plain or zipped inputs described in [the dictionary](data_dictionary.md). Validate headers and report missing files or malformed rows without exposing personal data.
- Load parents before dependent records in a transaction. A failed run must leave the previous successful state intact.
- Compare each table count with its source, including all 1,000,163 location observations for the current snapshot. Require zero foreign key violations.
- Run `venv/Scripts/python.exe ingestion/ingest.py` for a full refresh. Replace all nine tables of data together only after validation succeeds. A rerun must never silently duplicate data.

### Final acceptance

All checks below cover the local snapshot in [dataset_baseline.json](dataset_baseline.json). Run the commands in the [README](../README.md) to reproduce the checks. Times are observations on this machine.

- [x] Fresh initialization produced nine empty tables, 52 source columns, one generated key and six foreign keys. Repeat initialization preserved synthetic data.
- [x] Two full refreshes of seven zipped and two plain inputs committed 1,550,922 rows each in 94.35 and 91.85 seconds, including pre-commit checks.
- [x] Reopening each committed database and hashing source columns in insertion order took 9.31 and 9.77 seconds. All nine hashes and counts matched across runs. Raw file hashes stayed unchanged.
- [x] Standalone validation took 49.37 seconds. Schema, primary keys, references, SQLite integrity, source hashes, typed contents, identifiers and prefixes passed. Four warnings cover 153,259 missing cells and 261,831 repeated location rows. No failures.
- [x] All eight analytical queries ran in 6.83 seconds. Monthly and status totals each reconcile to 99,441 orders.
- [x] All 20 tests passed in 1.283 seconds. Coverage includes rollback after late failure, truncation, changed values, malformed archives, corrupt baseline, repeat runs and split payments.
- [x] Local data, generated outputs and virtual environments are excluded from the Git index. No credential patterns were found in the reviewed index.

This acceptance covers local batch ingestion and analysis. Cleaning, deployment and scheduled operations remain outside Level 1.
