"""Simulate Q1 2027 fleet coverage from one ARGOS snapshot, without writes to SAP."""

from collections import defaultdict, Counter
from pathlib import Path
from functools import lru_cache
import json, re, sys
import pandas as pd
from hermes.services import MaterialParser
from hermes.services.reconciliation import ReconciliationService, _InventoryRecord, _index_key

P, OUT = map(Path, sys.argv[1:3])
OUT.mkdir(exist_ok=True, parents=True)


def read(n):
    return pd.concat(
        [
            pd.read_csv(file, dtype=str, keep_default_na=False).assign(
                line=lambda x: x.index + 2
            )
            for file in sorted(P.glob(f"0{n}_*.csv"))
        ],
        ignore_index=True,
    )


base, si, lum, quant, inv = map(read, range(1, 6))
months = {"2027-01": "Enero", "2027-02": "Febrero", "2027-03": "Marzo"}
a = base[base.MES_PROGRAMA.str[:7].isin(months)].copy()
assert a.ID_REG.is_unique
a["month"] = a.MES_PROGRAMA.str[:7].map(months)
a["status"] = ""
a.loc[a.ESTATUS_A_BORDO.isin(["TERMINADA", "CANCELADA"]), "status"] = "Cerrada"
a.loc[a.ESTATUS_SI.eq("NO REQUIERE CUANTIFICACIÓN"), "status"] = "No requiere cuantificación"
a.loc[a.FUERA_DE_PROGRAMA.eq("SI"), "status"] = "Fuera de programa"
a["folio"] = a.PTE_FOLIO
sm = si[si._SI.ne("")].drop_duplicates("_SI", keep=False).set_index("_SI")._FOLIO_N
assert not (
    a.folio.ne("") & a.SOLICITUD_SI.isin(sm.index) & a.folio.ne(a.SOLICITUD_SI.map(sm))
).any()
# Never charge a HIM list to preventive work sharing its folio.
him = set(base.loc[base.TIPO.eq("HIM") & base.PTE_FOLIO.ne(""), "PTE_FOLIO"])
a.loc[a.folio.isin(him) & a.TIPO.eq("MANTENIMIENTO PREVENTIVO") & a.status.eq(""), "status"] = (
    "Validar folio compartido con HIM"
)
a["key"] = a.folio.where(a.folio.ne(""), a.ID_REG)
a = a.sort_values(["MES_PROGRAMA", "ID_REG"])
active = a[a.status.eq("")]
meta = {}
for key, g in active.groupby("key", sort=False):
    r = g.iloc[0]
    assert g.EMBARCACION.nunique() == 1
    meta[key] = dict(
        month=r.month,
        ship=r.EMBARCACION,
        ids=", ".join(g.ID_REG),
        type=r.TIPO,
        tax=" / ".join(g.TAXONOMIA),
        date=r.MES_PROGRAMA,
        folio=r.folio,
    )
print("activities", len(a), a.status.value_counts().to_dict(), len(meta))


def norm(x):
    return re.sub("[^A-Z0-9]", "", x.upper())


def unit(x):
    x = x.strip().upper().rstrip(".")
    return {"ML": "M", "JUEGO": "JGO", "M²": "M2"}.get(x, x)


def num(x):
    return float(x.replace(",", "").strip() or 0)


def join(seq):
    return ", ".join(dict.fromkeys(str(v) for v in seq if str(v)))


def dump(name, rows):
    df = pd.DataFrame(rows)
    df.to_csv(OUT / (name + ".csv"), index=False, encoding="utf-8-sig")
    return df


