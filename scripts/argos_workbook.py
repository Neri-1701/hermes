"""Build the Hermes fleet coverage workbook from the tables.json written by argos_quarter.py.

Usage: python scripts/argos_workbook.py <out_dir> [title]

Replaces the former build.mjs (which needed the Codex-only @oai/artifact-tool runtime).
The Resumen sheet uses live formulas over Listas and Partidas, so edits in the detail
sheets recalculate when the file is opened in Excel.
"""

import json
import sys
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

OUT = Path(sys.argv[1])
TITLE = sys.argv[2] if len(sys.argv) > 2 else "Cobertura de materiales de la flota, enero a marzo de 2027"
MONTHS = ["Enero", "Febrero", "Marzo"]
SHIPS = ["ARTEMIS", "ATLANTIS", "HERCULES", "IOLAIR", "NEPTUNO", "OLYMPUS"]
UNITS = ["PZA", "M", "M2", "KG", "T", "JGO", "JUNTA", "M3", "PAQUETE"]
TABS = ["Resumen", "Listas", "Brechas", "Cambios", "Programa", "Partidas",
        "Asignaciones", "Inventario", "Compras", "Alternativas", "Criterios"]

NAVY, TEAL = "123C50", "096961"
FONT = "Arial"
body = Font(name=FONT, size=10, color="152F3F")
bold = Font(name=FONT, size=10, color=NAVY, bold=True)
white = Font(name=FONT, size=10, color="FFFFFF", bold=True)
noteF = Font(name=FONT, size=10, color="375968", italic=True)
center = Alignment(horizontal="center", vertical="center", wrap_text=True)
right = Alignment(horizontal="right", vertical="center")
AMOUNT, PCT, INT = "#,##0.000", "0.0%", "#,##0"

data = json.loads((OUT / "tables.json").read_text(encoding="utf-8"))
wb = Workbook()
wb.remove(wb.active)
sheets = {name: wb.create_sheet(name) for name in TABS}


def col(n):
    return get_column_letter(n)


def setup(s, title, widths):
    s.sheet_view.showGridLines = False
    s.column_dimensions["A"].width = 2.8
    for k, w in enumerate(widths):
        s.column_dimensions[col(k + 2)].width = w
    s["B2"] = title
    s["B2"].font = Font(name=FONT, size=14, bold=True, color=NAVY)
    s.row_dimensions[2].height = 23
    line = Border(bottom=Side(style="thin", color="9AB4BC"))
    for k in range(len(widths)):
        s.cell(2, k + 2).border = line
    s["B3"] = s.title
    s["B3"].font = Font(name=FONT, size=10, bold=True, color=TEAL)


def band(s, row, vals):
    for k, v in enumerate(vals):
        c = s.cell(row, k + 2, v)
        c.fill = PatternFill("solid", fgColor="E0EBEE")
        c.font = bold
        c.alignment = center
    s.row_dimensions[row].height = 18


def note(s, row, text):
    s.cell(row, 2, text).font = noteF


