"""Validate a consistent SQLite snapshot against the original Olist CSV files."""
import csv
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO, TextIOWrapper
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

if __package__:
    from .database import DATABASE, SCHEMA
    from .sources import TABLES, RAW, source_path
else:
    from database import DATABASE, SCHEMA
    from sources import TABLES, RAW, source_path

BASELINE = RAW.parents[1] / "docs/dataset_baseline.json"
REPORT = DATABASE.with_name("quality_report.json")


def csv_bytes(table, raw):
    path, name, _ = source_path(table, raw)
    if path.suffix == ".zip":
        with ZipFile(path) as archive:
            return archive.read(name)
    return path.read_bytes()


def metadata(db, table):
    return (db.execute(f"PRAGMA table_info({table})").fetchall(),
            db.execute(f"PRAGMA foreign_key_list({table})").fetchall())


def fingerprint(row):
    # Include types and field boundaries. Keep only small digests in memory.
    return hashlib.sha256(repr(row).encode("utf-8")).digest()


def compare(db, table, raw, baseline, fields):
    columns = {r[1]: r[2] for r in fields if r[1] != "geolocation_id"}
    keys = [r[1] for r in fields if r[5]]
    data = csv_bytes(table, raw)
    digest = hashlib.sha256(data).hexdigest()
    rows = Counter()
    ids = Counter()
    with TextIOWrapper(BytesIO(data), encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError("Unexpected CSV header")
        numeric = {i: int if columns[c] == "INTEGER" else float
                   for i, c in enumerate(header) if columns[c] != "TEXT"}
        positions = [i for i, c in enumerate(header) if c.endswith(("_id", "_zip_code_prefix"))]
        for record in reader:
            if len(record) != len(header):
                raise ValueError("Incorrect CSV field count")
            for i, convert in numeric.items():
                if record[i]:
                    record[i] = convert(record[i])
                    if record[i] == 0:
                        record[i] = convert(0)  # SQLite stores negative zero as zero.
            row = tuple(None if v == "" else v for v in record)
            rows[fingerprint(row)] += 1
            if positions:
                ids[tuple(row[i] for i in positions)] += 1

    source_count = rows.total()
    del data
    missing = Counter()
    duplicates = 0
    actual = 0
    # Count repeated destination rows separately, including on mismatched data.
    seen = set()
    for row in db.execute(f"SELECT {', '.join(header)} FROM {table}"):
        actual += 1
        key = fingerprint(row)
        rows[key] -= 1
        duplicates += key in seen
        seen.add(key)
        if positions:
            ids[tuple(row[i] for i in positions)] -= 1
        for i, value in enumerate(row):
            if value is None:
                missing[header[i]] += 1

    group = ", ".join(keys)
    nulls = " OR ".join(f"{k} IS NULL" for k in keys)
    invalid_key = db.execute(
        f"SELECT 1 FROM {table} GROUP BY {group} HAVING COUNT(*) > 1 OR {nulls} LIMIT 1"
    ).fetchone()
    checks = {
        "baseline_rows": source_count == baseline["rows"] > 0,
        "source_sha256": digest == baseline["sha256"],
        "row_count": actual == source_count,
        "primary_key": invalid_key is None,
        "content": not any(rows.values()),
        "identifiers_and_prefixes": not any(ids.values()),
    }
    return dict(expected_rows=baseline["rows"], source_rows=source_count,
                database_rows=actual, sha256=digest, missing=missing, duplicates=duplicates,
                checks={k: "PASS" if ok else "FAIL" for k, ok in checks.items()})


def validate(db, raw=RAW, baseline_path=BASELINE):
    report = {"timestamp": datetime.now(timezone.utc).isoformat(), "tables": {},
              "failures": [], "warnings": [], "checks": {}}
    failures = report["failures"]
    warnings = report["warnings"]

    def check(name, passed):
        report["checks"][name] = "PASS" if passed else "FAIL"
        if not passed:
            failures.append(name)

    stage = "baseline"
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        check("baseline_tables", set(baseline) == set(TABLES))
        stage = "database"
        names = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'")
        check("tables", {r[0] for r in names} == set(TABLES))
        check("integrity", db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        check("foreign_keys", db.execute("PRAGMA foreign_key_check").fetchone() is None)
        with closing(sqlite3.connect(":memory:")) as reference:
            reference.executescript(SCHEMA.read_text(encoding="utf-8"))
            for table in TABLES:
                stage = table
                expected = metadata(reference, table)
                matches = metadata(db, table) == expected
                check(table + ".schema", matches)
                if not matches:
                    continue
                result = compare(db, table, raw, baseline[table], expected[0])
                report["tables"][table] = result
                for name, status in result["checks"].items():
                    if status == "FAIL":
                        failures.append(f"{table}.{name}")
                for name in ("missing", "duplicates"):
                    status = "WARNING" if result[name] else "PASS"
                    result["checks"][name] = status
                    if status == "WARNING":
                        warnings.append(f"{table}.{name}")
    except Exception as error:
        # Do not expose CSV values in logs or JSON.
        failures.append(f"{stage}: {type(error).__name__}")
    report["status"] = "FAIL" if failures else "WARNING" if warnings else "PASS"
    return report


def main(database=DATABASE, raw=RAW, baseline_path=BASELINE, output=REPORT):
    start = perf_counter()
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            report = validate(db, raw, baseline_path)
    except sqlite3.Error as error:
        report = dict(status="FAIL", failures=[type(error).__name__], warnings=[], tables={})
    report["seconds"] = round(perf_counter() - start, 2)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Table                   Expected    Source    SQLite   Missing  Duplicates")
    for name, t in report["tables"].items():
        print(f"{name:23} {t['expected_rows']:9} {t['source_rows']:9} {t['database_rows']:9}"
              f" {sum(t['missing'].values()):9} {t['duplicates']:10}")
    for key in ("warnings", "failures"):
        if report[key]:
            print(key.upper(), ", ".join(report[key]))
    print(report["status"], report["seconds"], "seconds", output)
    return int(report["status"] == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
