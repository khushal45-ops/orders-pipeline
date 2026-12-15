# Orders Analytics Data Pipeline

## Scope
Preserve both SQLite and PostgreSQL ingestion. Review docs/PRD.md and the dataset baseline before changing refresh behavior. Use the separate dbt environment and the restricted orders_dbt login for transformations. Docker, WSL2 and Airflow are deferred to Level 4.

## Development
- Run commands from the repository root with .\venv\Scripts\python.exe (Python 3.13).
- Install dependencies with .\venv\Scripts\python.exe -m pip install -r requirements.txt and verify with .\venv\Scripts\python.exe -m pip check.
- Keep requirements.txt in UTF-8. Update pins only for intentional dependency changes. SQLite is included with Python.
- Put loader modules in ingestion/ and tests in tests/. Use pathlib for portable paths. Avoid work at import time.

## Data and validation
- Treat data/raw/ as read-only input. Store generated SQLite files under data/processed/. Keep datasets, secrets and local databases out of Git.
- Validate headers and preserve identifiers as text. Report invalid rows and file errors without logging personal data.
- Use transactions and verify row counts. Test repeat runs, missing inputs and malformed rows with synthetic data and a temporary database.
- Run .\venv\Scripts\python.exe -m unittest discover -s tests and report the test count. Review git status and git diff before delivery.

## dbt
- Follow README.md for the two virtual environments. Keep dbt pins in dbt_project/requirements.txt.
- Use the wrapper from the repository root with `.\venv\Scripts\python.exe dbt_project/check_connection.py build`. A build replaces derived relations. Avoid concurrent ingestion.
- Keep raw sources read-only. Use source() in staging and ref() downstream. Document every model and column and test the grain, NULL rules and measures.
- Run live Python checks with RUN_POSTGRES_TESTS=1 on the initialized local database. Keep secrets, logs and generated docs outside Git.
