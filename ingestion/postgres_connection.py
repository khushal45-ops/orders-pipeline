"""Local PostgreSQL access. Keep the administrator account out of the pipeline."""
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

ENV = Path(__file__).resolve().parents[1] / ".env"


class ConfigurationError(ValueError):
    """Only use fixed messages without configuration values."""


def safe_error(error):
    """Never print raw server messages, SQL statements or connection strings."""
    if isinstance(error, ConfigurationError):
        return str(error)
    if not isinstance(error, psycopg.Error):
        return f"{type(error).__name__}: check local configuration and file access."
    state = error.sqlstate
    reasons = {
        "28P01": "Password authentication failed. Verify the role and its password.",
        "28000": "Server rejected the login or access policy.",
        "3D000": "Target database does not exist.",
        "42501": "Insufficient privileges for this operation.",
        "42P04": "Database already exists.",
        "42710": "Object already exists.",
        "53300": "Server connection limit reached.",
        "57P03": "Server is not ready to accept connections.",
    }
    reason = reasons.get(state)
    if not reason:
        # libpq often omits SQLSTATE for failures during initial connection.
        message = str(error).lower()
        patterns = {
            "password authentication failed": reasons["28P01"],
            "no password supplied": "No password supplied.",
            "no pg_hba.conf entry": "Server access policy rejected this connection.",
            "connection refused": "Connection refused. Check the service and port.",
            "timeout": "Connection timed out.",
            "does not exist": "Requested database or role does not exist.",
            "could not translate host name": "Host name could not be resolved.",
        }
        reason = next((v for k, v in patterns.items() if k in message),
                      "Check the local PostgreSQL log for this operation.")
    return f"{type(error).__name__} (SQLSTATE {state or 'unavailable'}): {reason}"


def settings(path=ENV):
    values = dotenv_values(path, interpolate=False)
    expected = dict(PGHOST="localhost", PGPORT="5432",
                    PGDATABASE="orders_analytics", PGUSER="orders_app")
    if any(values.get(k) != v for k, v in expected.items()):
        raise ConfigurationError("Check local database settings against .env.example")
    if not values.get("PGPASSWORD"):
        raise ConfigurationError("Missing project password in .env")
    # Explicit loopback prevents inherited PGHOSTADDR from redirecting libpq.
    return dict(host=values["PGHOST"], hostaddr="127.0.0.1", port=int(values["PGPORT"]),
                dbname=values["PGDATABASE"], user=values["PGUSER"],
                password=values["PGPASSWORD"], connect_timeout=5)


def connect_postgres():
    """Use with connect_postgres() as db to close the connection on exit."""
    return psycopg.connect(**settings())


def check_connection():
    with connect_postgres() as db:
        version = db.execute("SELECT version()").fetchone()[0]
        result = db.execute("SELECT 1").fetchone()[0]
        if result != 1:
            raise RuntimeError("Unexpected PostgreSQL response")
        return version, result


def temporary_connection_error(error):
    """Only signal a retry for known availability errors in this read-only probe."""
    if not isinstance(error, psycopg.OperationalError):
        return False
    if error.sqlstate:
        return error.sqlstate in {"08001", "08006", "53300", "57P01", "57P02", "57P03"}
    # Initial libpq connection failures often lack SQLSTATE.
    message = str(error).lower()
    if any(term in message for term in ("password", "authentication", "pg_hba", "does not exist")):
        return False
    return any(term in message for term in (
        "connection refused", "connection reset", "connection timed out",
        "timeout expired", "database system is starting up", "too many clients",
    ))


if __name__ == "__main__":
    try:
        version, result = check_connection()
    except (psycopg.Error, ValueError, RuntimeError, OSError) as error:
        print("Project login/check (orders_app, orders_analytics): " + safe_error(error), file=sys.stderr)
        raise SystemExit(75 if temporary_connection_error(error) else 1) from None
    print(version)
    print("SELECT 1 returned", result)
