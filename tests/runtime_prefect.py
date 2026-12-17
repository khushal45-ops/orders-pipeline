"""Run with .venv-prefect on Windows. All inputs and child processes are synthetic."""
import sqlite3
from datetime import datetime, timedelta, timezone
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import httpx
import win32api
import win32con
import win32event

from orchestration import local_runtime, pipeline


class RuntimeTests(unittest.TestCase):
    def test_daily_clock(self):
        from argparse import ArgumentTypeError
        from orchestration.deployment import cron
        self.assertEqual(cron("08:15"), "15 8 * * *")
        with self.assertRaises(ArgumentTypeError):
            cron("24:01")

    def test_daily_claim_uses_indian_midnight_and_rejects_duplicates(self):
        from orchestration.scheduled import claim
        now = datetime(2026, 12, 16, 18, 29, tzinfo=timezone.utc)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertIsNone(claim(now, now, root))
            self.assertIsNotNone(claim(now, now, root))
            tomorrow = now + timedelta(minutes=1)
            self.assertIsNone(claim(tomorrow, tomorrow, root))

    def test_missed_run_does_not_consume_daily_slot(self):
        from orchestration.scheduled import claim
        now = datetime.now(timezone.utc)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertIsNotNone(claim(now - timedelta(minutes=16), now, root))
            self.assertIsNone(claim(now, now, root))

    def test_daily_only_invokes_normal_pipeline(self):
        from orchestration import scheduled
        with (patch.object(scheduled, "claim", return_value=None),
              patch.object(scheduled, "flow_run", Mock()),
              patch.object(scheduled, "RUNNER_STOP", Mock(exists=Mock(return_value=False))),
              patch.object(scheduled, "exclusive_run"),
              patch.object(scheduled, "run_pipeline") as run):
            scheduled.daily.fn()
        run.assert_called_once_with(False)

    def test_stopping_runner_cannot_claim_or_start_work(self):
        from orchestration import scheduled
        with (patch.object(scheduled, "RUNNER_STOP", Mock(exists=Mock(return_value=True))),
              patch.object(scheduled, "exclusive_run"),
              patch.object(scheduled, "claim") as claim,
              patch.object(scheduled, "run_pipeline") as run):
            self.assertTrue(scheduled.daily.fn().is_cancelled())
        claim.assert_not_called()
        run.assert_not_called()

    def test_terminal_hooks_wait_for_events(self):
        from orchestration import scheduled
        for deployed in (scheduled.daily, scheduled.probe):
            self.assertIn(scheduled.flush_events, deployed.on_completion_hooks)
            self.assertIn(scheduled.flush_events, deployed.on_failure_hooks)
        with patch.object(scheduled.EventsWorker, "instance") as worker:
            scheduled.flush_events(None, None, None)
        worker.return_value.wait_until_empty.assert_called_once_with()

    def test_health_uses_backoff_for_network_and_unavailable_server(self):
        request = httpx.Request("GET", local_runtime.API + "/health")
        responses = [httpx.ConnectError("private"), httpx.Response(503, request=request),
                     httpx.Response(200, request=request, json=True)]
        warn = Mock()
        with (patch.object(httpx, "get", side_effect=responses),
              patch.object(local_runtime, "sleep") as sleep):
            local_runtime.retry_probe("health", local_runtime.check_server, warn)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4])
        self.assertNotIn("private", str(warn.call_args_list))

    def test_unexpected_server_response_stops_immediately(self):
        response = httpx.Response(403, request=httpx.Request("GET", local_runtime.API), text="private")
        with (patch.object(httpx, "get", return_value=response) as get,
              self.assertRaisesRegex(RuntimeError, "Unexpected") as caught):
            local_runtime.retry_probe("health", local_runtime.check_server, Mock())
        get.assert_called_once()
        self.assertNotIn("private", str(caught.exception))

    def test_real_transient_children_then_success(self):
        with TemporaryDirectory(dir=pipeline.ROOT) as tmp:
            count = Path(tmp) / "attempts"
            script = ("import sys,pathlib; p=pathlib.Path(sys.argv[1]); "
                      "p.write_text('x'+(p.read_text() if p.exists() else '')); "
                      "sys.exit(75 if len(p.read_text())<3 else 0)")
            with (patch.dict(pipeline.COMMANDS, {"check-postgres": ("-c", script, str(count))}),
                  patch.object(local_runtime, "sleep")):
                pipeline.execute("check-postgres", warn=Mock())
            self.assertEqual(count.read_text(), "xxx")

    def test_timeout_kills_descendants_rolls_back_and_releases_lock(self):
        # A grandchild holds an open transaction just like a nested dbt command.
        child = """
import os, pathlib, sqlite3, sys, time
folder = pathlib.Path(sys.argv[1])
db = sqlite3.connect(folder / 'trial.db')
db.execute('INSERT INTO trial VALUES (2)')
(folder / 'pid').write_text(str(os.getpid()))
time.sleep(60)
"""
        parent = ("import subprocess,sys; "
                  "subprocess.run([sys.executable, '-c', sys.argv[1], sys.argv[2]])")
        with TemporaryDirectory(dir=pipeline.ROOT) as tmp:
            folder = Path(tmp)
            lock = folder / "lock"
            with closing(sqlite3.connect(folder / "trial.db")) as db:
                db.execute("CREATE TABLE trial(value INTEGER)")
                db.execute("INSERT INTO trial VALUES (1)")
                db.commit()
            with (patch.dict(pipeline.COMMANDS, {"build-dbt": ("-c", parent, child, tmp)}),
                  self.assertRaisesRegex(RuntimeError, "timed out"), pipeline.exclusive_run(lock)):
                pipeline.execute("build-dbt", timeout=4)
            pid = int((folder / "pid").read_text())
            try:
                handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
            except win32api.error as error:
                self.assertEqual(error.winerror, 87)  # PID no longer exists
            else:
                try:
                    self.assertEqual(win32event.WaitForSingleObject(handle, 1000), win32event.WAIT_OBJECT_0)
                finally:
                    handle.Close()
            with pipeline.exclusive_run(lock), closing(sqlite3.connect(folder / "trial.db")) as db:
                self.assertEqual(db.execute("SELECT * FROM trial").fetchall(), [(1,)])
