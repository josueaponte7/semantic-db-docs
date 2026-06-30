import csv

ENTRADA = 'pendientes.csv'
TABLAS = {'POLIZAS', 'LotesPolizas'}

with open(ENTRADA, encoding='utf-8-sig', newline='') as f:
    reader = csv.DictReader(f, delimiter=';')
    cabeceras = reader.fieldnames
    filas = list(reader)

vaciadas = 0
for fila in filas:
    if fila['tabla'] in TABLAS and fila['descripcion'].strip():
        fila['descripcion'] = ''
        vaciadas += 1

with open(ENTRADA, 'w', encoding='utf-8-sig', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=cabeceras, delimiter=';')
    writer.writeheader()
    writer.writerows(filas)

print(f"Vaciadas {vaciadas} descripciones de {TABLAS}")