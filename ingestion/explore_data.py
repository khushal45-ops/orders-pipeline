"""Profile Olist inputs without extracting archives or writing a database."""
from pathlib import Path
if __package__:
    from .sources import source_path
else:
    from sources import source_path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
REPORT = ROOT / "docs/data_dictionary.md"
CATEGORY = "product_category_name"
KEYS = {
    "customers": "customer_id",
    "orders": "order_id",
    "order_items": "order_id order_item_id",
    "order_payments": "order_id payment_sequential",
    "order_reviews": "review_id order_id",
    "products": "product_id",
    "sellers": "seller_id",
    "category_translation": CATEGORY,
    "geolocation": "",
}
LINKS = [
    ("orders", "customers", "customer_id"),
    ("order_items", "products", "product_id"),
    ("order_items", "sellers", "seller_id"),
    ("products", "category_translation", CATEGORY),
    *((table, "orders", "order_id") for table in
      ("order_items", "order_payments", "order_reviews")),
]


def read_source(table):
    path, name, size = source_path(table, RAW)
    columns = pd.read_csv(path, nrows=0).columns
    required = set(KEYS[table].split())
    required.update(key for child, _, key in LINKS if child == table)
    if table in ("customers", "sellers", "geolocation"):
        required.add(table.rstrip("s") + "_zip_code_prefix")
    if required.difference(columns):
        raise ValueError(f"{name} missing columns {sorted(required.difference(columns))}")
    types = {c: "string" for c in columns if c.endswith(("_id", "_zip_code_prefix"))}
    frame = pd.read_csv(path, dtype=types, keep_default_na=False, na_values=[""],
                        low_memory=False, on_bad_lines="error")
    return frame, name, size, path.stat().st_size


def describe(table, df):
    keys = KEYS[table].split()
    lines = [f"## {table}", ""]
    if keys:
        missing = df[keys].isna().any(axis=1).sum()
        repeats = df.duplicated(keys).sum()
        status = "Pass" if not (missing or repeats) else "Fails"
        lines.append(f"Candidate primary key `{', '.join(keys)}` — {status}. "
                     f"{missing:,} incomplete rows and {repeats:,} repeats after the first.")
    else:
        lines.append("No natural primary key proposed. Use a generated row ID if needed.")
    lines += ["", "| Column | pandas type | Missing | Distinct nonblank |",
              "|---|---|---:|---:|"]
    for col, series in df.items():
        lines.append(f"| {col} | {series.dtype} | {series.isna().sum():,} | "
                     f"{series.nunique():,} |")
    return lines + [""]


def main():
    frames = {}
    summary = ["# Olist data dictionary", "",
               "Run `venv/Scripts/python.exe ingestion/explore_data.py` to refresh.",
               "Table names match the SQLite schema. Disk size includes any ZIP compression. "
               "Empty fields count as missing. IDs and postal prefixes are text. "
               "Dates remain strings. Duplicates count extra identical parsed rows.", "",
               "| SQLite table | CSV | CSV bytes | Disk bytes | Rows | Columns | Missing cells | Duplicates |",
               "|---|---|---:|---:|---:|---:|---:|---:|"]
    details = []
    for table in KEYS:
        df, name, size, disk = read_source(table)
        frames[table] = df
        summary.append(f"| {table} | {name} | {size:,} | {disk:,} | {len(df):,} | "
                       f"{len(df.columns)} | {df.isna().sum().sum():,} | {df.duplicated().sum():,} |")
        details.extend(describe(table, df))

    summary += ["", "## Relationships", "",
                "A foreign key links a child row to its parent. Both tables use the column shown. "
                "Unmatched counts exclude blanks. The last column counts parents without children.", "",
                "| Child | Parent | Candidate foreign key | Blank | Unmatched rows | Unmatched distinct keys | Parents without children |",
                "|---|---|---|---:|---:|---:|---:|"]
    for child, parent, key in LINKS:
        values = frames[child][key]
        targets = frames[parent][key]
        unmatched = values[values.notna() & ~values.isin(targets)]
        summary.append(f"| {child} | {parent} | {key} | {values.isna().sum():,} | "
                       f"{len(unmatched):,} | {unmatched.nunique():,} | "
                       f"{(~targets.isin(values)).sum():,} |")
    summary += ["", "Use customer_id to connect an order to its customer record. "
                "Use customer_unique_id to recognize repeat buyers. "
                "Items link orders to products and sellers. Payments and reviews also belong to orders. "
                "Aggregate each child table by order before combining totals to avoid double counting.",
                "", "Postal prefixes repeat in geolocation. A direct join can multiply rows. "
                "Use a unique prefix lookup for geographic analysis.", ""]
    prefixes = frames["geolocation"]["geolocation_zip_code_prefix"]
    for table in ("customers", "sellers"):
        codes = frames[table][table[:-1] + "_zip_code_prefix"]
        summary.append(f"- {table} has {(~codes.isin(prefixes)).sum():,} rows without a matching prefix.")
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(summary + [""] + details), encoding="utf-8")
    print("\n".join(summary))


if __name__ == "__main__":
    main()
