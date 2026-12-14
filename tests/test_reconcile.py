"""Cross-engine comparison tests using only synthetic records."""
import json
import sqlite3
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ingestion import reconcile as rec


class ReconciliationTests(unittest.TestCase):
    fields = {"product_id": "text", "price": rec.MONEY, "event": rec.TIME,
              "weight": "double precision", "count": "integer", "comment": "text"}
    first = ("001", Decimal("12.30"), datetime(2020, 2, 29), 1.25, 1, None)
    second = ("002", Decimal("1.20"), datetime(2020, 3, 1), 2.5, 2, "a,b\n")

    def check_rows(self, rows):
        reference = rec.profile([self.first, self.second], self.fields)
        return rec.compare_profiles(reference, rec.profile(rows, self.fields), reference,
                                    {"rows": 2, "sha256": "ok"}, "ok")

    def changed(self, index, value):
        row = list(self.first)
        row[index] = value
        return self.check_rows([row, self.second])

    def test_matches_across_types_and_order(self):
        sqlite = ("001", 12.3, "2020-02-29 00:00:00", 1.25, 1, None)
        self.assertEqual(set(self.check_rows([self.second, sqlite]).values()), {"PASS"})

    def test_missing_row(self):
        self.assertEqual(self.check_rows([self.first])["sqlite.rows"], "FAIL")

    def test_corrupt_same_count(self):
        checks = self.changed(4, 3)
        self.assertEqual(checks["sqlite.rows"], "PASS")
        self.assertEqual(checks["sqlite.content_sha256"], "FAIL")

    def test_cent_mismatch_and_precision(self):
        self.assertEqual(self.changed(1, 12.31)["sqlite.cents"], "FAIL")
        self.assertEqual(rec.normalize(0.29, rec.MONEY), 29)
        with self.assertRaises(ValueError):
            rec.normalize(Decimal("12.301"), rec.MONEY)

    def test_timestamp_difference(self):
        checks = self.changed(2, "2020-02-29T00:00:00.000001")
        self.assertEqual(checks["sqlite.timestamp_sha256"], "FAIL")

    def test_duplicates_and_multiplicity(self):
        self.assertEqual(self.check_rows([self.first] * 2)["sqlite.duplicates"], "FAIL")
        a = rec.profile([self.first, self.first, self.second], self.fields)
        b = rec.profile([self.first, self.second, self.second], self.fields)
        self.assertEqual(a["duplicates"], b["duplicates"])
        self.assertNotEqual(a["content_sha256"], b["content_sha256"])

    def test_leading_zero_and_null(self):
        self.assertEqual(self.changed(0, "1")["sqlite.leading_zeros"], "FAIL")
        self.assertEqual(self.changed(5, "")["sqlite.nulls"], "FAIL")

    def test_float_and_serialization(self):
        self.assertEqual(rec.normalize(-0.0, "double precision"), rec.normalize(0.0, "double precision"))
        self.assertEqual(self.changed(3, 1.2500000000000002)["sqlite.content_sha256"], "FAIL")
        self.assertNotEqual(rec.row_hash(["a,b", "c"]), rec.row_hash(["a", "b,c"]))
        with self.assertRaises(ValueError):
            rec.normalize(float("nan"), "double precision")

    def test_baseline_and_postgres_failure(self):
        a = rec.profile([self.first], self.fields)
        b = rec.profile([self.second], self.fields)
        checks = rec.compare_profiles(a, a, b, {"rows": 2, "sha256": "expected"}, "changed")
        for name in ("baseline_rows", "source_sha256", "postgres.content_sha256"):
            self.assertEqual(checks[name], "FAIL")

    def test_key_violation(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("CREATE TABLE products(product_id TEXT);"
                             "INSERT INTO products VALUES ('1'), ('1'), (NULL);")
            self.assertEqual(rec.key_errors(db, "", "products"), 2)

    def test_failing_exit_code_and_json(self):
        with TemporaryDirectory(dir=".") as folder, redirect_stdout(StringIO()):
            output = Path(folder) / "report.json"
            with patch.object(rec.sqlite3, "connect"), patch.object(
                rec.pg, "connect_postgres", side_effect=RuntimeError("sensitive")
            ) as connect:
                self.assertEqual(rec.main(output), 1)
                connect.assert_called_once()
            self.assertEqual(json.loads(output.read_text())["status"], "FAIL")
            self.assertNotIn("sensitive", output.read_text())
