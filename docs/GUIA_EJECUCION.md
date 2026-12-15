# Hermes · Guía de ejecución e implementación

Guía para correr Hermes de nuevo o adaptarlo a otro proyecto, periodo o empresa.
Hermes cruza lo que pide ingeniería con el inventario SAP existente. Lee las
descripciones técnicas, identifica familia y atributos (diámetro, cédula, espesor,
grado, norma, extremos…) y asigna existencias sin duplicar saldos ni mezclar unidades.
La conciliación corre en local y no consume IA.

## 1. Requisitos e instalación

- Python 3.10 o superior (probado con 3.12).
- Opcional: Node 18+ para regenerar la presentación y Excel o LibreOffice para abrir el libro de resultados.

```bash
cd hermes
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pytest -o addopts='' -q    # debe terminar en "passed"
```

`tests/test_sap_workbooks.py` se omite si no están los libros privados en `data/fixtures/`.

## 2. Estructura

| Ruta | Contenido |
|---|---|
| `src/hermes/services/material_parser.py` y `material_parsing/` | Lectura técnica de descripciones: 36 familias, extractores y resolución de cédula a espesor. |
| `src/hermes/services/material_parsing/catalog.py` | Política por familia: ancla, campos obligatorios, unidad y si requiere revisión. |
| `src/hermes/services/reconciliation.py` | Comparación técnica, reglas de aceptación y descuento secuencial de existencias. |
| `scripts/audit_sap.py` | Auditoría del motor con un corte SAP (inventario contra control de materiales). |
| `scripts/argos_quarter.py` | Simulación de cobertura de un periodo con un paquete ARGOS. |
| `scripts/argos_workbook.py` | Libro Excel de resultados con fórmulas vivas. |
| `scripts/argos_validation.py` y `argos_validation_template.html` | Página de validación humana: apruebo, rechazo y comentario. |
| `docs/presentacion/build_deck.js` | Presentación gerencial (pptxgenjs). |
| `.agents/skills/` (enlazado en `.claude/skills/`) | Skills de IA para repetir cada proceso con Claude Code o Codex. |

Los datos de entrada y las salidas (`data/fixtures`, `data/outputs`, `*.xlsx`) están en `.gitignore`. Nunca se publican.

## 3. Flujos de trabajo

### 3.1 Aplicación de escritorio

```bash
python main.py
```

Carga inventario y requerimientos (.xlsx), confirma el mapeo de columnas y genera el cruce y el reporte final.

### 3.2 Auditoría del motor con un corte SAP (skill `hermes-audit-sap`)

```bash
python scripts/audit_sap.py "data/fixtures/<INVENTARIO>.xlsx" "data/fixtures/<CONTROL>.xlsx" \
  --output data/outputs/audit.csv > data/outputs/audit-summary.txt
```

Compara con la corrida anterior antes de aceptar un cambio del motor. Revisa sobre todo las asignaciones nuevas y las que cambiaron de código.

### 3.3 Cobertura de un periodo con ARGOS (skill `hermes-argos-cobertura`)

```bash
PKG=~/Desktop/ARGOS_Paquete_IA_FLOTA_<fecha>     # 01_ a 05_*.csv
OUT=data/outputs/argos_<periodo>
python scripts/argos_quarter.py "$PKG" "$OUT" > "$OUT/run.txt"
python scripts/argos_workbook.py "$OUT" "Cobertura de materiales de la flota, <periodo>"
```

Orden de asignación:

1. LUM recibida o en traspaso de la propia actividad.
2. LUM con orden de compra.
3. Reasignación del saldo libre: SOBR, luego DISP y al final PROY.
4. En un escenario aparte, sustitutos técnicos con otro código SAP, que solo cuentan con aprobación de ingeniería.

El libro trae Resumen, Listas, Brechas, Cambios, Programa, Partidas, Asignaciones, Inventario, Compras, Alternativas y Criterios.

### 3.4 Validación humana

```bash
python scripts/argos_validation.py "$PKG" ~/Desktop/Hermes_Validacion_<periodo>.html
```

