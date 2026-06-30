"""
servidor_buscador.py
====================

API + frontend del buscador unificado del diccionario.

Dos modos enrutados por el parametro `modo`:
- "natural" -> buscar_columnas.buscar_dict  (semantico, e5-large + pgvector)
- "campo"   -> buscar_por_campo.buscar_dict (text matching sobre el catalogo JSON)

Carga el modelo e5 y el catalogo UNA sola vez al startup (lifespan de FastAPI);
nada caro se repite por request. Credenciales SOLO via .env, las mismas que el
resto del proyecto (PG_HOST/PG_PORT/PG_DB/PG_USER/PG_PASSWORD): nada hardcoded.

Uso (zero args - pulsa Run en PyCharm):
    python servidor_buscador.py
    # luego abrir http://127.0.0.1:8000/

Requisitos extra (sobre lo que ya hay en requirements.txt):
    pip install fastapi "uvicorn[standard]"
"""

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from sentence_transformers import SentenceTransformer

import buscar_columnas
import buscar_por_campo

# ----------------------------------------------------------------- AJUSTABLE
HOST          = "127.0.0.1"
PORT          = 8000
HTML_FILE     = "ersm_diccionario.html"
CATALOGO_JSON = "ersm_diccionario_completo.json"
# ---------------------------------------------------------------------------


estado = {}
# La conexion psycopg2 y el modelo no garantizan thread-safety para uso
# concurrente; FastAPI corre los endpoints sync en un threadpool, asi que
# serializamos las busquedas. Es un buscador local de un usuario, no hay
# necesidad de throughput.
busqueda_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()

    print(f"[startup] Catalogo {CATALOGO_JSON} ...", flush=True)
    estado["filas_campo"] = buscar_por_campo.cargar_columnas(CATALOGO_JSON)
    print(f"[startup]   {len(estado['filas_campo'])} columnas en el catalogo.", flush=True)

    print(f"[startup] Modelo {buscar_columnas.MODELO} ...", flush=True)
    estado["modelo"] = SentenceTransformer(buscar_columnas.MODELO)

    print("[startup] Conexion Postgres ...", flush=True)
    estado["conn"] = buscar_columnas.conectar()

    print(f"[startup] Listo. Abre http://{HOST}:{PORT}/", flush=True)
    yield

    if "conn" in estado:
        estado["conn"].close()


app = FastAPI(title="Buscador ERSM", lifespan=lifespan)


@app.get("/buscar")
def endpoint_buscar(
    q: str = Query(..., min_length=1, description="Texto a buscar"),
    modo: str = Query("natural", description="'natural' o 'campo'"),
):
    if modo not in ("natural", "campo"):
        raise HTTPException(400, "modo debe ser 'natural' o 'campo'")
    with busqueda_lock:
        if modo == "natural":
            return buscar_columnas.buscar_dict(estado["conn"], estado["modelo"], q)
        return buscar_por_campo.buscar_dict(estado["filas_campo"], q)


@app.get("/")
def home():
    ruta = Path(HTML_FILE)
    if not ruta.exists():
        raise HTTPException(
            404,
            f"No existe {HTML_FILE}. Generalo primero con "
            f"`python generar_web_desde_json.py`.",
        )
    return FileResponse(ruta)


def main():
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()