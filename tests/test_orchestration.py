"""Offline checks for the same executor and ordering used by Prefect."""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from orchestration import local_runtime, pipeline, preflight, server


class PipelineTests(unittest.TestCase):
    def test_persistent_runtime_uses_loopback_and_local_history(self):
        with patch.dict(os.environ, clear=True):
            local_runtime.configure(True)
            self.assertEqual(os.environ["PREFECT_API_URL"], "http://127.0.0.1:4200/api")
            self.assertEqual(os.environ["PREFECT_SERVER_UI_API_URL"], local_runtime.API)
            self.assertEqual(os.environ["PREFECT_SERVER_EPHEMERAL_ENABLED"], "false")
            self.assertEqual(os.environ["PREFECT_SERVER_SERVICES_SCHEDULER_ENABLED"], "false")
            self.assertEqual(os.environ["PREFECT_SERVER_DATABASE_CONNECTION_URL"],
                             f"sqlite+aiosqlite:///{pipeline.ROOT.as_posix()}/.prefect/prefect.db")

    def test_standalone_uses_ephemeral_server(self):
        with patch.dict(os.environ, clear=True):
            local_runtime.configure(False)
            self.assertNotIn("PREFECT_API_URL", os.environ)
            self.assertEqual(os.environ["PREFECT_SERVER_EPHEMERAL_ENABLED"], "true")

    def test_external_configuration_rejected_without_echoing_values(self):
        for key in ("PREFECT_API_URL", "PREFECT_API_KEY"):
            with (self.subTest(key=key), patch.dict(os.environ, {key: "private-test-value"}),
                  self.assertRaises(RuntimeError) as caught):
                local_runtime.configure(True)
            self.assertNotIn("private-test-value", str(caught.exception))

    def test_stop_refused_while_pipeline_locked(self):
        with (patch.object(sys, "argv", ["server.py", "stop"]),
              patch.object(server, "exclusive_run", side_effect=RuntimeError("busy")),
              patch.object(server, "STOP") as stop, self.assertRaises(RuntimeError)):
            server.main()
        stop.touch.assert_not_called()

    def test_server_mode_keeps_refresh_off(self):
        with (patch.object(pipeline, "exclusive_run"), patch.object(Path, "is_file", return_value=True),
              patch.object(pipeline, "local_runtime") as runtime,
              patch.object(pipeline, "run_pipeline") as flow, redirect_stdout(io.StringIO())):
            self.assertEqual(pipeline.main(["--server"]), 0)
        runtime.assert_called_once_with(persistent=True)
        flow.assert_called_once_with(False, False, None)

    def test_failure_summary_excludes_exception_text(self):
        log = Mock()
        run = Mock(side_effect=[1.0, RuntimeError("private-test-value")])
        with self.assertRaises(RuntimeError):
            pipeline.run_steps(False, run, log)
        summary = log.error.call_args.args
        message = summary[0] % summary[1:]
        self.assertIn("check-postgres", message)
        self.assertIn("1 completed, 5 skipped", message)
        self.assertNotIn("private-test-value", message)

    def test_full_run_order_and_timings(self):
        steps = []

        def run(name):
            steps.append(name)
            return 0.5

        timings = pipeline.run_steps(True, run, Mock())
        self.assertEqual(steps, [
            "check-sources", "check-postgres", "check-dbt", "load-sqlite",
            "validate-sqlite", "load-postgres", "reconcile", "build-dbt", "analytics",
        ])
        self.assertEqual(timings, dict.fromkeys(steps, 0.5))

    def test_default_reuses_snapshots(self):
        self.assertEqual(pipeline.plan(False), [
            "check-sources", "check-postgres", "check-dbt", "validate-sqlite",
            "reconcile", "build-dbt", "analytics",
        ])

    def test_dry_run_never_starts_runtime_or_processes(self):
        output = io.StringIO()
        with (patch.object(pipeline, "local_runtime") as runtime,
              patch.object(pipeline, "exclusive_run") as lock,
              patch.object(pipeline, "run_command") as child, redirect_stdout(output)):
            self.assertEqual(pipeline.main(["--dry-run", "--refresh"]), 0)
        runtime.assert_not_called()
        lock.assert_not_called()
        child.assert_not_called()
        self.assertIn("ingestion/postgres_ingest.py", output.getvalue())

    def test_dbt_uses_project_wrapper(self):
        with patch.object(pipeline, "run_command", return_value=0) as child:
            self.assertGreaterEqual(pipeline.execute("build-dbt"), 0)
        self.assertEqual(child.call_args.args[0], [
            str(pipeline.ROOT / "venv/Scripts/python.exe"), "dbt_project/check_connection.py", "build",
        ])
        self.assertEqual(child.call_args.args[1], pipeline.ROOT)
        self.assertEqual(child.call_args.args[3], 900)

    def test_real_child_failure_is_sanitized_and_stops_downstream(self):
        steps = []

        def run(name):
            steps.append(name)
            if name == "reconcile":
                return pipeline.execute(name)
            return 0

        command = ("-c", "import sys; sys.exit('private-test-value')")
        with (patch.object(pipeline, "PYTHON", sys.executable),
              patch.dict(pipeline.COMMANDS, reconcile=command),
              self.assertRaisesRegex(RuntimeError, "reconcile exited 1") as caught):
            pipeline.run_steps(False, run, Mock())
        self.assertNotIn("private-test-value", str(caught.exception))
        self.assertEqual(steps[-1], "reconcile")

    def test_launch_failure_is_sanitized(self):
        with (patch.object(pipeline, "run_command", side_effect=OSError("private-test-value")),
              self.assertRaisesRegex(RuntimeError, "analytics could not start") as caught):
            pipeline.execute("analytics")
        self.assertNotIn("private-test-value", str(caught.exception))

    def test_failed_flow_returns_nonzero_and_releases_lock(self):
        with (patch.object(pipeline, "exclusive_run") as lock,
              patch.object(pipeline, "local_runtime"),
              patch.object(Path, "is_file", return_value=True),
              patch.object(pipeline, "run_pipeline", side_effect=RuntimeError("failed")) as flow,
              redirect_stdout(io.StringIO())):
            self.assertEqual(pipeline.main([]), 1)
        flow.assert_called_once_with(False, False, None)
        lock.return_value.__exit__.assert_called_once()

    def test_changed_input_fails_preflight(self):
        with (patch.object(preflight, "csv_bytes", return_value=b"changed"),
              self.assertRaisesRegex(ValueError, "snapshot mismatch")):
            preflight.check_sources()

    @unittest.skipUnless(os.name == "nt", "Native Windows byte lock")
    def test_overlap_rejected_and_lock_released_after_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.lock"
            with self.assertRaisesRegex(ValueError, "abort"):
                with pipeline.exclusive_run(path):
                    with self.assertRaisesRegex(RuntimeError, "lock unavailable"):
                        with pipeline.exclusive_run(path):
                            self.fail("Second run entered")
                    raise ValueError("abort")
            with pipeline.exclusive_run(path):
                pass
