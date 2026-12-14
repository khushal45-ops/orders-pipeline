"""Run read-only PostgreSQL analytics and compare the eight SQLite results."""
import json
import re
import sqlite3
import sys
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from time import perf_counter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analytics.run_queries import run_queries as sqlite_queries
from ingestion.database import DATABASE
from ingestion.postgres_connection import connect_postgres, safe_error

SQL = Path(__file__).with_name("postgres_queries.sql")
REPORT = DATABASE.with_name("postgres_analytics.json")
CORE = ("total_orders", "recorded_payments", "monthly_orders", "order_status",
        "average_order_value", "top_categories", "repeat_buyers", "delivery")


def run_queries(db, script=None):
    """Execute named statements in the caller's transaction."""
    if script is None:
        script = SQL.read_text(encoding="utf-8")
    parts = re.split(r"^-- name: (\w+)$", script, flags=re.MULTILINE)
    results = {}
    for name, statement in zip(parts[1::2], parts[2::2], strict=True):
        if name in results:
            raise ValueError("Duplicate query name")
        cursor = db.execute(statement)
        columns = [col.name for col in cursor.description]
        results[name] = [dict(zip(columns, row)) for row in cursor]
    if len(results) != 12 or not set(CORE).issubset(results):
        raise ValueError("Unexpected analytical query list")
    return results


def compare(reference, results):
    # SQLite returns floats for rounded measures. Compare their decimal values exactly.
    normalized = json.loads(json.dumps(reference), parse_float=Decimal)
    return {name: "PASS" if rows == results[name] else "FAIL"
            for name, rows in zip(CORE, normalized, strict=True)}


def main():
    start = perf_counter()
    with connect_postgres() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        results = run_queries(db)
    pg_seconds = perf_counter() - start
    start = perf_counter()
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        reference = sqlite_queries(db)
    sqlite_seconds = perf_counter() - start
    checks = compare(reference, results)
    report = dict(postgres_seconds=round(pg_seconds, 3), sqlite_seconds=round(sqlite_seconds, 3),
                  comparison=checks, postgres=results, sqlite=dict(zip(CORE, reference)))
    REPORT.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    for name, rows in results.items():
        print(name, len(rows), "rows", checks.get(name, "PostgreSQL only"))
    print(f"PostgreSQL {pg_seconds:.3f}s | SQLite {sqlite_seconds:.3f}s | {REPORT}")
    return int("FAIL" in checks.values())


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit("Analytics failed. " + safe_error(error)) from None
