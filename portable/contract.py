"""Read the ARGOS exchange in memory. Never extract or import payloads."""

import csv
import io
import json
import re
import stat
import zipfile
from datetime import date
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIMIT = 128 * 1024**2
SCHEMA = "argos/1.0"
RESULT = "athena/1.0"
COLUMNS = json.loads((ROOT / "schemas/columns.json").read_text(encoding="utf8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def unique(items):
    result = dict(items)
    require(len(items) == len(result), "Duplicate JSON key")
    return result


def inputs(path):
    files = {}
    seen = set()
    total = 0

    def check(name, size):
        nonlocal total
        total += size
        require(len(seen) < 256 and total <= LIMIT, "Package exceeds limits")
        require(
            name.casefold() not in seen and len(name) <= 240, "Duplicate or long path"
        )
        seen.add(name.casefold())
        require(
            all(x not in ("", ".", "..") for x in name.rstrip("/").split("/"))
            and not re.search(r"[\\:\x00-\x1f]", name),
            "Unsafe path",
        )
        require(
            name in ("manifest.json", "tools/", "data/")
            or re.fullmatch(r"data/0[1-5]_[^/]+\.csv", name)
            or re.fullmatch(r"tools/Hermes_Portable_[0-9.]+\.zip", name),
            "Unexpected file: " + name,
        )

    if path.is_dir():
        nested = (path / "data").is_dir()
        folder = path / "data" if nested else path
        require(not folder.is_symlink(), "Linked folder")
        for f in folder.iterdir():
            if f.name == "manifest.json" and not nested:
                continue
            require(f.is_file() and not f.is_symlink(), "Unexpected directory or link")
            name = "data/" + f.name
            check(name, f.stat().st_size)
            files[name] = f.read_bytes()
        manifest = path / "manifest.json"
        if manifest.exists():
            require(
                not manifest.is_symlink() and manifest.is_file(), "Invalid manifest"
            )
            check(manifest.name, manifest.stat().st_size)
            files[manifest.name] = manifest.read_bytes()
    else:
        require(path.stat().st_size <= LIMIT, "ZIP too large")
        with zipfile.ZipFile(path) as z:
            for entry in z.infolist():
                name = entry.orig_filename
                check(name, entry.file_size)
                require(
                    not stat.S_ISLNK(entry.external_attr >> 16)
                    and not entry.flag_bits & 1
                    and entry.compress_type in (0, 8),
                    "Unsupported ZIP entry",
                )
                if not entry.is_dir():
                    files[name] = z.read(entry)
        require("manifest.json" in files, "Missing manifest")
    return files


def validate_manifest(files):
    if "manifest.json" not in files:
        return dict(
            schema=SCHEMA,
            source="folder",
            cutoff=None,
            warnings=["Missing manifest and cutoff"],
            missing=["cutoff"],
        )
    m = json.loads(files["manifest.json"], object_pairs_hook=unique)
    require(isinstance(m, dict) and m.get("schema") == SCHEMA, "Unsupported schema")
    for field in ("source", "cutoff"):
        require(isinstance(m.get(field), str) and m[field].strip(), "Missing " + field)
    require(
        date.fromisoformat(m["cutoff"]).isoformat() == m["cutoff"], "Invalid cutoff"
    )
    for field in ("warnings", "missing"):
        require(
            isinstance(m.get(field), list)
            and all(isinstance(s, str) for s in m[field]),
            "Invalid " + field,
        )
    require(not m["missing"], "Missing source fields: " + str(m["missing"]))
    contracts = m.get("contracts", {})
    require(
        isinstance(contracts, dict)
        and all(isinstance(v, str) and v.strip() for v in contracts.values()),
        "Invalid contracts",
    )
    require(
        m.get("files")
        == {k: digest(v) for k, v in files.items() if k.startswith("data/")},
        "File inventory or SHA-256 mismatch",
    )
    return m


def number(value):
    return bool(
        re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,6})?", value)
        and len(value) < 24
        and float(value.replace(",", "")) <= 1e9
    )


