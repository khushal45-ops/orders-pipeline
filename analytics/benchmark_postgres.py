"""Measure server execution time and save median plans locally. No DDL by default."""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analytics.run_postgres_queries import SQL
from ingestion.postgres_connection import connect_postgres, safe_error
from ingestion.database import DATABASE

OUTPUT = DATABASE.parent / "performance"
EXPLAIN = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "


def queries():
    parts = re.split(r"^-- name: (\w+)$", SQL.read_text(encoding="utf-8"), flags=re.MULTILINE)
    statements = dict(zip(parts[1::2], parts[2::2], strict=True))
    if len(statements) != 12:
        raise ValueError("Expected twelve distinct queries")
    return statements


def inventory(db):
    from psycopg.rows import dict_row
    with db.cursor(row_factory=dict_row) as cur:
        return {
            "tables": cur.execute("""
                SELECT s.relname, n_live_tup, n_dead_tup, seq_scan, idx_scan,
                       last_analyze, last_autoanalyze, relpages, relallvisible,
                       pg_table_size(relid) AS table_bytes, pg_indexes_size(relid) AS index_bytes
                FROM pg_stat_user_tables s JOIN pg_class c ON s.relid=c.oid
                WHERE schemaname='raw' ORDER BY s.relname
            """).fetchall(),
            "indexes": cur.execute("""
                SELECT indexname, indexdef, pg_relation_size(indexrelid) AS bytes
                FROM pg_indexes i JOIN pg_stat_user_indexes s
                  ON s.schemaname=i.schemaname AND s.indexrelname=i.indexname
                WHERE i.schemaname='raw' ORDER BY indexname
            """).fetchall(),
            "foreign_keys": cur.execute("""
                SELECT conrelid::regclass::text AS child, pg_get_constraintdef(oid) AS definition
                FROM pg_constraint WHERE connamespace='raw'::regnamespace AND contype='f'
            """).fetchall(),
            "settings": cur.execute("""
                SELECT name, setting, unit FROM pg_settings WHERE name IN
                ('server_version','shared_buffers','work_mem','random_page_cost',
                 'jit','max_parallel_workers_per_gather','block_size') ORDER BY name
            """).fetchall(),
        }


def result_hash(rows):
    payload = json.dumps(rows, default=str, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def summarize(plans):
    times = [p["Execution Time"] for p in plans]
    middle = median(times)
    representative = min(plans, key=lambda p: abs(p["Execution Time"] - middle))
    return {"times_ms": times, "median_ms": middle, "plan": representative}


def measure(db, *, baseline=False):
    report = {"utc": datetime.now(timezone.utc).isoformat(), "inventory": inventory(db),
              "sql_sha256": hashlib.sha256(SQL.read_bytes()).hexdigest(), "queries": {}}
    if baseline:
        names = [index["indexname"] for index in report["inventory"]["indexes"]]
        if len(names) != 9 or not all(name.endswith("_pkey") for name in names):
            raise RuntimeError("Baseline requires only the nine project primary keys. Use current instead.")
    for name, statement in queries().items():
        # One untimed warm-up also provides ordered results for the parity check.
        cursor = db.execute(statement)
        signature = result_hash([[c.name for c in cursor.description], cursor.fetchall()])
        plans = [db.execute(EXPLAIN + statement).fetchone()[0][0] for _ in range(5)]
        item = summarize(plans)
        item["result_sha256"] = signature
        report["queries"][name] = item
        print(name, item["median_ms"], "ms", flush=True)
    return report


def compare(before, after):
    if (before["sql_sha256"] != after["sql_sha256"] or
            before["inventory"]["settings"] != after["inventory"]["settings"] or
            before["queries"].keys() != after["queries"].keys()):
        raise ValueError("Benchmark inputs differ")
    results = {}
    for name, old in before["queries"].items():
        new = after["queries"][name]
        results[name] = {
            "before_ms": old["median_ms"], "after_ms": new["median_ms"],
            "results_match": old["result_sha256"] == new["result_sha256"],
        }
    return results


def save(label, report):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / (label + ".json")
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(path)


def refresh_trial():
    """Time the real loader on isolated logged tables. Always roll back the outer transaction."""
    from time import perf_counter
    from uuid import uuid4
    from ingestion.postgres_schema import SCHEMA
    from ingestion.postgres_indexes import definitions
    from ingestion.postgres_ingest import refresh, TABLES

    results = []
    reference = None
    for indexed in (False, True, True, False):
        prefix = "bench_" + uuid4().hex[:12] + "_"
        targets = {name: prefix + name for name in TABLES}
        with connect_postgres() as db, db.transaction(force_rollback=True):
            db.execute(SCHEMA.read_text(encoding="utf-8").replace("raw.", "raw." + prefix))
            if indexed:
                for ddl in definitions():
                    db.execute(ddl.replace("raw.", "raw." + prefix).replace(
                        "IF NOT EXISTS ", "IF NOT EXISTS " + prefix))
            start = perf_counter()
            rows = refresh(db, targets=targets)
            seconds = round(perf_counter() - start, 3)
            if reference is not None and rows != reference:
                raise ValueError("Refresh contents differ")
            reference = rows
            size = db.execute("""
                SELECT sum(pg_relation_size(indexrelid))::bigint FROM pg_stat_user_indexes
                WHERE schemaname='raw' AND starts_with(indexrelname, %s)
                  AND right(indexrelname, 5) <> '_pkey'
            """, (prefix,)).fetchone()[0] or 0
            results.append(dict(indexed=indexed, seconds=seconds, secondary_bytes=size,
                                rows=sum(n for n, digest in rows.values())))
        print(results[-1], flush=True)
    save("refresh", results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", choices=["baseline", "after", "current", "refresh"], nargs="?", default="current")
    label = parser.parse_args().label
    if label == "refresh":
        return refresh_trial()
    with connect_postgres() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        report = measure(db, baseline=label == "baseline")
    if label == "after":
        before = json.loads((OUTPUT / "baseline.json").read_text(encoding="utf-8"))
        report["comparison"] = compare(before, report)
    save(label, report)
    return int(any(not item["results_match"] for item in report.get("comparison", {}).values()))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit("Benchmark failed. " + safe_error(error)) from None
