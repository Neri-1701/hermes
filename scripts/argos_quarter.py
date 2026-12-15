"""Legacy quarter workbook adapter. Optional months in YYYY-MM format."""

import json
import sys
from pathlib import Path
import pandas as pd
from hermes.services.coverage import coverage, MONTHS

P, OUT = map(Path, sys.argv[1:3])
OUT.mkdir(exist_ok=True, parents=True)


def read(n):
    frame = pd.concat(
        [
            pd.read_csv(file, dtype=str, keep_default_na=False)
            for file in sorted(P.glob(f"0{n}_*.csv"))
        ],
        ignore_index=True,
    )
    return frame.assign(line=frame.index + 2)


frames = [read(n) for n in range(1, 6)]
periods = sys.argv[3:] or json.loads(
    Path(__file__).with_name("legacy_periods.json").read_text()
)
months = {m: MONTHS[int(m[5:7]) - 1] for m in periods}
results, a, meta, qkeys, descmap, parse, stock, join = coverage(
    frames, months, strict=False, log=print
)
for name, frame in results.items():
    frame.to_csv(OUT / (name + ".csv"), index=False, encoding="utf-8-sig")
D, W, S, L = (results[k] for k in ("demand", "movements", "stock", "lum"))
pool = ["SOBR", "DISP", "PROY"]
print(
    D.groupby("tier").agg(
        {
            "qty": "size",
            "firstok": "sum",
            "ok": "sum",
            "partial": "sum",
            "coverage": "mean",
        }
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
        {
            "qty": "size",
            "firstok": "sum",
            "ok": "sum",
            "partial": "sum",
            "coverage": "mean",
        }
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
            todo=join(g.loc[g.ok == 0, "mat"])[:140]
            or ("Sin SAP" if not g.ok.min() else ""),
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
a.loc[a.key.isin(set(D.key) - qkeys) & a.status.eq("Sin lista material"), "status"] = (
    "Solo LUM"
)
a.loc[
    a.key.isin(set(G.loc[G.ids.str.contains(","), "key"]))
    & a.status.eq("Cuantificada"),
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
    [
        12,
        14,
        15,
        17,
        15,
        13,
        17,
        17,
        17,
        17,
        17,
        16,
        17,
        33,
        35,
        22,
        24,
        30,
        16,
        28,
        26,
        100,
    ],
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
S["held"] = S.line.map(B[B.stage == "Apartado LUM"].groupby("line").used.sum()).fillna(
    0
)
S["used"] = S.line.map(B[B.stage != "Apartado LUM"].groupby("line").used.sum()).fillna(
    0
)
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
T = L.copy()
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
    .merge(
        D[["id", "mat", "family", "desc", "left", "alt"]],
        on="id",
        suffixes=("", "_req"),
    )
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
F["jan"] = F.month.eq(next(iter(months.values()))).astype(int)
F["shortinv"] = F.mat.map(S.drop_duplicates("mat").set_index("mat").desc).fillna(
    F.short
)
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
    "Faltantes por código y unidad, priorizados por cierre de listas y primer mes",
    "SAP|Unidad|Partidas|Primer mes|Última brecha|Demanda afectada|Faltante|Alternativa|Motivos|Texto de referencia",
    R,
    "code um n jan near qty left alt reasons txt",
    [16, 13, 15, 15, 19, 23, 19, 18, 49, 85],
)
table(
    "Cambios",
    "Reasignaciones para completar listas sin perder partidas",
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
