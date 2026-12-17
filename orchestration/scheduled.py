"""Local deployment entrypoints. No deployment parameters can enable ingestion."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from prefect import flow, get_run_logger
from prefect.events.worker import EventsWorker
from prefect.runtime import flow_run
from prefect.states import Cancelled

from orchestration.local_runtime import HOME, RUNNER_STOP
from orchestration.pipeline import exclusive_run, run_pipeline

ZONE = "Asia/Kolkata"


def claim(scheduled, now, folder=HOME):
    """Reserve one attempt per local calendar day, even across restarts."""
    local = ZoneInfo(ZONE)
    day = now.astimezone(local).date()
    if now - scheduled > timedelta(minutes=15) or scheduled.astimezone(local).date() != day:
        return "Missed the 15-minute start window"
    try:
        (folder / f"daily-{day}.lock").touch(exist_ok=False)
    except FileExistsError:
        return "Already attempted today"
    return None


def flush_events(flow, flow_run, state):
    """Deployed processes bypass local_runtime. Let Prefect finish queued events."""
    EventsWorker.instance().wait_until_empty()


@flow(name="orders-daily", retries=0, on_completion=[flush_events], on_failure=[flush_events])
def daily():
    with exclusive_run():
        if RUNNER_STOP.exists():
            return Cancelled(message="Runner stopping")
        reason = claim(flow_run.scheduled_start_time, datetime.now(timezone.utc))
        if reason:
            get_run_logger().warning(reason)
            return Cancelled(message=reason)
        return run_pipeline(False)


@flow(name="orders-schedule-check", retries=0, on_completion=[flush_events], on_failure=[flush_events])
def probe():
    get_run_logger().info("Scheduled smoke check completed without pipeline access")
    return 5
