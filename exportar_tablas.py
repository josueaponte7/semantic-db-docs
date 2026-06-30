"""
Genera `tablas_inventario.json` con métricas por tabla para priorizar.

Lee SQL Server vía `db.py` (mismo filtro de ruido) y vuelca un JSON con:
nombre, total_cols, documentadas, sin_doc, cobertura_pct, estado,
count_fks_entrantes, count_fks_salientes.

Este archivo NO escribe en SQL Server. Es read-only puro.

Uso (sin args — Run en PyCharm):
    python exportar_tablas.py
"""

import json
import sys
from datetime import datetime

import db


SALIDA = 'tablas_inventario.json'


def main():
    print("Conectando a SQL Server...")
    conn = db.conectar()

    print("Obteniendo auditoría por tabla...")
    auditoria = db.obtener_auditoria(conn)

    print("Contando FKs entrantes/salientes...")
    fks = db.obtener_fks_counts(conn)

    conn.close()

    if not auditoria:
        sys.exit("No hay tablas en el inventario tras aplicar el filtro de ruido.")

    tablas = []
    for row in auditoria:
        fk_info = fks.get(row.tabla, {'entrantes': 0, 'salientes': 0})
        tablas.append({
            'nombre':              row.tabla,
            'total_cols':          row.total_cols,
            'documentadas':        row.documentadas,
            'sin_doc':             row.sin_doc,
            'cobertura_pct':       float(row.cobertura_pct or 0),
            'estado':              row.estado,
            'count_fks_entrantes': fk_info['entrantes'],
            'count_fks_salientes': fk_info['salientes'],
        })

    tablas.sort(key=lambda t: t['nombre'])

    total_cols = sum(t['total_cols']   for t in tablas)
    total_docs = sum(t['documentadas'] for t in tablas)
    cobertura  = round(100.0 * total_docs / total_cols, 2) if total_cols else 0.0

    payload = {
        'metadata': {
            'base_datos':    db.BASE_DATOS,
            'generado':      datetime.now().isoformat(timespec='seconds'),
            'total_tablas':  len(tablas),
            'total_cols':    total_cols,
            'total_docs':    total_docs,
            'total_sin_doc': total_cols - total_docs,
            'cobertura_pct': cobertura,
        },
        'tablas': tablas,
    }

    with open(SALIDA, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\nInventario generado: {SALIDA}")
    print(f"Tablas: {len(tablas)}")
    print(f"Columnas: {total_cols} ({total_docs} documentadas, {cobertura}% cobertura)")


if __name__ == '__main__':
    main()