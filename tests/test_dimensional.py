"""Run the seven mart queries against read-only synthetic relations."""
import os
import re
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from ingestion.postgres_connection import connect_postgres

MODELS = Path(__file__).resolve().parents[1] / "dbt_project/models/marts"

# Two registrations for one buyer. Only order A has lines and split payments.
FIXTURES = """
stg_olist_customers(customer_id, customer_unique_id, customer_zip_code_prefix,
                    customer_city, customer_state) as (
    values ('c1','buyer','00120','x','SP'), ('c2','buyer','00340','y','RJ')
),
stg_olist_sellers(seller_id, seller_zip_code_prefix, seller_city, seller_state) as (
    values ('s','00001','z','SP')
),
int_products_enriched(product_id, product_category_name, product_category_name_english,
    category_label, product_name_length, product_description_length, product_photo_count,
    product_weight_g, product_length_cm, product_height_cm, product_width_cm) as (
    values ('p',null,null,'Unknown',null,null,null,null,null,null,null)
),
int_orders_enriched(order_id, customer_id, order_status, purchased_at, approved_at,
    handed_to_carrier_at, delivered_at, estimated_delivery_at, item_count, product_value_brl,
    freight_brl, payment_count, recorded_payment_brl, review_count, average_review_score,
    delivery_days, delivered_on_time) as (
    values ('a','c1','delivered',timestamp '2024-02-28',null::timestamp,null::timestamp,
            timestamp '2024-03-01',timestamp '2024-03-01',2,20.02,1.20,2,21.22,1,5,2,true),
           ('b','c2','canceled',timestamp '2024-03-01',null,null,null,
            timestamp '2024-03-02',0,null,null,0,null,0,null,null,null)
),
stg_olist_orders as (
    select order_id, customer_id, order_status, purchased_at, approved_at,
           handed_to_carrier_at, delivered_at, estimated_delivery_at from int_orders_enriched
),
stg_olist_order_items(order_id, order_item_id, product_id, seller_id,
                      shipping_deadline_at, price, freight_value) as (
    values ('a','01','p','s',timestamp '2024-03-03',10.01,1.20),
           ('a','02','p','s',timestamp '2024-03-03',10.01,0)
),
stg_olist_order_payments(order_id, payment_sequence, payment_type,
                         payment_installments, payment_value) as (
    values ('a',1,'card',2,16.11), ('a',2,'voucher',1,5.11)
),
stg_olist_order_reviews(review_created_at, review_answered_at) as (
    values (timestamp '2024-03-01',timestamp '2024-03-04')
)
"""


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires PostgreSQL")
class StarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect_postgres()
        cls.addClassCleanup(cls.db.close)
        cls.db.execute("set transaction read only")
        cls.db.execute("set local search_path = pg_catalog")
        cls.ctes = "with " + FIXTURES
        for path in sorted(MODELS.glob("*.sql")):
            sql = re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", path.read_text(encoding="utf8"))
            cls.ctes += f", {path.stem} as ({sql})\n"

    def rows(self, query):
        return self.db.execute(self.ctes + query).fetchall()

    def test_repeat_buyer_across_registrations(self):
        self.assertEqual(self.rows("""
            select customer_unique_id, count(*), min(customer_zip_code_prefix)
            from fct_orders join dim_customers using (customer_id)
            group by customer_unique_id
        """), [('buyer', 2, '00120')])

    def test_item_dimensions_do_not_duplicate_lines(self):
        self.assertEqual(self.rows("""
            select order_item_id, category_label, seller_zip_code_prefix, customer_id
            from fct_order_items join dim_products using (product_id)
            join dim_sellers using (seller_id) join dim_customers using (customer_id)
            join dim_date on purchase_date = date_key order by order_item_id
        """), [('01', 'Unknown', '00001', 'c1'), ('02', 'Unknown', '00001', 'c1')])

    def test_separate_rollups_keep_missing_order_and_exact_totals(self):
        self.assertEqual(self.rows("""
            select o.order_id, i.lines, i.products, p.entries, p.paid,
                   o.recorded_payment_brl, o.delivered_on_time
            from fct_orders o
            left join (select order_id, count(*) lines, sum(product_value_brl) products
                       from fct_order_items group by order_id) i using (order_id)
            left join (select order_id, count(*) entries, sum(recorded_payment_brl) paid
                       from fct_order_payments group by order_id) p using (order_id)
            order by o.order_id
        """), [('a', 2, Decimal('20.02'), 2, Decimal('21.22'), Decimal('21.22'), True),
               ('b', None, None, None, None, None, None)])

    def test_leap_day_and_review_only_endpoint(self):
        self.assertEqual(self.rows("""
            select min(date_key), max(date_key), count(*),
                   count(*) filter (where date_key = date '2024-02-29') from dim_date
        """), [(date(2024, 2, 28), date(2024, 3, 4), 6, 1)])
