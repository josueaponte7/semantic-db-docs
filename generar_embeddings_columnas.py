"""
Embebe corpus_columnas_limpias.csv con intfloat/multilingual-e5-large
(1024 dims, normalizado L2) y upserta en `diccionario_columnas` (Postgres +
pgvector). Pensado para reejecución frecuente: solo embebe lo nuevo o lo
modificado en el CSV — el resto se salta sin tocar el modelo.

Credenciales solo por .env (PG_HOST / PG_PORT / PG_DB / PG_USER / PG_PASSWORD).

`texto_passage` ya trae el prefijo "passage: " — se embebe TAL CUAL, sin
añadir nada. Cualquier transformación adicional rompería la simetría con la
query del retriever ("query: ...").
"""

import os
import sys
import time

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from pgvector.psycopg2 import register_vector
from sentence_transformers import SentenceTransformer


INPUT_CSV   = r'C:\Projects\doc-tabla-ersm\corpus_columnas_limpias.csv'
MODEL_NAME  = 'intfloat/multilingual-e5-large'
EMBED_BATCH = 64

UPSERT_SQL = """
INSERT INTO diccionario_columnas
    (schema_name, tabla, columna, tipo, tamano, pk, fk,
     relacionada, descripcion, texto_passage, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (schema_name, tabla, columna) DO UPDATE SET
    tipo          = EXCLUDED.tipo,
    tamano        = EXCLUDED.tamano,
    pk            = EXCLUDED.pk,
    fk            = EXCLUDED.fk,
    relacionada   = EXCLUDED.relacionada,
    descripcion   = EXCLUDED.descripcion,
    texto_passage = EXCLUDED.texto_passage,
    embedding     = EXCLUDED.embedding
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


def _flag(valor):
    return bool((valor or '').strip())


def _leer_estado(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT schema_name, tabla, columna, texto_passage "
            "FROM diccionario_columnas"
        )
        return {(s, t, c): p for s, t, c, p in cur.fetchall()}


def _clasificar(df, estado):
    nuevas, actualizadas, iguales = [], [], 0
    for fila in df.to_dict('records'):
        clave = (fila['schema'], fila['tabla'], fila['columna'])
        previa = estado.get(clave)
        if previa is None:
            nuevas.append(fila)
        elif previa != fila['texto_passage']:
            actualizadas.append(fila)
        else:
            iguales += 1
    return nuevas, actualizadas, iguales


def _upsertar(conn, filas, embeddings):
    with conn.cursor() as cur:
        for fila, emb in zip(filas, embeddings):
            cur.execute(UPSERT_SQL, (
                fila['schema'],
                fila['tabla'],
                fila['columna'],
                fila['tipo'],
                fila['tamano'],
                _flag(fila['pk']),
                _flag(fila['fk']),
                fila['relacionada'],
                fila['descripcion'],
                fila['texto_passage'],
                emb,
            ))
    conn.commit()


def main():
    t_inicio = time.time()

    print(f"Leyendo {INPUT_CSV}")
    df = pd.read_csv(INPUT_CSV, sep=';', encoding='utf-8-sig',
                     dtype=str).fillna('')
    print(f"  {len(df)} filas en CSV")

    print("Conectando a PostgreSQL")
    conn = _conectar()
    estado = _leer_estado(conn)
    print(f"  {len(estado)} filas ya en diccionario_columnas")

    nuevas, actualizadas, iguales = _clasificar(df, estado)
    pendientes = nuevas + actualizadas
    print(f"\n  Nuevas:       {len(nuevas)}")
    print(f"  Actualizadas: {len(actualizadas)}")
    print(f"  Saltadas:     {iguales}")

    t_modelo = t_embed = 0.0
    if pendientes:
        print(f"\nCargando {MODEL_NAME}")
        t0 = time.time()
        model = SentenceTransformer(MODEL_NAME)
        t_modelo = time.time() - t0
        print(f"  modelo listo en {t_modelo:.1f}s")

        pasajes = [f['texto_passage'] for f in pendientes]
        print(f"\nEmbebiendo {len(pasajes)} pasajes (batch={EMBED_BATCH})")
        t0 = time.time()
        embeddings = model.encode(
            pasajes,
            batch_size=EMBED_BATCH,
            normalize_embeddings=True,
            show_progress_bar=True,
        )
        t_embed = time.time() - t0
        print(f"  embeddings en {t_embed:.1f}s  shape={tuple(embeddings.shape)}")

        print(f"\nUpsertando en diccionario_columnas")
        _upsertar(conn, pendientes, embeddings)
    else:
        print("\nNada que embeber.")

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM diccionario_columnas")
        total = cur.fetchone()[0]
    conn.close()

    print(f"\n--- Resumen ---")
    print(f"  Nuevas:        {len(nuevas)}")
    print(f"  Actualizadas:  {len(actualizadas)}")
    print(f"  Saltadas:      {iguales}")
    print(f"  COUNT(*) BD:   {total}")
    print(f"  Tiempo modelo: {t_modelo:.1f}s")
    print(f"  Tiempo embed:  {t_embed:.1f}s")
    print(f"  Tiempo total:  {time.time() - t_inicio:.1f}s")


if __name__ == '__main__':
    main()