"""Run local dbt checks without putting passwords on the command line."""
import argparse
import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parent
SECRET = "DBT_ENV_SECRET_ORDERS_PASSWORD"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?",
                        choices=["debug", "parse", "test", "build", "docs"], default="debug")
    command = parser.parse_args().command
    env = os.environ.copy()
    password = env.get(SECRET) or dotenv_values(ROOT / ".env", interpolate=False).get(SECRET)
    if not password:
        raise SystemExit(f"Set {SECRET} in the local .env file.")
    env[SECRET] = password
    env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    env["PGHOSTADDR"] = "127.0.0.1"
    env.setdefault("DBT_ORDERS_HOST", env["PGHOSTADDR"])
    env.setdefault("DBT_ORDERS_PORT", "5432")
    env.setdefault("DBT_ORDERS_DATABASE", "orders_analytics")
    env["DBT_ORDERS_USER"] = "orders_dbt"
    dbt = ROOT / ".venv-dbt" / "Scripts" / "dbt.exe"
    if not dbt.is_file():
        raise SystemExit("Install dbt in .venv-dbt as described in README.md.")
    args = [dbt, command]
    if command == "docs":
        args.append("generate")
    args.extend(["--profiles-dir", ".", "--project-dir", "."])
    if command == "test":
        # Count comparisons also depend on views that may not exist on first setup.
        args.extend(["--select", "source:olist", "--indirect-selection", "cautious"])
    return subprocess.run(
        args,
        cwd=PROJECT, env=env, check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
