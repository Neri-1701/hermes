"""Build a self-contained HTML for human validation of every Hermes assignment.

Usage: python scripts/argos_validation.py <argos_package_dir> <output.html>

Reruns the quarter simulation into a temporary folder (no SAP writes), takes every
partida that Hermes supplied from inventory (same-code reassignment or substitute code),
and embeds required vs supplied data, with Hermes' parsed attributes on both sides.
"""

import contextlib
import io
import json
import runpy
import sys
import tempfile
from pathlib import Path

PKG, HTML = sys.argv[1], Path(sys.argv[2])
TEMPLATE = Path(__file__).with_name("argos_validation_template.html")

with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
    sys.argv = ["argos_quarter.py", PKG, tmp]
    g = runpy.run_path(str(Path(__file__).with_name("argos_quarter.py")))

D, W, descmap, parse, stock = g["D"], g["W"], g["descmap"], g["parse"], g["stock"]
KIND = {"Reasignación SAP": "Reasignación", "Alternativa Hermes": "Sustituto"}


def fmt(v):
    if isinstance(v, bool):
        return "Sí" if v else "No"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (list, tuple, set)):
        return ", ".join(fmt(x) for x in v)
    return str(v)


def attrs(text):
    if not text:
        return "", {}
    p = parse(text)
    return p.family.value, {k: fmt(v) for k, v in p.attributes.items() if v not in (None, "", [], ())}


def r6(x):
    return round(float(x), 6)


rows = []
H = W[W.stage.isin(KIND)]
dem = D.set_index("id")
for (rid, stage), g in H.groupby(["id", "stage"], sort=False):
    d = dem.loc[rid]
    sup_codes = list(dict.fromkeys(g.mat))
    sup_long = descmap.get(sup_codes[0], "")
    sup_short = g.desc.iloc[0]
    fam_r, a_r = attrs(d.desc)
    fam_s, a_s = attrs(sup_long or sup_short)
    rows.append(
        dict(
            uid=f"{rid}|{KIND[stage]}",
            id=rid,
            kind=KIND[stage],
            month=d.month,
            ship=d.ship,
            key=d.key,
            acts=d.ids,
            tax=d.tax,
            type=d.type,
            rmat=d.mat,
            rdesc=d.desc,
            um=d.um,
            rqty=r6(d.qty),
            lum=r6(d["first"]),
            left=r6(d.left),
            result=d.result,
            lumstage=d.stage,
            src=f"{d.source} filas {d.refs}" if d.refs else d.source,
            rfam=fam_r,
            rattr=a_r,
            smat=", ".join(sup_codes),
            sshort=sup_short,
            slong=sup_long,
            sfam=fam_s,
            sattr=a_s,
            sqty=r6(g.used.sum()),
            sval=round(float(g.val.sum()), 2),
            sig=f"{', '.join(sup_codes)}|{r6(g.used.sum()):g}",
            ndiff=sorted(k for k, v in a_r.items() if k in a_s and a_s[k] != v),
            lots=[
                dict(wh=m.wh, pep=m.pep, lot=m.lot, qty=r6(m.used), line=int(m.line), after=r6(m.after))
                for m in g.itertuples()
            ],
        )
    )

order = {"Sustituto": 0, "Reasignación": 1}
months = {"Enero": 1, "Febrero": 2, "Marzo": 3}
rows.sort(key=lambda r: (order[r["kind"]], not r["ndiff"], months.get(r["month"], 9), r["ship"], r["key"], r["id"]))
payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/[]", payload)
HTML.write_text(html, encoding="utf-8")
print(len(rows), "partidas", sum(r["kind"] == "Sustituto" for r in rows), "sustitutos", HTML)
