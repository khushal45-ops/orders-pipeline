"""Create the SQLite tables without loading any source data."""
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
DATABASE = SCHEMA.resolve().parents[1] / "data" / "processed" / "orders.db"


def connect_database(path=DATABASE):
    """Open a connection with foreign keys enabled. The caller must close it."""
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(path=DATABASE):
    """Create missing tables in one transaction. Existing tables stay intact."""
    schema = SCHEMA.read_text(encoding="utf-8")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection:
        connection.executescript(schema)


if __name__ == "__main__":
    initialize_database()
    print(f"Initialized {DATABASE}")
