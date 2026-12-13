"""Refresh all nine Olist tables together from read-only CSV or ZIP files."""
import csv
import logging
import math
import sqlite3
from contextlib import closing, contextmanager
from io import TextIOWrapper
from time import perf_counter
from zipfile import BadZipFile, ZipFile

if __package__:
    from .database import DATABASE, connect_database, initialize_database
    from .sources import source_path, RAW, TABLES
    from .validate import BASELINE, validate
else:
    from database import DATABASE, connect_database, initialize_database
    from sources import source_path, RAW, TABLES
    from validate import BASELINE, validate

BATCH_SIZE = 5000
log = logging.getLogger(__name__)


@contextmanager
def open_csv(path, name):
    if path.suffix == ".zip":
        with ZipFile(path) as archive, archive.open(name) as stream:
            with TextIOWrapper(stream, encoding="utf-8-sig", newline="") as text:
                yield text
    else:
        with path.open(encoding="utf-8-sig", newline="") as text:
            yield text


def load_table(db, table, source):
    path, name, _ = source
    schema = db.execute(f"PRAGMA table_info({table})")
    columns = {r[1]: r[2] for r in schema if r[1] != "geolocation_id"}
    with open_csv(path, name) as text:
        reader = csv.reader(text, strict=True)
        header = next(reader, [])
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError(f"{name} has missing, extra or duplicate column names")

        # Only use column names that matched the database schema.
        marks = ", ".join("?" for _ in header)
        sql = f"INSERT INTO {table} ({', '.join(header)}) VALUES ({marks})"
        numeric = [(i, columns[c]) for i, c in enumerate(header) if columns[c] != "TEXT"]
        batch = []
        count = 0
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"{name} line {reader.line_num} has the wrong field count")
            for i, kind in numeric:
                if row[i]:
                    try:
                        value = int(row[i]) if kind == "INTEGER" else float(row[i])
                        if not math.isfinite(value):
                            raise ValueError
                    except (ValueError, OverflowError):
                        raise ValueError(
                            f"{name} line {reader.line_num} has invalid {header[i]}"
                        ) from None
                    row[i] = value
            batch.append([None if v == "" else v for v in row])
            count += 1
            if len(batch) == BATCH_SIZE:
                db.executemany(sql, batch)
                batch.clear()
        if not count:
            raise ValueError(f"{name} contains no records")
        db.executemany(sql, batch)
    return count


def refresh(raw=RAW, database=DATABASE, baseline_path=BASELINE):
    start = perf_counter()
    sources = {table: source_path(table, raw) for table in TABLES}
    initialize_database(database)
    counts = {}
    # The connection context commits on success and rolls back on any exception.
    with closing(connect_database(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        # Abort before touching existing rows if the connection lacks enforcement.
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("SQLite foreign key enforcement unavailable")
        for table in reversed(TABLES):
            db.execute(f"DELETE FROM {table}")
        for table in TABLES:
            log.info("Reading %s", sources[table][0].name)
            counts[table] = load_table(db, table, sources[table])
        for table, expected in counts.items():
            actual = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            log.info("%s source=%d database=%d", table, expected, actual)
            if actual != expected:
                raise ValueError(f"Row count mismatch for {table}")
        log.info("Validating refresh before commit")
        report = validate(db, raw, baseline_path)
        if report["failures"]:
            raise ValueError(", ".join(report["failures"]))
        for warning in report["warnings"]:
            log.warning(warning)
    log.info("Committed %d rows in %.2f seconds", sum(counts.values()), perf_counter() - start)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        refresh()
    except (OSError, ValueError, csv.Error, BadZipFile, sqlite3.Error,
            OverflowError, RuntimeError) as error:
        # Archive errors can contain unexpected filenames or raw byte values.
        detail = type(error).__name__ if isinstance(error, (BadZipFile, UnicodeError)) else error
        log.error("Refresh failed without committing data changes. %s", detail)
        raise SystemExit(1) from None
