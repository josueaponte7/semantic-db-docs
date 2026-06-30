"""
Búsqueda semántica sobre diccionario_columnas (PostgreSQL + pgvector).

Uso:
    python buscar_columnas.py "saldo pendiente del cliente"   # one-shot
    python buscar_columnas.py                                  # bucle interactivo

Embebe la query con intfloat/multilingual-e5-large (1024 dims, L2-normalized)
con el prefijo "query: " — asimétrico con los passages indexados, que llevan
"passage: ". NO usar "passage:" para queries: rompe la asimetría que el modelo
espera y la calidad cae.

Recupera top-10 por distancia coseno (pgvector `<=>`) e imprime similitud
(1 - distancia). Calcula `gap_top1_rest = sim(top1) - media(sim top2..top10)`
pero NO filtra: el gate de calidad llegará en otra iteración.
"""

import os
import sys
import time

import psycopg2
from dotenv import load_dotenv
from pgvector.psycopg2 import register_vector
from sentence_transformers import SentenceTransformer


MODEL_NAME = 'intfloat/multilingual-e5-large'
TOP_K      = 10

SEARCH_SQL = """
SELECT tabla, columna, tipo, descripcion,
       1 - (embedding <=> %s::vector) AS similitud
FROM diccionario_columnas
ORDER BY embedding <=> %s::vector
LIMIT %s
"""


def _conectar():
    load_dotenv()
    requeridas = ('PG_HOST', 'PG_PORT', 'PG_DB', 'PG_USER', 'PG_PASSWORD')
    faltan = [v for v in requeridas if not os.getenv(v)]
    if faltan:
        sys.exit(f"ERROR: faltan variables en .env: {faltan}")
    conn = psycopg2.connect(
        host=os.getenv('PG_HOST'),
        port=os.getenv('PG_PORT'),
        dbname=os.getenv('PG_DB'),
        user=os.getenv('PG_USER'),
        password=os.getenv('PG_PASSWORD'),
    )
    register_vector(conn)
    return conn


def _embeber_query(model, texto):
    return model.encode(
        [f"query: {texto}"],
        normalize_embeddings=True,
    )[0]


def _buscar(conn, model, query):
    emb = _embeber_query(model, query)
    with conn.cursor() as cur:
        cur.execute(SEARCH_SQL, (emb, emb, TOP_K))
        return cur.fetchall()


def _imprimir(hits):
    if not hits:
        print("  (sin resultados)")
        return
    for tabla, columna, _tipo, descripcion, sim in hits:
        print(f"  {tabla}.{columna} — {descripcion}  (sim: {sim:.4f})")
    if len(hits) >= 2:
        sim_top1 = hits[0][4]
        resto    = [h[4] for h in hits[1:]]
        gap      = sim_top1 - sum(resto) / len(resto)
        print(f"\n  gap_top1_rest = {gap:.4f}")


def main():
    print(f"Cargando {MODEL_NAME}")
    t0 = time.time()
    model = SentenceTransformer(MODEL_NAME)
    print(f"  listo en {time.time() - t0:.1f}s")

    conn = _conectar()

    query_inicial = ' '.join(sys.argv[1:]).strip()
    if query_inicial:
        print(f"\nQuery: {query_inicial}")
        _imprimir(_buscar(conn, model, query_inicial))
        conn.close()
        return

    print("\nModo interactivo. Línea vacía o Ctrl+C para salir.")
    try:
        while True:
            q = input("\nquery> ").strip()
            if not q:
                break
            _imprimir(_buscar(conn, model, q))
    except (KeyboardInterrupt, EOFError):
        print()
    conn.close()


if __name__ == '__main__':
    main()