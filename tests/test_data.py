import csv
import importlib.util
from pathlib import Path

from app import data

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "kirana_sales.csv"


def test_all_rows_load_with_numbers():
    assert len(data.ROWS) == 216  # 3 stores x 6 items x 12 months
    first = data.ROWS[0]
    assert isinstance(first["units"], int) and isinstance(first["amount_inr"], int)
    assert first["month"] == "2026-01"


def test_lists_of_items_stores_months():
    assert data.items() == ["atta", "dal", "oil", "rice", "sugar", "tea"]
    assert len(data.stores()) == 3
    assert data.months()[0] == "2026-01" and data.months()[-1] == "2026-12"


def test_total_matches_a_sum_by_hand():
    # Add up March rice with the plain csv module, not with our code.
    units = amount = 0
    with CSV_PATH.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["item"] == "rice" and r["date"].startswith("2026-03"):
                units += int(r["units"])
                amount += int(r["amount_inr"])
    got = data.total_sales(item="rice", month="2026-03")
    assert got == {"units": units, "amount_inr": amount, "rows": 3}


def test_no_filters_means_everything():
    assert data.total_sales()["rows"] == 216


def test_csv_is_reproducible(tmp_path):
    # Load data/make_data.py as a module, write a fresh copy, compare the bytes.
    spec = importlib.util.spec_from_file_location("make_data", ROOT / "data" / "make_data.py")
    make_data = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_data)
    fresh = tmp_path / "again.csv"
    make_data.write_csv(make_data.make_rows(), fresh)
    assert fresh.read_bytes() == CSV_PATH.read_bytes()
