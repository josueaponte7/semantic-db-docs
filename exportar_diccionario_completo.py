"""
Genera `ersm_diccionario_completo.json` con TODO el diccionario de datos:
metadata + auditoría por tabla + detalle de cada columna.

Combina dos fuentes:
1. SQL Server: estructura completa (todas las 1078 tablas filtradas, todas
   sus columnas, tipos, FKs, y descripciones MS_Description que ya están
   aplicadas en BD).
2. `pendientes.csv` (si existe): superpone encima las descripciones generadas
   por el LLM y editadas a mano que aún no se han aplicado a BD. Esto permite
   que el JSON refleje TODO el trabajo realizado hasta la fecha, no solo lo
   que está en SQL.

Si `pendientes.csv` no existe, el JSON será un snapshot puro de BD.

Estructura del JSON (compatible con `ersm_data.json`, con extras):
    {
      "metadata":    { base_datos, generado, total_tablas, total_cols,
                       total_docs, total_sin_doc, cobertura_pct,
                       overrides_desde_csv, fuente_descripciones },
      "auditoria":   [ { tabla, total_cols, documentadas, sin_doc,
                         cobertura_pct, estado,
                         count_fks_entrantes, count_fks_salientes } ],
      "diccionario": { "<TABLA>": [ { columna, tipo, tamano, nulo,
                                      pk, fk, relacionada, descripcion } ] }
    }

Este archivo NO escribe en SQL Server. Es read-only puro.

Uso (sin args — Run en PyCharm):
    python exportar_diccionario_completo.py
"""

import csv
import json
import os
import sys
from datetime import datetime

import db


SALIDA       = 'ersm_diccionario_completo.json'
CSV_OVERLAY  = 'pendientes.csv'
FKS_REGLAS   = 'fks_inferidas.json'


def _columna_a_dict(row):
    return {
        'columna':     row.Columna,
        'tipo':        row.Tipo,
        'tamano':      row.Tamano,
        'nulo':        row.Nulo,
        'pk':          'PK' if row.EsPK else '',
        'fk':          'FK' if row.EsFK else '',
        'relacionada': row.Relacionada,
        'descripcion': row.Descripcion,
    }


def _cargar_overlay_csv(path):
    """Devuelve {(tabla, columna): descripcion} con las descripciones
    no vacías de pendientes.csv. Vacío si el CSV no existe."""
    if not os.path.exists(path):
        return {}
    overlay = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter=';')
        for fila in reader:
            desc = (fila.get('descripcion') or '').strip()
            if desc:
                overlay[(fila['tabla'], fila['columna'])] = desc
    return overlay


def _cargar_reglas_fks(path):
    """Lee fks_inferidas.json. Devuelve la lista de reglas o [] si no existe."""
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    return data.get('reglas', [])


def _aplicar_fks_inferidas(dicc_out, reglas):
    """Para cada columna sin FK declarada, intenta matchear una regla.
    Si matchea, marca fk='FK', relacionada=tabla_destino, fk_inferida=true.
    Las reglas 'igual_a' nunca se aplican a la propia tabla destino.
    Si la regla trae 'tablas' (lista opcional), solo se aplica a columnas de
    esas tablas (case-insensitive): permite que una misma columna apunte a
    destinos distintos según la tabla que la usa.
    Devuelve el contador de inferencias aplicadas."""
    if not reglas:
        return 0
    # Precalcula el filtro de tablas de cada regla (None = todas las tablas).
    filtros = [
        {t.lower() for t in r['tablas']} if r.get('tablas') else None
        for r in reglas
    ]
    aplicadas = 0
    for tabla, cols in dicc_out.items():
        tabla_l = tabla.lower()
        for c in cols:
            if c.get('fk'):  # ya tiene FK declarada por la BD, respetar
                continue
            nombre = c['columna']
            for regla, filtro in zip(reglas, filtros):
                tipo  = regla.get('tipo', '').lower()
                patron = regla.get('patron', '')
                destino = regla.get('tabla_destino')
                if not patron or not destino:
                    continue
                if filtro is not None and tabla_l not in filtro:
                    continue
                # Match
                if tipo == 'sufijo':
                    match = nombre.lower().endswith(patron.lower())
                elif tipo == 'igual_a':
                    match = nombre.lower() == patron.lower()
                    # No marcar como FK la PK de su propia tabla
                    if match and tabla.upper() == destino.upper():
                        match = False
                else:
                    match = False
                if match:
                    c['fk'] = 'FK'
                    c['relacionada'] = destino
                    c['fk_inferida'] = True
                    aplicadas += 1
                    break  # primera regla gana
    return aplicadas


