"""Offline connection tests. Live verification uses postgres_connection.py."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ingestion import postgres_connection as pg, setup_postgres


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / ".env"
        self.template = pg.ENV.with_name(".env.example").read_text().rstrip()

    def test_blank_or_missing_credentials(self):
        with self.assertRaises(ValueError):
            pg.settings(self.path)
        self.path.write_text(self.template)
        with self.assertRaisesRegex(ValueError, "Missing project password"):
            pg.settings(self.path)

    def test_admin_login_is_rejected(self):
        self.path.write_text(self.template.replace("orders_app", "postgres"))
        with self.assertRaisesRegex(ValueError, "local database"):
            pg.settings(self.path)

    def test_connection_parameters(self):
        self.path.write_text(self.template + "synthetic")
        params = pg.settings(self.path)
        with patch.object(pg.psycopg, "connect") as connect:
            with patch.object(pg, "settings", return_value=params):
                pg.connect_postgres()
            args = connect.call_args.kwargs
            self.assertEqual(args["host"], "localhost")
            self.assertEqual(args["hostaddr"], "127.0.0.1")
            self.assertEqual(args["port"], 5432)
            self.assertEqual(args["dbname"], "orders_analytics")
            self.assertEqual(args["user"], "orders_app")

    def test_check_queries_and_close(self):
        with patch.object(pg, "connect_postgres") as connect:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.side_effect = [("PostgreSQL",), (1,)]
            self.assertEqual(pg.check_connection(), ("PostgreSQL", 1))
            self.assertEqual([call.args[0] for call in db.execute.call_args_list],
                             ["SELECT version()", "SELECT 1"])
            connect.return_value.__exit__.assert_called_once()

    def test_sqlstate_without_sensitive_details(self):
        error = pg.psycopg.errors.InvalidPassword("sensitive detail")
        message = pg.safe_error(error)
        self.assertIn("28P01", message)
        self.assertNotIn("sensitive detail", message)

    def test_no_sqlstate_does_not_expose_credentials(self):
        error = pg.psycopg.OperationalError("password authentication failed: sensitive detail")
        message = pg.safe_error(error)
        self.assertIn("SQLSTATE unavailable", message)
        self.assertIn("Password authentication failed", message)
        self.assertNotIn("sensitive detail", message)

    def test_existing_objects_stop_setup_before_writes(self):
        with patch.object(pg.psycopg, "connect") as connect, patch("builtins.print"):
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = (True, False)
            with self.assertRaisesRegex(SystemExit, "Existing project objects"):
                setup_postgres.provision("synthetic")
            db.execute.assert_called_once()

    def test_fresh_setup_uses_generated_password_and_scram(self):
        template = self.path.with_name(".env.example")
        template.write_text(self.template + "\n# end\n")
        with patch.object(setup_postgres, "ENV", self.path), patch("builtins.print"), \
                patch.object(setup_postgres, "settings", lambda: pg.settings(self.path)), \
                patch.object(pg.psycopg, "connect") as connect:
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = (False, False)
            encrypt = db.pgconn.encrypt_password
            encrypt.return_value = b"synthetic-verifier"
            setup_postgres.provision("synthetic")
            password = pg.settings(self.path)["password"]
            self.assertTrue(password)
            encrypt.assert_called_once_with(password.encode(), b"orders_app", b"scram-sha-256")
            self.assertNotIn(password, str(db.execute.call_args_list))

    def test_check_only_runs_one_read_query(self):
        with patch.object(pg.psycopg, "connect") as connect, patch("builtins.print"):
            db = connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = (False, False)
            setup_postgres.provision("synthetic", check_only=True)
            connect.assert_called_once()
            self.assertEqual(connect.call_args.kwargs["hostaddr"], "127.0.0.1")
            db.execute.assert_called_once()
            self.assertTrue(db.execute.call_args.args[0].strip().startswith("SELECT"))
