import pandas as pd

df = pd.read_csv(r'C:\Projects\doc-tabla-ersm\pendientes.csv',
                 sep=';', encoding='utf-8-sig')

docs = df[df['descripcion'].fillna('').str.strip() != '']

# (columna, tipo) que aparecen en más de una tabla distinta
colisiones = docs.groupby(['columna', 'tipo'])['tabla'].nunique()
colisiones = colisiones[colisiones > 1]

afectadas = docs.merge(colisiones.reset_index()[['columna', 'tipo']],
                       on=['columna', 'tipo'])

print(f"Descripciones rellenas:        {len(docs)}")
print(f"Claves (col,tipo) colisionadas: {len(colisiones)}")
print(f"Filas afectadas (cota sup.):    {len(afectadas)}")
print(f"Filas limpias (clave única):    {len(docs) - len(afectadas)}")