"""Write review-only artifacts. Operational text is never HTML or a formula."""

import json
from html import escape

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf8",
    )


def workbook(path, result):
    book = Workbook()
    book.remove(book.active)
    book.properties.version = result["version"]
    tabs = {
        "summary": "Cobertura",
        "near": "Ultima brecha",
        "shortages": "Faltantes",
        "reassignments": "Reasignaciones",
        "substitutes": "Sustitutos",
        "demand": "Demanda",
        "movements": "Movimientos",
        "stock": "Existencias",
        "lum": "Compras",
        "program": "Programa",
        "excluidas": "Exclusiones",
        "matches": "Coincidencias",
        "requirements": "Requerimientos",
        "inventory": "Inventario",
        "user_report": "Detalle",
        "candidates": "Candidatos",
    }
    sheets = {
        "Ejecucion": [
            {"campo": k, "valor": v}
            for k, v in result.items()
            if k not in tabs and k != "sources"
        ]
    }
    sheets.update({label: result[key] for key, label in tabs.items() if key in result})
    for label, rows in sheets.items():
        ws = book.create_sheet(label)
        headers = list(dict.fromkeys(k for r in rows for k in r)) or ["Sin registros"]
        ws.append(headers)
        for i, r in enumerate(rows, 2):
            for j, k in enumerate(headers, 1):
                v = r.get(k)
                if isinstance(v, (dict, list)):
                    v = json.dumps(v, ensure_ascii=False)
                if isinstance(v, str) and len(v) > 32767:
                    raise ValueError("Excel cell exceeds limit")
                cell = ws.cell(i, j, v)
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        for c in ws[1]:
            c.font = Font(color="FFFFFF", bold=True)
            c.fill = PatternFill("solid", fgColor="124559")
            ws.column_dimensions[get_column_letter(c.column)].width = (
                45
                if c.value in ("desc", "requirement", "valor", "reason")
                else max(16, len(c.value) + 3)
            )
    book.save(path)


def review(path, result):
    rows = []
    for n, r in enumerate(result["movements"]):
        fields = [
            r["id"],
            r["key"],
            r["ship"],
            r["stage"],
            r.get("requirement", ""),
            r["mat"],
            r.get("catalog", r["desc"]),
            r["wh"],
            r["lot"],
            r["used"],
            r["um"],
            r["status"],
            "Liberar PEP" if r["requires_pep_release"] else "",
            json.dumps(r["requested_attributes"], ensure_ascii=False),
            json.dumps(r["stock_attributes"], ensure_ascii=False),
        ]
        rows.append(
            "<tr>"
            + "".join("<td>" + escape(str(v)) + "</td>" for v in fields)
            + f'<td><select id="m{n}"><option>Pendiente</option><option>Conforme</option><option>Rechazar</option><option>Consultar</option></select><input placeholder="Observaciones"></td></tr>'
        )
    path.write_text(
        """<!doctype html><html lang="es"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Hermes | Revisión</title>
<style>body{font:15px system-ui;color:#123448;margin:2rem}table{border-collapse:collapse}td,th{padding:10px;text-align:left;border-bottom:1px solid #bce}th,button{background:#124559;color:white;position:sticky;top:0}tr:nth-child(even){background:#edf6fa}input,select,button{padding:8px}</style>
<h1>Revisión de movimientos | Hermes """
        + result["version"]
        + """</h1>
<p>Simulación. Los dictámenes se descargan como borrador local. No autorizan movimientos ni modifican SAP.</p>
<button id="save">Descargar revisión</button>
<table><thead><tr>"""
        + "".join(
            "<th>" + h + "</th>"
            for h in "ID Folio Barco Etapa Requerimiento SAP Descripción Almacén Lote Cantidad UM Estado PEP Solicitado Disponible Dictamen".split()
        )
        + """</tr></thead><tbody>"""
        + "".join(rows)
        + """</tbody></table>
<script>
document.getElementById('save').onclick=()=>{
 const rows=Array.from(document.querySelectorAll('tbody tr'),(tr,index)=>({
 index,id:tr.cells[0].textContent,sap:tr.cells[5].textContent,
 opinion:tr.querySelector('select').value,note:tr.querySelector('input').value}));
 if(rows.some(r=>r.opinion==='Rechazar'&&!r.note.trim())){alert('Documente el motivo del rechazo');return;}
 const a=document.createElement('a');
 const draft={run:'"""
        + result["run_id"]
        + """',confirmed:false,rows};
 a.href=URL.createObjectURL(new Blob([JSON.stringify(draft)],{type:'application/json'}));
 a.download='revision.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
</script></html>""",
        encoding="utf8",
    )


def export(out, result):
    write_json(out / "result.json", result)
    write_json(
        out / "execution.json",
        {
            k: result[k]
            for k in (
                "run_id",
                "version",
                "timestamp",
                "parameters",
                "hashes",
                "dependencies",
                "warnings",
            )
        },
    )
    workbook(out / "detail.xlsx", result)
    if "demand" not in result:
        return
    write_json(
        out / "audit.json",
        dict(
            result["audit"],
            run_id=result["run_id"],
            version=result["version"],
            warnings=result["warnings"],
            blocked=[r["id"] for r in result["demand"] if r["block"]],
        ),
    )
    review(out / "validation.html", result)
    lines = [
        f"Hermes {result['version']} | Simulacion de cobertura",
        f"Corte {result['cutoff'] or 'sin informar'}",
        f"{len(result['shortages'])} de {len(result['demand'])} partidas con faltante.",
        f"{len(result['near'])} listas a una partida del cierre. {len(result['unquantified'])} sin demanda procesable.",
        f"{len(result['reassignments'])} movimientos de reasignacion sujetos a autorizacion.",
        f"{len(result['substitutes'])} sustituciones pendientes de ingenieria, excluidas de la cobertura.",
        "PROY requiere liberar PEP. El escenario libre usa solo SOBR y DISP.",
        "Ningun movimiento confirmado. Ver detail.xlsx y audit.json.",
        "",
    ]
    for r in result["summary"]:
        lines.append(
            "{ship} | {period} | {complete}/{items} completas | {partial} parciales | {free_complete} completas con saldo libre".format(
                **r
            )
        )
    lines.extend(result["warnings"])
    (out / "executive.txt").write_text("\n".join(lines) + "\n", encoding="utf8")