# Material supplies only. Remove work, installation and inspection, including services with a code.
service = r"^(?:CORTE |OBTURACION|CERTIFICACION|ASISTENCIA|SERVICIO|TRAMITE|RENTA |MOVILIZACION|DESMOVILIZACION|INSTALACION|MONTAJE|PREFABRICADO|ALINEACION|PROTECCION|CIERRE|INSPECC|DESMANTELAMIENTO|PRUEBA|RECORRIDO|APLICACION|LIMPIEZA|VAPORIZADO|RETIRO|LAVADO|HABILITADO|DISEÑO|MEDICION|ULTRASONIDO|TRABAJOS|RELEVADO|EQUIPO |APOYO |RECUBRIMIENTO GALVANIZADO|SUMINISTRO Y ACARREO)"
Q = quant[quant._FOLIO_N.isin(meta)].copy()
Q["reason"] = ""
Q.loc[Q.DATA_DESCRIPCIONMATERIAL.str.strip().str.upper().str.match(service), "reason"] = (
    "Trabajo o servicio"
)
Q.loc[Q.DATA_ESTATUSBPM.eq("Cancelado"), "reason"] = "Cancelada"
Q.loc[Q.DATA_CANTIDAD.map(num) <= 0, "reason"] = "Sin cantidad positiva"
Q.loc[Q.duplicated([c for c in quant if c != "line"]) & Q.reason.eq(""), "reason"] = (
    "Repetición idéntica"
)
print("Q", len(Q), Q.reason.value_counts().to_dict())
dump(
    "excluidas",
    Q[Q.reason.ne("")][
        ["_CTO", "line", "_FOLIO_N", "DATA_CODIGOTEMP", "DATA_PALABRACLAVE", "reason"]
    ],
)
Q = Q[Q.reason.eq("")].copy()
Q["u"] = Q.DATA_UNIDADMATERIAL.map(unit)
Q["item"] = Q._MAT.where(Q._MAT.ne(""), Q.DATA_DESCRIPCIONMATERIAL.str.strip().str.upper())
Q["qty"] = Q.DATA_CANTIDAD.map(num)
lines = []
for (key, item, u), g in Q.groupby(["_FOLIO_N", "item", "u"], sort=False):
    r = g.iloc[0]
    lines.append(
        dict(
            key=key,
            mat=r._MAT,
            um=u,
            qty=round(g.qty.sum(), 6),
            desc=r.DATA_DESCRIPCIONMATERIAL,
            source="INS " + r._CTO,
            refs=join(g.line),
            parts=join(g.DATA_PARTIDA),
            docs=join(g.DATA_NODOCUMENTO),
            rev=join(g.DATA_NOREVISION),
            state=join(g.DATA_ESTATUSBPM),
            multi=g.DATA_DESCRIPCIONMATERIAL.str.strip().nunique() > 1,
        )
    )
qkeys = set(Q._FOLIO_N)
print("demand", len(lines), len(qkeys), "no code", sum(not d["mat"] for d in lines))
# LUM may use umbrella PTEs. Require exact taxonomy, type, contract and quarter for fallback.
ctype = {
    "HIM": "HIM",
    "Req. Oper.": "REQUERIMIENTO OPERATIVO",
    "MPL": "MANTENIMIENTO PREVENTIVO",
    "Anomalía": "ANOMALIA",
}
cto = {"N": "801", "A": "815", "I": "819"}
shipcto = {
    "ATLANTIS": "815",
    "ARTEMIS": "815",
    "OLYMPUS": "815",
    "IOLAIR": "819",
    "HERCULES": "819",
    "NEPTUNO": "801",
}
tax = defaultdict(set)
for r in active.itertuples():
    tax[shipcto[r.EMBARCACION], norm(r.TAXONOMIA), r.TIPO].add(r.key)
