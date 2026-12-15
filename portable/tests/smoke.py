"""Run from any directory with Python and the two portable dependencies."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory() as work:

    def run(*args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, str(root / "run.py"), *args], cwd=work
            )
        )

    print(run("selftest"))
    run("simulate", root / "examples/data", "--out", "result")
    result = json.loads((Path(work) / "result/result.json").read_text(encoding="utf8"))
    if (
        result["confirmed"]
        or result["audit"]["checked_moves"] != 3
        or result["shortages"][0]["left"] != 1
    ):
        raise ValueError("Incorrect coverage")
