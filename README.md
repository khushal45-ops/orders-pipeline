# Orders Analytics Data Pipeline

How much did Olist customers pay, how often did they return, and how reliably were orders delivered? This local batch pipeline answers those questions across **99,441 orders** and verifies every source record in two independent databases.

Python loads nine historical datasets into SQLite and PostgreSQL. The pipeline checks both copies against the source before dbt builds six reporting tables. Prefect coordinates the work on native Windows and records task durations and failures.

**1,550,922 rows per database** | **27 dbt models** | **284 dbt tests** | **124 Python tests**

## Architecture

```mermaid
flowchart TD
    subgraph manual["Manual raw ingestion only"]
        source["9 Olist CSV or ZIP files"] --> loaders["Python loaders"]
        loaders -->|Batch inserts| sqlite[(SQLite orders)]
        loaders -->|COPY| pg[(PostgreSQL raw)]
    end
    trigger["Daily schedule or manual trigger"] --> runner["Local Prefect runner"]
    runner -.-> history["Prefect UI and separate SQLite history"]
    subgraph normal["Normal Prefect execution - no raw writes"]
        A["1. Check source SHA-256 hashes"] --> B["2. Check PostgreSQL connection"]
        B --> C["3. Run dbt debug"]
        C --> D["4. Validate SQLite"]
        D --> E["5. Reconcile sources and both databases"]
        E --> F["6. Build and test 27 dbt models"]
        F --> G["7. Run SQL analytics and compare 8 shared metrics"]
    end
    runner --> A
    source -.-> A
    sqlite -.-> D
    pg -.-> E
    F -.-> models["14 views, 4 dimensions, 3 facts and 6 reporting tables"]
```

The separate manual loaders populate the snapshots. An explicit `--refresh` CLI run inserts SQLite ingestion after step 3 and PostgreSQL ingestion after step 4. The daily deployment has no refresh option.

- **The normal deployment reuses both snapshots.** A verified seven-step run took 335 seconds including deployment overhead. The optional daily schedule starts paused. Only read-only connection checks retry automatically.
- **1,550,922 rows per database** matched the [source snapshot](docs/dataset_baseline.json) across nine tables. Reconciliation checks typed row fingerprints, duplicate counts, exact cents, timestamps, keys and leading zeros.
- **Transactional refreshes** roll back all nine tables on validation failure. A PostgreSQL advisory lock rejects overlapping refreshes. Each database commits independently.
- **12 PostgreSQL queries** include monthly growth, payment trends, category ranking and seller delivery. All 48 rows across eight shared metrics matched SQLite. Payments are grouped per order before averaging to avoid double counting.

## Business results

| Business question | Result |
|---|---|
| How much did customers pay? | R$16,008,872.12 in recorded payments, before refund adjustments |
| What was the average per order with payments? | R$160.99 across 99,440 orders |
| When did orders peak? | November 2017 with 7,544 orders |
| Which category led delivered unit sales? | `bed_bath_table` with 10,953 units |
| How many buyers ordered at least twice? | 2,997 of 96,096 (3.12%) across all statuses |
| How reliable was delivery? | 89,936 of 96,470 measurable deliveries arrived on time (93.23%). Average delivery took 12.56 days. |

See [metric definitions and validation](docs/data_quality.md), [database design](docs/database_design.md) and [acceptance results](docs/PRD.md).

## Performance

Three secondary indexes reduced the median monthly growth query from **249.83 to 74.71 ms** by eliminating an external sort. Monthly payments fell from 1,363.24 to 1,112.68 ms. All 12 results were unchanged. Some queries kept sequential scans and showed no consistent gain.

Building indexes after loading added 19.09 MiB. Maintaining them during isolated refreshes added 6.6% to median loader time and used 26.97 MiB. These are local warm-cache query measurements with five timed runs per query and two refresh trials per configuration. See [plans and limitations](docs/performance.md).

## Run locally

Use Windows 11, PowerShell, Git and Python 3.13. The full pipeline also needs native PostgreSQL 18. Run commands from the repository root after cloning. Stop on a nonzero exit code.