qcodes = {(d["key"], d["mat"], d["um"]) for d in lines}
L = []
for r in lum.to_dict("records"):
    k = r["_FOLIO_N"]
    typ = ctype.get(r["TIPO DE MAT."], "")
    quarter = r["MES HIMS"] in {"ENE27", "FEB27", "MAR27"}
    if k not in meta and not quarter:
        continue
    key = ""
    method = "Sin enlace"
    if (
        k in meta
        and shipcto[meta[k]["ship"]] == r["_CTO"]
        and (not typ or typ == meta[k]["type"])
    ):
        key = k
        method = "Folio"
    elif quarter and not k.startswith("LEV-"):
        cand = set()
        for c in ["_HIMS_N", "_UDC_N"]:
            if norm(r[c]):
                cand.update(tax[r["_CTO"], norm(r[c]), typ])
        if len(cand) == 1:
            key = cand.pop()
            method = "UDC y tipo"
        elif not cand and typ:
            moved = {
                kk
                for (ct, t, ty), ks in tax.items()
                if t == norm(r["_HIMS_N"]) and ty == typ
                for kk in ks
            }
            if len(moved) == 1:
                candidate = moved.pop()
                if (candidate, r["_MAT"], unit(r["UM"])) in qcodes:
                    key = candidate
                    method = "UDC y SAP entre contratos"
    if r["ESTATUS"] == "Cancelado":
        method = "Cancelada"
    elif r["ESTATUS"] in ["Recibido", "Recibido Traspaso"]:
        stage = "Recibido"
    elif re.match(r"\d+", r["ORD. CPRA."]):
        stage = "Con orden"
    else:
        stage = "En gestión"
    try:
        qty = num(r["CANT. REQ."])
    except ValueError:
        qty = 0
    L.append(
        dict(
            key=key,
            mat=r["_MAT"],
            um=unit(r["UM"]),
            qty=qty,
            desc=r["DESCRIPCIÓN SAP"],
            line=r["line"],
            method=method,
            stage=stage if method != "Cancelada" else "Cancelada",
            status=r["ESTATUS"],
            order=r["ORD. CPRA."],
            mes=r["MES HIMS"],
            pte=k,
            udc=r["_HIMS_N"],
            part=r["PARTIDA"],
        )
    )
valid = [r for r in L if r["key"] and r["method"] != "Cancelada" and r["qty"] > 0 and r["mat"]]
lumgroups = defaultdict(list)
for r in valid:
    lumgroups[r["key"], r["mat"], r["um"]].append(r)
for (k, m, u), g in lumgroups.items():
    if k not in qkeys and u not in ("", "NA", "-"):
        lines.append(
            dict(
                key=k,
                mat=m,
                um=u,
                qty=round(sum(r["qty"] for r in g), 9),
                desc=g[0]["desc"],
                source="Solo LUM",
                refs=join(r["line"] for r in g),
                parts=join(r["part"] for r in g),
                docs="",
                rev="",
                state="Sin lista INS",
                multi=False,
            )
        )
print("LUM", Counter(r["method"] for r in L), len(valid), "demand incl L", len(lines))
keys = {(d["key"], d["mat"], d["um"]) for d in lines}
for r in L:
    r["link"] = ""
    if r["method"] != "Cancelada" and r["key"]:
        r["link"] = (
            "Vinculada" if (r["key"], r["mat"], r["um"]) in keys else "Revisar código o unidad"
        )
print("links", Counter(r["link"] for r in L))
dump("lum", L)
stock = {}
for r in inv.to_dict("records"):
    qty = num(r["LIBRE UTILIZACIÓN"])
    stock[r["line"]] = dict(
        line=r["line"],
        mat=r["_MAT"],
        um=unit(r["UNIDAD MEDIDA BASE"]),
        qty=qty,
        wh=r["ALMACÉN"],
        pep=r["ELEMENTO PEP"],
        lot=r["LOTE"],
        desc=r["TEXTO BREVE DE MATERIAL"],
        val=num(r["VALOR LIBRE UTIL."]),
    )
