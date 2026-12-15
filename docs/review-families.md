# Calificación independiente por familia

Mantener la evidencia en almacenamiento privado fuera del repositorio. Ingeniería y un segundo revisor etiquetan pares sin ver la salida del motor. Resolver discrepancias o marcar ambiguous. Registrar en el control privado la revisión de la especificación, el responsable y el corte.

Usar CSV UTF-8 con columnas id,family,label,request,stock,unit,stock_unit,variation. El identificador debe ser opaco y único. family es el valor de MaterialFamily de una de las 19 políticas review. Las etiquetas son positive, negative y ambiguous. Incluir equivalentes correctos con redacción distinta, incompatibles cercanos, descripciones incompletas y pares donde solo varía un atributo crítico. Variar diámetro, clase, extremos, trim, material y unidades según familia. Separar por código, lote documental y corte para evitar pares repetidos entre desarrollo y evaluación.

Ejecutar con el proyecto instalado desde la raíz.

    python scripts/evaluate_families.py /ruta/privada/pares.csv

La hipótesis de evaluación exige candidato, atributos completos idénticos y unidades compatibles. No cambia las reglas de producción. Cada familia con evidencia recibe conteos, precisión TP/(TP+FP), exhaustividad TP/(TP+FN) e identificadores de errores. Un denominador vacío produce null. Los ambiguos se reportan aparte y requieren revisión aunque la hipótesis los sugiera. Una familia sin muestras carece de evaluación. Inspeccionar cada falso positivo y cada ambiguo sugerido. Documentar tamaño, sesgo, incertidumbre y criterios de aceptación acordados por ingeniería antes del corte ciego. Cualquier autorización requiere aprobación técnica y un cambio posterior con pruebas específicas. Ninguna métrica modifica el catálogo.
