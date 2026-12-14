# PostgreSQL performance

## Reproduce the measurement

Use the repository virtual environment and an idle, populated project database with current planner statistics. The default command is read-only and works with the existing indexes.

~~~powershell
.\venv\Scripts\python.exe analytics/benchmark_postgres.py
~~~

For a new deployment, load the data before the optional index step in the README. Start with the nine primary keys only. Do not drop indexes on a shared database to recreate the baseline.

~~~powershell
.\venv\Scripts\python.exe analytics/benchmark_postgres.py baseline
.\venv\Scripts\python.exe ingestion/postgres_indexes.py
.\venv\Scripts\python.exe analytics/benchmark_postgres.py after
.\venv\Scripts\python.exe analytics/benchmark_postgres.py refresh
~~~

The initializer takes the loader's advisory lock and verifies the definitions in one transaction. It succeeded twice. Schedule it between writes because a standard index build blocks writers. The optional refresh experiment requires the original inputs, extra disk space and permission to create tables in raw. It uses isolated copies and rolls back each trial.

Each command that measures performance replaces its own JSON file in `data/processed/performance/`. The after run requires baseline.json and checks SQL, selected settings, query names and result hashes. Keep the source snapshot fixed and avoid concurrent loads. See [the SQL](../analytics/postgres_queries.sql) and [metric definitions](data_quality.md#postgresql-analytics).

## Local measurements on PostgreSQL 18.6

Each query ran once to warm the cache and hash the ordered rows and column names, then five times with `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` in a read-only repeatable-read transaction. The reports store all five server execution times and the median plan. These times include profiling overhead and exclude planning, network and fetching results. All 12 SHA-256 comparisons matched. Changes with unchanged plans may simply reflect timing variation.

The server used 4 MiB work_mem, 128 MiB shared buffers, JIT enabled and up to two workers per gather. Median plans reported zero shared blocks read. Buffer hits count accesses, including repeated visits. Temporary files can still require I/O.

| Query | Before ms | After ms | Median plan observations |
|---|---:|---:|---|
| total_orders | 14.289 | 12.651 | Sequential scan of orders |
| recorded_payments | 20.758 | 20.642 | Sequential scan of payments |
| monthly_orders | 156.194 | 168.694 | Sequential scan, quicksort of 99,441 rows |
| order_status | 38.966 | 28.918 | Hash aggregate, quicksort of eight statuses |
| average_order_value | 182.371 | 121.970 | Primary key scan to covering index-only scan |
| top_categories | 489.477 | 482.643 | Hash joins, top-N heapsort |
| repeat_buyers | 404.041 | 409.285 | Hash join and spilling hash aggregate |
| delivery | 146.785 | 144.244 | Parallel sequential scan and Gather |
| monthly_growth | 249.830 | 74.714 | External sort replaced by ordered index-only scan before WindowAgg |
| monthly_payments | 1363.237 | 1112.680 | Covering index-only scan, hash join and external merge |
| category_ranking | 300.519 | 308.852 | Parallel aggregation, window functions and quicksort |
| seller_delivery | 1013.135 | 814.453 | Incremental sort replaced by index-only scan before Unique |

Monthly payments remained the slowest query. Its hash join used two batches and the external merge still wrote temporary data. The indexed plan wrote 1,039 temporary blocks overall. Seller delivery wrote 978. Repeat buyers grouped 96,096 customers and wrote 151. The monthly growth sort alone had required an external merge before indexing. The new plan eliminated the sort and reduced temporary writes from 367 blocks to zero.

## Index decisions

The [three B-tree indexes](../ingestion/postgres_indexes.sql) added 20,021,248 bytes (19.09 MiB) to 68,050,944 bytes of primary key indexes. The nine tables occupied 154,370,048 bytes excluding indexes. All nine had automatic analysis statistics. Estimated dead rows totaled one. See the baseline report for per-table sizes, scan counters, estimates and constraint definitions.

| Index | Bytes | Evidence |
|---|---:|---|
| orders_month_day_idx | 4,063,232 | Month and day expressions supply the grouping and distinct-day order. Including the purchase timestamp enabled an index-only scan with 493 buffer hits. |
| payments_order_value_idx | 6,160,384 | Including the amount allowed grouped payments without heap access. Buffer hits fell from 104,762 to 746 for average value and from 106,602 to 2,586 for monthly payments. |
| items_seller_order_idx | 9,797,632 | Ordered seller and order pairs feed Unique directly. Buffer hits fell from 4,826 to 3,019. |

These index-only scans had zero heap fetches. After a refresh, visibility map coverage and physical index size can change. Recheck after normal vacuum and analysis. A faster median here does not guarantee faster cold reads or other workloads.

A separate seven-index trial was rolled back before installing only the three above. A status index gave 44.315 ms for status distribution versus 38.966 ms initially. A purchase timestamp index still required sorting for monthly orders and took 188.367 ms. Neither the customer foreign key on orders nor the product foreign key on items used its candidate index in the median plans. Full hash joins were appropriate. The seller foreign key leads the retained pair index. Items and payments already have primary keys starting with order_id. The sixth foreign key, reviews.order_id, has no lookup in these queries.

Full scans make sense for totals and broad filters. Delivered orders account for 96,478 of 99,441 orders. A selective lookup would skip little work. The average value trial also varied (202.106 ms with all seven candidates), so the payment decision relies on both queries and buffer evidence.

## Refresh trade-off

The four runs took 80.427 s without secondary indexes, 84.801 s and 83.915 s with them, then 77.788 s without. Median refresh time went from 79.108 s to 84.358 s (+6.6%). Two samples per configuration give a rough estimate. The indexes maintained during COPY occupied 28,278,784 bytes each run in total, compared with 20,021,248 bytes when built on populated tables.

All four runs matched the same nine table fingerprints and 1,550,922 rows. The timer covers the real refresh function including truncation of empty logged copies, COPY, hash and relationship checks and savepoint release. It excludes table and index creation, outer rollback and durable commit. This measures the loader with validation, not isolated COPY throughput.
