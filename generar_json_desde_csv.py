"""
Genera `ersm_data.json` a partir de `pendientes.csv`.

JSON estructurado con metadata + auditoría + diccionario, consumible
por la web (`generar_web_desde_json.py`) u otras herramientas.

Estructura:
    {
      "metadata":    { base_datos, generado, total_tablas, total_cols,
                       total_docs, total_sin_doc, cobertura_pct },
      "auditoria":   [ { tabla, total_cols, documentadas, sin_doc,
                         cobertura_pct, estado } ],
      "diccionario": { "<TABLA>": [ { columna, tipo, tamano, nulo,
                                      pk, fk, relacionada, descripcion } ] }
    }

Uso (sin args — pulsa Run en PyCharm):
    python generar_json_desde_csv.py
"""

import json
import os
import sys
from datetime import datetime

from dotenv import load_dotenv

import csv_loader


load_dotenv()

ENTRADA_CSV = 'pendientes.csv'
SALIDA_JSON = 'ersm_data.json'
BASE_DATOS  = os.environ.get('ERSM_DB_NAME', 'SE4458_DEV')


def _columna_a_dict(col):
    return {
        'columna':     col.Columna,
        'tipo':        col.Tipo,
        'tamano':      col.Tamano,
        'nulo':        col.Nulo,
        'pk':          col.EsPK,
        'fk':          col.EsFK,
        'relacionada': col.Relacionada,
        'descripcion': col.Descripcion,
    }


def main():
    if not os.path.exists(ENTRADA_CSV):
        sys.exit(
            f"ERROR: no existe {ENTRADA_CSV} en el directorio actual.\n"
            f"Ejecuta primero `python descripciones.py` para generarlo."
        )

    print(f"Leyendo {ENTRADA_CSV}...")
    diccionario = csv_loader.cargar_csv(ENTRADA_CSV)
    if not diccionario:
        sys.exit(f"{ENTRADA_CSV} está vacío. Nada que volcar.")

    auditoria = csv_loader.construir_auditoria(diccionario)

    total_cols = sum(len(cols) for cols in diccionario.values())
    total_docs = sum(1 for cols in diccionario.values() for c in cols if c.Descripcion)
    cobertura  = round(100.0 * total_docs / total_cols, 2) if total_cols else 0.0

    payload = {
        'metadata': {
            'base_datos':    BASE_DATOS,
            'generado':      datetime.now().isoformat(timespec='seconds'),
            'total_tablas':  len(diccionario),
            'total_cols':    total_cols,
            'total_docs':    total_docs,
            'total_sin_doc': total_cols - total_docs,
            'cobertura_pct': cobertura,
        },
        'auditoria': [a._asdict() for a in auditoria],
        'diccionario': {
            tabla: [_columna_a_dict(c) for c in cols]
            for tabla, cols in sorted(diccionario.items())
        },
    }

    with open(SALIDA_JSON, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\nJSON generado: {SALIDA_JSON}")
    print(f"Tablas: {len(diccionario)}")
    print(f"Columnas: {total_cols} ({total_docs} documentadas, {cobertura}% cobertura)")


if __name__ == '__main__':
    main()