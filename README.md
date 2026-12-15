# Orders Analytics Data Pipeline

How much did Olist customers pay, how often did they return, and how reliably were orders delivered? This local batch pipeline answers those questions across **99,441 orders** and verifies every source record in two independent databases.

**Verified on Windows** with Python 3.13.14, pandas, SQLite, PostgreSQL 18.6, Psycopg 3, dbt Core and unittest.

**1,550,922 rows per database** | **27 dbt models** | **284 dbt tests** | **87 Python tests**

## Architecture

```mermaid
flowchart TD
    files[9 Olist CSV or ZIP files] --> py[Python loaders and SHA-256 checks]
    py -->|Batch inserts| sqlite[(SQLite)]
    py -->|COPY| raw[(PostgreSQL raw)]
    sqlite --> verify[Read-only reconciliation]
    raw --> verify
    raw --> stage[9 staging views]
    stage --> intermediate[5 intermediate views]
    stage --> star[4 dimensions and 3 facts]
    intermediate --> star
    star --> reports[6 business reports]
    raw --> analytics[12 reference SQL queries]
    analytics --> compare[Metric comparison]
    reports --> compare
    star --> compare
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

## Tests

**55 offline tests** passed without requiring credentials or source files. Enabling the **32 live checks** brought the total to **87 passing tests**. Live checks require the schema and indexes. They inspect metadata, query synthetic fixtures and roll back writes to isolated tables.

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
| 3 | dbt transformations | [Verified locally](docs/PRD.md#step-7-release-verification) |
| 4 | Docker, WSL2 and Airflow orchestration | Planned |
| 5 | pytest and GitHub Actions CI | Planned |
| 6 | CD, monitoring and dashboard | Planned |
