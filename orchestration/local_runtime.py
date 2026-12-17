"""Configure the pinned Prefect runtime before importing its decorators."""
import os
from contextlib import contextmanager
from pathlib import Path
from time import sleep


HOME = Path(__file__).resolve().parents[1] / ".prefect"
RUNNER_STOP = HOME / "runner.stop"
HOST = "127.0.0.1"
PORT = 4200
API = f"http://{HOST}:{PORT}/api"
KEEP_ALIVE = 900  # Long local tasks may leave Prefect's HTTP clients idle.


def retry_probe(name, probe, warn):
    """A read-only probe returns False only for a confirmed temporary failure."""
    for attempt, delay in enumerate((2, 4, 0), start=1):
        if probe():
            return
        if not delay:
            raise RuntimeError(f"{name}: temporary connection failure after {attempt} attempts")
        warn(f"{name}: temporary connection failure on attempt {attempt}. Retrying in {delay}s.")
        sleep(delay)


def check_server():
    import httpx

    try:
        response = httpx.get(API + "/health", trust_env=False, timeout=5)
        if response.status_code in (502, 503, 504):
            return False
        response.raise_for_status()
        if response.json() is not True:
            raise ValueError
    except (httpx.NetworkError, httpx.TimeoutException):
        return False
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("Unexpected local Prefect health response. Check port 4200.") from None
    return True


def configure(persistent):
    url = os.getenv("PREFECT_API_URL")
    if os.getenv("PREFECT_API_KEY") or (url and (not persistent or url != API)):
        raise RuntimeError("Remove external Prefect API settings before running locally.")
    os.environ.update(
        PREFECT_HOME=str(HOME),
        PREFECT_PROFILES_PATH=str(HOME / "profiles.toml"),
        PREFECT_SERVER_API_HOST=HOST,
        PREFECT_SERVER_API_PORT=str(PORT),
        PREFECT_SERVER_API_CORS_ALLOWED_ORIGINS=f"http://{HOST}:{PORT}",
        PREFECT_SERVER_UI_API_URL=API,
        UVICORN_TIMEOUT_KEEP_ALIVE=str(KEEP_ALIVE),
        NO_PROXY="127.0.0.1,localhost",
        PREFECT_SERVER_SERVICES_SCHEDULER_ENABLED="false",
        PREFECT_SERVER_SERVICES_LATE_RUNS_ENABLED="false",
        PREFECT_SERVER_ANALYTICS_ENABLED="false",
        PREFECT_SERVER_EPHEMERAL_ENABLED="false" if persistent else "true",
        PREFECT_SERVER_EPHEMERAL_STARTUP_TIMEOUT_SECONDS="120",
        PREFECT_SERVER_DATABASE_CONNECTION_URL=f"sqlite+aiosqlite:///{HOME.as_posix()}/prefect.db",
    )
    if persistent:
        os.environ["PREFECT_API_URL"] = API


@contextmanager
def local_runtime(persistent=False):
    configure(persistent)
    from prefect.events.worker import EventsWorker
    from prefect.logging.handlers import APILogWorker
    from prefect.settings import get_current_settings

    settings = get_current_settings()
    if settings.api.url != (API if persistent else None) or settings.api.key:
        raise RuntimeError("Unexpected Prefect profile. Check local settings.")
    if persistent:
        retry_probe("Prefect health (check the local server)", check_server, print)
    events = EventsWorker.instance()
    try:
        yield
    finally:
        # Flush local state and logs before the client exits.
        events.wait_until_empty()
        events.drain()
        APILogWorker.instance().drain()
