# Orders Analytics Data Pipeline

How much did Olist customers pay, how often did they return, and how reliably were orders delivered? This local batch pipeline answers those questions across **99,441 orders** and verifies every source record in two independent databases.

**Verified on Windows** with Python 3.13.14, pandas, SQLite, PostgreSQL 18.6, Psycopg 3 and unittest.

## Architecture

```mermaid
flowchart LR
    A[9 Olist CSV or ZIP files] --> B[SQLite batch inserts]
    A --> C[PostgreSQL COPY]
    D[SHA-256 baseline] --> B
    D --> C
    B -->|Validate then commit| E[(SQLite)]
    C -->|Validate then commit| F[(PostgreSQL raw)]
    E --> G[Read-only reconciliation]
    F --> G
    A --> G
    E --> H[8 shared SQL metrics]
    F --> H
    F --> I[4 advanced analyses]
```

- **1,550,922 rows per database** matched the [source snapshot](docs/dataset_baseline.json) across nine tables. Reconciliation checks typed row fingerprints, duplicate counts, exact cents, timestamps, keys and leading zeros.
- **Transactional refreshes** roll back all nine tables on validation failure. A PostgreSQL advisory lock rejects overlapping refreshes. Each database commits independently.
- **12 PostgreSQL queries** include monthly growth, payment trends, category ranking and seller delivery. All 48 rows across eight shared metrics matched SQLite. Payments are grouped per order before averaging to avoid double counting.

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

Use PowerShell with Python 3.13. Run commands from the repository root after cloning. Stop on a nonzero exit code.

```powershell
git clone https://github.com/khushal45-ops/orders-pipeline.git
cd orders-pipeline
python --version
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip check
New-Item -ItemType Directory -Force -Path data/raw,data/processed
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

Use the project login for all remaining commands. The schema and index initializers are repeatable. Run the optional benchmark baseline before installing indexes on a fresh database as described in the performance guide.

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
.\venv\Scripts\python.exe analytics/benchmark_postgres.py
```

## Tests

**55 offline tests** passed without requiring credentials or source files. Enabling the **16 live checks** brought the total to **71 passing tests**. Live checks require the schema and indexes. They inspect metadata, query synthetic fixtures and roll back writes to isolated tables.

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests
$env:RUN_POSTGRES_TESTS = '1'
.\venv\Scripts\python.exe -m unittest discover -s tests
Remove-Item Env:RUN_POSTGRES_TESTS
```

## Limitations

- Four expected warnings cover 153,259 missing cells and 261,831 repeated location observations. Different exports require baseline review.
- Each CSV is limited to 128 MiB uncompressed. Fingerprint checks use memory proportional to the largest table.
- PostgreSQL refreshes hold exclusive locks. SQLite permits one writer. There is no distributed transaction, scheduling or automatic recovery across databases.

## Roadmap

| Level | Scope | Status |
|---|---|---|
| 1 | Python and SQLite ingestion, validation and SQL analytics | [Verified](docs/PRD.md) |
| 2 | Native PostgreSQL and Psycopg 3 | [Verified](docs/PRD.md#step-8-release-verification) |
| 3 | dbt transformations | Planned |
| 4 | Docker, WSL2 and Airflow orchestration | Planned |
| 5 | pytest and GitHub Actions CI | Planned |
| 6 | CD, monitoring and dashboard | Planned |
