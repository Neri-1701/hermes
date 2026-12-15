"""Compare a trusted checkout of the reference commit against an extracted build."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pandas as pd


def compare(reference, skill):
    data = skill / "examples/data"
    with tempfile.TemporaryDirectory() as work:
        legacy = Path(work) / "old"
        env = dict(os.environ, PYTHONPATH=str(reference / "src"))
        subprocess.run(
            [sys.executable, str(reference / "scripts/argos_quarter.py"), data, legacy],
            check=True,
            env=env,
            cwd=work,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [sys.executable, str(skill / "run.py"), "simulate", data, "--out", "new"],
            check=True,
            cwd=work,
            stdout=subprocess.DEVNULL,
        )
        result = json.loads((Path(work) / "new/result.json").read_text(encoding="utf8"))
        # Compare all original table fields except display month (localized to ISO).
        for name in ("demand", "stock", "movements", "lum"):
            old = pd.read_csv(
                legacy / (name + ".csv"), keep_default_na=False, dtype=str
            )
            new = pd.DataFrame(result[name])[old.columns]
            if "month" in old:
                old["month"] = old.month.map({"Enero": "2027-01", "Febrero": "2027-02"})
            for col in old:
                if pd.api.types.is_numeric_dtype(new[col]) and new[col].dtype != bool:
                    pd.testing.assert_series_equal(
                        pd.to_numeric(old[col]),
                        new[col],
                        check_dtype=False,
                        rtol=1e-12,
                        atol=1e-9,
                    )
                else:
                    pd.testing.assert_series_equal(old[col], new[col].astype(str))
            print(name, len(old), len(old.columns))
        # Same adapter, original service loaded in a separate interpreter.
        env["PYTHONPATH"] += os.pathsep + str(skill)
        code = """from contract import load,Path
from operations import reconcile
import hermes,json,sys
assert Path(hermes.__file__).resolve().is_relative_to(Path(sys.argv[2]))
print(json.dumps(reconcile(load(Path(sys.argv[1]))[1])))"""
        baseline = json.loads(
            subprocess.check_output(
                [sys.executable, "-c", code, data, reference], env=env, cwd=work
            )
        )
        current = json.loads(
            subprocess.check_output(
                [sys.executable, str(skill / "run.py"), "reconcile", data], cwd=work
            )
        )
        for name, rows in baseline.items():
            if current[name] != rows:
                raise ValueError(name + " mismatch")
            print(name, len(rows))


if __name__ == "__main__":
    compare(*(Path(x).resolve() for x in sys.argv[1:]))
