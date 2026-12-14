"""Offline benchmark checks and opt-in inspection of the deployed indexes."""
import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from analytics import benchmark_postgres as bench
from ingestion import postgres_indexes as indexes


class BenchmarkTests(unittest.TestCase):
    def test_median_plan_ignores_outlier(self):
        plans = [{"Execution Time": t} for t in (4, 6, 1000, 2, 5)]
        result = bench.summarize(plans)
        self.assertEqual(result["median_ms"], 5)
        self.assertIs(result["plan"], plans[4])

    def test_workload_and_sample_count(self):
        db = Mock()
        cursor = db.execute.return_value
        cursor.description = [Mock()]
        cursor.description[0].name = "n"
        cursor.fetchall.return_value = [(1,)]
        cursor.fetchone.return_value = ([{"Execution Time": 2}],)
        with patch.object(bench, "inventory", return_value={}), redirect_stdout(StringIO()):
            result = bench.measure(db)
        self.assertEqual(len(result["queries"]), 12)
        self.assertEqual(db.execute.call_count, 72)
        self.assertEqual(sum(c.args[0].startswith(bench.EXPLAIN)
                             for c in db.execute.call_args_list), 60)
        for query in result["queries"].values():
            self.assertEqual(len(query["times_ms"]), 5)

    def test_baseline_rejects_existing_secondary_indexes(self):
        db = Mock()
        with patch.object(bench, "inventory", return_value={"indexes": [{"indexname": "extra"}]}):
            with self.assertRaisesRegex(RuntimeError, "primary keys"):
                bench.measure(db, baseline=True)
        db.execute.assert_not_called()

    def test_changed_results_and_settings(self):
        def report(rows, settings):
            return dict(sql_sha256="same", inventory=dict(settings=settings),
                        queries={"q": dict(median_ms=5, result_sha256=bench.result_hash(rows))})
        before = report([(1,), (2,)], {})
        after = report([(2,), (1,)], {})
        self.assertFalse(bench.compare(before, after)["q"]["results_match"])
        self.assertTrue(bench.compare(before, before)["q"]["results_match"])
        with self.assertRaises(ValueError):
            bench.compare(before, report([], {"work_mem": 4096}))

    def test_index_file_only_contains_reviewed_creates(self):
        statements = indexes.definitions()
        self.assertEqual(len(statements), 3)
        self.assertEqual({s.split()[5] for s in statements},
                         {"orders_month_day_idx", "payments_order_value_idx", "items_seller_order_idx"})
        for stmt in statements:
            self.assertTrue(stmt.startswith("CREATE INDEX IF NOT EXISTS "))
            self.assertIn(" ON raw.", stmt)

    def test_wrong_target_stops_before_ddl(self):
        with patch.object(indexes, "connect_postgres") as connect:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = ("other", "orders_app")
            with self.assertRaisesRegex(RuntimeError, "database"):
                indexes.initialize_indexes()
            self.assertFalse(any("CREATE INDEX" in c.args[0] for c in db.execute.call_args_list))

    def test_conflicting_definition_aborts_transaction(self):
        with patch.object(indexes, "connect_postgres") as connect:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.side_effect = [
                ("orders_analytics", "orders_app"), ("different definition",)]
            with self.assertRaisesRegex(RuntimeError, "definition"):
                indexes.initialize_indexes()
            self.assertIs(connect.return_value.__exit__.call_args.args[0], RuntimeError)


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "requires installed project indexes")
class LiveIndexTests(unittest.TestCase):
    def test_index_definitions_are_valid(self):
        with indexes.connect_postgres() as db:
            db.execute("SET TRANSACTION READ ONLY")
            for stmt in indexes.definitions():
                name = stmt.split()[5]
                row = db.execute("""
                    SELECT pg_get_indexdef(indexrelid), indisvalid, indisready
                    FROM pg_index WHERE indexrelid = %s::regclass
                """, ("raw." + name,)).fetchone()
                self.assertEqual(row, (stmt.replace("IF NOT EXISTS ", ""), True, True))
