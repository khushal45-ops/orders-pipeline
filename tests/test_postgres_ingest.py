"""Use private, uncommitted table copies for live COPY tests."""
import csv
import hashlib
import json
import os
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import psycopg

from ingestion import postgres_ingest as pg
from ingestion.postgres_schema import SCHEMA


class ConversionTests(unittest.TestCase):
    def test_exact_values(self):
        self.assertEqual(pg.money("12.3"), Decimal("12.30"))
        self.assertEqual(pg.timestamp("2024-02-29 00:01:02.123456"),
                         datetime(2024, 2, 29, 0, 1, 2, 123456))

    def test_bad_values(self):
        for convert, examples in [
            (pg.money, ["0.005", "NaN", "1000000000000.00"]),
            (pg.timestamp, ["2023-02-29 00:00:00", "2024-01-01 00:00:00.1234567",
                            "2024-01-01 00:00:00+01:00"]),
            (pg.measurement, ["Infinity", "NaN", "1e-999"]),
            (pg.integer, ["1.5", "1_0"]),
        ]:
            for value in examples:
                with self.subTest(value=value), self.assertRaises(ValueError):
                    convert(value)

    def test_headers_and_private_errors(self):
        for data in [b"id,id\n1,2", b"id,price\n1", b"id,price\n001,private"]:
            with self.assertRaises(pg.RefreshError) as failure:
                list(pg.source_rows(data, "sample", {"id": "text", "price": "numeric(14,2)"}))
            self.assertNotIn("private", str(failure.exception))

    def test_fingerprints_preserve_multiplicity(self):
        self.assertEqual(pg.summary([b"a", b"b"]), pg.summary([b"b", b"a"]))
        self.assertNotEqual(pg.summary([b"a", b"a"]), pg.summary([b"a", b"b"]))


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires local PostgreSQL")
class CopyTests(unittest.TestCase):
    def setUp(self):
        self.db = pg.connect_postgres()
        self.addCleanup(self.db.close)  # Never commit the outer transaction.
        prefix = "test_" + uuid4().hex[:16] + "_"
        self.targets = {t: prefix + t for t in pg.TABLES}
        ddl = SCHEMA.read_text().replace("raw.", "raw." + prefix)
        self.db.execute(ddl)
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name)
        self.baseline = self.raw / "snapshot.json"
        self.expected = {}
        for table, target in self.targets.items():
            fields = pg.columns(self.db, target)
            values = {"integer": "1", "text": "001", "numeric(14,2)": "1.20",
                      "double precision": "2.5", "timestamp without time zone": "2024-02-01 12:00:00"}
            row = [values[kind] for kind in fields.values()]
            if table == "order_reviews":
                row[3:5] = ["", "first line,\nsecond line"]
            name = ("product_category_name_translation.csv" if table == "category_translation"
                    else f"olist_{table}_dataset.csv")
            path = self.raw / name
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(fields)
                writer.writerow(row)
                if table == "geolocation":
                    writer.writerow(row)
            self.expected[table] = {"rows": 2 if table == "geolocation" else 1,
                                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            if table == "customers":
                with ZipFile(self.raw / (name + ".zip"), "w") as archive:
                    archive.write(path, name)
                path.unlink()
        self.baseline.write_text(json.dumps(self.expected))

    def load(self):
        return pg.refresh(self.db, self.raw, self.baseline, self.targets)

    def test_repeat_copy(self):
        first = self.load()
        self.assertEqual(first, self.load())
        self.assertEqual(first["geolocation"][0], 2)
        reviews = self.targets["order_reviews"]
        row = self.db.execute(f"SELECT review_id, review_comment_title, review_comment_message "
                              f"FROM raw.{reviews}").fetchone()
        self.assertEqual(row, ("001", None, "first line,\nsecond line"))

    def test_late_failure_preserves_previous_rows(self):
        first = self.load()
        path = self.raw / "olist_geolocation_dataset.csv"
        with path.open("ab") as stream:
            stream.write(b"too,few\n")
        with self.assertRaisesRegex(pg.RefreshError, "SHA-256"):
            self.load()
        self.expected["geolocation"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.baseline.write_text(json.dumps(self.expected))
        with self.assertRaisesRegex(pg.RefreshError, "field count"):
            self.load()
        self.assertEqual(first, pg.snapshot(self.db, self.targets))

    def test_foreign_key_failure_rolls_back(self):
        first = self.load()
        path = self.raw / "olist_orders_dataset.csv"
        path.write_bytes(path.read_bytes().replace(b"001,001,", b"001,002,"))
        self.expected["orders"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.baseline.write_text(json.dumps(self.expected))
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            self.load()
        self.assertEqual(first, pg.snapshot(self.db, self.targets))

    def test_concurrent_refresh_rejected(self):
        with pg.connect_postgres() as other:
            other.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                          ("olist.refresh." + self.targets["orders"],))
            with self.assertRaisesRegex(pg.RefreshError, "Another refresh"):
                self.load()

    def test_count_mismatch_rolls_back(self):
        first = self.load()
        self.expected["geolocation"]["rows"] = 1
        self.baseline.write_text(json.dumps(self.expected))
        with self.assertRaisesRegex(pg.RefreshError, "baseline count"):
            self.load()
        self.assertEqual(first, pg.snapshot(self.db, self.targets))

    def test_same_count_corruption_rolls_back(self):
        first = self.load()
        original = pg.copy_table

        def corrupt(db, table, target, raw, expected):
            result = original(db, table, target, raw, expected)
            if table == "sellers":
                db.execute(f"UPDATE raw.{target} SET seller_zip_code_prefix = '1'")
            return result

        with patch.object(pg, "copy_table", side_effect=corrupt):
            with self.assertRaisesRegex(pg.RefreshError, "content mismatch"):
                self.load()
        self.assertEqual(first, pg.snapshot(self.db, self.targets))
