"""Run the portfolio queries against the committed SQLite database."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter

SQL = Path(__file__).resolve().with_name("queries.sql")
DATABASE = SQL.parents[1] / "data/processed/orders.db"


def run_queries(db):
    results = []
    statement = ""
    for line in SQL.read_text(encoding="utf-8").splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            cursor = db.execute(statement)
            names = [column[0] for column in cursor.description]
            results.append([dict(zip(names, row)) for row in cursor])
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete SQL at the end of queries.sql")
    return results


if __name__ == "__main__":
    start = perf_counter()
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        results = run_queries(db)
    output = DATABASE.with_name("analytics_results.json")
    report = json.dumps(results, indent=2)
    output.write_text(report + "\n", encoding="utf-8")
    print(report)
    print(f"{len(results)} queries in {perf_counter() - start:.2f} seconds. Saved {output}")
