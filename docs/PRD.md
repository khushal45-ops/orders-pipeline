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

## Level 2 | Native PostgreSQL (verified locally)

Use the existing localhost:5432 server for orders_analytics. Require a restricted orders_app login and local credentials excluded from Git. Verify the server version and SELECT 1 through Psycopg 3 before migration. Preserve the Level 1 SQLite pipeline. Docker and WSL2 move to Level 4 with Airflow.

### Step 3 schema verification

Verified on December 14, 2026 using PostgreSQL 18.6 on localhost port 5432.

- [x] The postgres administrator owns raw. The orders_app role has USAGE and CREATE there and owns all nine tables. It lacks database-wide CREATE, CREATE in public, superuser, database creation, role creation, replication and row-security bypass.
- [x] Two committed initializer runs took 0.220 s and 0.199 s locally. Reopening the database after each run confirmed identical table object IDs, definitions, constraints and counts.
- [x] All 33 tests passed in 1.573 s with no skips (30 offline, 3 live). A synthetic product survived two more initializations within a test transaction. Rollback left all nine tables empty.
- [x] SQLite retained 1,550,922 rows and the same database file checksum. Its integrity check passed, no foreign key violations were found, and all eight read-only queries matched the saved results.

The PostgreSQL schema is ready for a separate loading step. No Olist data was loaded during these checks.

### Step 4 PostgreSQL COPY ingestion

Verified on December 14, 2026 against PostgreSQL 18.6. The two full refreshes committed in 65.02 s and 64.49 s including validation. Separate read-only checks after each commit took 10.97 s and 11.68 s. All nine table counts and fingerprints matched across runs, totaling 1,550,922 rows. Source hashes and the SQLite file checksum stayed unchanged.

PostgreSQL retained 153,259 NULL cells and 261,831 repeated geolocation observations. All six relationship checks passed. Recorded payments totaled R$16,008,872.12. All 43 tests passed with live checks enabled, including ten new ingestion tests. Live COPY tests used isolated tables in rollback-only transactions.

### Step 5 cross-database reconciliation

Verified December 14, 2026. The read-only run took 114.20 seconds. All nine source hashes and baseline counts passed. SQLite and PostgreSQL each matched the 1,550,922 source records, including column names, per-column NULL counts, duplicate frequency, timestamps and leading zeros. Each database had zero invalid primary key groups and zero orphan rows across six relationships.

| Field | Source, SQLite and PostgreSQL totals in cents |
|---|---:|
| price | 1,359,164,370 |
| freight_value | 225,190,954 |
| payment_value | 1,600,887,212 |

The report returned WARNING and exit code 0. All four warnings were expected source characteristics. No critical mismatches occurred. The SQLite file checksum remained unchanged. All 54 tests passed in 4.335 seconds, including eleven new reconciliation tests.

### Step 6 PostgreSQL analytics

Verified December 14, 2026. All 48 ordered rows from the eight shared metrics matched across SQLite and PostgreSQL. Monthly counts and status totals reconciled to 99,441 orders. Monthly payments summed to R$16,008,872.12. Both databases were queried read-only.

The 12 PostgreSQL queries took 2.693 seconds and the eight SQLite queries took 6.038 seconds, including connection and fetching time. These are local timings for different workloads. The four additional PostgreSQL queries produced 18 eligible growth comparisons, 25 monthly payment totals, 74 ranked categories covering 110,197 delivered units, and 2,970 sellers with 97,811 seller-order observations. The top ten ranking entries matched the shared category query.

