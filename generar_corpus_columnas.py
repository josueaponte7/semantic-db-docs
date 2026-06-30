import csv
from collections import defaultdict

ENTRADA = 'pendientes.csv'
SALIDA = 'corpus_columnas_limpias.csv'
CABECERAS = ['schema', 'tabla', 'columna', 'tipo', 'tamano', 'pk', 'fk', 'relacionada', 'descripcion', 'texto_passage']

with open(ENTRADA, encoding='utf-8-sig', newline='') as f:
    filas = list(csv.DictReader(f, delimiter=';'))

# solo filas con descripción
docs = [r for r in filas if r['descripcion'].strip()]

# (columna, tipo) que aparecen en UNA sola tabla → clave única
tablas_por_clave = defaultdict(set)
for r in docs:
    tablas_por_clave[(r['columna'], r['tipo'])].add(r['tabla'])

limpias = [r for r in docs
           if len(tablas_por_clave[(r['columna'], r['tipo'])]) == 1]

for r in limpias:
    r['texto_passage'] = f"passage: {r['tabla']}.{r['columna']} — {r['descripcion'].strip()}"

with open(SALIDA, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=CABECERAS, delimiter=';', extrasaction='ignore')
    w.writeheader()
    w.writerows(limpias)

print(f"{len(limpias)} filas en {SALIDA}")