1. Abre el HTML en el navegador y escribe tu nombre como revisor.
2. Revisa primero los sustitutos y las tarjetas marcadas con «⚠ Distinto».
3. Aprueba o rechaza cada partida. Al rechazar, el comentario es obligatorio.
4. Exporta el CSV con frecuencia. Con *Importar CSV* retomas la revisión o juntas la de varios revisores.
5. Cada decisión queda ligada al código y la cantidad suministrados. Si Hermes cambia el suministro, la partida vuelve a pendiente.

Cada rechazo se convierte en una regla del motor:

1. Agrupa los rechazos por motivo.
2. Escribe una prueba con el par real (como `tests/test_wall_rule.py`).
3. Corrige el motor con la skill `hermes-material-family`.
4. Corre la auditoría (3.2) y regenera la simulación (3.3) y la página (3.4).

### 3.5 Presentación gerencial

```bash
cd docs/presentacion
npm install pptxgenjs react react-dom react-icons sharp jszip
SKILL=<ruta a la skill pptx con scripts/apply_theme.js> node build_deck.js ~/Desktop/Hermes_Resultados.pptx
```

Las cifras están escritas en el script. Actualízalas con `run.txt` y el libro de resultados antes de regenerarla.

## 4. Reglas de negocio vigentes

- **Pared:** el espesor de pared o cédula suministrado debe ser **igual o mayor, nunca menor**. La pared mayor se marca `ACEPTABLE_SUPERIOR` y se consume después de la igual. Aplica a tubería, bridas, codos y a la pared de niples, tees, reducciones, coples, tapones y olets.
- **Coincidencia:** diámetro, longitud, clase, tipo, cara, extremos, grado y norma deben coincidir. Una discrepancia conocida excluye el candidato, y un dato necesario faltante impide descontar.
- **Unidades:** no se convierten unidades (pieza, kilo, metro, metro cuadrado). ML equivale a M y M² a M2.
- **Servicio NACE:** si el requerimiento lo pide, el inventario debe acreditarlo.
- **Revisión:** las familias con `review=True` (válvulas, prefabricados, láminas…) solo se sugieren y nunca descuentan.
- **Inventario utilizable:** solo libre utilización. Se excluyen tránsito, calidad, bloqueado y BAJA.
- **Primero lo comprado:** las compras LUM con código o unidad por aclarar apartan su saldo antes de reasignarlo.

## 5. Adaptar a otro proyecto

| Cambio | Dónde |
|---|---|
| Otro periodo | `months` y los meses LUM (`ENE27`…) al inicio de `scripts/argos_quarter.py`. |
| Otro barco o contrato | `shipcto` y `cto` en `argos_quarter.py`, y `SHIPS` en `argos_workbook.py`. |
| Otros almacenes elegibles | `basic`, `pool` y las listas de `simulate(...)` al final de `argos_quarter.py`. |
| Otro formato de origen | `read()` y los nombres de columna en `argos_quarter.py`. Para la app, el mapeo de columnas. |
| Familia nueva o regla técnica | Skill `hermes-material-family`: `domain/materials.py`, `catalog.py`, `extractors/catalog_items.py` y pruebas primero. |
| Otra empresa sin ARGOS | Usa la app (3.1) o `audit_sap.py` con dos Excel: inventario y requerimientos. |

## 6. Checklist antes de entregar resultados

- [ ] `pytest` pasa por completo.
- [ ] Ningún lote queda negativo (aserciones de `argos_quarter.py`) y lo consumido no supera la libre utilización.
- [ ] Ninguna asignación tiene pared menor. Usa la verificación de la sección 4 o `tests/test_wall_rule.py`.
- [ ] Los porcentajes se reportan por partidas y por unidad, sin sumar kilos, metros y piezas.
- [ ] Los escenarios están separados: base, solo DISP y SOBR, otros almacenes, sustitutos y sin apartados.
- [ ] Los valores aparecen como valor libre SAP, sin moneda ni ahorro supuestos.
- [ ] La validación humana se exportó y sus rechazos están convertidos en pruebas.

## 7. Problemas conocidos

- Sin LibreOffice, las fórmulas del Excel se calculan al abrirlo en Excel. Para verificarlas, evalúalas en Python como indica la skill.
- Algunos navegadores no guardan datos para archivos `file://`. La página lo avisa; exporta el CSV.
- Keynote no dibuja las gráficas de pptxgenjs. Revisa la presentación en PowerPoint.
