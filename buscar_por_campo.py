#!/usr/bin/env python3
"""
buscar_por_campo.py
==================

Busqueda por NOMBRE de tabla/campo sobre el catalogo completo.
Complementa a buscar_columnas.py (busqueda semantica): este modo NO usa IA ni
embeddings; busca coincidencias de texto en los nombres reales del esquema.

Responde preguntas tipo "que tablas tienen el campo ofi_code", devolviendo la
lista exacta de tablas/columnas cuyo nombre contiene los terminos buscados.
Cubre el esquema completo (todas las tablas del JSON), tengan o no descripcion.

Fuente: ersm_diccionario_completo.json (volcado del catalogo, regenerable con
exportar_diccionario_completo.py). Funciona sin conexion a la BD.

Uso:
    python buscar_por_campo.py "ofi code"      # tablas con un campo asi
    python buscar_por_campo.py "fecha alta"    # varios terminos (AND)
    python buscar_por_campo.py                  # modo interactivo

Coincidencia: separa la consulta en palabras y exige que TODAS aparezcan en el
nombre de la columna (sin distinguir mayusculas, ignorando _ y espacios). Asi
"ofi code" encuentra OFI_Code, OfcCode, COL_OfiCode, etc.
"""

import json
import os
import re
import sys

# ----------------------------------------------------------------- AJUSTABLE
JSON_CATALOGO = "ersm_diccionario_completo.json"  # AJUSTABLE - volcado del catalogo
MAX_RESULTADOS = 50                                # AJUSTABLE - tope de filas mostradas
# ---------------------------------------------------------------------------


def normalizar(texto):
    """minusculas, sin guiones bajos ni espacios: 'OFI_Code' -> 'oficode'."""
    return re.sub(r"[\s_]+", "", texto.lower())


def cargar_columnas(ruta):
    """Devuelve lista de (tabla, columna, tipo, descripcion) desde el JSON.

    Estructura esperada:
        { "diccionario": { "NOMBRE_TABLA": [ {columna, tipo, descripcion, ...}, ... ] } }
    """
    if not os.path.exists(ruta):
        sys.exit(f"[ERROR] No existe el catalogo: {ruta}\n"
                 f"Regeneralo con exportar_diccionario_completo.py")

    with open(ruta, encoding="utf-8") as f:
        data = json.load(f)

    diccionario = data.get("diccionario")
    if not isinstance(diccionario, dict):
        sys.exit("[ERROR] El JSON no tiene la clave 'diccionario' como dict.")

    filas = []
    for nombre_tabla, columnas in diccionario.items():
        if not isinstance(columnas, list):
            continue
        for col in columnas:
            if not isinstance(col, dict):
                continue
            nombre = col.get("columna", "")
            if not nombre:
                continue
            filas.append((
                nombre_tabla,
                nombre,
                col.get("tipo", ""),
                col.get("descripcion", ""),
            ))

    if not filas:
        sys.exit("[ERROR] No se pudieron extraer columnas del JSON.")
    return filas


def buscar(filas, consulta):
    """Filas cuyo nombre de columna contiene TODOS los terminos de la consulta."""
    terminos = [normalizar(t) for t in consulta.split() if t.strip()]
    if not terminos:
        return []
    res = []
    for tabla, col, tipo, desc in filas:
        col_norm = normalizar(col)
        if all(t in col_norm for t in terminos):
            res.append((tabla, col, tipo, desc))
    return res


def buscar_dict(filas, consulta):
    """Devuelve resultados estructurados. No imprime.

    Estructura:
        {
            "modo": "campo",
            "query": consulta,
            "total": int,           # total bruto antes de truncar
            "truncado": bool,       # True si total > MAX_RESULTADOS
            "max_resultados": int,
            "resultados": [
                {"tabla", "columna", "tipo", "descripcion"}, ...
            ],
        }
    """
    res = buscar(filas, consulta)
    res.sort(key=lambda r: (r[0], r[1]))
    total = len(res)
    visibles = res[:MAX_RESULTADOS]
    return {
        "modo": "campo",
        "query": consulta,
        "total": total,
        "truncado": total > MAX_RESULTADOS,
        "max_resultados": MAX_RESULTADOS,
        "resultados": [
            {"tabla": t, "columna": c, "tipo": tp, "descripcion": d}
            for t, c, tp, d in visibles
        ],
    }


def responder(filas, consulta):
    res = buscar_dict(filas, consulta)
    if res["total"] == 0:
        print("  Ningun campo coincide con esos terminos.")
        return
    print(f"  {res['total']} coincidencia(s):")
    for r in res["resultados"]:
        extra = f" — {r['descripcion']}" if r['descripcion'] else ""
        print(f"  {r['tabla']}.{r['columna']} ({r['tipo']}){extra}")
    if res["truncado"]:
        print(f"  ... y {res['total'] - MAX_RESULTADOS} mas "
              f"(sube MAX_RESULTADOS para verlas)")


def main():
    filas = cargar_columnas(JSON_CATALOGO)
    print(f"Catalogo: {len(filas)} columnas cargadas de {JSON_CATALOGO}\n")

    args = sys.argv[1:]
    if args:
        consulta = " ".join(args)
        print(f"Buscar campo: {consulta}")
        responder(filas, consulta)
    else:
        print("Modo interactivo. Linea vacia o Ctrl+C para salir.\n")
        try:
            while True:
                consulta = input("campo> ").strip()
                if not consulta:
                    break
                responder(filas, consulta)
                print()
        except (KeyboardInterrupt, EOFError):
            print()


if __name__ == "__main__":
    main()
