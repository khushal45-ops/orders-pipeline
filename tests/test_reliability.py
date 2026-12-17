"""Offline failure and recovery policy checks."""
import io
import subprocess
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, call, patch

from ingestion import postgres_connection as pg
from orchestration import local_runtime, pipeline, process


class ReliabilityTests(unittest.TestCase):
    def test_availability_errors(self):
        for error in (pg.psycopg.errors.CannotConnectNow(), pg.psycopg.errors.TooManyConnections(),
                      pg.psycopg.OperationalError("Connection refused")):
            self.assertTrue(pg.temporary_connection_error(error))

    def test_login_configuration_and_unknown_errors(self):
        for error in (pg.psycopg.errors.InvalidPassword("timeout expired"),
                      pg.psycopg.OperationalError("password authentication failed: connection refused"),
                      pg.ConfigurationError("missing settings"), pg.psycopg.OperationalError("unknown")):
            self.assertFalse(pg.temporary_connection_error(error))

    def test_temporary_then_success(self):
        warn = Mock()
        with (patch.object(pipeline, "run_command", side_effect=[75, 75, 0]) as child,
              patch.object(local_runtime, "sleep") as sleep):
            pipeline.execute("check-postgres", warn=warn)
        self.assertEqual(sleep.call_args_list, [call(2), call(4)])
        self.assertEqual(warn.call_count, 2)
        self.assertEqual(child.call_count, 3)
        self.assertEqual(child.call_args.args[3], 120)

    def test_retry_budget_exhausted(self):
        with (patch.object(pipeline, "run_command", return_value=75) as child,
              patch.object(local_runtime, "sleep") as sleep,
              self.assertRaisesRegex(RuntimeError, "after 3 attempts")):
            pipeline.execute("check-postgres", warn=Mock())
        self.assertEqual(child.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_permanent_probe_fails_immediately(self):
        with (patch.object(pipeline, "run_command", return_value=1) as child,
              self.assertRaisesRegex(RuntimeError, "Non-retryable")):
            pipeline.execute("check-postgres")
        child.assert_called_once()

    def test_temporary_exit_does_not_retry_other_steps(self):
        for name in pipeline.plan(True):
            if name != "check-postgres":
                with (self.subTest(name=name), patch.object(pipeline, "run_command", return_value=75) as child,
                      self.assertRaisesRegex(RuntimeError, "Non-retryable")):
                    pipeline.execute(name)
                child.assert_called_once()

    def test_timeout_is_not_a_retry_signal(self):
        for name in ("check-postgres", "load-sqlite", "load-postgres", "build-dbt"):
            with (self.subTest(name=name),
                  patch.object(pipeline, "run_command", side_effect=TimeoutError("private")) as child,
                  self.assertRaisesRegex(RuntimeError, "timed out after 7s") as caught):
                pipeline.execute(name, timeout=7)
            child.assert_called_once()
            self.assertEqual(child.call_args.args[3], 7)
            self.assertNotIn("private", str(caught.exception))

    def test_cleanup_failure_is_reported_without_child_output(self):
        child = Mock(pid=123, poll=Mock(return_value=None))
        child.wait.side_effect = [subprocess.TimeoutExpired("private", 5), 1]
        with (patch.object(subprocess, "Popen", return_value=child),
              patch.object(subprocess, "run", return_value=subprocess.CompletedProcess("private", 1)) as stop,
              self.assertRaisesRegex(RuntimeError, "Cannot confirm cleanup") as caught):
            process.run_command(["private"], pipeline.ROOT, {}, 5)
        self.assertEqual(stop.call_args.args[0][1:], ["/PID", "123", "/T", "/F"])
        self.assertNotIn("private", str(caught.exception))

    def test_already_exited_process_is_never_targeted(self):
        with patch.object(subprocess, "run") as stop:
            process.stop_tree(Mock(poll=Mock(return_value=0)))
        stop.assert_not_called()

    def test_partial_refresh_followed_by_read_only_recovery(self):
        steps = []

        def partial(name):
            steps.append(name)
            if name == "load-postgres":
                raise RuntimeError("aborted")
            return 1

        with self.assertRaisesRegex(RuntimeError, "aborted"):
            pipeline.run_steps(True, partial, Mock())
        self.assertIn("load-sqlite", steps)
        self.assertEqual(steps[-1], "load-postgres")
        recovered = pipeline.run_steps(False, Mock(return_value=1), Mock(), recover=True)
        self.assertEqual(list(recovered), ["check-sources", "check-postgres", "validate-sqlite", "reconcile"])

    def test_failed_recovery_is_not_a_repair(self):
        run = Mock(side_effect=[1, 1, RuntimeError("invalid snapshot")])
        with self.assertRaisesRegex(RuntimeError, "invalid snapshot"):
            pipeline.run_steps(False, run, Mock(), recover=True)
        self.assertEqual(run.call_args_list, [call("check-sources"), call("check-postgres"),
                                              call("validate-sqlite")])

    def test_invalid_cli_options_rejected_before_execution(self):
        for args in (["--recover", "--refresh"], ["--timeout", "0"], ["--timeout", "86401"]):
            with (self.subTest(args=args), redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit) as stopped):
                pipeline.main(args)
            self.assertEqual(stopped.exception.code, 2)
