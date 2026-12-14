"""Transactional COPY refresh of the nine raw PostgreSQL tables."""
import csv
import hashlib
import json
import logging
import math
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, TextIOWrapper
from time import perf_counter

import psycopg
from psycopg import sql

if __package__:
    from .postgres_connection import connect_postgres, safe_error
    from .sources import RAW, TABLES
    from .validate import BASELINE, csv_bytes, fingerprint
else:
    from postgres_connection import connect_postgres, safe_error
    from sources import RAW, TABLES
    from validate import BASELINE, csv_bytes, fingerprint

log = logging.getLogger(__name__)
TARGETS = {table: table for table in TABLES}
LINKS = [
    ("orders", "customers", "customer_id"),
    ("order_items", "products", "product_id"),
    ("order_items", "sellers", "seller_id"),
    ("order_items", "orders", "order_id"),
    ("order_payments", "orders", "order_id"),
    ("order_reviews", "orders", "order_id"),
]


class RefreshError(Exception):
    """Messages contain only trusted metadata, never source values."""


def money(value):
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError
    amount = Decimal(value)
    cents = amount.quantize(Decimal("0.01"))
    if amount != cents or abs(cents) >= 10**12:
        raise ValueError
    return cents if cents else Decimal("0.00")


def timestamp(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?", value):
        raise ValueError
    return datetime.fromisoformat(value)


def measurement(value):
    number = float(value)
    if not math.isfinite(number) or (number == 0 and Decimal(value) != 0):
        raise ValueError
    return number or 0.0


def integer(value):
    if not re.fullmatch(r"[+-]?[0-9]+", value):
        raise ValueError
    return int(value)


CONVERTERS = {"text": str, "integer": integer, "numeric(14,2)": money,
              "timestamp without time zone": timestamp, "double precision": measurement}


def columns(db, target):
    fields = db.execute("""
        SELECT attname, format_type(atttypid, atttypmod)
        FROM pg_attribute WHERE attrelid = %s::regclass
          AND attnum > 0 AND NOT attisdropped AND attidentity = ''
        ORDER BY attnum
    """, ("raw." + target,)).fetchall()
    return dict(fields)


def source_rows(data, table, fields):
    with TextIOWrapper(BytesIO(data), encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if len(header) != len(fields) or set(header) != set(fields):
            raise RefreshError(f"{table}: unexpected CSV header")
        plan = [(header.index(name), name, CONVERTERS[kind]) for name, kind in fields.items()]
        for record in reader:
            if len(record) != len(header):
                raise RefreshError(f"{table}: invalid field count at line {reader.line_num}")
            row = []
            for index, name, convert in plan:
                value = record[index]
                try:
                    row.append(convert(value) if value else None)
                except (ValueError, InvalidOperation, OverflowError):
                    raise RefreshError(f"{table}.{name}: invalid value at line {reader.line_num}") from None
            yield tuple(row)


def summary(hashes):
    # Sorting fixed-width hashes ignores physical order but retains multiplicity.
    hashes.sort()
    digest = hashlib.sha256()
    for item in hashes:
        digest.update(item)
    return len(hashes), digest.hexdigest()


def copy_table(db, table, target, raw, expected):
    data = csv_bytes(table, raw)
    if hashlib.sha256(data).hexdigest() != expected["sha256"]:
        raise RefreshError(f"{table}: source SHA-256 mismatch")
    fields = columns(db, target)
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier("raw", target), sql.SQL(", ").join(map(sql.Identifier, fields)))
    hashes = []
    with db.cursor() as cursor, cursor.copy(statement) as copy:
        for row in source_rows(data, table, fields):
            copy.write_row(row)
            hashes.append(fingerprint(row))
    if not hashes or len(hashes) != expected["rows"]:
        raise RefreshError(f"{table}: baseline count mismatch")
    return summary(hashes)


def snapshot(db, targets=TARGETS):
    results = {}
    for table, target in targets.items():
        fields = columns(db, target)
        query = sql.SQL("SELECT {} FROM {}").format(
            sql.SQL(", ").join(map(sql.Identifier, fields)), sql.Identifier("raw", target))
        with db.cursor(name="verify_olist") as cursor:
            cursor.itersize = 10000
            cursor.execute(query)
            results[table] = summary([fingerprint(row) for row in cursor])
    return results


def check_links(db, targets):
    for child, parent, column in LINKS:
        query = sql.SQL("""
            SELECT 1 FROM {} c LEFT JOIN {} p USING ({})
            WHERE p.{} IS NULL LIMIT 1
        """).format(sql.Identifier("raw", targets[child]), sql.Identifier("raw", targets[parent]),
                    sql.Identifier(column), sql.Identifier(column))
        if db.execute(query).fetchone():
            raise RefreshError(f"{child}.{column}: missing parent")


def refresh(db, raw=RAW, baseline_path=BASELINE, targets=TARGETS):
    """One transaction, or a savepoint inside an existing test transaction."""
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    if set(baseline) != set(TABLES) or set(targets) != set(TABLES):
        raise RefreshError("Expected all nine tables")
    with db.transaction():
        if db.execute("SELECT current_database(), current_user").fetchone() != ("orders_analytics", "orders_app"):
            raise RefreshError("Unexpected database or role")
        db.execute("SET LOCAL lock_timeout = '5s'")
        db.execute("SET LOCAL search_path = pg_catalog")
        lock = "olist.refresh." + targets["orders"]
        if not db.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (lock,)).fetchone()[0]:
            raise RefreshError("Another refresh is running")
        names = sql.SQL(", ").join(sql.Identifier("raw", targets[t]) for t in TABLES)
        db.execute(sql.SQL("TRUNCATE TABLE {} RESTART IDENTITY").format(names))
        expected = {}
        for table in TABLES:
            start = perf_counter()
            log.info("Loading %s", table)
            expected[table] = copy_table(db, table, targets[table], raw, baseline[table])
            log.info("%s: %d rows in %.2fs", table, expected[table][0], perf_counter() - start)
        db.execute("SET CONSTRAINTS ALL IMMEDIATE")
        check_links(db, targets)
        actual = snapshot(db, targets)
        for table in TABLES:
            if expected[table] != actual[table]:
                raise RefreshError(f"{table}: row count or content mismatch")
    return actual


def main():
    start = perf_counter()
    try:
        with connect_postgres() as db:
            results = refresh(db)
    except Exception as error:
        # COPY exceptions can include the original record. Never log raw exceptions.
        detail = str(error) if isinstance(error, RefreshError) else safe_error(error)
        log.error("PostgreSQL refresh failed: %s", detail)
        return 1
    log.info("Committed %d rows in %.2fs", sum(n for n, _ in results.values()), perf_counter() - start)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
