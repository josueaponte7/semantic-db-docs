#!/usr/bin/env python3
"""
calibrar_umbral.py
==================

Calibra el detector de consultas fuera de dominio para la busqueda semantica
sobre `diccionario_columnas`, comparando DOS senales:

  - gap_top1_rest : cuanto destaca el 1.o sobre el resto del top-K.
  - sim_top1      : similitud absoluta del 1.o (cuanto se parece el mejor
                    match a la pregunta, en terminos absolutos).

Para cada senal busca el umbral que mejor separa positivas (en dominio) de
negativas (fuera de dominio) y reporta cual de las dos separa mejor este corpus.

Por que dos senales
-------------------
El gap funciona cuando hay un ganador claro. En esquemas con mucha redundancia
(columnas como OFI_Code repetidas en decenas de tablas) ningun resultado
destaca y el gap deja de separar. La similitud absoluta no depende de que haya
un unico ganador, solo de cuanto se parece el mejor match a la pregunta - puede
separar donde el gap no puede. Cual gana depende del corpus, no del modelo;
por eso se mide en vez de asumirse.

Como crecer el eval set
-----------------------
Editar `eval_columnas.csv` (no este script). Una fila por pregunta:
    pregunta ; tabla_esperada ; tipo
    positiva -> tabla_esperada con la tabla correcta | negativa -> vacio

Requisitos
----------
    pip install sentence-transformers psycopg2-binary pgvector pandas python-dotenv
    .env con PG_HOST/PG_PORT/PG_DB/PG_USER/PG_PASSWORD
"""

import os
import sys

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from pgvector.psycopg2 import register_vector
from sentence_transformers import SentenceTransformer

# ----------------------------------------------------------------- AJUSTABLE
EVAL_CSV    = "eval_columnas.csv"   # AJUSTABLE - eval set editable a mano
TOP_K       = 5                      # AJUSTABLE - cuantos resultados se miran
MODELO      = "intfloat/multilingual-e5-large"
TABLA       = "diccionario_columnas"
# Rango de umbrales que se prueban (vale para ambas senales):
UMBRAL_MIN  = 0.000                  # AJUSTABLE
UMBRAL_MAX  = 1.000                  # AJUSTABLE
UMBRAL_PASO = 0.001                  # AJUSTABLE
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
    """Devuelve (tablas_topk, sim_top1, gap_top1_rest) para una pregunta."""
    vec = modelo.encode(f"query: {pregunta}", normalize_embeddings=True)
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT tabla, 1 - (embedding <=> %s::vector) AS sim
            FROM {TABLA}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (vec, vec, TOP_K),
        )
        filas = cur.fetchall()

    tablas = [r[0] for r in filas]
    sims = [r[1] for r in filas]
    sim_top1 = sims[0] if sims else 0.0
    gap = sims[0] - (sum(sims[1:]) / len(sims[1:])) if len(sims) >= 2 else 0.0
    return tablas, sim_top1, gap


def mejor_umbral(vals_pos, vals_neg):
    """Busca el corte que maximiza aciertos (pos>=u, neg<u)."""
    mejor_u, mejor_ac = None, -1
    u = UMBRAL_MIN
    while u <= UMBRAL_MAX:
        tp = sum(1 for g in vals_pos if g >= u)
        tn = sum(1 for g in vals_neg if g < u)
        if tp + tn > mejor_ac:
            mejor_ac, mejor_u = tp + tn, u
        u += UMBRAL_PASO
    tp = sum(1 for g in vals_pos if g >= mejor_u)
    tn = sum(1 for g in vals_neg if g < mejor_u)
    fn = len(vals_pos) - tp
    fp = len(vals_neg) - tn
    margen = min(vals_pos) - max(vals_neg)
    return mejor_u, mejor_ac, tp, tn, fp, fn, margen