# Detail sheets: one Excel table each, header in row 5, data from row 6.
detail = {}
for name, (title, headers, rows, widths) in data.items():
    s = sheets[name]
    setup(s, title, widths)
    if name == "Listas":
        headers = [h.replace("¹", "") for h in headers]
    for k, h in enumerate(headers):
        c = s.cell(5, k + 2, h)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.font = white
        c.alignment = center
    s.row_dimensions[5].height = 27
    for i, r in enumerate(rows):
        for k, v in enumerate(r):
            c = s.cell(6 + i, k + 2, v)
            c.font = body
    n = len(rows) + 5
    for k, h in enumerate(headers):
        values = [r[k] for r in rows if isinstance(r[k], (int, float)) and not isinstance(r[k], bool)]
        if not values:
            continue
        fmt = (PCT if h in ("Cobertura", "% completo")
               else "#,##0.00" if h == "Valor proporcional"
               else AMOUNT if any(not float(v).is_integer() for v in values) else INT)
        for i in range(len(rows)):
            c = s.cell(6 + i, k + 2)
            c.number_format = fmt
            c.alignment = right
    if rows:
        ref = f"B5:{col(len(headers) + 1)}{n}"
        t = Table(displayName="Datos" + name, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
        s.add_table(t)
    s.freeze_panes = "B6"
    detail[name] = n
    print(name, n)

# Resumen: formulas over Listas (B..T) and Partidas (B..W).
summary = sheets["Resumen"]
setup(summary, TITLE, [29, 15, 15, 15, 15, 15, 16, 17])
lastL, lastD = detail["Listas"], detail["Partidas"]


def L(c):
    return f"Listas!${c}$6:${c}${lastL}"


def D(c):
    return f"Partidas!${c}$6:${c}${lastD}"


def fx(addr, formula, fmt=INT):
    c = summary[addr]
    c.value = "=" + formula
    c.number_format = fmt
    c.alignment = right
    c.font = body


def label(addr, text):
    summary[addr] = text
    summary[addr].font = body


H = ["Periodo", "Partidas", "Por LUM", "Adicionales", "Completas", "Parciales", "Sin cubrir", "% completo"]


def group(row, text, by=None, first=7, last=9):
    label(f"B{row}", text)
    # Listas: G partidas, H por LUM, I completas, J parciales; C mes, D barco.
    for c, src in [("C", "G"), ("D", "H"), ("F", "I"), ("G", "J")]:
        fx(f"{c}{row}", f"SUMIF({L(by)},B{row},{L(src)})" if by else f"SUM({c}{first}:{c}{last})")
    fx(f"E{row}", f"F{row}-D{row}")
    fx(f"H{row}", f"C{row}-F{row}-G{row}")
    fx(f"I{row}", f'IFERROR(F{row}/C{row},"n.a.")', PCT)


band(summary, 5, H)
for i, m in enumerate(MONTHS):
    group(7 + i, m, "C")
group(6, "Trimestre")
for k in range(2, 10):
    summary.cell(6, k).fill = PatternFill("solid", fgColor="D1EFE5")
    summary.cell(6, k).font = Font(name=FONT, size=10, bold=True, color=TEAL)

prog = Counter(r[6] for r in data["Programa"][2])
n_act = sum(prog.values())
n_dem = prog["Cuantificada"] + prog["Lista compartida"] + prog["Solo LUM"] + prog.get("Solo LUM, revisar PTE", 0)
note(summary, 10, "El cálculo incluye los almacenes DISP, SOBR y PROY. Usar saldo PROY entre proyectos requiere liberar el PEP.")
note(summary, 11, f"Hay demanda identificada en {n_dem} de {n_act} actividades. La cobertura cuenta partidas completas y excluye las sustituciones propuestas.")

band(summary, 13, ["Barco"] + H[1:])
for i, ship in enumerate(SHIPS):
    group(14 + i, ship, "D")

band(summary, 21, ["Escenario", "Completas", "Cobertura", "Condición", "", "", "", ""])
scen = [
    ("Solo DISP y SOBR", "M", "Respeta los apartados LUM y no usa PROY."),
    ("Solo prioridad LUM", "H", "Material recibido o con OC que coincide con la demanda y tiene saldo."),
    ("Base con PROY", "I", "Reasigna el saldo después de proteger las compras."),
    ("Otros almacenes", "N", "Suma RESG, PCCA, PMCA y CONS, sujetos a liberación."),
    ("Otros códigos", "P", "Requiere validar cada sustitución de la hoja Alternativas."),
    ("Sin apartados", "O", "Supone liberar los apartados de compras con código o unidad por aclarar."),
]
for k, (text, c, cond) in enumerate(scen):
    row = 22 + k
    label(f"B{row}", text)
    fx(f"C{row}", f"SUM({L(c)})")
    fx(f"D{row}", f'IFERROR(C{row}/$C$6,"n.a.")', PCT)
    label(f"E{row}", cond)
note(summary, 28, "Cada escenario parte del mismo inventario inicial. Los resultados de las filas no se suman.")

band(summary, 30, ["Unidad", "Demanda", "Por LUM", "Reasignado", "Asignado", "Faltante", "% cantidad", "Partidas"])
# Partidas: G unidad, H demanda, I por LUM, J reasignado, K asignado, L faltante.
for k, u in enumerate(UNITS):
    row = 31 + k
    label(f"B{row}", u)
    for c, src in [("C", "H"), ("D", "I"), ("E", "J"), ("F", "K"), ("G", "L")]:
        fx(f"{c}{row}", f"SUMIF({D('G')},B{row},{D(src)})", AMOUNT)
    fx(f"H{row}", f'IFERROR(F{row}/C{row},"n.a.")', PCT)
    fx(f"I{row}", f"COUNTIF({D('G')},B{row})")
note(summary, 40, "Las piezas fraccionarias quedan pendientes. Metros, metros cuadrados y piezas se calculan por separado y no se suman.")

band(summary, 42, ["Listas por folio", "Evaluadas", "Completas", "Falta una", "Cronológico", "Media surtida¹", "", ""])
label("B43", "Flota")
fx("C43", f"COUNT({L('G')})")
fx("D43", f"COUNTIF({L('K')},0)")
fx("E43", f"COUNTIF({L('K')},1)")
fx("F43", f"SUMPRODUCT(--({L('Q')}={L('G')}))")
fx("G43", f'IFERROR(SUM({L("R")})/C6,"n.a.")', PCT)
note(summary, 44, "¹ Promedio del porcentaje surtido por partida, con igual peso. Cronológico cuenta listas completas sin priorizar cierres.")
note(summary, 45, "En Brechas, la columna Última brecha indica cuántas listas dependen de un solo material pendiente.")
summary.freeze_panes = "B6"

# Criterios: counts come from the tables, not hardcoded.
comp = data["Compras"][2]
n_review = sum(r[1] == "Revisar código o unidad" for r in comp)
n_held = sum((r[11] or 0) > 0 for r in comp)
n_free = sum(r[1] == "Sin enlace" for r in comp)
rules = sheets["Criterios"]
setup(rules, "Criterios de la simulación y límites de uso", [31, 110])
rows = [
    ("Periodo y fuentes", "Paquete ARGOS (01 a 05). Se usa el mes del programa activo de enero a marzo de 2027. El buffer de bajas no aporta demanda."),
    ("Actividades", "Estatus por actividad: " + ", ".join(f"{k} {v}" for k, v in prog.most_common()) + ". El mantenimiento preventivo que comparte folio con un HIM queda separado para validación."),
    ("Origen de la lista", "01_BASE_ACTIVIDADES define barco y mes. 02_SOLICITUDES_SI contrasta el folio. 04_INS_CUANT de 801, 815 y 819 aporta cantidades. El barco puede diferir del contrato de compra."),
    ("Folio compartido", "Un folio se cuenta una sola vez, en el primer mes aplicable, y se listan todos sus ID."),
    ("Partida", "Folio o actividad, código SAP y unidad. Sin SAP se agrupa por texto y unidad. Se excluyen servicios, trabajos, cancelaciones y repeticiones idénticas."),
    ("Compras", "03_LUM se enlaza por folio y tipo compatible, o por UDC exacta, tipo y contrato del trimestre. Entre contratos se exige además SAP y unidad iguales. La compra no incrementa el inventario."),
    ("Prioridad", "Primero se cubre la cantidad LUM recibida o en traspaso y después la cantidad con orden de compra, limitadas a demanda y saldo. Las gestiones sin orden compiten por el saldo residual."),
    ("Apartados", f"{n_review} registros LUM vinculados difieren en código o unidad. Se apartó saldo para {n_held} registros con recepción u orden. No cuentan como cobertura."),
    ("Sin enlace", f"{n_free} registros LUM del trimestre no cancelados quedaron sin vínculo inequívoco. Verificar compromisos fuera del programa antes de liberar saldos."),
    ("Inventario", "05_INVENTARIOS_TIERRA, solo libre utilización. Se excluyen tránsito, calidad, bloqueado, BAJA y almacén vacío. La simulación no hizo movimientos en SAP."),
    ("Optimización", "Se reservan primero listas completables, luego mes y menor pendiente. Orden de almacén SOBR, DISP, PROY; dentro de cada uno, primero saldos pequeños. Sin fecha de alta no se mide antigüedad."),
    ("Sustituciones", "Hermes compara descripciones técnicas y solo propone coincidencias exactas sin avisos, sobre el faltante. Revisar grado, acabado, norma y certificados antes de sustituir."),
    ("Unidades", "No se convierte peso a longitud ni piezas a superficie. Las partidas en M2 con inventario en PZA quedan como Unidad distinta; confirmar dimensiones útiles y corte."),
    ("Lectura de Listas", "Pendientes incluye parciales. Las columnas de escenario cuentan partidas completas. Equivalentes suma fracciones de cobertura."),
    ("Trazabilidad", "Las filas citan el registro CSV, con el encabezado como fila 1. El valor proporcional se prorratea con VALOR LIBRE UTIL. sin asumir moneda ni ahorro."),
    ("Revisión previa al surtido", "Confirmar PEP, reservas de otros periodos, existencia física, cortes de tramos y liberación entre proyectos. No incluye inventario a bordo."),
]
band(rules, 5, ["Tema", "Regla aplicada"])
for i, (k, v) in enumerate(rows):
    a, b = rules.cell(6 + i, 2, k), rules.cell(6 + i, 3, v)
    a.font = Font(name=FONT, size=10, bold=True, color=TEAL)
    b.font = body
    for c in (a, b):
        c.alignment = Alignment(vertical="top", wrap_text=True)
    rules.row_dimensions[6 + i].height = 40

wb.calculation.fullCalcOnLoad = True
path = OUT / "Hermes_Flota_T1_2027.xlsx"
wb.save(path)
print("Exportado", path)
