# Validación del cruce SAP de Hermes

El corte local de junio de 2026 contiene 13,066 filas de requerimientos y
7,344 filas con código de inventario. Se utilizó la primera hoja de cada archivo.
Los libros originales permanecen intactos. Los descuentos se simulan en memoria.

## Cómo repetir la auditoría

Desde la raíz del proyecto con las dependencias de desarrollo instaladas, ejecuta

```bash
.venv/bin/python -m pytest -o addopts='' -q -rs
.venv/bin/python scripts/audit_sap.py "data/fixtures/INVENTARIOS GENERALES 15.06.2026.xlsx" "data/fixtures/CONTROL MATERIALES 16.06.2026.xlsx" --output data/outputs/audit.csv
```

La interfaz permite elegir el mapeo manualmente. Las preferencias anteriores
tienen prioridad sobre las sugerencias. Para reproducir el corte usa estas columnas.

| Origen | Descripción | Cantidad | Unidad detectada | Identificador |
|---|---|---|---|---|
| GENERALES ATL | Descripcion Larga | CANT | U.M. | CODIGO |
| CONTROL 2026 | DESCRIPCION DEL MATERIAL | CANTIDAD TOTAL | UNIDAD | Fila de Excel |

El CSV técnico muestra candidatos incluso cuando requieren revisión o se agotaron.
Para contar descuentos usa `cantidad_asignada > 0`. En el reporte de usuario las
columnas de asignación permanecen vacías si no se descontó stock.

## Resultado del corte

| Indicador | Base 29ac5ef | Motor ampliado (regla de pared, dic 2026) |
|---|---:|---:|
| Familias reconocidas en requerimientos | 5 | 36 |
| Filas de requerimientos con familia | 6,608 | 12,977 |
| Filas de inventario con familia | 1,228 | 6,520 |
| Requerimientos totalmente cubiertos | 1,270 | 2,006 |
| Requerimientos parcialmente cubiertos | 126 | 246 |
| Candidatos que requieren revisión | 39 | 3,231 |
| Candidatos compatibles sin saldo | 2,940 | 4,524 |

De los 12,738 renglones con demanda positiva, 2,670 no tuvieron candidato
compatible y 61 quedaron sin familia. Otros 328 renglones tenían cantidad nula,
inválida o no positiva. El motor los conserva sin asignación. Al contar todas
las filas quedan 89 sin familia, incluidas notas de actividad y textos incompletos.

De las 2,252 filas con alguna asignación, el primer candidato se clasificó como
exacto en 1,352, aceptable dimensionalmente en 800 y de pared superior en 100.
El cruce verifica saldos no negativos, balance de cantidades por familia,
unidades y ausencia de descuentos para casos en revisión. Estos controles
no sustituyen el dictamen de ingeniería sobre equivalencia técnica.

## Alcance y decisiones

- **Regla de pared (validación humana, 14 dic 2026):** el espesor de pared o
  cédula suministrado debe ser igual o mayor que el requerido, nunca menor.
  Aplica a tubería, bridas, codos y a `pared`/`pared_derivacion` de niples, tees,
  reducciones, coples, tapones y olets. La pared mayor se marca
  `ACEPTABLE_SUPERIOR` y se consume después de la pared igual. En bridas se compara
  el espesor explícito o el resuelto por cédula; si el requerimiento indica pared y el
  inventario no, la brida queda en revisión. Antes de la corrección, el corte de junio
  tenía 20 bridas asignadas con pared menor; ahora tiene 0 (`tests/test_wall_rule.py`).
- Las cinco familias originales mantienen reglas propias. Un espárrago sin grado ni norma
  puede admitirse dimensionalmente según la regla histórica. Un grado explícito
  ilegible o contradictorio exige revisión. Si el requerimiento especifica
  servicio NACE, la falta de evidencia en inventario bloquea la asignación.
- Pueden descontar existencias los niples, tapones, tees, reducciones, coples,
  olets, placas, soleras, redondos, perfiles, tornillos y tuercas que cumplan
  la política. Cada extremo de una reducción requiere su propia resolución de pared.
  Las placas lisas sin corte se concilian por área y los perfiles angulares por
  longitud. No hay conversión entre pieza, masa, área y longitud. Se normaliza
  ML como metro lineal y M² como M2. Cuando faltan columnas de unidad, las
  nuevas familias de material a granel quedan en revisión. Las familias por pieza
  pueden procesarse sin columna de unidad.
- Solo se sugieren para revisión válvulas, prefabricados, abrazaderas, conectores,
  rejillas, masillas, tubing, láminas, flejes, hebillas, arandelas, medias cañas,
  neopreno, cables, boquillas, instrumentos, cintas, kits de aislamiento y láminas
  de sello. Cuando falta el atributo de búsqueda o hay un conflicto conocido,
  el motor puede descartar el candidato. Los componentes de un prefabricado
  nunca se tratan como existencias independientes.
- La política está en `src/hermes/services/material_parsing/catalog.py`. El
  puntaje de coincidencia expresa coincidencia de atributos comparados. Una
  advertencia bloqueante prevalece incluso con puntaje 1.

## Evidencia reproducible

La batería pasó 164 pruebas, incluidas 28 comparaciones sobre filas del corte y 12 de la regla de pared.
Los pares de `tests/test_sap_workbooks.py` usan una unidad por lado para aislar
la decisión técnica. Se omiten si los libros privados no están disponibles.

| Fila CONTROL | Código SAP contrastado | Resultado esperado |
|---:|---:|---|
| 12 | 30113525 | Niple compatible pese a la palabra «LONG ITUD» dividida |
| 22 | 30109331 | Placa lisa A36 de media pulgada en m² |
| 467 | 30136907 | Reducción de 6 a 4 pulgadas con ambas paredes verificadas |
| 14 | 30176685 | Válvula de compuerta en revisión |
| 211 | 30184447 | Se excluye el prefabricado de placa A36 |
| 560 | 30109848 | Se excluye el codo roscado para caja soldable |
| 1778 | 30117105 | Se excluye el espárrago de 7½ pulgadas para longitud de 7¾ |

Los pares se seleccionaron para detectar regresiones. El 99.32 % corresponde
a clasificación de requerimientos. Para estimar precisión y exhaustividad
se necesita una muestra independiente de pares etiquetados por ingeniería,
incluidos candidatos descartados, casos sin saldo y solicitudes sin correspondencia.
