"""Run the Orders pipeline manually from the native Windows Prefect environment."""
import argparse
import os
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

if __package__:
    from .local_runtime import local_runtime, retry_probe
    from .process import run_command
else:
    from local_runtime import local_runtime, retry_probe
    from process import run_command

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / "venv/Scripts/python.exe"
DBT = ROOT / ".venv-dbt/Scripts/dbt.exe"
LOCK = ROOT / ".prefect/orders.lock"
COMMANDS = {
    "check-sources": ("-m", "orchestration.preflight"),
    "check-postgres": ("ingestion/postgres_connection.py",),
    "check-dbt": ("dbt_project/check_connection.py", "debug"),
    "load-sqlite": ("ingestion/ingest.py",),
    "validate-sqlite": ("ingestion/validate.py",),
    "load-postgres": ("ingestion/postgres_ingest.py",),
    "reconcile": ("ingestion/reconcile.py",),
    "build-dbt": ("dbt_project/check_connection.py", "build"),
    "analytics": ("analytics/run_postgres_queries.py",),
}
LOADERS = {"load-sqlite", "load-postgres"}
RECOVERY = ("check-sources", "check-postgres", "validate-sqlite", "reconcile")
HINTS = {
    "check-sources": "Check the nine input files and dataset baseline.",
    "check-postgres": "Check the local PostgreSQL service and project login.",
    "check-dbt": "Check the dbt environment and orders_dbt login.",
    "load-sqlite": "Check input files, disk space and SQLite locks.",
    "validate-sqlite": "Inspect the latest quality_report.json.",
    "load-postgres": "Check raw permissions, schema and competing refreshes.",
    "reconcile": "Inspect the latest reconciliation_report.json.",
    "build-dbt": "Inspect the latest dbt target/run_results.json.",
    "analytics": "Inspect the latest postgres_analytics.json.",
}


def plan(refresh, recover=False):
    if recover:
        if refresh:
            raise ValueError("Recovery cannot refresh databases.")
        return list(RECOVERY)
    return [name for name in COMMANDS if refresh or name not in LOADERS]


@contextmanager
def exclusive_run(path=LOCK):
    """Windows releases the byte lock on close, even after a process crash."""
    import msvcrt

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("Pipeline lock unavailable. Check for another run.") from None
        yield


def execute(name, timeout=None, warn=print):
    """Run only fixed commands. Never forward child output to Prefect."""
    args = [str(PYTHON), *COMMANDS[name]]
    env = os.environ.copy()
    env.update(DBT_ORDERS_HOST="127.0.0.1", DBT_ORDERS_PORT="5432",
               DBT_ORDERS_DATABASE="orders_analytics")
    limit = timeout if timeout is not None else (120 if name.startswith("check-") else 900)
    started = perf_counter()

    def attempt():
        try:
            code = run_command(args, ROOT, env, limit)
        except TimeoutError:
            raise RuntimeError(f"{name} timed out after {limit}s. Process tree stopped. "
                               "Check state with --recover before continuing.") from None
        except OSError:
            raise RuntimeError(f"{name} could not start or control its process. "
                               "Check the Windows Prefect environment.") from None
        if name == "check-postgres" and code == 75:
            return False
        if code:
            raise RuntimeError(f"{name} exited {code} after {perf_counter()-started:.2f}s. "
                               "Non-retryable failure.")
        return True

    if name == "check-postgres":
        retry_probe(name, attempt, warn)
    else:
        attempt()
    return round(perf_counter() - started, 2)


def run_steps(refresh, run_task, log, recover=False):
    timings = {}
    steps = plan(refresh, recover)
    start = perf_counter()
    log.info("Starting %d steps with raw refresh=%s recovery=%s", len(steps), refresh, recover)
    for name in steps:
        try:
            timings[name] = run_task(name)
        except Exception:
            log.error("FAILED at %s after %.2fs. %d completed, %d skipped. %s",
                      name, perf_counter() - start, len(timings),
                      len(steps) - len(timings) - 1, HINTS[name])
            raise
        log.info("%s exited 0 in %.2fs", name, timings[name])
    log.info("COMPLETED all %d steps in %.2fs", len(timings), perf_counter() - start)
    return timings


def run_pipeline(refresh, recover=False, timeout=None):
    from prefect import flow, get_run_logger, task
    from prefect.cache_policies import NO_CACHE

    # Direct task calls block until completion. An exception stops the flow.
    @task(task_run_name="{name}", cache_policy=NO_CACHE, retries=0)
    def run_task(name: str):
        logger = get_run_logger()
        logger.info("Starting %s", name)
        seconds = execute(name, timeout, logger.warning)
        logger.info("Completed %s in %.2fs", name, seconds)
        return seconds

    @flow(name="orders-pipeline", retries=0)
    def orders_pipeline(refresh: bool, recover: bool):
        return run_steps(refresh, run_task, get_run_logger(), recover)

    return orders_pipeline(refresh, recover)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--refresh", action="store_true", help="Replace both raw snapshots once")
    modes.add_argument("--recover", action="store_true", help="Check both snapshots without rebuilding")
    parser.add_argument("--timeout", type=int, help="Override each command timeout in seconds (1-86400)")
    parser.add_argument("--dry-run", action="store_true", help="Print the plan only")
    parser.add_argument("--server", action="store_true", help="Use the local dashboard on port 4200")
    options = parser.parse_args(argv)
    if options.timeout is not None and not 1 <= options.timeout <= 86400:
        parser.error("--timeout must be between 1 and 86400 seconds")
    if options.dry_run:
        for name in plan(options.refresh, options.recover):
            print(name, PYTHON, *COMMANDS[name])
        return 0

    start = perf_counter()
    try:
        with exclusive_run():
            if not PYTHON.is_file() or (not options.recover and not DBT.is_file()):
                raise RuntimeError("Check the required project environments.")
            with local_runtime(persistent=options.server):
                run_pipeline(options.refresh, options.recover, options.timeout)
    except RuntimeError as error:
        print(f"Pipeline stopped: {error}")
        return 1
    finally:
        print(f"Elapsed: {perf_counter()-start:.2f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