def _construir_auditoria(dicc_out, fks):
    """Calcula audit (con FKs) a partir del diccionario YA mergeado, así
    los conteos reflejan el estado post-overlay."""
    auditoria = []
    for tabla, columnas in dicc_out.items():
        total = len(columnas)
        docs  = sum(1 for c in columnas if (c.get('descripcion') or '').strip())
        sin   = total - docs
        pct   = round(100.0 * docs / total, 2) if total else 0.0
        if docs == total:
            estado = 'Completa'
        elif docs == 0:
            estado = 'Sin documentar'
        else:
            estado = 'Parcial'
        fk_info = fks.get(tabla, {'entrantes': 0, 'salientes': 0})
        auditoria.append({
            'tabla':               tabla,
            'total_cols':          total,
            'documentadas':        docs,
            'sin_doc':             sin,
            'cobertura_pct':       pct,
            'estado':              estado,
            'count_fks_entrantes': fk_info['entrantes'],
            'count_fks_salientes': fk_info['salientes'],
        })
    auditoria.sort(key=lambda a: a['tabla'])
    return auditoria


def main():
    print("Conectando a SQL Server...")
    conn = db.conectar()

    print("Contando FKs entrantes/salientes...")
    fks = db.obtener_fks_counts(conn)

    print("Leyendo diccionario completo (todas las columnas)...")
    diccionario_bd = db.obtener_diccionario(conn, tablas_filtro=None, solo_sin_doc=False)

    conn.close()

    if not diccionario_bd:
        sys.exit("No hay tablas en el inventario tras aplicar el filtro de ruido.")

    # Diccionario inicial: estructura de BD + descripciones MS_Description ya aplicadas
    dicc_out = {
        tabla: [_columna_a_dict(row) for row in columnas]
        for tabla, columnas in sorted(diccionario_bd.items())
    }

    # Overlay desde pendientes.csv (lo que el LLM/usuario generó pero aún no se aplicó a BD)
    overlay = _cargar_overlay_csv(CSV_OVERLAY)
    overrides_aplicados = 0
    if overlay:
        print(f"Aplicando overlay desde {CSV_OVERLAY}...")
        for tabla, cols in dicc_out.items():
            for c in cols:
                key = (tabla, c['columna'])
                if key in overlay:
                    c['descripcion'] = overlay[key]
                    overrides_aplicados += 1
        print(f"  {overrides_aplicados} descripciones aplicadas encima del estado de BD")
    else:
        print(f"({CSV_OVERLAY} no existe — JSON reflejará solo el estado de BD)")

    # FKs inferidas desde fks_inferidas.json (relaciones que la BD no declara)
    reglas_fks = _cargar_reglas_fks(FKS_REGLAS)
    fks_inferidas = 0
    if reglas_fks:
        print(f"Aplicando {len(reglas_fks)} reglas de FK inferida desde {FKS_REGLAS}...")
        fks_inferidas = _aplicar_fks_inferidas(dicc_out, reglas_fks)
        print(f"  {fks_inferidas} relaciones FK marcadas como inferidas")
    else:
        print(f"({FKS_REGLAS} no existe — no se infieren FKs)")

    # Auditoría post-merge (la cobertura ya incluye los overrides)
    auditoria = _construir_auditoria(dicc_out, fks)

    total_cols = sum(a['total_cols']   for a in auditoria)
    total_docs = sum(a['documentadas'] for a in auditoria)
    cobertura  = round(100.0 * total_docs / total_cols, 2) if total_cols else 0.0

    payload = {
        'metadata': {
            'base_datos':           db.BASE_DATOS,
            'generado':             datetime.now().isoformat(timespec='seconds'),
            'total_tablas':         len(auditoria),
            'total_cols':           total_cols,
            'total_docs':           total_docs,
            'total_sin_doc':        total_cols - total_docs,
            'cobertura_pct':        cobertura,
            'overrides_desde_csv':  overrides_aplicados,
            'fks_inferidas':        fks_inferidas,
            'fuente_descripciones': (
                f"BD + {CSV_OVERLAY}" if overrides_aplicados else "solo BD"
            ),
        },
        'auditoria':   auditoria,
        'diccionario': dicc_out,
    }

    with open(SALIDA, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\nJSON completo generado: {SALIDA}")
    print(f"Tablas: {len(auditoria)}")
    print(f"Columnas: {total_cols} ({total_docs} documentadas, {cobertura}% cobertura)")
    if overrides_aplicados:
        print(f"De ellas, {overrides_aplicados} vienen del CSV (aún no aplicadas a BD)")
    if fks_inferidas:
        print(f"FKs inferidas por reglas: {fks_inferidas}")


if __name__ == '__main__':
    main()