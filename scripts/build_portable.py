"""Build deterministic, byte-identical skill and terminal archives from source."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src/hermes"
VERSION = runpy.run_path(str(SRC / "__init__.py"))["__version__"]
NAME = "Hermes_Portable_" + VERSION
SUPPORT = """SKILL.md README.md requirements.txt run.py operations.py contract.py reports.py
schemas/columns.json schemas/argos.json schemas/athena.json
references/agents.md references/contract.md examples/argos.js tests/smoke.py
examples/data/01_program.csv examples/data/02_si.csv examples/data/03_lum.csv
examples/data/04_ins.csv examples/data/05_inv.csv""".split()


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    files = {k: (ROOT / "portable" / k).read_bytes() for k in SUPPORT}
    for k in ("README.md", "references/contract.md", "examples/argos.js"):
        files[k] = files[k].replace(b"@VERSION@", VERSION.encode())
    for rel in (ROOT / "scripts/portable_engine.txt").read_text().splitlines():
        f = SRC / rel
        if (
            f.is_symlink()
            or not f.resolve().is_relative_to(SRC)
            or f.suffix not in {".py", ".csv"}
        ):
            raise ValueError(rel)
        files["hermes/" + rel] = f.read_bytes()
    files["manifest.json"] = (
        json.dumps(
            {
                "name": "hermes-argos",
                "version": VERSION,
                "input": "argos/1.0",
                "output": "athena/1.0",
                "sha256": {k: sha256(v).hexdigest() for k, v in files.items()},
            },
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode()
    target = out / (NAME + ".zip")
    with ZipFile(target, "w") as z:
        for k, v in sorted(files.items()):
            info = ZipInfo("hermes-argos/" + k)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, v, compress_type=ZIP_DEFLATED, compresslevel=9)
    content = target.read_bytes()
    (out / "hermes-argos.zip").write_bytes(content)
    print(
        json.dumps(
            dict(
                name=target.name,
                files=len(files),
                zip_bytes=len(content),
                raw_bytes=sum(map(len, files.values())),
                sha256=sha256(content).hexdigest(),
            )
        )
    )
    return target


if __name__ == "__main__":
    build(ROOT / "dist")
