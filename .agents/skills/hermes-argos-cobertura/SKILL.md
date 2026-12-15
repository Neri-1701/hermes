---
name: hermes-argos-cobertura
description: Simula cuánto material programado de la flota se puede surtir con el inventario de tierra existente, a partir de un paquete ARGOS (actividades, SI, LUM, cuantificaciones INS e inventarios). Úsala para un nuevo corte o trimestre, para medir cobertura por mes, barco y lista, o para identificar faltantes y saldos rezagados que se pueden consumir.
---

La simulación no escribe en SAP ni modifica el paquete. Solo produce archivos locales.

## Ejecutar

Desde la raíz de Hermes:

```bash
PKG=~/Desktop/ARGOS_Paquete_IA_FLOTA_<fecha>     # carpeta con 01_ a 05_*.csv
OUT=data/outputs/argos_<periodo>
.venv/bin/python scripts/argos_quarter.py "$PKG" "$OUT" > "$OUT/run.txt"
.venv/bin/python scripts/argos_workbook.py "$OUT" "Cobertura de materiales de la flota, <periodo>"
```

`argos_quarter.py` escribe `demand.csv`, `lum.csv`, `movements.csv`, `stock.csv`, `excluidas.csv` y `tables.json`. `argos_workbook.py` arma `Hermes_Flota_T1_2027.xlsx` con fórmulas vivas en Resumen. Para otro trimestre cambia `months` y los meses LUM (`ENE27`, `FEB27`, `MAR27`) al inicio de `argos_quarter.py`. Si aparece un barco nuevo, agrégalo a `shipcto` y a `SHIPS`.

## Verificar antes de reportar

1. El script debe terminar sin `AssertionError`. Las aserciones comprueban que ningún lote quede negativo, que la unidad coincida y que lo asignado más el pendiente sume la demanda.
2. Cruza `movements.csv` contra `05_INVENTARIOS_TIERRA.csv` por `line`. Lo consumido por fila no puede superar `LIBRE UTILIZACIÓN`, y el código y el almacén deben coincidir.
3. Sin LibreOffice, evalúa en Python las fórmulas de Resumen (SUMIF/COUNTIF sobre Listas y Partidas) y compáralas con `run.txt`.
4. Ejecuta `.venv/bin/python -m pytest -q`. Si el motor cambió, corre también `hermes-audit-sap`.

## Cómo reportar

- Reporta partidas completas sobre el total de partidas (folio + SAP + unidad), por mes y barco. No sumes PZA, M, M2 y KG; da el porcentaje de cantidad por unidad.
- Separa siempre los escenarios: solo DISP y SOBR (saldo libre real), base con PROY (requiere liberar el PEP), otros almacenes, sustitutos de Hermes (requieren ingeniería) y sin apartados LUM.
- Informa las listas completas y las que están a una partida de cerrarse (hoja Brechas, columna Última brecha). Es la palanca más útil para compras.
- Para hablar de inventario rezagado, usa el valor consumido de DISP y SOBR contra su valor libre inicial. No lo presentes como ahorro, porque el archivo no indica moneda ni antigüedad.
- Las sustituciones de la hoja Alternativas son propuestas. Ninguna cuenta como cobertura en el escenario base.

## Validación humana

```bash
.venv/bin/python scripts/argos_validation.py "$PKG" ~/Desktop/Hermes_Validacion_<periodo>.html
```

Genera un HTML autónomo, sin dependencias externas, con cada partida que Hermes surtió desde inventario: reasignaciones con el mismo código SAP y sustitutos con otro código. Cada tarjeta compara la partida requerida con la suministrada, junto con los atributos que extrajo Hermes y los lotes. El revisor aprueba o rechaza. Si rechaza, el comentario es obligatorio. Las decisiones se guardan en el navegador y se exportan o importan como CSV (columna `Clave` = `ID|Tipo`). Usa los rechazos como pares de prueba en `hermes-material-family`.
