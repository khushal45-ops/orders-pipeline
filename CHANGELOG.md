# Changelog

## v0.4.0 — 2026-12-17

### Local orchestration with Prefect

- Run validation, reconciliation, dbt and analytics from one Windows command. The normal flow reuses both raw snapshots. The deployment never reloads raw data. Use the standalone CLI with `--refresh` for a full reload.
- Inspect task timing and failure summaries through a loopback-only dashboard. Prefect history uses a separate SQLite database.
- Register a paused daily deployment for 08:00 Asia/Kolkata. One daily attempt, a 15-minute start window and a shared process lock limit duplicate execution.
- Retry temporary connection failures with bounded backoff. Stop timed-out command trees and use read-only recovery checks before deciding whether to repair a snapshot.

### Upgrade from v0.3.0

Keep the existing databases, application and dbt environments. Install the [isolated Prefect environment](README.md#prefect-on-windows), run the smoke test and preview the plan. No schema migration or raw reload is required. The optional server and runner must stay active on an awake laptop. Scheduling requires explicit activation.

See the [verification record](docs/PRD.md#level-4--native-windows-prefect) and [recovery instructions](README.md#reliability-and-recovery). Independent database commits and partially completed dbt builds still require operator review after interruptions.

## v0.3.0

Added dbt staging and intermediate views, dimensional tables, business reporting and data tests.

## v0.2.0

Added PostgreSQL COPY ingestion, reconciliation with SQLite, analytical SQL and measured indexing improvements.

## v0.1.0

Established Python and SQLite ingestion, source validation and reference analytics.