def load(path):
    import pandas as pd

    files = inputs(path)
    m = validate_manifest(files)
    frames = []
    sources = {}
    for prefix, columns in COLUMNS.items():
        rows = []
        sources[prefix] = {}
        names = sorted(k for k in files if k.startswith("data/" + prefix + "_"))
        require(names, "Missing CSV " + prefix)
        for name in names:
            reader = csv.reader(
                io.StringIO(files[name].decode("utf-8-sig"), newline=""), strict=True
            )
            header = next(reader, [])
            missing = set(columns) - set(header)
            require(
                not missing and len(header) == len(set(header)),
                f"{name}: duplicate or missing columns {sorted(missing)}",
            )
            for n, row in enumerate(reader, 2):
                require(
                    len(row) == len(header)
                    and all(
                        len(v) <= 8192
                        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", v)
                        for v in row
                    ),
                    f"{name}:{n} malformed row",
                )
                sources[prefix][len(rows) + 2] = [name, n]
                record = dict(zip(header, row))
                rows.append([record[c].strip() for c in columns])
                require(len(rows) <= 250000, "Too many records")
        frame = pd.DataFrame(rows, columns=columns, dtype=str)
        frame["line"] = frame.index + 2
        frames.append(frame)
    base, si, lum, quant, inv = frames
    require(len(base) and len(inv) and (len(quant) or len(lum)), "Incomplete package")
    for frame, cols in [
        (base, ["ID_REG", "EMBARCACION", "MES_PROGRAMA", "TIPO"]),
        (
            quant,
            [
                "_FOLIO_N",
                "DATA_PARTIDA",
                "DATA_DESCRIPCIONMATERIAL",
                "DATA_UNIDADMATERIAL",
            ],
        ),
        (lum, ["PARTIDA", "UM", "DESCRIPCIÓN SAP", "_MAT"]),
        (inv, ["_MAT", "UNIDAD MEDIDA BASE", "ALMACÉN", "TEXTO BREVE DE MATERIAL"]),
    ]:
        for c in cols:
            require(not frame[c].eq("").any(), "Empty " + c)
    require(
        base.ID_REG.is_unique and not base.ID_REG.str.contains(",").any(),
        "Invalid activity IDs",
    )
    require(not si.loc[si._SI.ne(""), "_SI"].duplicated().any(), "Duplicate SI")
    for v in base.MES_PROGRAMA:
        require(re.fullmatch(r"\d{4}-\d\d(-\d\d)?", v), "Invalid program date")
        date.fromisoformat(v + "-01" if len(v) == 7 else v)
    for frame, col in [
        (inv, "LIBRE UTILIZACIÓN"),
        (inv, "VALOR LIBRE UTIL."),
        (quant, "DATA_CANTIDAD"),
        (lum, "CANT. REQ."),
    ]:
        require(all(number(x) for x in frame[col]), "Invalid quantity or value: " + col)
    require(
        all(float(x.replace(",", "")) > 0 for x in quant.DATA_CANTIDAD),
        "Nonpositive demand",
    )
    require(
        not inv[["_MAT", "ALMACÉN", "ELEMENTO PEP", "LOTE"]]
        .apply(lambda c: c.str.upper())
        .duplicated()
        .any(),
        "Duplicate stock key",
    )
    require(
        not quant.duplicated(
            ["_CTO", "_FOLIO_N", "DATA_NODOCUMENTO", "DATA_PARTIDA"]
        ).any(),
        "Duplicate INS item or revision",
    )
    require(not lum.duplicated(COLUMNS["03"]).any(), "Duplicate LUM")
    for frame, col, um in [
        (inv, "LIBRE UTILIZACIÓN", "UNIDAD MEDIDA BASE"),
        (quant, "DATA_CANTIDAD", "DATA_UNIDADMATERIAL"),
        (lum, "CANT. REQ.", "UM"),
    ]:
        frame[col] = frame[col].str.replace(",", "", regex=False)
        require(
            all(
                float(q).is_integer()
                for q, u in zip(frame[col], frame[um])
                if u.upper().rstrip(".") in ("PZA", "PZAS", "PIEZAS", "PIEZA")
            ),
            "Fractional pieces",
        )
    return m, frames, sources, {k: digest(v) for k, v in sorted(files.items())}
