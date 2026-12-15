"""Synthetic only. Check the shipped bytes in addition to source adapters."""

import csv
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import zipfile

import jsonschema
import openpyxl
import pytest

from hermes.domain.materials import MaterialFamily
from hermes.services.material_parsing.catalog import POLICIES

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "portable"
sys.path.insert(0, str(PORT))
from contract import load
from operations import simulate, audit, reconcile

build = runpy.run_path(str(ROOT / "scripts/build_portable.py"))["build"]


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "input"
    shutil.copytree(PORT / "examples/data", folder)
    return folder


def edit(data, prefix, col, value):
    path = next(data.glob(prefix + "*"))
    rows = list(csv.reader(path.read_text().splitlines()))
    rows[1][rows[0].index(col)] = value
    with path.open("w", newline="") as f:
        csv.writer(f).writerows(rows)


def calc(data, months=None):
    m, f, *_ = load(data)
    return simulate(f, m, months)


def package(data, **changes):
    files = {"data/" + p.name: p.read_bytes() for p in data.iterdir()}
    manifest = {
        "schema": "argos/1.0",
        "cutoff": "2026-12-15",
        "source": "demo",
        "warnings": [],
        "missing": [],
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
    }
    manifest.update(changes)
    path = data.parent / "package.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr(
            "tools/" + build(data.parent / "dist").name,
            (data.parent / "dist/hermes-argos.zip").read_bytes(),
        )
    return path, manifest


def test_policy_freeze():
    assert len(MaterialFamily) - 1 == 36
    assert sum(p.review for p in POLICIES.values()) == 19


@pytest.mark.parametrize(
    "value", ["-1", "1e50", "NaN", "inf", "1,5", "1.1", "", "0", "2.0000001"]
)
def test_bad_qty(data, value):
    edit(data, "04", "DATA_CANTIDAD", value)
    with pytest.raises(ValueError):
        load(data)


@pytest.mark.parametrize(
    "name",
    [
        "../x",
        "/x",
        "data/../05_x.csv",
        "C:/x",
        "data\\x",
        "tools/run.py",
        "data/05_INV.csv",
    ],
)
def test_zip_paths(data, name):
    path, _ = package(data)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr(name, "bad")
    with pytest.raises(ValueError):
        load(path)


@pytest.mark.parametrize(
    "changes",
    [
        {"schema": "argos/2"},
        {"missing": ["SAP"]},
        {"files": {}},
        {"cutoff": "2026-02-30"},
    ],
)
def test_manifest(data, changes):
    with pytest.raises(ValueError):
        load(package(data, **changes)[0])


def test_incomplete_corrupt(data):
    path = data / "01_program.csv"
    with pytest.raises(zipfile.BadZipFile):
        load(path)
    path.write_text("ID_REG\n1")
    with pytest.raises(ValueError, match="columns"):
        load(data)
    path.unlink()
    with pytest.raises(ValueError, match="Missing CSV"):
        load(data)


def test_duplicate(data):
    path = data / "05_inv.csv"
    path.write_bytes(path.read_bytes() + path.read_bytes().splitlines(keepends=True)[1])
    with pytest.raises(ValueError, match="Duplicate stock"):
        load(data)


def test_ambiguity(data):
    edit(data, "04", "DATA_DESCRIPCIONMATERIAL", "ESPARRAGO SIN DATOS")
    r = calc(data)
    assert r["demand"][0]["block"] and not r["demand"][0]["full"]


def test_units(data):
    edit(data, "04", "DATA_UNIDADMATERIAL", "M")
    assert not calc(data)["demand"][0]["full"]
    assert not reconcile(load(data)[1])["matches"][0]["cantidad_asignada"]


def test_exhaustion_and_priority(data):
    edit(data, "05", "LIBRE UTILIZACIÓN", "1")
    r = calc(data)
    assert [d["full"] for d in r["demand"]] == [0, 1]
    assert r["movements"][0]["stage"] == "LUM recibida"
    assert sum(d["alt"] for d in r["demand"]) == 1
    assert all(x["status"] == "pending_engineering" for x in r["substitutes"])
    assert all(x["scenario_remaining"] >= 0 for x in r["stock"])
    r["movements"] *= 2
    with pytest.raises(ValueError):
        audit(r)


def test_no_eligible(data):
    edit(data, "05", "ALMACÉN", "HOLD")
    edit(data, "05", "LIBRE UTILIZACIÓN", "0")
    r = calc(data)
    assert not any(x["full"] for x in r["demand"])


def test_stable_period(data):
    r = calc(data)
    assert r["demand"][1]["item_id"] == calc(data, ["2027-02"])["demand"][0]["item_id"]
    with pytest.raises(ValueError):
        calc(data, ["2029-12"])


def test_empty_lum(data):
    path = data / "03_lum.csv"
    path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    assert len(calc(data)["demand"]) == 2


