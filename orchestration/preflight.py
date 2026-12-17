"""Check the pinned input bytes before either loader writes."""
import hashlib
import json

from ingestion.validate import BASELINE, RAW, TABLES, csv_bytes


def check_sources():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    for table in TABLES:
        if hashlib.sha256(csv_bytes(table, RAW)).hexdigest() != baseline[table]["sha256"]:
            raise ValueError(f"Source snapshot mismatch for {table}")


if __name__ == "__main__":
    check_sources()
