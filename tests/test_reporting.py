"""Read-only PostgreSQL tests of reporting SQL with independent synthetic facts."""
import os
import re
import unittest
from decimal import Decimal
from pathlib import Path

from ingestion.postgres_connection import connect_postgres

MARTS = Path(__file__).resolve().parents[1] / "dbt_project/models/marts"

# A has two sellers, repeated lines and split payments. B is late. C is
# canceled with a recorded zero. D has no payment and no measured delivery.
FIXTURES = """
fct_orders(order_id, customer_id, purchase_date, order_status, recorded_payment_brl,
           delivered_on_time, delivery_days) as (
    values ('a','c1',date '2024-01-01','delivered',20.00,true,1.5),
           ('b','c2',date '2024-01-02','delivered',10.00,false,3.5),
           ('c','c3',date '2024-01-03','canceled',0,null,null),
           ('d','c4',date '2024-02-03','delivered',null,null,null)
),
dim_date as (
    select purchase_date date_key, date_trunc('month',purchase_date)::date month_start
    from fct_orders
),
dim_customers(customer_id, customer_unique_id) as (
    values ('c1','x'),('c2','y'),('c3','x'),('c4','z')
),
dim_products(product_id, category_label) as (values ('p','Books'),('q','Unknown')),
dim_sellers(seller_id, seller_state) as (values ('s','SP'),('t','RJ')),
fct_order_items(order_id, order_status, seller_id, product_id, product_value_brl) as (
    values ('a','delivered','s','p',5.01),('a','delivered','s','p',5.01),
           ('a','delivered','t','q',4),('b','delivered','s','p',10),
           ('c','canceled','s','p',500),('d','delivered','t','q',1)
),
fct_order_payments(order_id, payment_type, recorded_payment_brl) as (
    values ('a','card',5.00),('a','card',10.00),('a','voucher',5.00),
           ('b','voucher',10.00),('c','cash',0)
)
"""


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires PostgreSQL")
class ReportingTests(unittest.TestCase):
    def rows(self, name, columns, fixtures=FIXTURES):
        script = (MARTS / f"mart_{name}.sql").read_text(encoding="utf8")
        model = re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", script)
        with connect_postgres() as db:
            db.execute("set transaction read only")
            db.execute("set local search_path = pg_catalog")
            return db.execute(f"with {fixtures}, report as ({model}) select {columns} from report order by 1").fetchall()

    def test_sales_zero_and_missing(self):
        self.assertEqual(self.rows("sales_monthly",
            "extract(month from month_start), order_count, paid_orders, recorded_payment_brl, average_order_value_brl"),
            [(1, 3, 3, 30, 10), (2, 1, 0, 0, None)])

    def test_growth_requires_adjacent_complete_months(self):
        calendar = """
        fct_orders as (
            select d::date purchase_date, 1::numeric recorded_payment_brl
            from generate_series(timestamp '2024-01-01', timestamp '2024-05-01', interval '1 day') d
            where extract(month from d) <> 3
        )"""
        self.assertEqual(self.rows("sales_monthly",
            "extract(month from month_start), all_days, growth_pct", calendar),
            [(1, True, None), (2, True, Decimal("-6.45")), (4, True, None), (5, False, None)])

    def test_repeat_across_registrations_and_statuses(self):
        self.assertEqual(self.rows("customer_summary",
            "customer_unique_id, order_count, is_repeat_buyer, average_order_value_brl"),
            [('x', 2, True, 10), ('y', 1, False, 10), ('z', 1, False, None)])

    def test_delivered_units_and_equal_prices(self):
        self.assertEqual(self.rows("product_performance",
            "product_id, units, delivered_orders, item_value_brl"),
            [('p', 3, 2, Decimal('20.02')), ('q', 2, 2, 5)])

    def test_one_delivery_per_seller_order(self):
        self.assertEqual(self.rows("seller_performance",
            "seller_id, units, delivered_orders, measured_orders, on_time_pct, average_delivery_days"),
            [('s', 3, 2, 2, 50, Decimal('2.5')), ('t', 2, 2, 1, 100, Decimal('1.5'))])

    def test_unmeasurable_month(self):
        self.assertEqual(self.rows("delivery_monthly",
            "extract(month from month_start), delivered_orders, late_orders, on_time_pct, average_delivery_days"),
            [(1, 2, 1, 50, Decimal('2.5')), (2, 1, 0, None, None)])

    def test_split_and_zero_method(self):
        self.assertEqual(self.rows("payment_summary",
            "payment_type, payment_entries, orders_using_method, contribution_pct"),
            [('card', 2, 1, 50), ('cash', 1, 1, 0), ('voucher', 2, 2, 50)])

    def test_zero_total_has_no_contribution_rate(self):
        zero = "fct_order_payments(order_id,payment_type,recorded_payment_brl) as (values ('a','cash',0.00))"
        self.assertEqual(self.rows("payment_summary", "contribution_pct", zero), [(None,)])