parser = MaterialParser()
parse = lru_cache(None)(parser.parse_description)
mats = set(inv._MAT)
pairs = set(zip(inv._MAT, inv["UNIDAD MEDIDA BASE"]))
for n, d in enumerate(lines, 1):
    d.update(meta[d["key"]])
    d["id"] = f"R{n:04}"
    g = lumgroups[d["key"], d["mat"], d["um"]]
    d["lum"] = join(r["line"] for r in g)
    d["stage"] = join(r["stage"] for r in g) or "Sin LUM vinculada"
    d["received"] = sum(r["qty"] for r in g if r["stage"] == "Recibido")
    d["ordered"] = sum(r["qty"] for r in g if r["stage"] == "Con orden")
    d["pending"] = sum(r["qty"] for r in g if r["stage"] == "En gestión")
    p = parse(d["desc"])
    d["family"] = p.family.value
    d["warnings"] = join(p.warnings)
    d["block"] = ""
    if not d["mat"]:
        d["block"] = "Sin código SAP"
    elif d["um"] == "PZA" and abs(round(d["qty"]) - d["qty"]) > 1e-8:
        d["block"] = "Pieza fraccionaria"
    elif d["um"] not in {"PZA", "M", "M2"}:
        d["block"] = "Unidad fuera del inventario"
    elif d["mat"] in mats and (d["mat"], d["um"]) not in pairs:
        d["block"] = "Unidad distinta"
print("blocked", Counter(d["block"] for d in lines))
print("stage", Counter(d["stage"] for d in lines))
dump("demand", lines)

# Recover full catalog descriptions by exact material code, never quantities from third-party lists.
descmap = {}
for frame, col in [(lum, "DESCRIPCIÓN SAP"), (quant, "DATA_DESCRIPCIONMATERIAL")]:
    for m, t in zip(frame._MAT, frame[col]):
        if m in mats and len(t) > 30 and not re.match(service, t.upper()):
            descmap.setdefault(m, t)
service_match = ReconciliationService()
byanchor = defaultdict(list)
for m, t in descmap.items():
    p = parse(t)
    if p.family.value != "UNKNOWN" and not p.warnings:
        byanchor[_index_key(p)].append((m, p))
alternatives = defaultdict(list)
for d in lines:
    if d["block"] not in ("", "Sin código SAP") or d["multi"]:
        continue
    p = parse(d["desc"])
    if p.warnings:
        continue
    for m, target in byanchor[_index_key(p)]:
        if m == d["mat"] or (m, d["um"]) not in pairs:
            continue
        candidate = service_match._candidate(
            p, _InventoryRecord(0, m, target.raw_description, 0, 0, target, d["um"]), d["um"]
        )
        # Equal or greater wall only (the engine rejects lower walls); equal is preferred.
        if candidate and candidate.exact and candidate.match_type in ("EXACTA", "ACEPTABLE_SUPERIOR"):
            alternatives[d["id"]].append((candidate.match_type != "EXACTA", m))
    if d["id"] in alternatives:
        alternatives[d["id"]] = [m for _, m in sorted(alternatives[d["id"]])]
print("potential alternatives", len(alternatives))
# Preserve reserved priority across all months, then favor completing smaller lines in each month.
reserve = []
for r in valid:
    if (
        r["link"] != "Vinculada"
        and r["stage"] in ["Recibido", "Con orden"]
        and r["um"] in ["M", "M2", "PZA"]
    ):
        reserve.append(
            dict(
                **meta[r["key"]],
                key=r["key"],
                id="L" + str(r["line"]),
                qty=r["qty"],
                mat=r["mat"],
                um=r["um"],
                stage=r["stage"],
            )
        )


