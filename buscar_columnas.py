#!/usr/bin/env python3
"""
buscar_columnas.py
=================

Busqueda semantica en lenguaje natural sobre `diccionario_columnas`.
Incluye un gate de deteccion fuera de dominio: si el mejor resultado no se
parece lo bastante a la pregunta (similitud absoluta < UMBRAL), responde
"no hay informacion suficiente" en vez de devolver resultados dudosos.

Uso:
    python buscar_columnas.py "estado actual de la poliza"   # one-shot
    python buscar_columnas.py                                  # modo interactivo

Senal del gate
--------------
Se usa sim_top1 (similitud absoluta del 1.o), NO gap_top1_rest. En este corpus
-con columnas muy repetidas entre tablas- el gap no separa preguntas validas de
invalidas; la similitud absoluta si. (Ver calibrar_umbral.py.)

Requisitos
----------
    pip install sentence-transformers psycopg2-binary pgvector python-dotenv
    .env con PG_HOST/PG_PORT/PG_DB/PG_USER/PG_PASSWORD
"""

import os
import sys

import psycopg2
from dotenv import load_dotenv
from pgvector.psycopg2 import register_vector
from sentence_transformers import SentenceTransformer

# ----------------------------------------------------------------- AJUSTABLE
MODELO  = "intfloat/multilingual-e5-large"
TABLA   = "diccionario_columnas"
TOP_K   = 20
# Umbral del gate sobre sim_top1. PROVISIONAL (calibrado con n=8, margen ~0.016).
# Recalibrar con calibrar_umbral.py al crecer el eval set.
UMBRAL_SIM_TOP1 = 0.8430
# ---------------------------------------------------------------------------


def conectar():
    load_dotenv()
    faltan = [v for v in ("PG_DB", "PG_USER", "PG_PASSWORD") if not os.getenv(v)]
    if faltan:
        sys.exit(f"[ERROR] Faltan variables de entorno: {', '.join(faltan)}")
    conn = psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5432"),
        dbname=os.getenv("PG_DB"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD"),
    )
    register_vector(conn)
    return conn


def buscar(conn, modelo, pregunta):
    vec = modelo.encode(f"query: {pregunta}", normalize_embeddings=True)
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT tabla, columna, tipo, descripcion,
                   1 - (embedding <=> %s::vector) AS sim
            FROM {TABLA}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (vec, vec, TOP_K),
        )
        return cur.fetchall()


def buscar_dict(conn, modelo, pregunta):
    """Devuelve resultados estructurados aplicando el gate fuera de dominio.

    No imprime nada; pensado para reutilizar desde el servidor o cualquier otro
    llamador. Estructura:
        {
            "modo": "natural",
            "query": pregunta,
            "indice_vacio": bool,        # True si la BD no devolvio filas
            "out_of_scope": bool,        # True si sim_top1 < UMBRAL_SIM_TOP1
            "sim_top1": float,
            "umbral": float,
            "resultados": [
                {"tabla", "columna", "tipo", "descripcion", "sim"}, ...
            ],
        }
    """
    filas = buscar(conn, modelo, pregunta)
    if not filas:
        return {
            "modo": "natural",
            "query": pregunta,
            "indice_vacio": True,
            "out_of_scope": False,
            "sim_top1": 0.0,
            "umbral": UMBRAL_SIM_TOP1,
            "resultados": [],
        }

    sim_top1 = float(filas[0][4])
    out_of_scope = sim_top1 < UMBRAL_SIM_TOP1
    resultados = [] if out_of_scope else [
        {
            "tabla": tabla,
            "columna": columna,
            "tipo": tipo,
            "descripcion": desc,
            "sim": float(sim),
        }
        for tabla, columna, tipo, desc, sim in filas
    ]
    return {
        "modo": "natural",
        "query": pregunta,
        "indice_vacio": False,
        "out_of_scope": out_of_scope,
        "sim_top1": sim_top1,
        "umbral": UMBRAL_SIM_TOP1,
        "resultados": resultados,
    }


def responder(conn, modelo, pregunta):
    res = buscar_dict(conn, modelo, pregunta)
    if res["indice_vacio"]:
        print("  (indice vacio)")
        return
    if res["out_of_scope"]:
        print(f"  No hay informacion suficiente para esta consulta.")
        print(f"  (mejor coincidencia {res['sim_top1']:.4f} < umbral {res['umbral']})")
        return
    for r in res["resultados"]:
        print(f"  {r['tabla']}.{r['columna']} ({r['tipo']}) — {r['descripcion']}  (sim: {r['sim']:.4f})")


def main():
    conn = conectar()
    print(f"Cargando {MODELO} ...", flush=True)
    modelo = SentenceTransformer(MODELO)

    args = sys.argv[1:]
    if args:
        pregunta = " ".join(args)
        print(f"\nQuery: {pregunta}")
        responder(conn, modelo, pregunta)
    else:
        print("Modo interactivo. Linea vacia o Ctrl+C para salir.\n")
        try:
            while True:
                pregunta = input("query> ").strip()
                if not pregunta:
                    break
                responder(conn, modelo, pregunta)
                print()
        except (KeyboardInterrupt, EOFError):
            print()

    conn.close()


if __name__ == "__main__":
    main()
