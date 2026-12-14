"""Offline safety checks and opt-in live comparison with the SQLite contract."""
import os
import re
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import Mock, patch
from uuid import uuid4

from ingestion import database, postgres_schema as pg


class SchemaSafetyTests(unittest.TestCase):
    def test_only_create_missing_tables(self):
        ddl = re.sub(r"--.*", "", pg.SCHEMA.read_text())
        statements = [s.strip() for s in ddl.split(";") if s.strip()]
        self.assertEqual(len(statements), 9)
        for statement in statements:
            self.assertTrue(statement.startswith("CREATE TABLE IF NOT EXISTS raw."))

    def test_wrong_database_stops_before_ddl(self):
        db = Mock()
        db.execute.return_value.fetchone.return_value = ("postgres", "orders_app")
        with self.assertRaisesRegex(RuntimeError, "orders_analytics"):
            pg.apply_schema(db)
        self.assertFalse(any("CREATE TABLE" in c.args[0] for c in db.execute.call_args_list))

    def test_missing_grant_stops_before_ddl(self):
        db = Mock()
        db.execute.return_value.fetchone.side_effect = [
            ("orders_analytics", "orders_app"), (True, False)]
        with self.assertRaisesRegex(RuntimeError, "grant"):
            pg.apply_schema(db)
        self.assertFalse(any("CREATE TABLE" in c.args[0] for c in db.execute.call_args_list))


def expected_type(name, sqlite_type):
    if name == "geolocation_id":
        return "bigint"
    if name in ("price", "freight_value", "payment_value"):
        return "numeric(14,2)"
    if name.endswith(("_timestamp", "_date", "_approved_at")):
        return "timestamp without time zone"
    if sqlite_type == "REAL":
        return "double precision"
    return sqlite_type.lower()


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires initialized raw schema")
class LiveSchemaTests(unittest.TestCase):
    def setUp(self):
        self.db = pg.connect_postgres()
        self.addCleanup(self.db.close)  # No commit, including on failure.

    def test_columns_and_keys(self):
        with closing(sqlite3.connect(":memory:")) as reference:
            reference.executescript(database.SCHEMA.read_text())
            for table in pg.TABLES:
                with self.subTest(table=table):
                    fields = reference.execute(f"PRAGMA table_info({table})").fetchall()
                    expected = [(name, expected_type(name, kind), bool(required or pk),
                                 "a" if name == "geolocation_id" else "")
                                for _, name, kind, required, _, pk in fields]
                    actual = self.db.execute("""
                        SELECT attname, format_type(atttypid, atttypmod), attnotnull,
                               attidentity::text
                        FROM pg_attribute WHERE attrelid = %s::regclass
                        AND attnum > 0 AND NOT attisdropped ORDER BY attnum
                    """, ("raw." + table,)).fetchall()
                    self.assertEqual(actual, expected)
                    pk = ", ".join(r[1] for r in sorted(fields, key=lambda r: r[5]) if r[5])
                    keys = {f"PRIMARY KEY ({pk})"}
                    for fk in reference.execute(f"PRAGMA foreign_key_list({table})"):
                        keys.add(f"FOREIGN KEY ({fk[3]}) REFERENCES raw.{fk[2]}({fk[4]})")
                    actual_keys = self.db.execute("""
                        SELECT pg_get_constraintdef(oid) FROM pg_constraint
                        WHERE conrelid = %s::regclass AND contype IN ('p','f','u')
                          AND convalidated AND conenforced
                    """, ("raw." + table,)).fetchall()
                    self.assertEqual({k for k, in actual_keys}, keys)

    def test_restricted_role(self):
        flags = self.db.execute("""
            SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
                   has_database_privilege(current_database(),'CREATE'),
                   has_schema_privilege('public','CREATE'),
                   has_schema_privilege('raw','USAGE'), has_schema_privilege('raw','CREATE')
            FROM pg_roles WHERE rolname = current_user
        """).fetchone()
        self.assertEqual(flags, (False,) * 7 + (True, True))

    def test_repeat_preserves_synthetic_row(self):
        # Redirect the initializer to private tables, never the loaded project data.
        prefix = "test_" + uuid4().hex[:16] + "_"
        ddl = pg.SCHEMA.read_text().replace("raw.", "raw." + prefix)
        targets = tuple(prefix + table for table in pg.TABLES)
        with patch.object(pg, "SCHEMA") as schema, patch.object(pg, "TABLES", targets):
            schema.read_text.return_value = ddl
            pg.apply_schema(self.db)
            key = uuid4().hex
            self.db.execute(f"INSERT INTO raw.{prefix}products (product_id) VALUES (%s)", (key,))
            pg.apply_schema(self.db)
            pg.apply_schema(self.db)
            row = self.db.execute(f"SELECT product_id FROM raw.{prefix}products").fetchone()
            self.assertEqual(row, (key,))
        self.db.rollback()
