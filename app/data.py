"""The data layer: read the sales file ONCE, at import, then answer from memory.

Why once? Reading the file on every request is slow and a request could see a
half-written file. 216 rows fit easily in memory, and they never change while
the app runs.
"""

import csv
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "kirana_sales.csv"


def load_rows(path: Path = DATA_PATH) -> list[dict]:
    """Read the CSV into a list of dicts with real numbers and a month like 2026-03."""
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            rows.append(
                {
                    "date": r["date"],
                    "month": r["date"][:7],  # "2026-03-01" -> "2026-03"
                    "store": r["store"],
                    "item": r["item"],
                    "units": int(r["units"]),  # the CSV gives text; we want numbers
                    "amount_inr": int(r["amount_inr"]),
                }
            )
    return rows


ROWS = load_rows()  # runs once, when the module is first imported


def items() -> list[str]:
    return sorted({r["item"] for r in ROWS})


def stores() -> list[str]:
    return sorted({r["store"] for r in ROWS})


def months() -> list[str]:
    return sorted({r["month"] for r in ROWS})


def total_sales(item: str | None = None, store: str | None = None, month: str | None = None) -> dict:
    """Add up the rows that match every filter given. None means 'any'."""
    matched = [
        r
        for r in ROWS
        if (item is None or r["item"] == item)
        and (store is None or r["store"] == store)
        and (month is None or r["month"] == month)
    ]
    return {
        "units": sum(r["units"] for r in matched),
        "amount_inr": sum(r["amount_inr"] for r in matched),
        "rows": len(matched),
    }
