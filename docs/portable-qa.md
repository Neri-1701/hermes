# Hermes Portable 0.6.0 | Evidencia de validación

## Referencia

Auditoría sobre main en 2f0af1f44a55bfc02267849ec57fa60d0677e388. La aplicación y pyproject declaraban 0.4.0. El código identifica 36 familias. Cinco reglas especializadas y doce políticas de catálogo permiten asignación condicionada. Otras 19 exigen revisión.

Los imports de Qt estaban en application.py y ui. El arranque de escritorio usa esos módulos. El dominio y los servicios ya funcionaban sin Qt. El instalador original incluye PySide6 por compatibilidad con escritorio. El ZIP usa pandas para tablas, openpyxl para Excel y la tabla CSV de espesores para resolver cédulas. La lista explícita está en scripts/portable_engine.txt. No incluye la GUI, preferencias locales, tablero, plantillas históricas ni paquetes de terceros. El ZIP necesita que Python y sus dependencias estén disponibles. Los pines directos no fijan todas las transitivas.

El simulador original corría al importar y usaba un trimestre fijo. Ahora el cálculo vive en hermes.services.coverage. El adaptador de informes históricos conserva su periodo por defecto en scripts/legacy_periods.json. Los formatos históricos de Excel y HTML siguen especializados en ese trimestre. El portátil genera nuevas salidas por mes ISO. Su Excel es una instantánea sin fórmulas y el HTML descarga dictámenes locales sin persistencia automática ni firma. La entrada portátil necesita las cinco tablas CSV. Los libros originales con mapeos arbitrarios siguen siendo parte del escritorio.

## Ejecución local

Linux, Python 3.12.16, pandas 2.2.3, openpyxl 3.1.5, PySide6 6.12.1 solo para escritorio. pytest 9.2.0. Una advertencia de deprecación del complemento anyio.

| Batería | Aprobadas | Omitidas | Fallidas |
| --- | ---: | ---: | ---: |
| Antes | 136 | 28 | 0 |
| Después | 172 | 28 | 0 |

Las 28 omisiones corresponden a pares de dos libros SAP privados ausentes. Se conservaron las pruebas originales. El escritorio pasó las pruebas Qt offscreen y la construcción de wheel con versión 0.6.0. No se probó manualmente en Windows ni macOS.

La prueba de inventario dividido falló antes de la corrección. Dos archivos con fila 2 sobrescribían un lote en el diccionario de existencias. El motor ahora numera por tabla concatenada y el portátil conserva archivo y registro lógico en sources. Dos pruebas adicionales detectaron que la coincidencia de código no protegía frente a atributos contradictorios y faltaba identificar PROY. El portátil bloquea evidencia insuficiente o incompatible y señala liberación de PEP. Esta cautela puede reducir cobertura respecto al cálculo histórico, sobre todo con textos SAP abreviados. Un código compartido por descripciones diferentes requiere revisión. Los registros duplicados por SAP, almacén, PEP y lote requieren consolidación previa.

## Comparación reproducible

Con Python y dependencias instalados en un entorno aislado, desde la raíz del repositorio y con rutas de destino nuevas.

    python -m pip install -r requirements-dev.txt
    python -m pytest -o addopts= -q
    python scripts/build_portable.py
    python -m zipfile -e dist/hermes-argos.zip build/check
    python build/check/hermes-argos/tests/smoke.py
    git worktree add --detach ../hermes-reference 2f0af1f44a55bfc02267849ec57fa60d0677e388
    python scripts/compare_portable.py ../hermes-reference build/check/hermes-argos

El comparador carga el servicio original en otro intérprete. Con el ejemplo sintético coincidieron las cuatro tablas técnicas completas y, al convertir el nombre del mes a ISO, los campos originales de demanda (2 filas, 50 campos), existencias (2, 10), movimientos (3, 15) y compras (2, 16). Una pieza recibida de LUM tuvo prioridad. Dos se reasignaron en simulación. La última pieza sigue faltando aunque existe un sustituto pendiente. No se demuestra equivalencia universal ni rendimiento sobre cortes privados.

En un entorno virtual nuevo sin Qt, con las dos dependencias directas y sus transitivas, se bloquearon los eventos de socket de Python. Pasaron selftest y simulate. Sin pandas el diagnóstico terminó con código 2. Se verificaron dos construcciones idénticas, integridad, entradas corruptas, rutas ZIP, columnas, cantidades, agotamiento, unidades, advertencias, HTML y fórmulas inertes, orden, conservación y esquemas. Chromium sin interfaz descargó un borrador con confirmed falso. Node ejecutó el adaptador de Drive con servicios simulados y rechazó confirmaciones. Apps Script y Gemini corporativos requieren validación en destino. El protocolo está en portable/references/agents.md. No se ha desplegado ARGOS.

## Artefactos

46 archivos, 78 141 bytes ZIP y 287 504 bytes descomprimidos. Los dos nombres corresponden a los mismos bytes. SHA-256 del ZIP de referencia en Python 3.12.16 con compresión DEFLATE nivel 9.

    85c98aa714e0a438dc309e88b39552fcb157b31870391ad9e954e5dcd02f33a2

Usar una copia confiable del hash por separado. El manifiesto interno detecta corrupción, pero no autentica al autor. Los informes contienen datos del usuario y deben permanecer en almacenamiento autorizado. No se hizo una auditoría forense del historial Git. Los ZIP se construyen con una lista permitida y ejemplos sintéticos.