All 61 tests passed in 4.577 seconds with live tests enabled. Seven new tests cover comparison and [analytical definitions](data_quality.md#postgresql-analytics), including split payments, shared deliveries, category ties and gaps in monthly coverage.

### Step 7 PostgreSQL performance

Verified December 14, 2026. All 12 ordered result hashes matched after indexing. Each query had one warm-up and five measured executions per configuration. Three secondary indexes added 19.09 MiB on populated tables. Monthly growth avoided an external sort and its median fell from 249.830 to 74.714 ms. Four other candidates were discarded. See [performance analysis](performance.md) for all plans and trade-offs.

Four isolated refreshes matched on all nine fingerprints. Median loader time increased from 79.108 to 84.358 seconds with secondary indexes. Reconciliation matched 1,550,922 records in each database against the source in 109.64 seconds with four expected source warnings and zero failures. All 69 tests passed in 4.153 seconds with live checks enabled.

### Step 8 release verification

Verified on Windows with a fresh Python 3.13.14 environment and PostgreSQL 18.6. These checks cover a local batch pipeline. Publication is a separate step.

- [x] Pinned dependencies installed and pip check passed. All 55 offline tests passed. Enabling live tests ran all 71 successfully in 5.530 seconds.
- [x] Project login, restricted permissions, nine table definitions, six foreign keys and three secondary indexes passed. Schema and index initialization succeeded on the existing installation. First-time provisioning was tested with mocks to preserve the existing database and login.
- [x] An isolated indexed COPY refresh validated 1,550,922 records in 72.23 seconds. The outer transaction rolled back and left zero trial tables. Tests also exercise competing refreshes, late failures and altered records.
- [x] Read-only reconciliation matched all nine tables in 100.19 and 137.51 seconds across two runs with four known source warnings and zero failures. The SQLite checksum was unchanged.
- [x] All 12 PostgreSQL queries ran in 2.091 seconds. The eight shared SQLite queries took 6.461 seconds. All 48 shared result rows matched.
- [x] Saved timing samples, median plans, SQL hash, result hashes, storage sizes and refresh trials support the Step 7 measurements. No new performance claim is based on the release smoke test.

## Level 3 | dbt transformations

### Step 1 installation and connectivity

- [x] Install dbt-core 1.12.8 and dbt-postgres 1.11.0 on Python 3.13.14 in an isolated environment. Both environments passed pip check. All 71 existing tests passed with live checks enabled.
- [x] Parse the empty project and keep generated files and local credentials out of Git. A temporary read-only diagnostic using orders_app passed dbt debug on PostgreSQL 18.6.
- [x] Verified dbt debug as orders_dbt and effective privileges. SELECT on all nine raw tables, no raw writes or CREATE in raw, no database-wide CREATE, and USAGE and CREATE in staging and marts.

See [setup instructions](../README.md#dbt-setup).

### Step 2 source verification

- [x] Parsed nine raw sources and 53 documented columns, including the generated identity.
- [x] Passed all 55 [source checks](data_quality.md#dbt-source-checks) in 3.35 seconds with no warnings, errors or skips. The 71 existing Python tests passed in 4.912 seconds with live checks enabled.
- [x] Verified 1,550,922 rows. SHA-256 hashes of ordered PostgreSQL binary exports matched before and after testing for every table, including generated IDs. The checks streamed data in memory.
- [x] Configured staging and intermediate folders to share staging and the marts folder to use marts. No transformation models or new database schemas were created.

### Step 3 staging views

- [x] Built nine views in staging as orders_dbt without additional grants. Both builds passed all 64 staging tests in 5.14 and 5.76 seconds respectively.
- [x] Verified all 53 column names against the model documentation and types against raw. Both runs matched the expected transformed values across 1,550,922 records. All nine original raw fingerprints remained unchanged.
- [x] All 55 source tests passed in 3.44 seconds and 71 Python tests passed in 3.098 seconds with live checks enabled.
- [x] Limited this step to single-source staging views. Intermediate models and marts follow in Steps 4 through 6.

### Step 4 intermediate transformations

- [x] Built all 14 views and passed 156 dbt tests twice in 11.80 and 11.26 seconds. All five intermediate views belong to orders_dbt in staging.
- [x] Both runs matched the [verified totals](data_quality.md#intermediate-validation) and retained all orders and products. All nine raw SHA-256 fingerprints matched before and after.
- [x] All 75 Python tests passed in 3.100 seconds, including four new read-only synthetic tests. No additional permissions or marts were required.

### Step 5 dimensional model

- [x] Materialized [four dimensions and three facts](dimensional_model.md) in marts with the existing orders_dbt grants. No aggregate reporting tables were created.
- [x] Verified 99,441 orders, 112,650 items and 103,886 payments with exact per-order reconciliation and a continuous 1,314-day calendar.
- [x] Two complete builds took 20.58 and 21.39 seconds locally. Each passed 233 data tests and built 21 models. All seven table fingerprints matched across builds. All nine raw fingerprints remained unchanged.
- [x] All 79 Python tests passed in 3.845 seconds including four new read-only dimensional tests.

### Step 6 business reporting

- [x] Published locally as six tables in the authorized marts schema. See [metric definitions](business_metrics.md) for grains, filters, denominators and coverage.
- [x] Two full builds ran in 25.44 and 25.80 seconds. Each built 27 models and passed 281 data tests. All six report hashes matched across builds and all nine raw hashes were unchanged.
- [x] Reproduced all 3,142 ordered rows from the 12 existing analytical queries using reporting tables and the order fact for status counts. Payment methods reconciled separately to payment facts.
- [x] All 87 Python tests passed in 4.235 seconds with live checks enabled. Dashboard work remains deferred.

### Step 7 release verification

Verified locally on December 15, 2026 for v0.3.0.

- [x] Installed the two requirements files in separate fresh Python 3.13 environments. Both dependency checks passed. The application and dbt logins retained their existing privileges.
- [x] Two builds with partial parsing disabled completed in 30.10 and 25.61 seconds. Each produced 14 views and 13 tables and passed all 284 data tests. All 13 table hashes matched before and after each build. The nine raw hashes were unchanged.
- [x] Rechecked all 3,142 reference SQL result rows and payment methods. Financial totals matched the validated snapshot. The 87 Python tests passed with live checks enabled.
- [x] Generated local documentation. The catalog and manifest agreed on all 202 model columns and 53 source columns. All 27 models and nine sources have descriptions and test coverage. The dependency graph contains 40 model-to-parent links and no cycles.

Use the [README](../README.md#local-dbt-documentation-and-lineage) to regenerate and view the documentation. Generated artifacts stay local.
