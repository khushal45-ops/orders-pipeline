"""PostgreSQL fixtures use read-only VALUES expressions, never project tables."""
import os
import re
import unittest
from decimal import Decimal

from analytics import run_postgres_queries as analytics

# A has two payment methods and three items from two sellers. B arrives late.
# C is canceled. D has no payment or delivery timestamp.
FIXTURE = """
customers(customer_id, customer_unique_id) AS (
    VALUES ('c1','x'), ('c2','y'), ('c3','x'), ('c4','z')
),
orders(order_id, customer_id, order_status, order_purchase_timestamp,
       order_delivered_customer_date, order_estimated_delivery_date) AS (
    VALUES
    ('a','c1','delivered',timestamp '2024-01-01',timestamp '2024-01-02 12:00',date '2024-01-02'),
    ('b','c2','delivered',timestamp '2024-01-03',timestamp '2024-01-06 12:00',date '2024-01-05'),
    ('c','c3','canceled',timestamp '2024-02-03',NULL,date '2024-02-05'),
    ('d','c4','delivered',timestamp '2024-03-03',NULL,date '2024-03-05')
),
order_payments(order_id, payment_value) AS (
    VALUES ('a',10.11), ('a',9.89), ('b',30.00), ('c',10.00)
),
products(product_id, product_category_name) AS (
    VALUES ('p','casa'), ('q','books'), ('r',NULL)
),
category_translation(product_category_name, product_category_name_english) AS (
    VALUES ('casa','home')
),
order_items(order_id, product_id, seller_id, price) AS (
    VALUES ('a','p','s1',5), ('a','p','s1',7), ('a','q','s2',8),
           ('b','q','s1',30), ('c','p','s1',10), ('d','r','s3',1)
)
"""


def fixture_sql(ctes):
    # Add the fixture CTEs to each statement, ahead of any existing WITH clause.
    script = analytics.SQL.read_text(encoding="utf-8").replace("raw.", "")
    def inject(match):
        return match[1] + "WITH " + ctes + (", " if match[2] else "\n")
    return re.sub(r"^(-- name: \w+\n(?:--[^\n]*\n)*)(WITH )?", inject, script, flags=re.M)


class ComparisonTests(unittest.TestCase):
    def test_decimal_equivalence_and_mismatch(self):
        reference = [[{"value": 1.2}] for _ in analytics.CORE]
        results = {key: [{"value": Decimal("1.20")}] for key in analytics.CORE}
        self.assertEqual(set(analytics.compare(reference, results).values()), {"PASS"})
        results["delivery"] = [{"value": Decimal("1.21")}]
        self.assertEqual(analytics.compare(reference, results)["delivery"], "FAIL")


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires PostgreSQL")
class PostgresAnalyticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with analytics.connect_postgres() as db:
            db.execute("SET TRANSACTION READ ONLY")
            cls.rows = analytics.run_queries(db, fixture_sql(FIXTURE))

    def test_order_counts(self):
        self.assertEqual(self.rows["total_orders"], [{"total_orders": 4}])
        self.assertEqual(self.rows["monthly_orders"], [
            {"month": "2024-01", "orders": 2}, {"month": "2024-02", "orders": 1},
            {"month": "2024-03", "orders": 1}])
        self.assertEqual(self.rows["order_status"], [
            {"order_status": "delivered", "orders": 3}, {"order_status": "canceled", "orders": 1}])

    def test_split_payments_and_unpaid_month(self):
        self.assertEqual(self.rows["recorded_payments"], [{"total_brl": 60}])
        self.assertEqual(self.rows["average_order_value"], [
            {"orders_with_payments": 3, "average_brl": 20}])
        self.assertEqual(self.rows["monthly_payments"], [
            {"month": "2024-01", "orders_with_payments": 2, "total_brl": 50},
            {"month": "2024-02", "orders_with_payments": 1, "total_brl": 10},
            {"month": "2024-03", "orders_with_payments": 0, "total_brl": 0}])

    def test_dense_ranks_and_missing_translation(self):
        self.assertEqual(self.rows["top_categories"], [
            {"category": "books", "units": 2}, {"category": "home", "units": 2},
            {"category": "Unknown", "units": 1}])
        self.assertEqual([tuple(row.values()) for row in self.rows["category_ranking"]],
                         [(1, "books", 2, 38, 40), (1, "home", 2, 12, 40),
                          (2, "Unknown", 1, 1, 20)])

    def test_repeat_buyer_includes_cancellation(self):
        self.assertEqual(self.rows["repeat_buyers"], [
            {"buyers": 3, "repeat_buyers": 1, "repeat_pct": Decimal("33.33")}])

    def test_same_day_delivery_and_shared_order(self):
        self.assertEqual(self.rows["delivery"], [
            {"measured": 2, "on_time_orders": 1, "late_orders": 1, "on_time_pct": 50, "avg_days": 2.5}])
        self.assertEqual([tuple(row.values()) for row in self.rows["seller_delivery"]],
                         [("s1", 2, 1, 50, 2.5), ("s2", 1, 1, 100, 1.5)])

    def test_growth_contiguous_months_and_gap(self):
        # Jan 31 orders, leap Feb 29, no March, April 30, only one day in May.
        calendar = """
        orders AS (
            SELECT 'a' AS order_id, 'c1' AS customer_id, 'created' AS order_status,
                   day AS order_purchase_timestamp, NULL::timestamp AS order_delivered_customer_date,
                   day AS order_estimated_delivery_date
            FROM generate_series(timestamp '2024-01-01', timestamp '2024-05-01', interval '1 day') AS day
            WHERE extract(month FROM day) <> 3
        )
        """
        fixture = FIXTURE[:FIXTURE.index("orders(")] + calendar + "," + FIXTURE[FIXTURE.index("order_payments("):]
        with analytics.connect_postgres() as db:
            db.execute("SET TRANSACTION READ ONLY")
            growth = analytics.run_queries(db, fixture_sql(fixture))["monthly_growth"]
        self.assertEqual([r["growth_pct"] for r in growth], [None, Decimal("-6.45"), None, None])
        self.assertEqual([r["all_days"] for r in growth], [True, True, True, False])
