"""One-time native PostgreSQL setup. Run interactively from the project root."""
import argparse
import getpass
import os
import secrets
import sys

import psycopg
from psycopg import sql

if __package__:
    from .postgres_connection import ENV, check_connection, settings, safe_error
else:
    from postgres_connection import ENV, check_connection, settings, safe_error


def provision(admin_password, check_only=False):
    if not admin_password:
        raise SystemExit("Administrator password was empty. No changes made.")
    print("Administrator login: postgres at localhost:5432, database postgres")
    admin = dict(host="localhost", hostaddr="127.0.0.1", port=5432, user="postgres",
                 password=admin_password, connect_timeout=5)
    with psycopg.connect(**admin, dbname="postgres", autocommit=True) as db:
        role_exists, database_exists = db.execute("""
            SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = 'orders_app'),
                   EXISTS (SELECT FROM pg_database WHERE datname = 'orders_analytics')
        """).fetchone()
        print(f"orders_app exists: {role_exists}, orders_analytics exists: {database_exists}")
        if check_only:
            return
        if role_exists or database_exists:
            raise SystemExit("Existing project objects detected. No changes made.")
        print("Checking project configuration and creating orders_analytics")
        if not ENV.exists():
            template = ENV.with_name(".env.example").read_text(encoding="utf-8")
            if template.splitlines().count("PGPASSWORD=") != 1:
                raise SystemExit("Expected one empty password field in .env.example.")
            config = template.replace("PGPASSWORD=", "PGPASSWORD=" + secrets.token_urlsafe(36))
            # Exclusive creation. Windows uses the project folder's inherited ACL.
            fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(config)
        password = settings()["password"]
        # Send a SCRAM verifier instead of embedding the cleartext password in SQL.
        verifier = db.pgconn.encrypt_password(password.encode(), b"orders_app", b"scram-sha-256")
        db.execute("CREATE DATABASE orders_analytics")

    # CREATE DATABASE requires autocommit. Apply role and grants together.
    print("Database created. Connecting as postgres to create orders_app and grant access.")
    with psycopg.connect(**admin, dbname="orders_analytics") as db:
        db.execute(sql.SQL("""
            CREATE ROLE orders_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS PASSWORD {}
        """).format(sql.Literal(verifier.decode())))
        db.execute("REVOKE ALL ON DATABASE orders_analytics FROM PUBLIC")
        db.execute("GRANT CONNECT ON DATABASE orders_analytics TO orders_app")
        db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        db.execute("GRANT USAGE ON SCHEMA public TO orders_app")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Run in an interactive PowerShell terminal.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true",
                        help="Verify administrator login and list project object status without changes.")
    args = parser.parse_args()
    try:
        provision(getpass.getpass("Local postgres administrator password (hidden): "),
                  check_only=args.check_only)
        if not args.check_only:
            print("Checking project login as orders_app")
            print(check_connection())
    except (psycopg.Error, ValueError, OSError, RuntimeError) as error:
        raise SystemExit("Setup stopped. " + safe_error(error)) from None