def reportar(nombre, pos, neg):
    print(f"\n--- Senal: {nombre} ---")
    print(f"  Positivas - min/max: {min(pos):.4f} / {max(pos):.4f}")
    print(f"  Negativas - min/max: {min(neg):.4f} / {max(neg):.4f}")
    u, ac, tp, tn, fp, fn, margen = mejor_umbral(pos, neg)
    total = len(pos) + len(neg)
    print(f"  Umbral propuesto: >= {u:.4f}  -> aciertos {ac}/{total}")
    print(f"    Positivas aceptadas (TP): {tp}/{len(pos)}")
    print(f"    Negativas rechazadas (TN): {tn}/{len(neg)}")
    if fp:
        print(f"    [!] Falsos positivos: {fp}")
    if fn:
        print(f"    [!] Falsos negativos: {fn}")
    estado = ("SOLAPAN" if margen <= 0
              else "margen fino" if margen < 0.005
              else "separacion limpia")
    print(f"  Margen positiva-negativa: {margen:.4f}  ({estado})")
    return {"nombre": nombre, "umbral": u, "aciertos": ac,
            "margen": margen, "total": total}


def main():
    if not os.path.exists(EVAL_CSV):
        sys.exit(f"[ERROR] No existe el eval set: {EVAL_CSV}")

    ev = pd.read_csv(EVAL_CSV, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    print(f"Eval set: {len(ev)} preguntas "
          f"({(ev['tipo'] == 'positiva').sum()} positivas, "
          f"{(ev['tipo'] == 'negativa').sum()} negativas)\n")

    conn = conectar()
    modelo = SentenceTransformer(MODELO)

    sim_pos, sim_neg = [], []
    gap_pos, gap_neg = [], []
    ranking_fallido = []

    print(f"{'tipo':<9} {'sim_top1':>8} {'gap':>8}  {'topK?':<7} pregunta")
    print("-" * 72)
    for _, fila in ev.iterrows():
        pregunta = fila["pregunta"].strip()
        esperada = fila["tabla_esperada"].strip().lower()
        tipo = fila["tipo"].strip()

        tablas, sim_top1, gap = buscar(conn, modelo, pregunta)
        tablas_lower = [t.lower() for t in tablas]

        if tipo == "positiva":
            en_topk = esperada in tablas_lower
            marca = "si" if en_topk else "NO [!]"
            if not en_topk:
                ranking_fallido.append((pregunta, esperada, tablas))
            sim_pos.append(sim_top1)
            gap_pos.append(gap)
        else:
            marca = "(neg)"
            sim_neg.append(sim_top1)
            gap_neg.append(gap)

        print(f"{tipo:<9} {sim_top1:>8.4f} {gap:>8.4f}  {marca:<7} {pregunta}")

    conn.close()

    if not sim_pos or not sim_neg:
        sys.exit("\n[ERROR] Hacen falta positivas Y negativas para calibrar.")

    print("\n" + "=" * 72)
    r_gap = reportar("gap_top1_rest", gap_pos, gap_neg)
    r_sim = reportar("sim_top1 (absoluta)", sim_pos, sim_neg)

    print("\n" + "=" * 72)
    ganadora = max([r_gap, r_sim], key=lambda r: (r["aciertos"], r["margen"]))
    print(f"SENAL QUE MEJOR SEPARA: {ganadora['nombre']}  "
          f"(umbral >= {ganadora['umbral']:.4f}, "
          f"{ganadora['aciertos']}/{ganadora['total']} aciertos, "
          f"margen {ganadora['margen']:.4f})")
    if ganadora["margen"] <= 0:
        print("[!] Ni siquiera la mejor separa limpio en este corpus. "
              "Ampliar eval set o probar otra senal (reranker).")

    if ranking_fallido:
        print("\nPROBLEMA DE RANKING (no del umbral) - positivas sin su tabla en top-K:")
        for pregunta, esperada, tablas in ranking_fallido:
            print(f"  '{pregunta}' -> esperaba {esperada}, salio: {tablas}")

    print("\n" + "=" * 72)
    print(f"NOTA: provisional con n={r_gap['total']}. Crece eval_columnas.csv y re-ejecuta.")


if __name__ == "__main__":
    main()