def test_distribution(data, tmp_path):
    original = {f: f.read_bytes() for f in data.iterdir()}
    path, m = package(data)
    for name, obj in [("argos", m)]:
        jsonschema.validate(
            obj, json.loads((PORT / f"schemas/{name}.json").read_text())
        )
    first = build(tmp_path / "one")
    second = build(tmp_path / "two")
    assert first.read_bytes() == second.read_bytes() and first.stat().st_size < 1000000
    with zipfile.ZipFile(first) as z:
        assert all("/ui/" not in n and "__pycache__" not in n for n in z.namelist())
        z.extractall(tmp_path)
    skill = tmp_path / "hermes-argos"
    guard = tmp_path / "sitecustomize.py"
    guard.write_text("""import sys
def guard(event,args):
    if event.startswith("socket.") or (event=="import" and args[0].startswith("PySide6")):
        raise RuntimeError("Offline test")
sys.addaudithook(guard)
""")

    def run(*args, ok=True):
        proc = subprocess.run(
            [sys.executable, str(skill / "run.py"), *args],
            cwd=tmp_path,
            env=dict(os.environ, PYTHONPATH=str(tmp_path)),
            capture_output=True,
            text=True,
        )
        assert proc.returncode == (0 if ok else 2), proc.stderr
        return json.loads(proc.stdout if ok else proc.stderr)

    run("selftest")
    run("validate", path)
    run("simulate", path, "--out", "results")
    out = tmp_path / "results"
    result = json.loads((out / "result.json").read_text())
    jsonschema.validate(result, json.loads((PORT / "schemas/athena.json").read_text()))
    assert result["confirmed"] == []
    assert result["demand"] == calc(data)["demand"]
    assert run("reconcile", data)["matches"] == reconcile(load(data)[1])["matches"]
    assert run("search", data, result["demand"][0]["desc"])["candidates"]
    assert run("parse", result["demand"][0]["desc"])["family"] == "ESPARRAGOS"
    assert all(f.read_bytes() == v for f, v in original.items())
    run("simulate", path, "--out", "results", ok=False)
    if shutil.which("node"):
        js = (
            (skill / "examples/argos.js").read_text()
            + """
const m=JSON.parse(process.argv[1]);
const r=JSON.parse(require('fs').readFileSync('results/result.json'));
if(previewHermes(m,r).length!==2)throw Error('preview');
r.confirmed.push('forbidden');
let blocked=false;
try {previewHermes(m,r);} catch(e){blocked=true;}
if(!blocked)throw Error('confirmation');
"""
        )
        mock = (skill / "examples/argos.js").read_text() + (
            ROOT / "tests/drive_mock.js"
        ).read_text()
        subprocess.run(["node", "-e", mock], cwd=tmp_path, check=True)
        subprocess.run(["node", "-e", js, json.dumps(m)], cwd=tmp_path, check=True)
    (skill / "README.md").write_text("tampered")
    run("verify", ok=False)


def test_inert_text(data, tmp_path):
    from reports import export

    edit(data, "05", "TEXTO BREVE DE MATERIAL", "=1+1")
    edit(data, "05", "LOTE", "</td><script>alert(1)</script>")
    result = calc(data)
    result.update(
        version="test",
        run_id="demo",
        timestamp="",
        hashes={},
        parameters={},
        dependencies={},
        warnings=[],
        cutoff=None,
    )
    export(tmp_path, result)
    book = openpyxl.load_workbook(tmp_path / "detail.xlsx")
    assert not any(c.data_type == "f" for s in book for row in s for c in row)
    assert "<script>alert" not in (tmp_path / "validation.html").read_text()


def test_conflicting_catalog_cannot_supply(data):
    edit(
        data,
        "05",
        "TEXTO BREVE DE MATERIAL",
        'ESPARRAGO ASTM A193/A193M GRADO B7, DE 3/4" DE DIAMETRO NOMINAL X 8" DE LONGITUD',
    )
    r = calc(data)
    assert not any(d["full"] for d in r["demand"])
    assert all(d["block"] for d in r["demand"])


def test_project_stock_requires_release(data):
    edit(data, "05", "ALMACÉN", "PROY")
    r = calc(data)
    assert all(m["requires_pep_release"] for m in r["movements"] if m["mat"] == "X")
    assert all(d["small"] == 0 for d in r["demand"])


def test_review_family_stays_blocked(data):
    edit(
        data,
        "04",
        "DATA_DESCRIPCIONMATERIAL",
        'VALVULA DE COMPUERTA DE 3/4" EXTREMOS ROSCADOS, CLASE 800, ASTM A105, TRIM 8',
    )
    r = calc(data)
    assert r["demand"][0]["block"] and not r["demand"][0]["full"]


def test_shadow_never_changes_policies():
    evaluate = runpy.run_path(str(ROOT / "scripts/evaluate_families.py"))["evaluate"]
    before = POLICIES.copy()
    rows = [
        dict(
            id=str(i),
            family="VALVULAS",
            label=label,
            request="VALVULA",
            stock="VALVULA",
            unit="PZA",
            stock_unit="PZA",
            variation="missing trim",
        )
        for i, label in enumerate(["positive", "negative", "ambiguous"])
    ]
    result = evaluate(rows)["VALVULAS"]
    assert result["total"] == 3 and result["fn"] == 1 and result["ambiguous"] == 1
    assert result["precision"] is None and result["recall"] == 0
    assert before == POLICIES
