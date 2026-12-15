"""Execute the real intermediate SQL over independent, read-only PostgreSQL fixtures."""
import os
import re
import unittest
from decimal import Decimal
from pathlib import Path

from ingestion.postgres_connection import connect_postgres

MODELS = Path(__file__).resolve().parents[1] / "dbt_project/models/intermediate"


def model(name):
    # Bind simple dbt refs to CTEs instead of live relations.
    sql = (MODELS / f"{name}.sql").read_text(encoding="utf-8")
    return re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", r"\1", sql)


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires PostgreSQL")
class IntermediateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The two identical line prices must both contribute. A direct join of
        # two items, two payments and two reviews would produce eight rows.
        query = f"""
        with stg_olist_order_items(order_id, price, freight_value) as (
            values ('a', 10.01, 1.20), ('a', 10.01, 0)
        ), stg_olist_order_payments(order_id, payment_value) as (
            values ('a', 5.11), ('a', 16.11), ('b', 0)
        ), stg_olist_order_reviews(order_id, review_score) as (
            values ('a', 2), ('a', 5)
        ), stg_olist_orders(order_id, customer_id, order_status, purchased_at,
            approved_at, handed_to_carrier_at, delivered_at, estimated_delivery_at) as (
            values ('a', 'c1', 'delivered', timestamp '2024-01-01', null, null,
                    timestamp '2024-01-02 12:00', timestamp '2024-01-02'),
                   ('b', 'c2', 'canceled', timestamp '2024-01-01', null, null, null, null),
                   ('c', 'c3', 'delivered', timestamp '2024-01-01', null, null, null, null)
        ), int_order_items_aggregated as ({model('int_order_items_aggregated')}),
           int_order_payments_aggregated as ({model('int_order_payments_aggregated')}),
           int_order_reviews_aggregated as ({model('int_order_reviews_aggregated')}),
           enriched as ({model('int_orders_enriched')})
        select order_id, item_count, product_value_brl, freight_brl, payment_count,
               recorded_payment_brl, review_count, average_review_score, delivery_days,
               delivered_on_time from enriched order by order_id
        """
        with connect_postgres() as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL search_path = pg_catalog")
            cls.rows = db.execute(query).fetchall()

    def test_multiple_children_without_multiplication(self):
        self.assertEqual(len(self.rows), 3)
        self.assertEqual(self.rows[0], ("a", 2, Decimal("20.02"), Decimal("1.20"),
                                        2, Decimal("21.22"), 2, Decimal("3.5"), Decimal("1.5"), True))

    def test_real_zero_payment(self):
        self.assertEqual(self.rows[1], ("b", 0, None, None, 1, 0, 0, None, None, None))

    def test_no_children_or_receipt(self):
        self.assertEqual(self.rows[2], ("c", 0, None, None, 0, None, 0, None, None, None))

    def test_category_fallback(self):
        query = f"""
        with stg_olist_products(product_id, product_category_name, product_name_length,
            product_description_length, product_photo_count, product_weight_g,
            product_length_cm, product_height_cm, product_width_cm) as (
            select id, label, null, null, null, null, null, null, null
            from (values ('a','casa'), ('b','livros'), ('c',null)) p(id,label)
        ), stg_olist_category_translation(product_category_name, product_category_name_english)
            as (values ('casa','home')),
           enriched as ({model('int_products_enriched')})
        select product_id, product_category_name, category_label from enriched order by product_id
        """
        with connect_postgres() as db:
            db.execute("SET TRANSACTION READ ONLY")
            self.assertEqual(db.execute(query).fetchall(), [
                ("a", "casa", "home"), ("b", "livros", "livros"), ("c", None, "Unknown")])
