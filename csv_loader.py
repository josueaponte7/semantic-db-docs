"""
Carga `pendientes.csv` y construye el modelo en memoria.

Responsabilidades:
- Leer el CSV con la cabecera definida por `descripciones.py`.
- Producir un diccionario {tabla: [ColumnaRow, ...]}.
- Calcular la auditoría por tabla a partir de ese diccionario.

Módulo importable por los generadores (`generar_pdf_desde_csv.py`,
`generar_json_desde_csv.py`, etc.). No depende de la BD ni del LLM,
no tiene CLI.
"""

import csv
from collections import defaultdict, namedtuple


ColumnaRow = namedtuple(
    'ColumnaRow',
    'Columna Tipo Tamano Nulo EsPK EsFK Relacionada Descripcion',
)
AuditoriaRow = namedtuple(
    'AuditoriaRow',
    'tabla total_cols documentadas sin_doc cobertura_pct estado',
)


def cargar_csv(path):
    diccionario = defaultdict(list)
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter=';')
        for fila in reader:
            descripcion = (fila.get('descripcion') or '').strip()
            if not descripcion:
                descripcion = (fila.get('descripcion_actual') or '').strip()
            diccionario[fila['tabla']].append(ColumnaRow(
                Columna     = fila.get('columna', ''),
                Tipo        = fila.get('tipo', ''),
                Tamano      = fila.get('tamano') or '-',
                Nulo        = '',
                EsPK        = fila.get('pk', '') or '',
                EsFK        = fila.get('fk', '') or '',
                Relacionada = fila.get('relacionada', '') or '',
                Descripcion = descripcion,
            ))
    return diccionario


def construir_auditoria(diccionario):
    auditoria = []
    for tabla, columnas in diccionario.items():
        total = len(columnas)
        docs  = sum(1 for c in columnas if c.Descripcion)
        sin   = total - docs
        pct   = round(100.0 * docs / total, 2) if total else 0.0
        if docs == total:
            estado = 'Completa'
        elif docs == 0:
            estado = 'Sin documentar'
        else:
            estado = 'Parcial'
        auditoria.append(AuditoriaRow(
            tabla=tabla, total_cols=total, documentadas=docs,
            sin_doc=sin, cobertura_pct=pct, estado=estado,
        ))
    auditoria.sort(key=lambda r: (r.cobertura_pct, -r.total_cols))
    return auditoria