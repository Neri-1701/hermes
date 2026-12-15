---
name: hermes-audit-sap
description: Audita la conciliación de Hermes con los Excel locales de inventario SAP y control de materiales. Úsala para medir cobertura, detectar falsos positivos, investigar un código o validar una modificación del motor.
---

Desde la raíz de Hermes, identifica los dos cortes de `data/fixtures`. Para el corte de junio ejecuta

```bash
.venv/bin/python -m pytest -q -rs
.venv/bin/python scripts/audit_sap.py "data/fixtures/INVENTARIOS GENERALES 15.06.2026.xlsx" "data/fixtures/CONTROL MATERIALES 16.06.2026.xlsx" --output data/outputs/audit.csv
```

Para otros cortes pasa las rutas explícitas y un destino nuevo. Revisa las columnas en `scripts/audit_sap.py`. Las pruebas de `tests/test_sap_workbooks.py` dependen del corte de junio. Si se omiten, indícalo. No traslades los números de fila de un corte a otro. Conserva los libros y las salidas detalladas en local.

1. Compara con la corrida anterior sobre los mismos archivos y mapeos. Separa familia detectada, cruce con candidato, revisión, asignaciones, falta de stock y cantidad solicitada cero. Calcula tasas con el denominador explícito. Un porcentaje de familias reconocidas no mide precisión.
2. Revisa primero las asignaciones nuevas, las que cambiaron de código y las que tienen avisos. Usa `fila_requerimiento` y `filas_inventario` para recuperar los textos originales. El mismo código puede estar en varios lotes. Contrasta atributos y evidencia con `MaterialParser.parse_description`. En reportes de usuario solo deben aparecer como asignados códigos con descuento.
3. Para cada error guarda el par con su decisión razonada y prueba una variante que cambie una sola condición técnica. Usa la habilidad `hermes-material-family` para ajustar las reglas. Repite la auditoría completa y verifica saldos, unidades y que ningún caso en revisión consuma inventario.
4. Reporta pares comprobados, regresiones y motivos pendientes. Si faltan especificaciones, mantén la revisión. Evita sumar kilos, metros y piezas para informar cobertura.

Si el usuario autoriza colaboración con Claude, envía únicamente patrones técnicos mínimos, pide una revisión adversarial sin herramientas y limita turnos y presupuesto. Evalúa las recomendaciones con los casos locales. La conciliación funciona sin llamadas a modelos.
