"""Make Kesar Kirana Stores' sales file: data/kirana_sales.csv.

SYNTHETIC DATA. Kesar Kirana Stores is a made-up grocery chain for the course.
No real shop, sale or price is in this file.

Shape: 3 stores x 6 items x 12 months of 2026 = 216 rows, one row per store, item and month.
Columns: date (first day of the month), store, item, units, amount_inr.

The random generator has a fixed seed, so every run writes the same file, byte for byte:
    python data/make_data.py
    git diff --exit-code data/kirana_sales.csv     # no change = reproducible
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

SEED = 2026
OUT = Path(__file__).resolve().parent / "kirana_sales.csv"

STORES = ["jayanagar", "indiranagar", "koramangala"]
# item -> (price per unit in rupees, typical units a month in one store). Made-up numbers.
ITEMS = {
    "rice": (62, 420),
    "atta": (48, 380),
    "dal": (140, 210),
    "sugar": (45, 300),
    "oil": (165, 190),
    "tea": (120, 150),
}
# A small festival bump: Diwali month (November 2026) sells more.
SEASON = {10: 1.10, 11: 1.25, 12: 1.05}


def make_rows(seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)            # our own generator: the seed fixes every number
    rows = []
    for month in range(1, 13):
        for store in STORES:
            for item, (price, base_units) in ITEMS.items():
                units = round(base_units * SEASON.get(month, 1.0) * rng.uniform(0.85, 1.15))
                rows.append({
                    "date": f"2026-{month:02d}-01",
                    "store": store,
                    "item": item,
                    "units": units,
                    "amount_inr": units * price,
                })
    return rows


def write_csv(rows: list[dict], path: Path = OUT) -> None:
    # newline="" stops Windows adding a blank line between rows; "\n" keeps the file the same on any OS.
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "store", "item", "units", "amount_inr"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    rows = make_rows()
    write_csv(rows)
    print(f"wrote {len(rows)} rows to {OUT}")
