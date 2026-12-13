# Olist orders analytics pipeline

A local batch pipeline that loads nine Brazilian e-commerce datasets into SQLite and checks every record before publishing a new database snapshot. It answers questions about payments, repeat purchases and delivery performance across **99,441 orders**.

**Stack** | Python 3.13, SQLite, SQL and unittest. Optional data exploration uses pandas.

## Engineering design

```mermaid
flowchart LR
    A[CSV or ZIP files] --> B[Load SQLite transaction]
    B --> C[Validate rows and keys]
    D[SHA-256 baseline] --> C
    C -->|Failure| E[Roll back]
    C -->|Pass or known warnings| F[Commit orders.db]
    F --> G[8 analytical queries]
    F --> H[Read-only quality report]
```

- **Safe refresh.** Load parents before dependent records in batches of 5,000. A failed check rolls back changes to all nine tables.
- **Source fidelity.** Compare uncompressed file hashes and counts of typed row fingerprints. Preserve leading zeros, missing fields and repeated geographic observations.
- **Accurate aggregation.** Sum split payments per order before averaging. Count delivered items separately so multiple payments cannot inflate unit sales.

## Verified results

Two full refreshes on Windows with Python 3.13.14 and SQLite 3.50.4 took **94.35 s** and **91.85 s** including validation. Both produced **1,550,922 rows** and identical post-commit fingerprints across all nine tables. Standalone validation took 49.37 s and eight queries took 6.83 s on the same machine. All **20 automated tests** passed. These are local observations for the [reference snapshot](docs/dataset_baseline.json).

| Business question | Result |
|---|---|
| How much did customers pay? | R$16,008,872.12 in recorded payments, before refund adjustments |
| What was the average per order with payments? | R$160.99 across 99,440 orders |
| When did orders peak? | November 2017 with 7,544 orders |
| Which category led delivered unit sales? | `bed_bath_table` with 10,953 units |
| How many buyers ordered at least twice? | 2,997 of 96,096 (3.12%) across all statuses |
| How reliable was delivery? | 89,936 of 96,470 measurable deliveries arrived on time (93.23%). Average delivery took 12.56 days. |

## Run locally

From PowerShell, use Python 3.13 and run the following commands.

```powershell
git clone https://github.com/khushal45-ops/orders-pipeline.git
cd orders-pipeline
python --version
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip check
.\venv\Scripts\python.exe -m unittest discover -s tests -v
New-Item -ItemType Directory -Force -Path data/raw,data/processed
```

Tests use synthetic data. To run the full pipeline, download the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle. Extract the combined archive and place the [nine named CSV files](docs/data_dictionary.md) directly in `data/raw/`. Each CSV can instead be supplied as a single-file ZIP, for example `olist_orders_dataset.csv.zip` containing only `olist_orders_dataset.csv`. Supply one format per table. Preserve file bytes and line endings.

```powershell
.\venv\Scripts\python.exe ingestion/ingest.py
.\venv\Scripts\python.exe ingestion/validate.py
.\venv\Scripts\python.exe analytics/run_queries.py
```

Check `$LASTEXITCODE` after each command. Stop on a nonzero result. A failed refresh may leave an older valid snapshot in place. Outputs under `data/processed/` are `orders.db`, `quality_report.json` and `analytics_results.json` in [query order](analytics/queries.sql).

Optional profiling with `.\venv\Scripts\python.exe ingestion/explore_data.py` regenerates the data dictionary without changing the baseline.

## Scope and limitations

- Four expected warnings cover 153,259 missing cells and 261,831 duplicate geographic observations. See [quality checks](docs/data_quality.md) and [schema decisions](docs/database_design.md).
- The baseline detects changes to the reviewed snapshot. A different CSV export needs review even if its row count matches.
- SQLite allows one writer at a time. Validation uses memory proportional to the largest table. The uncompressed limit is 128 MiB per file. Payment queries round to cents before summing SQLite REAL values.

## Roadmap

| Level | Scope | Status |
|---|---|---|
| 1 | Python and SQLite ingestion, validation and SQL analytics | [Verified](docs/PRD.md) |
| 2 | PostgreSQL and Docker | Planned |
| 3 | dbt transformations | Planned |
| 4 | Airflow orchestration | Planned |
| 5 | pytest and GitHub Actions CI | Planned |
| 6 | CD, monitoring and dashboard | Planned |
