"""Shared file checks for exploration and ingestion."""
from zipfile import ZipFile
from pathlib import Path

# The largest file in this snapshot is 61 MB uncompressed.
MAX_CSV_BYTES = 128 * 1024 * 1024
RAW = Path(__file__).resolve().parents[1] / "data/raw"
TABLES = ("customers", "sellers", "products", "category_translation", "orders",
          "order_items", "order_payments", "order_reviews", "geolocation")


def source_path(table, raw):
    name = ("product_category_name_translation.csv" if table == "category_translation"
            else f"olist_{table}_dataset.csv")
    csv = raw / name
    archive = raw / (name + ".zip")
    if csv.exists() and archive.exists():
        raise ValueError(f"Ambiguous input for {name}")
    if csv.is_file():
        path = csv
        size = csv.stat().st_size
    elif archive.is_file():
        path = archive
        with ZipFile(path) as z:
            if z.namelist() != [name]:
                raise ValueError(f"Expected only {name} in {archive.name}")
            size = z.getinfo(name).file_size
    else:
        raise FileNotFoundError(f"Missing {name} or {name}.zip")

    if size > MAX_CSV_BYTES:
        raise ValueError(f"{name} exceeds the 128 MiB snapshot safety limit")
    return path, name, size
