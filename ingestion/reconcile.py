"""Compare a pinned Olist snapshot with SQLite and PostgreSQL without writes."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from time import perf_counter

if __package__:
    from . import postgres_ingest as pg
    from .database import DATABASE
    from .explore_data import KEYS
else:
    import postgres_ingest as pg
    from database import DATABASE
    from explore_data import KEYS

REPORT = DATABASE.with_name("reconciliation_report.json")
MONEY = "numeric(14,2)"
TIME = "timestamp without time zone"


def normalize(value, kind):
    if value is None:
        return None
    if kind == MONEY:
        return int(pg.money(str(value)) * 100)
    if kind == TIME:
        stamp = pg.timestamp(value) if isinstance(value, str) else value
        if stamp.tzinfo is not None:
            raise ValueError("Unexpected timezone")
        return stamp.isoformat(timespec="microseconds")
    if kind == "double precision":
        return pg.measurement(value).hex()
    if kind == "integer" and type(value) is int:
        return value
    if kind == "text" and isinstance(value, str):
        return value
    raise ValueError("Unexpected column type")


def row_hash(row):
    data = json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).digest()


def profile(rows, fields):
    """Digest a multiset of rows in schema order, without retaining raw records."""
    names = list(fields)
    nulls = dict.fromkeys(names, 0)
    cents = {name: 0 for name in names if fields[name] == MONEY}
    zeros = {name: 0 for name in names if name.endswith(("_id", "_zip_code_prefix"))}
    times = [i for i, name in enumerate(names) if fields[name] == TIME]
    timestamps = []
    hashes = []
    for row in rows:
        values = []
        for name, value in zip(names, row, strict=True):
            item = normalize(value, fields[name])
            values.append(item)
            if item is None:
                nulls[name] += 1
            elif name in cents:
                cents[name] += item
            elif name in zeros and item.startswith("0"):
                zeros[name] += 1
        hashes.append(row_hash(values))
        if times:
            timestamps.append(row_hash([values[i] for i in times]))
    count, digest = pg.summary(hashes)
    duplicates = sum(hashes[i] == hashes[i-1] for i in range(1, count))
    return dict(rows=count, nulls=nulls, duplicates=duplicates, cents=cents,
                leading_zeros=zeros, timestamp_sha256=pg.summary(timestamps)[1] if times else None,
                content_sha256=digest)


def key_errors(db, prefix, table):
    # Identity values participate only in uniqueness checks within each database.
    keys = KEYS[table].split() or ["geolocation_id"]
    columns = ", ".join(keys)
    missing = " OR ".join(f"{key} IS NULL" for key in keys)
    return db.execute(f"""
        SELECT COUNT(*) FROM (
            SELECT {columns} FROM {prefix}{table} GROUP BY {columns}
            HAVING COUNT(*) > 1 OR {missing}
        ) AS invalid
    """).fetchone()[0]


def foreign_errors(db, prefix):
    errors = {}
    for child, parent, key in pg.LINKS:
        errors[f"{child}.{key}"] = db.execute(f"""
            SELECT COUNT(*) FROM {prefix}{child} c
            LEFT JOIN {prefix}{parent} p ON c.{key} = p.{key}
            WHERE p.{key} IS NULL
        """).fetchone()[0]
    return errors


def compare_profiles(source, sqlite, postgres, baseline, digest):
    checks = {"source_sha256": digest == baseline["sha256"],
              "baseline_rows": source["rows"] == baseline["rows"] > 0}
    for name, values in (("sqlite", sqlite), ("postgres", postgres)):
        for key in source:
            checks[f"{name}.{key}"] = values[key] == source[key]
    return {key: "PASS" if ok else "FAIL" for key, ok in checks.items()}


def compare_table(local, server, table, baseline, raw):
    fields = pg.columns(server, table)
    sqlite_names = [r[1] for r in local.execute(f"PRAGMA table_info({table})")]
    postgres_names = [r[0] for r in server.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema='raw' AND table_name=%s ORDER BY ordinal_position
    """, (table,))]
    result = {"columns": {"sqlite": sqlite_names, "postgres": postgres_names}}
    # Require the original field order. Only geolocation has a generated column.
    expected = (["geolocation_id"] if table == "geolocation" else []) + list(fields)
    if not fields or sqlite_names != expected or postgres_names != expected:
        result["checks"] = {"columns": "FAIL"}
        return result
    data = pg.csv_bytes(table, raw)
    digest = hashlib.sha256(data).hexdigest()
    source = profile(pg.source_rows(data, table, fields), fields)
    del data
    # Validate names against the source header before using them in SELECT.
    columns = ", ".join('"' + c.replace('"', '""') + '"' for c in fields)
    sqlite = profile(local.execute(f"SELECT {columns} FROM {table}"), fields)
    with server.cursor(name="reconcile_rows") as cursor:
        cursor.itersize = 10000
        cursor.execute(f"SELECT {columns} FROM raw.{table}")
        postgres = profile(cursor, fields)
    checks = compare_profiles(source, sqlite, postgres, baseline, digest)
    checks["columns"] = "PASS"
    result.update(source=source, sqlite=sqlite, postgres=postgres, baseline=baseline,
                  source_sha256=digest, checks=checks)
    for name, db, prefix in (("sqlite", local, ""), ("postgres", server, "raw.")):
        errors = key_errors(db, prefix, table)
        result[name]["invalid_key_groups"] = errors
        checks[f"{name}.primary_key"] = "FAIL" if errors else "PASS"
    if any(source["nulls"].values()):
        checks["source_nulls"] = "WARNING"
    if source["duplicates"]:
        checks["source_duplicates"] = "WARNING"
    return result


def reconcile(database=DATABASE, raw=pg.RAW, baseline_path=pg.BASELINE):
    start = perf_counter()
    report = {"utc": datetime.now(timezone.utc).isoformat(), "tables": {},
              "warnings": [], "failures": []}
    stage = "baseline"
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        if set(baseline) != set(pg.TABLES):
            raise ValueError("Unexpected baseline")
        stage = "connections"
        uri = database.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as local, pg.connect_postgres() as server:
            local.execute("PRAGMA query_only = ON")
            local.execute("BEGIN")
            server.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            server.execute("SET LOCAL lock_timeout = '5s'")
            stage = "foreign_keys"
            report["foreign_key_errors"] = {
                "sqlite": foreign_errors(local, ""),
                "postgres": foreign_errors(server, "raw."),
            }
            for engine, errors in report["foreign_key_errors"].items():
                if any(errors.values()):
                    report["failures"].append(engine + ".foreign_keys")
            for table in pg.TABLES:
                stage = table
                result = compare_table(local, server, table, baseline[table], raw)
                report["tables"][table] = result
                for check, status in result["checks"].items():
                    if status != "PASS":
                        group = "failures" if status == "FAIL" else "warnings"
                        report[group].append(f"{table}.{check}")
                print(table, result.get("sqlite", {}).get("rows"), result.get("postgres", {}).get("rows"),
                      flush=True)
    except Exception as error:
        # Driver and parsing exceptions can contain source values or credentials.
        report["failures"].append(f"{stage}: {type(error).__name__}")
    report["status"] = "FAIL" if report["failures"] else "WARNING" if report["warnings"] else "PASS"
    report["seconds"] = round(perf_counter() - start, 2)
    return report


def main(output=REPORT):
    print("Table SQLite PostgreSQL")
    report = reconcile()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["status"], report["seconds"], "seconds", output)
    for issue in report["failures"] + report["warnings"]:
        print(issue)
    return int(report["status"] == "FAIL")


if __name__ == "__main__":
    raise SystemExit(main())