def simulate(order, save=False, protect=True, complete=False):
    balance = {n: r["qty"] for n, r in stock.items()}
    pools = defaultdict(list)
    for n, r in stock.items():
        if r["wh"] in order and r["qty"] > 0 and r["mat"]:
            pools[r["mat"], r["um"]].append(n)
    for pool in pools.values():
        pool.sort(key=lambda n: (order.index(stock[n]["wh"]), balance[n], n))
    demands = lines + reserve if protect else lines
    pending = {d["id"]: d["qty"] for d in demands}
    moves = []

    def take(d, mat, cap, stage):
        rid = d["id"]
        for n in pools.get((mat, d["um"]), []):
            r = stock[n]
            used = min(cap, balance[n], pending[rid])
            if d["um"] == "PZA":
                used = int(used)
            if used < 1e-8:
                continue
            balance[n] = round(balance[n] - used, 9)
            pending[rid] = round(pending[rid] - used, 9)
            cap = round(cap - used, 9)
            moves.append(
                dict(
                    id=rid,
                    month=d["month"],
                    ship=d["ship"],
                    key=d["key"],
                    stage=stage,
                    mat=mat,
                    um=d["um"],
                    used=used,
                    wh=r["wh"],
                    pep=r["pep"],
                    lot=r["lot"],
                    line=n,
                    after=balance[n],
                    val=used * r["val"] / r["qty"],
                    desc=r["desc"],
                )
            )
            if cap <= 0 or pending[rid] <= 0:
                break

    for stage, field in [
        ("LUM recibida", "received"),
        ("LUM con OC", "ordered"),
        ("Reasignación SAP", None),
    ]:
        if not field and protect:
            for d in sorted(
                reserve, key=lambda x: (x["stage"] != "Recibido", x["date"], x["qty"])
            ):
                take(d, d["mat"], d["qty"], "Apartado LUM")
        if complete and not field:
            # Reserve whole feasible lists before allocating residuals by month.
            lists = defaultdict(list)
            for d in lines:
                lists[d["key"]].append(d)
            for group in sorted(
                lists.values(), key=lambda x: (x[0]["date"], len(x), x[0]["key"])
            ):
                if all(
                    not d["block"]
                    and pending[d["id"]]
                    <= 1e-9 + sum(balance[n] for n in pools.get((d["mat"], d["um"]), []))
                    for d in group
                ):
                    for d in group:
                        take(d, d["mat"], pending[d["id"]], stage)
        for d in sorted(lines, key=lambda d: (d["date"], pending[d["id"]], d["key"], d["id"])):
            if d["block"]:
                continue
            take(d, d["mat"], d[field] if field else pending[d["id"]], stage)
    assigned = {k: round(d["qty"] - pending[k], 9) for d in lines for k in [d["id"]]}
    if save:
        totals = defaultdict(Counter)
        locations = defaultdict(list)
        for m in moves:
            totals[m["id"]][m["stage"]] += m["used"]
            locations[m["id"]].append(m["wh"])
        for n, v in balance.items():
            stock[n]["remaining"] = v
        for r in L:
            key = "L" + str(r["line"])
            r["held"] = round(r["qty"] - pending[key], 9) if key in pending else 0
        dump("lum", L)
        for d in lines:
            rid = d["id"]
            t = totals[rid]
            d["first"] = round(t["LUM recibida"] + t["LUM con OC"], 9)
            d["extra"] = round(t["Reasignación SAP"], 9)
            d["left"] = pending[rid]
            d["wh"] = join(locations[rid])
            d["result"] = (
                "Completa" if not d["left"] else ("Parcial" if assigned[rid] else "Sin cubrir")
            )
            d["reason"] = d["block"] or (
                "Sin saldo elegible"
                if d["left"] and (d["mat"], d["um"]) not in pools
                else "Saldo insuficiente" if d["left"] else ""
            )
            d["alt"] = 0
        # Separate, non-authorized engineering scenario, on the residual only.
        for d in sorted(
            lines, key=lambda d: (d["date"], len(alternatives[d["id"]]), d["left"])
        ):
            if not d["left"]:
                continue
            for m in alternatives[d["id"]]:
                take(d, m, d["left"], "Alternativa Hermes")
            d["alt"] = round(d["left"] - pending[d["id"]], 9)
    assert min(balance.values()) >= 0 and min(pending.values()) >= 0
    check = Counter()
    usage = Counter()
    for m in moves:
        check[m["id"]] += m["used"]
        usage[m["line"]] += m["used"]
        assert stock[m["line"]]["um"] == m["um"]
    assert all(abs(usage[n] + balance[n] - r["qty"]) < 1e-6 for n, r in stock.items())
    assert all(abs(check[d["id"]] + pending[d["id"]] - d["qty"]) < 1e-6 for d in demands)
    print(
        order,
        sum(assigned[d["id"]] == d["qty"] for d in lines),
        len(moves),
        sum(m["stage"] == "Alternativa Hermes" for m in moves),
    )
    return assigned, moves


