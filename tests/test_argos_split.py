"""Stock row numbers are local to each CSV, never global identifiers."""
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def test_inventory_split_preserves_each_lot(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(ROOT / "portable/examples/data", data)
    inv = data / "05_inv.csv"
    header, x, y = inv.read_bytes().splitlines(keepends=True)
    inv.write_bytes(header + x)
    (data / "05_more.csv").write_bytes(header + y)
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(ROOT / "scripts/argos_quarter.py"),
                    str(data), str(out)], check=True)
    assert set(pd.read_csv(out / "stock.csv").mat) == {"X", "Y"}
