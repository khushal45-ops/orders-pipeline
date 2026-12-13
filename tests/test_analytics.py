"""Check metric definitions on a small, deliberately uneven set of orders."""
import sqlite3
import unittest
from contextlib import closing

from analytics.run_queries import run_queries
from ingestion.database import SCHEMA


class AnalyticsTests(unittest.TestCase):
    def test_split_payments_repeat_buyer_and_same_day_delivery(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA.read_text())
            db.executescript("""
                INSERT INTO customers VALUES
                  ('c1','buyer','001','City','XX'), ('c2','buyer','001','City','XX');
                INSERT INTO sellers VALUES ('s','001','City','XX');
                INSERT INTO products(product_id) VALUES ('p');
                INSERT INTO orders VALUES
                  ('a','c1','delivered','2020-01-01',NULL,NULL,'2020-01-02 18:00','2020-01-02'),
                  ('b','c2','canceled','2020-01-03',NULL,NULL,NULL,'2020-01-04');
                INSERT INTO order_items VALUES
                  ('a','1','p','s','2020-01-01',10,0),
                  ('a','2','p','s','2020-01-01',20,0);
                INSERT INTO order_payments VALUES
                  ('a',1,'card',1,22.50), ('a',2,'voucher',1,7.50);
            """)
            total, payments, months, statuses, avg, top, buyers, delivery = run_queries(db)
        self.assertEqual(total[0]["total_orders"], 2)
        self.assertEqual(payments[0]["total_brl"], 30)
        self.assertEqual(months[0]["orders"], 2)
        self.assertEqual(sum(r["orders"] for r in statuses), 2)
        self.assertEqual(avg[0]["average_brl"], 30)
        self.assertEqual(top, [{"category": "Unknown", "units": 2}])
        self.assertEqual(buyers[0]["repeat_buyers"], 1)
        self.assertEqual(delivery[0]["on_time_orders"], 1)