basic = ["SOBR", "DISP"]
pool = basic + ["PROY"]
released, _ = simulate(pool, protect=False, complete=True)
small, _ = simulate(basic, complete=True)
wide, _ = simulate(pool + ["RESG", "PCCA", "PMCA", "CONS"], complete=True)
whole, other_moves = simulate(pool)
full, moves = simulate(pool, True, complete=True)
for d in lines:
    rid = d["id"]
    d["chrono"] = whole[rid]
    d["chronook"] = int(whole[rid] == d["qty"])
    d["released"] = released[rid]
    d["releaseok"] = int(released[rid] == d["qty"])
    d["small"] = small[rid]
    d["wide"] = wide[rid]
    d["full"] = full[rid]
    d["tier"] = (
        "Con LUM recibida u OC"
        if d["received"] + d["ordered"]
        else "En gestión sin OC" if d["pending"] else "Sin vínculo LUM"
    )
    d["coverage"] = full[rid] / d["qty"]
    d["firstok"] = int(d["first"] == d["qty"])
    d["ok"] = int(not d["left"])
    d["partial"] = int(0 < d["left"] < d["qty"])
    d["smallok"] = int(d["small"] == d["qty"])
    d["wideok"] = int(d["wide"] == d["qty"])
    d["altok"] = int(d["alt"] == d["left"])
D = dump("demand", lines)
W = dump("movements", moves)
S = dump("stock", stock.values())
print(
    D.groupby("tier").agg(
        {"qty": "size", "firstok": "sum", "ok": "sum", "partial": "sum", "coverage": "mean"}
    )
)
print(
    D.groupby("um").agg(
        {
            "qty": "sum",
            "first": "sum",
            "extra": "sum",
            "full": "sum",
            "left": "sum",
            "alt": "sum",
        }
    )
)
print(
    D.groupby("ship").agg(
        {"qty": "size", "firstok": "sum", "ok": "sum", "partial": "sum", "coverage": "mean"}
    )
)
print(W.groupby(["wh", "stage"]).agg({"used": "size", "val": "sum"}))
print("full", D.groupby("key").ok.min().sum(), "alt", D.altok.sum(), D.coverage.mean())

print("Chronological", D.groupby("key").chronook.min().sum())
print(
    D[D.chrono != D.full][["key", "month", "mat", "qty", "full", "chrono"]].to_string(
        index=False
    )[:900]
)

# Hand off typed tables to the workbook, retaining every input row reference.
tables = {}


def table(name, title, headers, frame, cols, widths):
    t = frame[cols.split()].copy()
    h = headers.split("|")
    assert len(h) == len(t.columns) == len(widths), name
    t.columns = h
    tables[name] = [
        title,
        h,
        json.loads(t.to_json(orient="values", force_ascii=False, double_precision=12)),
        widths,
    ]


groups = []
for key, g in D.groupby("key"):
    r = g.iloc[0]
    groups.append(
        dict(
            key=key,
            month=r.month,
            ship=r.ship,
            ids=r.ids,
            tax=r.tax,
            scope="Solo LUM" if r.source == "Solo LUM" else "INS",
            n=len(g),
            first=g.firstok.sum(),
            ok=g.ok.sum(),
            partial=g.partial.sum(),
            gap=len(g) - g.ok.sum(),
            rate=g.ok.mean(),
            small=g.smallok.sum(),
            wide=g.wideok.sum(),
            release=g.releaseok.sum(),
            alt=g.altok.sum(),
            chrono=g.chronook.sum(),
            equiv=g.coverage.sum(),
            todo=join(g.loc[g.ok == 0, "mat"])[:140] or ("Sin SAP" if not g.ok.min() else ""),
        )
    )
