"""Install the reviewed PostgreSQL indexes as one transaction."""
from pathlib import Path

if __package__:
    from .postgres_connection import connect_postgres, safe_error
else:
    from postgres_connection import connect_postgres, safe_error

INDEXES = Path(__file__).with_name("postgres_indexes.sql")


def definitions():
    # Each statement is one line in PostgreSQL's pg_get_indexdef format.
    return [line.rstrip(";") for line in INDEXES.read_text(encoding="utf-8").splitlines()
            if line.startswith("CREATE INDEX")]


def initialize_indexes():
    with connect_postgres() as db:
        db.execute("SET LOCAL search_path = pg_catalog")
        db.execute("SET LOCAL lock_timeout = '5s'")
        if db.execute("SELECT current_database(), current_user").fetchone() != ("orders_analytics", "orders_app"):
            raise RuntimeError("Unexpected project database or role")
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended('olist.refresh.orders', 0))")
        db.execute(INDEXES.read_text(encoding="utf-8"))
        for statement in definitions():
            expected = statement.replace("IF NOT EXISTS ", "")
            name = expected.split()[2]
            found = db.execute("""
                SELECT pg_get_indexdef(indexrelid) FROM pg_index
                WHERE indexrelid = to_regclass(%s) AND indisvalid AND indisready
            """, ("raw." + name,)).fetchone()
            if found != (expected,):
                raise RuntimeError("Unexpected index definition. Review raw indexes.")


if __name__ == "__main__":
    try:
        initialize_indexes()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(safe_error(error)) from None
    print("Verified project indexes.")
