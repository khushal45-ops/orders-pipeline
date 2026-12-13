import csv
import json
import hashlib
from io import StringIO
from contextlib import redirect_stdout
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from ingestion.database import connect_database, initialize_database
from ingestion.ingest import TABLES, refresh
from ingestion.validate import validate, main
from unittest.mock import patch


class RefreshTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name)
        self.database = self.raw / "sample.db"
        initialize_database(self.database)
        with closing(connect_database(self.database)) as db:
            for table in TABLES:
                name = ("product_category_name_translation.csv" if table == "category_translation"
                        else f"olist_{table}_dataset.csv")
                info = db.execute(f"PRAGMA table_info({table})")
                fields = [r for r in info if r[1] != "geolocation_id"]
                values = ["001" if r[3] else "" for r in fields]
                with (self.raw / name).open("w", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow([r[1] for r in fields])
                    writer.writerow(values)
                    if table == "geolocation":
                        writer.writerow(values)
        self.geo = self.raw / "olist_geolocation_dataset.csv"

        self.baseline = self.raw / "baseline.json"
        baseline = {}
        for table in TABLES:
            name = ("product_category_name_translation.csv" if table == "category_translation"
                    else f"olist_{table}_dataset.csv")
            baseline[table] = dict(rows=2 if table == "geolocation" else 1,
                                   sha256=hashlib.sha256((self.raw / name).read_bytes()).hexdigest())
        self.baseline.write_text(json.dumps(baseline))

    def refresh(self):
        return refresh(self.raw, self.database, self.baseline)

    def snapshot(self):
        with closing(connect_database(self.database)) as db:
            return {t: db.execute(f"SELECT * FROM {t}").fetchall() for t in TABLES}

    def test_refresh_twice_with_zip(self):
        with ZipFile(self.raw / (self.geo.name + ".zip"), "w") as archive:
            archive.write(self.geo, self.geo.name)
        self.geo.unlink()
        self.refresh()
        first = self.snapshot()
        self.refresh()
        self.assertEqual(first, self.snapshot())
        self.assertEqual(len(first["geolocation"]), 2)
        self.assertEqual(first["geolocation"][0][1], "001")
        self.assertEqual(first["products"][0][:2], ("001", None))

    def test_late_error_restores_all_tables(self):
        self.refresh()
        before = self.snapshot()
        customers = self.raw / "olist_customers_dataset.csv"
        with customers.open("a") as stream:
            stream.write("002,002,002,Sample,XX\n")
        with self.geo.open("a") as stream:
            stream.write("too,few\n")
        with self.assertRaisesRegex(ValueError, "field count"):
            self.refresh()
        self.assertEqual(before, self.snapshot())

    def test_missing_input(self):
        self.geo.unlink()
        with self.assertRaises(FileNotFoundError):
            self.refresh()

    def test_invalid_header(self):
        self.geo.write_text("wrong,header\n")
        with self.assertRaisesRegex(ValueError, "column names"):
            self.refresh()

    def test_bad_number(self):
        with self.geo.open("a") as stream:
            stream.write("001,invalid,1,Sample,XX\n")
        with self.assertRaisesRegex(ValueError, "geolocation_lat"):
            self.refresh()

    def test_baseline_truncation_rolls_back(self):
        self.refresh()
        before = self.snapshot()
        self.geo.write_bytes(b"".join(self.geo.read_bytes().splitlines(True)[:-1]))
        with self.assertRaisesRegex(ValueError, "geolocation.baseline_rows"):
            self.refresh()
        self.assertEqual(before, self.snapshot())

    def test_same_size_source_change_rolls_back(self):
        self.refresh()
        before = self.snapshot()
        self.geo.write_bytes(self.geo.read_bytes().replace(b"001", b"002", 1))
        with self.assertRaisesRegex(ValueError, "geolocation.source_sha256"):
            self.refresh()
        self.assertEqual(before, self.snapshot())

    def test_warnings_and_generated_id(self):
        self.refresh()
        with closing(connect_database(self.database)) as db:
            db.execute("UPDATE geolocation SET geolocation_id = geolocation_id + 10")
            report = validate(db, self.raw, self.baseline)
        self.assertEqual(report["status"], "WARNING")
        self.assertIn("geolocation.duplicates", report["warnings"])
        self.assertIn("products.missing", report["warnings"])

    def test_content_and_leading_zero_mismatch(self):
        self.refresh()
        with closing(connect_database(self.database)) as db:
            db.execute("UPDATE customers SET customer_zip_code_prefix = '1'")
            db.commit()
        output = self.raw / "report.json"
        with redirect_stdout(StringIO()):
            self.assertEqual(main(self.database, self.raw, self.baseline, output), 1)
        report = json.loads(output.read_text())
        self.assertIn("customers.content", report["failures"])
        self.assertIn("customers.identifiers_and_prefixes", report["failures"])

    def test_schema_change_and_orphan(self):
        self.refresh()
        with closing(connect_database(self.database)) as db:
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute("UPDATE orders SET customer_id = 'missing'")
            db.execute("ALTER TABLE products ADD COLUMN extra TEXT")
            report = validate(db, self.raw, self.baseline)
        self.assertIn("foreign_keys", report["failures"])
        self.assertIn("products.schema", report["failures"])

    def test_content_change_during_refresh_rolls_back(self):
        self.refresh()
        before = self.snapshot()
        with closing(connect_database(self.database)) as db:
            db.execute("""CREATE TRIGGER change_city AFTER INSERT ON sellers
                          BEGIN UPDATE sellers SET seller_city = 'changed'; END""")
        with self.assertRaisesRegex(ValueError, "sellers.content"):
            self.refresh()
        self.assertEqual(before, self.snapshot())

    def test_reject_ambiguous_source(self):
        with ZipFile(self.raw / (self.geo.name + ".zip"), "w") as archive:
            archive.write(self.geo, self.geo.name)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.refresh()

    def test_reject_extra_zip_member(self):
        with ZipFile(self.raw / (self.geo.name + ".zip"), "w") as archive:
            archive.write(self.geo, self.geo.name)
            archive.writestr("unexpected.csv", "extra")
        self.geo.unlink()
        with self.assertRaisesRegex(ValueError, "Expected only"):
            self.refresh()

    def test_oversized_input_is_rejected(self):
        with patch("ingestion.sources.MAX_CSV_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "safety limit"):
                self.refresh()

    def test_missing_database_fails_without_creating_it(self):
        missing = self.raw / "missing.db"
        with redirect_stdout(StringIO()):
            code = main(missing, self.raw, self.baseline, self.raw / "failure.json")
        self.assertEqual(code, 1)
        self.assertFalse(missing.exists())

    def test_corrupt_baseline_rolls_back(self):
        self.refresh()
        before = self.snapshot()
        self.baseline.write_text("{")
        with self.assertRaisesRegex(ValueError, "baseline"):
            self.refresh()
        self.assertEqual(before, self.snapshot())
