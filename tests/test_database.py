"""Check schema behavior with synthetic records in a disposable database."""
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from ingestion.database import connect_database, initialize_database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sample.db"
        initialize_database(self.path)

    def test_repeat_initialization_preserves_duplicates_and_zeros(self):
        with closing(connect_database(self.path)) as db:
            for _ in range(2):
                db.execute("""
                    INSERT INTO geolocation
                    (geolocation_zip_code_prefix, geolocation_lat, geolocation_lng,
                     geolocation_city, geolocation_state)
                    VALUES ('00123', 1, 2, 'Sample', 'XX')
                """)
            db.commit()
        initialize_database(self.path)
        with closing(connect_database(self.path)) as db:
            rows = db.execute("""
                SELECT geolocation_id, geolocation_zip_code_prefix
                FROM geolocation ORDER BY geolocation_id
            """).fetchall()
            self.assertEqual(rows, [(1, "00123"), (2, "00123")])

    def test_missing_product_details_and_unknown_category(self):
        with closing(connect_database(self.path)) as db:
            db.execute("INSERT INTO products (product_id) VALUES ('001')")
            db.execute("""
                INSERT INTO products (product_id, product_category_name)
                VALUES ('002', 'unknown')
            """)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO products (product_id) VALUES ('001')")

    def test_foreign_keys_on_new_connections(self):
        with closing(connect_database(self.path)) as db:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
                db.execute("""
                    INSERT INTO order_payments
                    VALUES ('missing', 1, 'test', 1, 10.0)
                """)
