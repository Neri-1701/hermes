"""Shared ARGOS allocation scenarios. No filesystem writes."""

from collections import Counter, defaultdict
from functools import lru_cache
import re

import pandas as pd
from hermes.services import MaterialParser
from hermes.services.reconciliation import (
    ReconciliationService,
    _InventoryRecord,
    _index_key,
)

MONTHS = "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre".split()


def coverage(frames, months, *, contracts=None, strict=True, log=lambda *args: None):
    base, si, lum, quant, inv = frames
    tables = {}
    periods = {MONTHS[int(m[5:7]) - 1][:3].upper() + m[2:4] for m in months}
    a = base[base.MES_PROGRAMA.str[:7].isin(months)].copy()
    if not a.ID_REG.is_unique:
        raise ValueError("Duplicate ID_REG")
    a["month"] = a.MES_PROGRAMA.str[:7].map(months)
    a["status"] = ""
    a.loc[a.ESTATUS_A_BORDO.isin(["TERMINADA", "CANCELADA"]), "status"] = "Cerrada"
    a.loc[a.ESTATUS_SI.eq("NO REQUIERE CUANTIFICACIÓN"), "status"] = (
        "No requiere cuantificación"
    )
    a.loc[a.FUERA_DE_PROGRAMA.eq("SI"), "status"] = "Fuera de programa"
    a["folio"] = a.PTE_FOLIO
    sm = si[si._SI.ne("")].drop_duplicates("_SI", keep=False).set_index("_SI")._FOLIO_N
    if (
        a.folio.ne("")
        & a.SOLICITUD_SI.isin(sm.index)
        & a.folio.ne(a.SOLICITUD_SI.map(sm))
    ).any():
        raise ValueError("SI / folio conflict")
    # Never charge a HIM list to preventive work sharing its folio.
    him = set(base.loc[base.TIPO.eq("HIM") & base.PTE_FOLIO.ne(""), "PTE_FOLIO"])
    a.loc[
        a.folio.isin(him) & a.TIPO.eq("MANTENIMIENTO PREVENTIVO") & a.status.eq(""),
        "status",
    ] = "Validar folio compartido con HIM"
    a["key"] = a.folio.where(a.folio.ne(""), a.ID_REG)
    a = a.sort_values(["MES_PROGRAMA", "ID_REG"])
    active = a[a.status.eq("")]
    meta = {}
    for key, g in active.groupby("key", sort=False):
        r = g.iloc[0]
        if g.EMBARCACION.nunique() != 1:
            raise ValueError("Shared folio across ships")
        meta[key] = dict(
            month=r.month,
            ship=r.EMBARCACION,
            ids=", ".join(g.ID_REG),
            type=r.TIPO,
            tax=" / ".join(g.TAXONOMIA),
            date=r.MES_PROGRAMA,
            folio=r.folio,
        )
    log("activities", len(a), a.status.value_counts().to_dict(), len(meta))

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
        if name == "movements" and df.empty:
            df = pd.DataFrame(
                columns="id month ship key stage mat um used wh pep lot line after val desc".split()
            )
        tables[name] = df
        return df

    # Material supplies only. Remove work, installation and inspection, including services with a code.
    service = r"^(?:CORTE |OBTURACION|CERTIFICACION|ASISTENCIA|SERVICIO|TRAMITE|RENTA |MOVILIZACION|DESMOVILIZACION|INSTALACION|MONTAJE|PREFABRICADO|ALINEACION|PROTECCION|CIERRE|INSPECC|DESMANTELAMIENTO|PRUEBA|RECORRIDO|APLICACION|LIMPIEZA|VAPORIZADO|RETIRO|LAVADO|HABILITADO|DISEÑO|MEDICION|ULTRASONIDO|TRABAJOS|RELEVADO|EQUIPO |APOYO |RECUBRIMIENTO GALVANIZADO|SUMINISTRO Y ACARREO)"
    Q = quant[quant._FOLIO_N.isin(meta)].copy()
    Q["reason"] = ""
    Q.loc[
        Q.DATA_DESCRIPCIONMATERIAL.str.strip().str.upper().str.match(service), "reason"
    ] = "Trabajo o servicio"
    Q.loc[Q.DATA_ESTATUSBPM.eq("Cancelado"), "reason"] = "Cancelada"
    Q.loc[Q.DATA_CANTIDAD.map(num) <= 0, "reason"] = "Sin cantidad positiva"
    Q.loc[
        Q.duplicated([c for c in quant if c != "line"]) & Q.reason.eq(""), "reason"
    ] = "Repetición idéntica"
    log("Q", len(Q), Q.reason.value_counts().to_dict())
    dump(
        "excluidas",
        Q[Q.reason.ne("")][
            [
                "_CTO",
                "line",
                "_FOLIO_N",
                "DATA_CODIGOTEMP",
                "DATA_PALABRACLAVE",
                "reason",
            ]
        ],
    )
    Q = Q[Q.reason.eq("")].copy()
    Q["u"] = Q.DATA_UNIDADMATERIAL.map(unit)
    Q["item"] = Q._MAT.where(
        Q._MAT.ne(""), Q.DATA_DESCRIPCIONMATERIAL.str.strip().str.upper()
    )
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
    log("demand", len(lines), len(qkeys), "no code", sum(not d["mat"] for d in lines))
    # LUM may use umbrella PTEs. Require exact taxonomy, type, contract and quarter for fallback.
    ctype = {
        "HIM": "HIM",
        "Req. Oper.": "REQUERIMIENTO OPERATIVO",
        "MPL": "MANTENIMIENTO PREVENTIVO",
        "Anomalía": "ANOMALIA",
    }

    shipcto = {
        "ATLANTIS": "815",
        "ARTEMIS": "815",
        "OLYMPUS": "815",
        "IOLAIR": "819",
        "HERCULES": "819",
        "NEPTUNO": "801",
    }
    shipcto.update(contracts or {})
    tax = defaultdict(set)
    for r in active.itertuples():
        if r.EMBARCACION not in shipcto:
            raise ValueError("Missing manifest contract for " + r.EMBARCACION)
        tax[shipcto[r.EMBARCACION], norm(r.TAXONOMIA), r.TIPO].add(r.key)
    qcodes = {(d["key"], d["mat"], d["um"]) for d in lines}
    L = []
    for r in lum.to_dict("records"):
        k = r["_FOLIO_N"]
        typ = ctype.get(r["TIPO DE MAT."], "")
        quarter = r["MES HIMS"] in periods
        if k not in meta and not quarter:
            continue
        key = ""
        method = "Sin enlace"
        if (
            k in meta
            and shipcto.get(meta[k]["ship"]) == r["_CTO"]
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
    valid = [
        r
        for r in L
        if r["key"] and r["method"] != "Cancelada" and r["qty"] > 0 and r["mat"]
    ]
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
    log("LUM", Counter(r["method"] for r in L), len(valid), "demand incl L", len(lines))
    keys = {(d["key"], d["mat"], d["um"]) for d in lines}
    for r in L:
        r["link"] = ""
        if r["method"] != "Cancelada" and r["key"]:
            r["link"] = (
                "Vinculada"
                if (r["key"], r["mat"], r["um"]) in keys
                else "Revisar código o unidad"
            )
    log("links", Counter(r["link"] for r in L))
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
    service_match = ReconciliationService()
    parser = MaterialParser()
    parse = lru_cache(None)(parser.parse_description)
    if not lines:
        raise ValueError("No active material demand in period")
    mats = set(inv._MAT)
    pairs = set(zip(inv._MAT, inv["UNIDAD MEDIDA BASE"].map(unit)))
    evidence = defaultdict(set)
    if strict:
        for r in stock.values():
            evidence[r["mat"]].add(r["desc"])
        for r in L:
            if r["method"] != "Cancelada":
                evidence[r["mat"]].add(r["desc"])
        for m, t in zip(Q._MAT, Q.DATA_DESCRIPCIONMATERIAL):
            evidence[m].add(t)

    @lru_cache(None)
    def compatible(mat, text, um):
        if not strict or not mat:
            return True
        for other in sorted(evidence[mat]):
            target = parse(other)
            if target.family.value == "UNKNOWN" or service_match._blocking_warnings(
                target
            ):
                return False
            candidate = service_match._candidate(
                parse(text), _InventoryRecord(0, mat, other, 0, 0, target, um), um
            )
            if not candidate or not candidate.exact:
                return False
        return True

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
        # Identical SAP codes do not override engineering holds or incompatible units.
        self_match = (
            service_match._candidate(
                p, _InventoryRecord(0, d["mat"], d["desc"], 0, 0, p, d["um"]), d["um"]
            )
            if strict
            else None
        )
        if strict and (not self_match or not self_match.exact or d["multi"]):
            d["block"] = "Validar descripcion"
        elif not compatible(d["mat"], d["desc"], d["um"]):
            d["block"] = "Conflicto o evidencia insuficiente para SAP"
        elif not d["mat"]:
            d["block"] = "Sin código SAP"
        elif d["um"] == "PZA" and abs(round(d["qty"]) - d["qty"]) > 1e-8:
            d["block"] = "Pieza fraccionaria"
        elif d["um"] not in {"PZA", "M", "M2"}:
            d["block"] = "Unidad fuera del inventario"
        elif d["mat"] in mats and (d["mat"], d["um"]) not in pairs:
            d["block"] = "Unidad distinta"
    log("blocked", Counter(d["block"] for d in lines))
    log("stage", Counter(d["stage"] for d in lines))
    dump("demand", lines)

    # Recover full catalog descriptions by exact material code, never quantities from third-party lists.
    descmap = {}
    for frame, col in [(lum, "DESCRIPCIÓN SAP"), (quant, "DATA_DESCRIPCIONMATERIAL")]:
        for m, t in zip(frame._MAT, frame[col]):
            if m in mats and len(t) > 30 and not re.match(service, t.upper()):
                descmap.setdefault(m, t)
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
            if not compatible(m, target.raw_description, d["um"]):
                continue
            candidate = service_match._candidate(
                p,
                _InventoryRecord(0, m, target.raw_description, 0, 0, target, d["um"]),
                d["um"],
            )
            # Equal or greater wall only (the engine rejects lower walls); equal is preferred.
            if (
                candidate
                and candidate.exact
                and candidate.match_type in ("EXACTA", "ACEPTABLE_SUPERIOR")
            ):
                alternatives[d["id"]].append((candidate.match_type != "EXACTA", m))
        if d["id"] in alternatives:
            alternatives[d["id"]] = [m for _, m in sorted(alternatives[d["id"]])]
    log("potential alternatives", len(alternatives))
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
                    reserve,
                    key=lambda x: (x["stage"] != "Recibido", x["date"], x["qty"]),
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
                        <= 1e-9
                        + sum(balance[n] for n in pools.get((d["mat"], d["um"]), []))
                        for d in group
                    ):
                        for d in group:
                            take(d, d["mat"], pending[d["id"]], stage)
            for d in sorted(
                lines, key=lambda d: (d["date"], pending[d["id"]], d["key"], d["id"])
            ):
                if d["block"]:
                    continue
                take(d, d["mat"], d[field] if field else pending[d["id"]], stage)
        assigned = {
            k: round(d["qty"] - pending[k], 9) for d in lines for k in [d["id"]]
        }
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
                    "Completa"
                    if not d["left"]
                    else ("Parcial" if assigned[rid] else "Sin cubrir")
                )
                d["reason"] = d["block"] or (
                    "Sin saldo elegible"
                    if d["left"] and (d["mat"], d["um"]) not in pools
                    else "Saldo insuficiente"
                    if d["left"]
                    else ""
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
        if any(x < 0 for x in (*balance.values(), *pending.values())):
            raise ValueError("Negative balance")
        check = Counter()
        usage = Counter()
        for m in moves:
            check[m["id"]] += m["used"]
            usage[m["line"]] += m["used"]
            if stock[m["line"]]["um"] != m["um"]:
                raise ValueError("Invalid unit")
        if not all(
            abs(usage[n] + balance[n] - r["qty"]) < 1e-6 for n, r in stock.items()
        ):
            raise ValueError("Stock conservation")
        if not all(
            abs(check[d["id"]] + pending[d["id"]] - d["qty"]) < 1e-6 for d in demands
        ):
            raise ValueError("Demand conservation")
        log(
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
    whole, _ = simulate(pool)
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
            else "En gestión sin OC"
            if d["pending"]
            else "Sin vínculo LUM"
        )
        d["coverage"] = full[rid] / d["qty"]
        d["firstok"] = int(d["first"] == d["qty"])
        d["ok"] = int(not d["left"])
        d["partial"] = int(0 < d["left"] < d["qty"])
        d["smallok"] = int(d["small"] == d["qty"])
        d["wideok"] = int(d["wide"] == d["qty"])
        d["altok"] = int(d["alt"] == d["left"])
    dump("demand", lines)
    dump("movements", moves)
    dump("stock", stock.values())

    return tables, a, meta, qkeys, descmap, parse, stock, join