**To evaluate without a dataset or credentials**, install the application environment below, then follow [Prefect setup](#prefect-on-windows) and [offline tests](#tests). For a complete setup, continue through SQLite, PostgreSQL and dbt in order. See the [changelog](CHANGELOG.md) for release notes.

```powershell
git clone https://github.com/khushal45-ops/orders-pipeline.git
cd orders-pipeline
python --version
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip check
New-Item -ItemType Directory -Force -Path data/raw,data/processed
.\venv\Scripts\python.exe -m unittest discover -s tests
```

Download the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle. Extract the combined archive and place the [nine named CSV files](docs/data_dictionary.md) directly in `data/raw/`. Each CSV can instead be supplied as a single-file ZIP, for example `olist_orders_dataset.csv.zip` containing only `olist_orders_dataset.csv`. Supply one format per table. Preserve file bytes and line endings.

### SQLite

Each ingestion script **replaces the contents of all nine tables** in its target database. Use only dedicated project databases. For existing snapshots, skip ingestion and run the read-only checks.

```powershell
.\venv\Scripts\python.exe ingestion/ingest.py
.\venv\Scripts\python.exe ingestion/validate.py
.\venv\Scripts\python.exe analytics/run_queries.py
```

### PostgreSQL setup

Use native PostgreSQL 18 on localhost (IPv4 port 5432). For an existing setup, keep your local .env matching [.env.example](.env.example) and skip provisioning and namespace creation. Keep this folder private.

On a new installation, run the first command in an interactive terminal. Enter the administrator password only at the hidden prompt. Run the second command only if **both** objects are absent and no local .env exists. Setup generates a project password in .env and creates the administrator-owned database and restricted login. Database creation is separate from role creation. Inspect partial setups before retrying.

```powershell
.\venv\Scripts\python.exe ingestion/setup_postgres.py --check-only
.\venv\Scripts\python.exe ingestion/setup_postgres.py
```

Create the raw schema once as the administrator.

```powershell
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -X -W -h localhost -p 5432 -U postgres -d orders_analytics -v ON_ERROR_STOP=1 -c "BEGIN; CREATE SCHEMA raw; GRANT USAGE, CREATE ON SCHEMA raw TO orders_app; COMMIT;"
```

### Load and compare

The loaders use the restricted project login. The schema and index initializers are repeatable. Benchmarking is optional. See the [performance guide](docs/performance.md) before installing indexes if you want a baseline.

```powershell
.\venv\Scripts\python.exe ingestion/postgres_connection.py
.\venv\Scripts\python.exe ingestion/postgres_schema.py
.\venv\Scripts\python.exe ingestion/postgres_ingest.py
.\venv\Scripts\python.exe ingestion/postgres_indexes.py
```

With both databases populated, run between refreshes. Reports stay local under `data/processed/`.

```powershell
.\venv\Scripts\python.exe ingestion/reconcile.py
.\venv\Scripts\python.exe analytics/run_postgres_queries.py
```

## dbt setup

The [dbt project](dbt_project/dbt_project.yml) builds 14 views, seven dimensional tables and six reporting tables in PostgreSQL. Use a separate environment because dbt-common requires python-dateutil below 3 and ingestion pins 4.0.0.

```powershell
.\venv\Scripts\python.exe -m venv .venv-dbt
.\.venv-dbt\Scripts\python.exe -m pip install -r dbt_project/requirements.txt
.\.venv-dbt\Scripts\python.exe -m pip check
```

After initializing the nine raw tables, run [the administrator script](dbt_project/setup_role.sql) once on a new installation. It creates `orders_dbt` with SELECT on those tables and USAGE and CREATE in administrator-owned `staging` and `marts`. It stops on existing objects. Review any existing grants before proceeding.

```powershell
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -X -W -h 127.0.0.1 -p 5432 -U postgres -d orders_analytics -f .\dbt_project\setup_role.sql
```

Enter the administrator password, then a distinct dbt password twice. After COMMIT, set `DBT_ENV_SECRET_ORDERS_PASSWORD` privately in the ignored root `.env`. Keep the ingestion password separate. The wrapper passes the dbt password from that file to the isolated dbt CLI. A process environment value takes precedence.

```powershell
.\venv\Scripts\python.exe dbt_project/check_connection.py
```

The [profile](dbt_project/profiles.yml) targets local PostgreSQL and defaults to staging. A successful `dbt debug` confirms login, not table grants. Newly created raw tables need explicit SELECT grants.

### Check sources and build all models

With the raw tables populated, run these commands from the repository root.

```powershell
.\venv\Scripts\python.exe dbt_project/check_connection.py parse
.\venv\Scripts\python.exe dbt_project/check_connection.py test
.\venv\Scripts\python.exe dbt_project/check_connection.py build
```

The optional source check runs independently. The full build repeats those checks and refreshes all 13 tables in `marts`. Run it after each ingestion. Views reflect source changes immediately. Avoid overlapping loads, builds and reporting because models are replaced individually.

| Layer | Output | Purpose |
|---|---|---|
| [Staging](dbt_project/models/staging/staging.yml) | 9 views | Standardize text and column names while preserving every observation |
| [Intermediate](dbt_project/models/intermediate/README.md) | 5 views | Aggregate items, payments and reviews separately to prevent double counting |
| [Dimensional](docs/dimensional_model.md) | 7 tables | Share customer, product, seller and date dimensions across three fact grains |
| [Reporting](docs/business_metrics.md) | 6 tables | Sales, buyer frequency, product, seller, delivery and payment KPIs |

Credit cards accounted for 78.34% of recorded payments. Only 18 monthly growth comparisons have consecutive full daily coverage. The [business metrics guide](docs/business_metrics.md) explains which denominators to use when combining periods.

### Local dbt documentation and lineage

After a successful build, generate the catalog and serve the ignored target directory on loopback. Run from the repository root.

```powershell
.\venv\Scripts\python.exe dbt_project/check_connection.py docs
.\venv\Scripts\python.exe -m http.server 8080 --bind 127.0.0.1 --directory dbt_project/target
```

Open [local dbt docs](http://127.0.0.1:8080/), select a model and open its lineage graph. Stop the server with Ctrl+C. Regenerate after model changes. The generated files include database metadata and compiled SQL. Keep them private.

## Prefect on Windows

Use a third environment for manual orchestration. Run these setup commands once from the repository root without a configured Prefect API or key. The smoke flow tests one arithmetic task without using project data.

```powershell
.\venv\Scripts\python.exe -m venv .venv-prefect
.\.venv-prefect\Scripts\python.exe -m pip install -r orchestration/requirements.txt
.\.venv-prefect\Scripts\python.exe -m pip check
.\.venv-prefect\Scripts\python.exe orchestration/smoke_flow.py
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --dry-run
.\.venv-prefect\Scripts\python.exe -m unittest discover -s tests -p runtime_prefect.py
```

### Run the pipeline

Complete PostgreSQL provisioning, schema setup and dbt permissions first. Keep the nine source files available for verification. Install the three PostgreSQL indexes once with the standalone index initializer. Existing indexes survive a refresh.

```powershell
# Preview the full plan without starting Prefect or accessing databases
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --dry-run --refresh

# Reuse loaded snapshots, validate, reconcile, rebuild dbt and run analytics
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py

# Alternatively, replace both raw snapshots once as part of the run
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --refresh
```

Choose one execution mode. **Normal and refresh runs replace derived dbt relations.** Use `--dry-run` for a preview or `--recover` for read-only checks of the orders databases.

The [manual flow](docs/PRD.md#level-4--native-windows-prefect) starts a temporary local server by default. Only one pipeline run can hold the project lock. Avoid standalone writes during a run.

### Persistent local dashboard

Start a server in one PowerShell window and leave it running between flows.

```powershell
.\.venv-prefect\Scripts\python.exe orchestration/server.py start
```

Open [Prefect on this PC](http://127.0.0.1:4200/) once [API health](http://127.0.0.1:4200/api/health) returns `true`. In a second PowerShell window at the repository root, run the monitored pipeline instead of the standalone command.

```powershell
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --server
```

Open **Runs**, select the latest `orders-pipeline` flow, and inspect its tasks and logs. The summary shows the outcome and elapsed time. If a task fails, check the exit code, diagnostic hint and skipped count. Child output is intentionally excluded. Check timestamps before using `quality_report.json`, `reconciliation_report.json` or `postgres_analytics.json` in `data/processed/`, or `dbt_project/target/run_results.json`. Skipped steps can leave old reports.

After flows finish, request shutdown from the second window. Wait for the server to exit before starting it again.

```powershell
.\.venv-prefect\Scripts\python.exe orchestration/server.py stop
```

Both modes use the same ignored `.prefect/prefect.db` history, separate from the orders database. The dashboard listens only on IPv4 loopback and has no login. Use a trusted PC and keep the project private. There is no Windows service or automatic startup. If the server is offline, `--server` fails without launching a replacement.

### Daily deployment

The optional `orders-daily/local` deployment runs the normal seven steps, including dbt and analytics. It never requests a raw refresh. **Each runner start registers the deployment paused.** The default time is 08:00 Asia/Kolkata. Use a different 24-hour time at startup to change it.

Start the [persistent server](#persistent-local-dashboard) first. From the repository root in another PowerShell window, start the runner and leave it open.

```powershell
.\.venv-prefect\Scripts\python.exe -m orchestration.deployment start --time 08:00
```

Use a separate window for these individual actions. Check status before enabling execution.

| Action | PowerShell command |
|---|---|
| Check schedule | `.\.venv-prefect\Scripts\python.exe -m orchestration.deployment status` |
| Request one run, even while paused | `.\.venv-prefect\Scripts\python.exe -m orchestration.deployment trigger` |
| Enable daily runs explicitly | `.\.venv-prefect\Scripts\python.exe -m orchestration.deployment resume` |
| Pause future runs | `.\.venv-prefect\Scripts\python.exe -m orchestration.deployment pause` |
| Stop the idle runner before stopping the server | `.\.venv-prefect\Scripts\python.exe -m orchestration.deployment stop` |

Keep Windows awake, PostgreSQL available, the project files accessible and both server and runner running. Nothing wakes the laptop or starts at boot. Pausing does not interrupt an active run. After a restart check status and explicitly resume when ready.

The deployment accepts at most one attempt per Kolkata date, including manual triggers and failures. The runner handles one flow at a time. A shared Windows lock blocks overlapping CLI runs. Local daily markers under `.prefect/` survive restarts. Keep them intact. Scheduled or manually queued runs more than 15 minutes late or from a previous date are cancelled before any pipeline command. If no run was created during downtime there is no backfill. Check the dashboard before triggering a missed run. After a failure use the standalone recovery procedure below. Standalone commands bypass the daily limit.

For a no-data scheduling check, first stop the daily runner. Append `--probe` to the start, resume, status and pause commands for the separate minute-interval test deployment. Confirm a completed run, pause the probe, stop the runner and restart the daily runner paused.

For a clean restart, wait for the current flow to finish. Stop the runner first and wait for its process to exit, then stop the server. Start the server, verify API health, start the runner and confirm `status` shows the intended time and `paused`. The server and runner are separate processes. An accessible dashboard alone does not mean the runner is available.

### Reliability and recovery

Only the Prefect health check and the read-only PostgreSQL login probe retry confirmed connectivity failures. They wait 2 seconds and then 4 seconds, with three attempts at most. Authentication errors, validation failures, unknown exits and subprocess timeouts stop the run. Loaders and dbt commands never retry automatically.

The three preflight commands have 120 seconds each. Other commands have 900 seconds each. Use `--timeout` to override the per-attempt limit with 1–86,400 seconds. On timeout Windows targets the launched process tree by PID. If cleanup is uncertain, check that no writer is active before continuing. A timeout cannot undo a completed commit.

```powershell
# Inspect raw snapshots without ingestion, dbt builds or analytics
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --recover

# Same checks with dashboard logging and a five-minute limit per command
.\.venv-prefect\Scripts\python.exe orchestration/pipeline.py --server --recover --timeout 300
```

1. After an interrupted run, correct the reported connectivity or configuration problem. Run `--recover` to check inputs, PostgreSQL connectivity, SQLite validation and cross-database reconciliation. It writes local reports and Prefect history. It cannot be combined with `--refresh`.
2. If a check fails, stop at the first failed step. Inspect current report timestamps. Confirm the source baseline and identify the affected database before intentionally running only its loader from the setup instructions. Repeat recovery. Never infer rollback from a process exit code.
3. If recovery passes, the raw snapshots agree. For a partial dbt build, fix the model problem and run the normal pipeline without `--refresh` before using reports. For an analytics-only failure after a successful build, rerun `analytics/run_postgres_queries.py` with the ingestion interpreter.

If Prefect reports pending events at shutdown, inspect both the parent deployment and its child flow in **Runs**. Compare task states with report timestamps and the latest dbt build results. A stopped worker can leave stale task history. Do not delete daily markers or replay writes to repair the display. Verify there is no active writer before recovery. A completed dbt build verifies the current local snapshot, not the recency of the historical Olist export.

## Tests

The application suite includes **82 offline tests** and **32 live checks**. Ten additional tests run in the Windows Prefect environment with synthetic inputs. Live checks require the schema and indexes. They inspect metadata, query synthetic fixtures and roll back writes to isolated tables.

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests
$env:RUN_POSTGRES_TESTS = '1'
.\venv\Scripts\python.exe -m unittest discover -s tests
Remove-Item Env:RUN_POSTGRES_TESTS
.\.venv-prefect\Scripts\python.exe -m unittest discover -s tests -p runtime_prefect.py
```

## Limitations

- Four expected warnings cover 153,259 missing cells and 261,831 repeated location observations. Different exports require baseline review.
- Each CSV is limited to 128 MiB uncompressed. Fingerprint checks use memory proportional to the largest table.
- PostgreSQL refreshes hold exclusive locks. SQLite permits one writer. There is no distributed transaction or automatic recovery across databases.

## Roadmap

| Level | Scope | Status |
|---|---|---|
| 1 | Python and SQLite ingestion, validation and SQL analytics | [Verified](docs/PRD.md) |
| 2 | Native PostgreSQL and Psycopg 3 | [Verified](docs/PRD.md#step-8-release-verification) |
| 3 | dbt transformations | [Verified locally](docs/PRD.md#step-7-release-verification) |
| 4 | Native Windows orchestration with Prefect | [Verified in v0.4.0](CHANGELOG.md) |
| 5 | pytest and GitHub Actions CI | Planned |
| 6 | Continuous delivery, operational alerts and a business dashboard | Planned |
