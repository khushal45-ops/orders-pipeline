"""Create missing raw tables in one transaction. Never replace existing tables."""
from pathlib import Path

import psycopg

if __package__:
    from .postgres_connection import connect_postgres, safe_error
    from .sources import TABLES
else:
    from postgres_connection import connect_postgres, safe_error
    from sources import TABLES

SCHEMA = Path(__file__).with_name("postgres_schema.sql")


def apply_schema(db):
    """Use the caller's transaction, including for rollback-only tests."""
    db.execute("SET LOCAL search_path = pg_catalog")
    db.execute("SET LOCAL lock_timeout = '5s'")
    target = db.execute("SELECT current_database(), current_user").fetchone()
    if target != ("orders_analytics", "orders_app"):
        raise RuntimeError("Expected orders_app on orders_analytics.")
    permissions = db.execute("""
        SELECT has_schema_privilege(oid, 'USAGE'), has_schema_privilege(oid, 'CREATE')
        FROM pg_namespace WHERE nspname = 'raw'
    """).fetchone()
    if permissions != (True, True):
        raise RuntimeError("Administrator must create raw and grant USAGE and CREATE. See README.")
    db.execute(SCHEMA.read_text(encoding="utf-8"))
    owned = db.execute("""
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'raw' AND tableowner = current_user
    """).fetchall()
    if not set(TABLES).issubset({name for name, in owned}):
        raise RuntimeError("Missing raw tables or unexpected ownership. Rolling back.")


def initialize_schema():
    with connect_postgres() as db:
        apply_schema(db)


if __name__ == "__main__":
    try:
        initialize_schema()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (psycopg.Error, OSError, ValueError) as error:
        raise SystemExit(safe_error(error)) from None
    print("All nine raw tables are present. Existing data was preserved.")
