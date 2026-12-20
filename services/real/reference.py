"""Dated public benchmark records; no quote fabrication or automatic repricing."""
import csv
import math
from pathlib import Path
from urllib.parse import urlparse

REFERENCE_FILE = Path(__file__).resolve().parents[2] / "data" / "reference_prices.csv"


def reference_prices(path=REFERENCE_FILE):
    rows = []
    try:
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    price = float(row["price"])
                    if not math.isfinite(price) or price <= 0:
                        continue
                    if urlparse(row["source_url"]).scheme != "https":
                        continue
                    if not row["date_collected"] or not row["count_spec"]:
                        continue
                    per_kg = price / 4.5359237 if row["unit"] == "10 lb" else price if row["unit"] == "kg" else None
                    rows.append({**row, "price": price, "price_per_kg": round(per_kg, 2) if per_kg is not None else None})
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return rows
