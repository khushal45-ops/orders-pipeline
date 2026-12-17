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

Use the existing localhost:5432 server for orders_analytics. Require a restricted orders_app login and local credentials excluded from Git. Verify the server version and SELECT 1 through Psycopg 3 before migration. Preserve the Level 1 SQLite pipeline.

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

## Level 4 | Native Windows Prefect

### Step 1 local runtime

Use a third Python 3.13 environment for [Prefect setup](../README.md#prefect-on-windows). A standalone smoke flow must complete locally without running a refresh or a dbt build.

Verified on Windows with Prefect 3.9.8 and Python 3.13.14. All three environments passed `pip check`. The first run took 81.29 seconds including local server startup and shutdown. The task returned 5. Despite a pending-events warning at shutdown, the local history recorded both the task and flow as completed. The temporary listener closed.

All 87 Python tests passed with PostgreSQL checks enabled. All 284 dbt tests passed against the existing models without rebuilding them.

### Step 2 manual pipeline

Use the [Windows commands](../README.md#run-the-pipeline) to start one flow. A Windows byte lock guards the entire CLI run in this checkout. Closing the handle releases it, so an old lock file requires no cleanup. The lock does not cover scripts started independently or other checkouts. Dry runs only print the plan and bypass Prefect entirely.

1. Check the nine CSV hashes against the pinned baseline, then test the application and dbt connections before loading.
2. With `--refresh`, run the SQLite loader, standalone validation and PostgreSQL loader once each. Otherwise run standalone validation against existing data. Both loaders retain their transaction checks. Schema setup and index installation are separate provisioning steps.
3. Require successful read-only reconciliation before calling the dbt build wrapper. The wrapper selects the separate dbt interpreter and restricted login.
4. Run the PostgreSQL analytics script, which also runs the SQLite reference queries. Record exit codes and elapsed times. Only fixed step names are task arguments. Child output stays out of Prefect logs.

Each task runs synchronously with Prefect task caching and whole-task retries disabled. A failed step stops downstream work. Each loader commits independently. Inspect both snapshots before deciding whether a loader needs rerunning. A failed dbt build can leave a mix of old and new relations.

#### Controlled refresh verification

On December 16, 2026 the nine-step refresh exited 0 in 450.38 seconds including startup and shutdown. SQLite loading took 85.23 seconds, validation 42.65 seconds, PostgreSQL loading 84.63 seconds and reconciliation 125.18 seconds. Both databases matched all 1,550,922 source rows. All 18 table fingerprints matched the previous reconciliation report. The four expected warnings concerned source NULLs and repeated locations.

The dbt wrapper built 27 models and passed 284 tests in 45.82 seconds including process startup. Analytics took 8.66 seconds for 12 PostgreSQL queries and eight matching SQLite results. All 96 Python tests passed separately. A second process was denied the lock.

Prefect warns when the event queue still contains items as shutdown begins. Waiting for queued events removed that warning in the smoke check and full run. A separate Windows socket reset (10054) appeared after flow completion. Local history confirmed all nine tasks completed and the temporary listener stopped. Explicit worker shutdown was added afterward.

### Step 3 persistent local monitoring

The [optional local dashboard](../README.md#persistent-local-dashboard) serves Prefect 3.9.8 on 127.0.0.1:4200 with the existing project SQLite metadata. No global profile changes are required. Start and stop it manually. Stop requests use the pipeline lock. The API has no authentication, so keep it on loopback.

Verified locally on December 16, 2026.

- The monitored default run completed seven steps in 235.42 seconds (247.99 seconds measured by the CLI). No loader ran. The orders SQLite checksum was unchanged. Reconciliation matched 1,550,922 records per database with four expected warnings and zero failures. All 27 models built, all 284 dbt tests passed, and the eight shared analytical results matched. A second process was denied the run lock.
- A synthetic first task exited 17. Prefect recorded a failed task and flow, skipped the six downstream steps and returned CLI status 1. A marker printed by the child was absent from all 69 stored log entries. Restart preserved the exact six run IDs, both summaries, task durations and logs.
- The server working set sampled before and during execution was about 191 and 201 MiB respectively. These are individual observations, not peak memory measurements. The project metadata directory used about 3.1 MiB after two additional checks.
- The pending-events warning did not recur. Windows reported a separate socket reset (10054) after successful flow completion. After increasing the local server keep-alive timeout to 30 seconds, a 35-second idle flow and standalone smoke flow exited cleanly. The underlying cause remains unconfirmed. The full pipeline was run only once.
- All 70 offline tests and 32 live Python checks passed, including six new monitoring tests.

### Step 4 reliability and failure recovery

Follow the [recovery procedure](../README.md#reliability-and-recovery) after an interrupted refresh. The four recovery checks make no changes to either orders database. They cannot establish whether derived dbt relations are current. Recovery stops on the first failure and never replays a write.

| Failure | Action |
|---|---|
| Local Prefect health request reports a network error, timeout or HTTP 502/503/504 | Retry after 2 and 4 seconds, then stop |
| PostgreSQL read-only probe reports an availability error (exit 75) | Use the same bounded backoff |
| Invalid credentials, missing inputs, unexpected responses or other command failures | Stop and inspect the failed step |
| Child exceeds the time limit | Stop the specific Windows process tree, release the pipeline lock and verify state before proceeding |

The PostgreSQL probe uses SQLSTATE when available and a narrow set of connection error messages otherwise. Child output, credentials and driver messages stay out of Prefect logs. These limits apply to each subprocess attempt. They do not bound total flow duration, server shutdown or work already accepted by a database server. If Windows cannot confirm termination, check for remaining writers before starting another run.

#### Verification on December 16, 2026

- The monitored recovery flow took 159.81 seconds (164.50 seconds including CLI overhead). Both databases matched all 1,550,922 records. All 18 fingerprints and the SQLite file checksum were unchanged. Four known warnings and zero failures were reported. No loader or dbt build ran.
- Two simulated temporary failures followed by success took 6.49 seconds across three attempts. Tests also covered permanent errors, exhausted retries, partial refreshes, invalid arguments and uncertain termination. A four-second timeout stopped a nested process holding a temporary SQLite transaction. The previous row survived and the lock was reacquired.
- The application suite passed 114 checks including 32 live checks. All four additional Windows runtime checks and all 284 dbt data tests passed.
- An idle-only reproduction traced WinError 10054 to the Prefect loopback connection during asyncio shutdown. With the server HTTP keep-alive increased from 30 to 900 seconds, the same 2, 45 and 112 second pauses completed without the reset. This is a mitigation. The exact cause remains unconfirmed. The standalone smoke flow also passed.

### Step 5 local deployment and scheduling

The [daily deployment](../README.md#daily-deployment) requires the persistent server and one native Windows runner. Only the persistent server enables scheduling. Startup registers a paused deployment with one concurrency slot. The flow shares the existing lock, connection retry policy and command timeouts. It has no refresh parameter. A local date marker reserves the attempt before executing the normal pipeline, including if the process fails. Recovery remains manual.

Verified on December 16, 2026. Prefect automatically created and completed one no-data run on a one-minute test schedule. Two manual requests produced one additional completed run with the same ID returned to both requests. Pause, resume and runner shutdown were exercised. Both short worker processes warned of one pending event on exit. The API retained both completed states. The production schedule remained paused at 08:00 Asia/Kolkata with no production executions.

All 114 application checks and eight Windows runtime tests passed. Coverage includes clock parsing, local date boundaries, duplicate prevention, stale runs and selection of the normal pipeline. The scheduled production workload and actual laptop sleep were not exercised.

### Step 6 orchestration release verification

Verified December 16, 2026 on native Windows. The server and runner exited cleanly and restarted with both deployments paused. One manual trigger of `orders-daily/local` completed in 335.02 seconds. Its seven pipeline steps took 333.55 seconds with refresh and recovery disabled. A concurrent lock request was denied. The lock was available after completion and only the server and runner interpreters remained.

- SQLite integrity passed, with zero foreign key failures and an unchanged file checksum. All nine PostgreSQL raw relation IDs and all 18 reconciliation fingerprints matched the previous snapshot. Both databases retained 1,550,922 rows with four known warnings and zero failures.
- The current build artifact recorded successful execution of all 27 models during the run. PostgreSQL contained 14 views and 13 newly replaced tables. All 284 dbt tests and eight shared analytics comparisons passed.
- The deployment engine bypasses the standalone worker cleanup context. Completion and failure hooks now wait for queued events. Prefect retained both completed flows and all seven completed pipeline tasks. The deployed run logged no pending-event warning or socket reset. An older standalone smoke task still has a stale pending record. Historical metadata was left intact.
- The application suite passed 114 tests with live checks enabled. Ten Windows runtime tests passed. A clean file export ran the seven-step preview and passed 82 offline tests using the installed interpreter. All three installed environments passed dependency and offline requirements checks, including 105 exact Prefect pins. A fresh download and installation was not tested in this step.

The original one-minute no-data schedule also completed without a pending-event warning after the hook change. The test schedule was paused again and the daily runner restored.

Use the [restart instructions](../README.md#daily-deployment) and [recovery procedure](../README.md#reliability-and-recovery) before resuming work after an interruption. The daily marker reserves the attempt even if a run fails. Keep scheduling paused until explicitly enabled.

### Step 7 release candidate verification

December 17, 2026. A clean Windows export without project credentials or source data installed the application, Prefect and dbt requirements into three new Python 3.13 environments. All three passed dependency checks. All 105 orchestration pins matched. Prefect 3.9.8 completed the local smoke flow and saved both completion states. The default dry run listed seven commands without loaders. An offline dbt parse with a placeholder found nine sources, 27 models and 284 tests.

The clean export passed 82 offline application tests and ten Windows runtime tests. In the initialized project, all 114 application tests including the 32 live checks passed in 10.026 seconds. All 284 dbt tests passed in 114.88 seconds against existing models. Counting overlapping coverage once gives 408 checks. This verification did not provision a new PostgreSQL server, refresh raw records or rebuild models.

The [v0.4.0 release notes](../CHANGELOG.md) describe the upgrade. The production schedule remains paused. Level 5 (pytest and GitHub Actions CI) and Level 6 (continuous delivery, operational alerts and a business dashboard) are planned.