G = pd.DataFrame(groups).sort_values(["gap", "ship", "key"])
table(
    "Listas",
    "Cobertura por folio y grupo de actividades",
    "Folio o ID|Mes|Barco|Actividades|Origen|Partidas|Por LUM|Completas|Parciales|Pendientes¹|% completo|DISP y SOBR|Ampliado|Sin apartar|Con sustitutos|Cronológico|Equivalentes|Taxonomía|SAP pendientes",
    G,
    "key month ship ids scope n first ok partial gap rate small wide release alt chrono equiv tax todo",
    [17, 14, 16, 30, 15, 13, 13, 15, 14, 16, 17, 18, 15, 16, 18, 18, 19, 47, 65],
)
a.loc[a.status.eq(""), "status"] = "Sin lista material"
a.loc[a.key.isin(qkeys) & a.status.eq("Sin lista material"), "status"] = "Cuantificada"
a.loc[a.key.isin(set(D.key) - qkeys) & a.status.eq("Sin lista material"), "status"] = "Solo LUM"
a.loc[
    a.key.isin(set(G.loc[G.ids.str.contains(","), "key"])) & a.status.eq("Cuantificada"),
    "status",
] = "Lista compartida"
a.loc[a.ESTATUS_SI.eq("PTE CANCELADA"), "status"] = "Solo LUM, revisar PTE"
table(
    "Programa",
    "Alcance de las actividades programadas",
    "ID de ARGOS|Barco|Mes|Tipo|Taxonomía|Folio o ID|Base material|Solicitud|Estatus SI|LUM en base|A bordo|Compra en base|Fila 01",
    a,
    "ID_REG EMBARCACION month TIPO TAXONOMIA key status SOLICITUD_SI ESTATUS_SI LUM ESTATUS_A_BORDO SOLICITADO_A_COMPRA line",
    [17, 16, 14, 34, 39, 17, 30, 17, 43, 17, 19, 20, 12],
)
D["short"] = D.desc.str.replace(r"\s+", " ", regex=True).str[:85]
D["short"] = D.short.where(D.desc.str.len() <= 85, D.short + "…")
table(
    "Partidas",
    "Demanda consolidada y asignación por código SAP",
    "ID|Mes|Barco|Folio o ID|SAP|Unidad|Demanda|Por LUM|Reasignado|Asignado|Faltante|Cobertura|Resultado|Motivo pendiente|Situación LUM|Almacén|Familia|Actividad|Origen|Filas de origen|Filas LUM|Descripción abreviada",
    D.sort_values(["date", "ship", "key", "mat"]),
    "id month ship key mat um qty first extra full left coverage result reason stage wh family ids source refs lum short",
    [12, 14, 15, 17, 15, 13, 17, 17, 17, 17, 17, 16, 17, 33, 35, 22, 24, 30, 16, 28, 26, 100],
)
B = W[W.stage != "Alternativa Hermes"].copy()
table(
    "Asignaciones",
    "Salidas simuladas y apartados por lote en el centro 1102",
    "ID|Etapa|Mes|Barco|Folio o ID|SAP|Unidad|Cantidad|Almacén|Elemento PEP|Lote|Fila 05|Saldo posterior|Valor proporcional|Texto SAP",
    B,
    "id stage month ship key mat um used wh pep lot line after val desc",
    [12, 24, 14, 16, 18, 16, 12, 17, 15, 34, 21, 13, 20, 24, 53],
)
S["held"] = S.line.map(B[B.stage == "Apartado LUM"].groupby("line").used.sum()).fillna(0)
S["used"] = S.line.map(B[B.stage != "Apartado LUM"].groupby("line").used.sum()).fillna(0)
S["elig"] = S.wh.isin(pool).map({True: "Incluido", False: "Excluido"})
assert (abs(S.qty - S.held - S.used - S.remaining) < 1e-7).all()
table(
    "Inventario",
    "Conciliación de libre utilización por registro de tierra",
    "Fila 05|Código SAP|Almacén|Elemento PEP|Lote|Unidad|Libre inicial|Asignado|Apartado|Saldo final|Escenario base|Texto SAP",
    S,
    "line mat wh pep lot um qty used held remaining elig desc",
    [13, 16, 15, 33, 19, 13, 17, 17, 17, 17, 21, 55],
)
T = pd.DataFrame(L)
T["ship"] = T.key.map({k: m["ship"] for k, m in meta.items()}).fillna("")
T["link"] = T.link.where(T.link != "", T.method)
table(
    "Compras",
    "Trazabilidad de compras y traspasos del periodo o folio",
    "Fila 03|Vínculo|Método|Barco destino|Folio o ID|PTE en LUM|Mes LUM|UDC en LUM|SAP|Unidad|Cant. LUM|Apartado|Estado|Orden|Partida LUM",
    T,
    "line link method ship key pte mes udc mat um qty held status order part",
    [13, 32, 35, 20, 18, 18, 14, 38, 16, 12, 17, 17, 36, 22, 22],
)
H = (
    W[W.stage == "Alternativa Hermes"]
    .copy()
    .merge(D[["id", "mat", "family", "desc", "left", "alt"]], on="id", suffixes=("", "_req"))
)
H["long"] = H.mat.map(descmap)
table(
    "Alternativas",
    "Candidatos de Hermes con otro código, sujetos a revisión de ingeniería",
    "ID|Folio o ID|Barco|Familia|SAP pedido|SAP candidato|Unidad|Propuesta|Falta inicial|Almacén|PEP|Fila 05|Texto SAP|Requerimiento|Descripción recuperada",
    H,
    "id key ship family mat_req mat um used left wh pep line desc desc_req long",
    [12, 17, 16, 23, 17, 19, 13, 16, 18, 16, 34, 13, 52, 95, 95],
)
F = D[D.left > 0].copy()
F["code"] = F.mat.where(F.mat.ne(""), "Sin SAP")
F["near"] = F.key.isin(set(G[G.gap == 1].key)).astype(int)
F["jan"] = F.month.eq("Enero").astype(int)
F["shortinv"] = F.mat.map(S.drop_duplicates("mat").set_index("mat").desc).fillna(F.short)
R = (
    F.groupby(["code", "um"], as_index=False)
    .agg(
        n=("id", "size"),
        jan=("jan", "sum"),
        near=("near", "sum"),
        qty=("qty", "sum"),
        left=("left", "sum"),
        alt=("alt", "sum"),
        txt=("shortinv", "first"),
        reasons=("reason", join),
    )
    .sort_values(["near", "jan", "n"], ascending=False)
)
R.loc[R.code == "Sin SAP", "txt"] = "Varios materiales sin código"
table(
    "Brechas",
    "Faltantes por código y unidad, priorizados por cierre de listas y enero",
    "SAP|Unidad|Partidas|De enero|Última brecha|Demanda afectada|Faltante|Alternativa|Motivos|Texto de referencia",
    R,
    "code um n jan near qty left alt reasons txt",
    [16, 13, 15, 15, 19, 23, 19, 18, 49, 85],
)
table(
    "Cambios",
    "Reasignaciones de marzo para completar listas sin perder partidas",
    "ID|Folio o ID|Barco|SAP|Unidad|Cronológico|Propuesta|Actividad|Descripción abreviada",
    D[D.chrono != D.full],
    "id key ship mat um chrono full ids short",
    [13, 18, 16, 16, 14, 19, 17, 21, 95],
)
print(
    "scope",
    a.status.value_counts().to_dict(),
    "near",
    len(G[G.gap == 1]),
    "units",
    D.groupby("um").full.sum().to_dict(),
)
print("value", B[B.stage != "Apartado LUM"].val.sum(), "held", len(T[T.held > 0]))
print(
    "reason",
    D.reason.value_counts().to_dict(),
    "cases",
    G[["small", "wide", "release", "alt", "chrono"]].sum().to_dict(),
)
print("top", R.head(10)[["code", "um", "near", "jan", "left"]].to_string(index=False))
(OUT / "tables.json").write_text(json.dumps(tables, ensure_ascii=False))
