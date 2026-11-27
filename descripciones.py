"""
Genera `pendientes.csv` con descripciones MS_Description sugeridas por IA.

Flujo (sin argumentos — pulsa Run en PyCharm):
1. Lee de SQL Server las columnas SIN MS_Description (respeta tablas.txt).
2. Pide sugerencias al LLM en paralelo (ThreadPoolExecutor), reutilizando
   descripciones ya conocidas (caché por tabla+columna+tipo) y reintentando con
   espera ante 429.
3. Guarda incrementalmente en pendientes.csv tras cada chunk.
4. Si existe tablas_priorizadas.txt, al terminar cada tabla la marca como
   `completada` (todas las cols rellenas) o `parcial` (alguna vacía).

Si pendientes.csv ya existe, se reanuda: solo se piden sugerencias para
las filas con la columna `descripcion` todavía vacía. Para empezar de
cero, borra pendientes.csv.

Configuración LLM en .env (ver ia.py / .env.example):
- ERSM_AI_*           endpoint principal (Groq, Ollama, etc.).
- ERSM_AI_FALLBACK_*  endpoint secundario opcional; se activa automáticamente
                      tras 429 persistente en el principal.

Este archivo NO escribe en SQL Server. La aplicación posterior del CSV
a la BD vive en otro archivo (cuando se cree).
"""

import argparse
import csv
import os
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from openai import RateLimitError

import db
import ia


CSV_CABECERAS = [
    'schema', 'tabla', 'columna', 'tipo', 'tamano',
    'pk', 'fk', 'relacionada', 'descripcion_actual', 'descripcion',
    'intentos',
]

OUTPUT_DEFAULT        = 'pendientes.csv'
PRIORIZADAS_PATH      = 'tablas_priorizadas.txt'
CHUNK_SIZE            = 25     # columnas por llamada al LLM
MAX_WORKERS           = 2      # chunks en paralelo
SLEEP_BETWEEN_SUBMITS = 0.2    # segundos entre lanzamientos al executor
MAX_RETRIES_429       = 3      # reintentos por chunk ante 429
WAIT_429_SECS         = 60     # espera entre reintentos
MAX_INTENTOS          = 3      # tope de intentos LLM por columna (vacías se saltan tras esto)


# --------------------------------------------------------------------- CSV I/O

def _fila_a_csv(row):
    return {
        'schema':             row.Esquema,
        'tabla':              row.Tabla,
        'columna':            row.Columna,
        'tipo':               row.Tipo,
        'tamano':             row.Tamano,
        'pk':                 'PK' if row.EsPK else '',
        'fk':                 'FK' if row.EsFK else '',
        'relacionada':        row.Relacionada,
        'descripcion_actual': row.Descripcion,
        'descripcion':        '',
        'intentos':           '0',
    }


def _guardar_csv(path, filas, cabeceras):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=cabeceras, delimiter=';')
        writer.writeheader()
        writer.writerows(filas)


def _leer_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter=';')
        cabeceras = list(reader.fieldnames or [])
        # `intentos` es opcional para compat. con CSVs anteriores al contador.
        obligatorias = [c for c in CSV_CABECERAS if c != 'intentos']
        faltan = set(obligatorias) - set(cabeceras)
        if faltan:
            sys.exit(f"ERROR: faltan columnas en {path}: {sorted(faltan)}")
        filas = list(reader)
        if 'intentos' not in cabeceras:
            cabeceras.append('intentos')
            for fila in filas:
                fila['intentos'] = '0'
        else:
            for fila in filas:
                if not (fila.get('intentos') or '').strip():
                    fila['intentos'] = '0'
        return filas, cabeceras


def _cargar_o_crear_csv(path, args):
    """Carga pendientes.csv o lo crea desde BD. Si ya existe y `tablas.txt`
    menciona tablas NO presentes en el CSV, las consulta a BD y las añade
    (extensión incremental — el trabajo previo se conserva intacto)."""
    tablas_filtro = db.cargar_tablas(args)

    if os.path.exists(path):
        filas, cabeceras = _leer_csv(path)
        print(f"CSV existente: {path} ({len(filas)} filas)")

        if tablas_filtro is None:
            print("(tablas.txt vacío/no existe → no se buscan tablas nuevas; "
                  "para regenerar de cero, borra pendientes.csv)")
            return filas, cabeceras

        tablas_en_csv = {f['tabla'].lower() for f in filas}
        tablas_nuevas = [t for t in tablas_filtro if t.lower() not in tablas_en_csv]

        if not tablas_nuevas:
            print("Todas las tablas de tablas.txt ya están en el CSV — "
                  "no se añade nada.")
            return filas, cabeceras

        print(f"Tablas nuevas en tablas.txt no presentes en el CSV: "
              f"{len(tablas_nuevas)}")
        for t in tablas_nuevas[:20]:
            print(f"  + {t}")
        if len(tablas_nuevas) > 20:
            print(f"  ... y {len(tablas_nuevas) - 20} más")

        print("Conectando a SQL Server para añadirlas...")
        conn = db.conectar()
        print(f"Buscando columnas sin documentar para esas "
              f"{len(tablas_nuevas)} tablas...")
        diccionario = db.obtener_diccionario(conn, tablas_nuevas, solo_sin_doc=True)
        conn.close()

        if not diccionario:
            print("Las tablas nuevas no tienen columnas pendientes "
                  "(o no existen tras filtro de ruido).")
            return filas, cabeceras

        nuevas_filas = [_fila_a_csv(row) for cols in diccionario.values() for row in cols]
        filas.extend(nuevas_filas)
        _guardar_csv(path, filas, cabeceras)
        print(f"Añadidas {len(nuevas_filas)} filas nuevas al CSV "
              f"({len(diccionario)} tablas nuevas con columnas pendientes).")
        return filas, cabeceras

    # CSV no existe: crear desde cero con el filtro
    print("Conectando a SQL Server...")
    conn = db.conectar()
    print("Buscando columnas sin documentar...")
    diccionario = db.obtener_diccionario(conn, tablas_filtro, solo_sin_doc=False)
    conn.close()

    if not diccionario:
        print("No hay columnas sin documentar con los filtros actuales.")
        return [], CSV_CABECERAS

    filas = [_fila_a_csv(row) for cols in diccionario.values() for row in cols]
    _guardar_csv(path, filas, CSV_CABECERAS)
    print(f"{path} creado: {len(filas)} filas, {len(diccionario)} tablas")
    return filas, CSV_CABECERAS


# ----------------------------------------------------------- LLM client + retry

class _AgotadoSinFallback(Exception):
    """Se agotaron los reintentos por 429 y no hay fallback (o también falló)."""


class _LLMManager:
    """Mantiene cliente principal y de fallback; cambia atómicamente al
    fallback ante 429 persistente y se queda ahí el resto de la ejecución."""

    def __init__(self):
        self._cliente_p = ia.crear_cliente()
        self._modelo_p  = ia.modelo_activo()
        self._cliente_f = ia.crear_cliente_fallback()
        self._modelo_f  = ia.modelo_fallback()
        self._en_fallback = False
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if self._en_fallback and self._cliente_f is not None:
                return self._cliente_f, self._modelo_f
            return self._cliente_p, self._modelo_p

    def activar_fallback(self):
        """Devuelve True si activó el fallback ahora; False si ya estaba
        activo o no hay fallback configurado."""
        with self._lock:
            if self._en_fallback or self._cliente_f is None:
                return False
            self._en_fallback = True
            print(f"\n  >> Activando FALLBACK -> {ia.base_url_fallback()} "
                  f"({ia.modelo_fallback()})")
            return True


def _verificar_endpoint(client, modelo):
    """Ping minúsculo al endpoint. Devuelve None si OK, o str con el error."""
    try:
        client.chat.completions.create(
            model=modelo,
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=5,
        )
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def _llamar_con_retry(manager, tabla, columnas):
    """Llama al LLM con MAX_RETRIES_429 reintentos ante 429 (espera WAIT_429_SECS
    entre reintentos). Si los agota, activa fallback (si lo hay) y reintenta una
    vez. Si tampoco, lanza _AgotadoSinFallback. Otras excepciones suben tal cual.
    """
    last_429 = None
    for intento in range(MAX_RETRIES_429):
        client, modelo = manager.get()
        try:
            return ia.sugerir_para_tabla(tabla, columnas, client=client, modelo=modelo)
        except RateLimitError as e:
            last_429 = e
            if intento < MAX_RETRIES_429 - 1:
                time.sleep(WAIT_429_SECS)

    if manager.activar_fallback():
        client, modelo = manager.get()
        try:
            return ia.sugerir_para_tabla(tabla, columnas, client=client, modelo=modelo)
        except Exception as e:
            raise _AgotadoSinFallback(
                f"429 persistente en principal y fallback falló: "
                f"{type(e).__name__}: {e}"
            )

    raise _AgotadoSinFallback(
        f"429 persistente y sin fallback configurado ({last_429})"
    )


# ------------------------------------------------------------------ Cache

def _intentos(fila):
    """Lee `intentos` como int, tolerando ausencia o valor no numérico."""
    try:
        return int((fila.get('intentos') or '0').strip())
    except (ValueError, AttributeError):
        return 0


def _construir_cache(filas):
    """{(tabla, columna, tipo): descripcion} con las filas ya rellenas."""
    cache = {}
    for fila in filas:
        desc = (fila.get('descripcion') or '').strip()
        if desc:
            cache[(fila.get('tabla', ''), fila.get('columna', ''), fila.get('tipo', ''))] = desc
    return cache


# --------------------------------------------- Marcar estado en priorizadas.txt

def _marcar_estado_final(tabla, filas, lock):
    """Si existe tablas_priorizadas.txt, actualiza el estado de `tabla` a
    `completada` (todas sus cols con descripción no vacía) o `parcial`
    (alguna sigue vacía). Conserva la razón."""
    cols_tabla = [f for f in filas if f.get('tabla') == tabla]
    if not cols_tabla:
        return
    todas = all((f.get('descripcion') or '').strip() for f in cols_tabla)
    estado_nuevo = 'completada' if todas else 'parcial'

    with lock:
        if not os.path.exists(PRIORIZADAS_PATH):
            return
        with open(PRIORIZADAS_PATH, encoding='utf-8') as f:
            lineas = f.readlines()
        modificado = False
        for i, linea in enumerate(lineas):
            partes = [p.strip() for p in linea.split('|')]
            if len(partes) >= 3 and partes[0] == tabla:
                nueva = f"{partes[0]} | {partes[1]} | {estado_nuevo}"
                if linea.endswith('\n'):
                    nueva += '\n'
                if lineas[i] != nueva:
                    lineas[i] = nueva
                    modificado = True
                break
        if modificado:
            with open(PRIORIZADAS_PATH, 'w', encoding='utf-8') as f:
                f.writelines(lineas)
            print(f"  ~ [{tabla}] marcada `{estado_nuevo}` en {PRIORIZADAS_PATH}")


# ------------------------------------------------------------- Worker por chunk

def _procesar_chunk(tabla, chunk_idx, filas, cache, cache_lock,
                    csv_lock, output, cabeceras, manager):
    """Devuelve dict con llenas/desde_cache_count/usage/total."""
    # Aplicar cache primero
    pendientes_real = []
    desde_cache = 0
    with cache_lock:
        for i in chunk_idx:
            key = (filas[i].get('tabla', ''), filas[i].get('columna', ''), filas[i].get('tipo', ''))
            if key in cache:
                filas[i]['descripcion'] = cache[key]
                desde_cache += 1
            else:
                pendientes_real.append(i)

    if not pendientes_real:
        # Chunk resuelto entero desde cache, sólo guardar
        with csv_lock:
            _guardar_csv(output, filas, cabeceras)
        return {'llenas': desde_cache, 'desde_cache_count': desde_cache,
                'usage': None, 'total': len(chunk_idx)}

    columnas = [filas[i] for i in pendientes_real]
    sugerencias, usage = _llamar_con_retry(manager, tabla, columnas)

    llenas = desde_cache
    with cache_lock:
        for i in pendientes_real:
            col  = filas[i].get('columna', '')
            tipo = filas[i].get('tipo', '')
            sugerida = (sugerencias.get(col) or '').strip()
            if sugerida:
                filas[i]['descripcion'] = sugerida
                cache[(tabla, col, tipo)] = sugerida
                llenas += 1
            else:
                filas[i]['intentos'] = str(_intentos(filas[i]) + 1)

    with csv_lock:
        _guardar_csv(output, filas, cabeceras)

    return {'llenas': llenas, 'desde_cache_count': desde_cache,
            'usage': usage, 'total': len(chunk_idx)}


# -------------------------------------------------------------- Orquestación

def _rellenar_con_ia(filas, cabeceras, output, args):
    pendientes_idx = []
    saltadas_intentos = 0
    for i, fila in enumerate(filas):
        if (fila.get('descripcion') or '').strip():
            continue
        if _intentos(fila) >= MAX_INTENTOS:
            saltadas_intentos += 1
            continue
        pendientes_idx.append(i)

    if not pendientes_idx:
        print("No hay columnas pendientes para pedir al LLM.")
        if saltadas_intentos:
            print(f"  ({saltadas_intentos} vacías saltadas por "
                  f"intentos>={MAX_INTENTOS})")
        return

    t_inicio    = time.perf_counter()
    cache       = _construir_cache(filas)
    cache_lock  = threading.Lock()
    csv_lock    = threading.Lock()
    prio_lock   = threading.Lock()
    manager     = _LLMManager()

    # Agrupar pendientes por tabla → construir lista de chunks
    por_tabla = defaultdict(list)
    for i in pendientes_idx:
        por_tabla[filas[i]['tabla']].append(i)

    # Prioridad: si hay tablas.txt, procesar primero esas tablas
    tablas_prio = db.cargar_tablas(args) or []
    if tablas_prio:
        ordenado = {}
        for t in tablas_prio:
            if t in por_tabla:
                ordenado[t] = por_tabla[t]
        for t, idx in por_tabla.items():
            if t not in ordenado:
                ordenado[t] = idx
        por_tabla = ordenado

    trabajos = []  # [(tabla, [indices]), ...]
    for tabla, indices in por_tabla.items():
        for start in range(0, len(indices), CHUNK_SIZE):
            trabajos.append((tabla, indices[start:start + CHUNK_SIZE]))

    chunks_restantes = {t: 0 for t in por_tabla}
    for tabla, _ in trabajos:
        chunks_restantes[tabla] += 1

    print(f"\nPidiendo sugerencias para {len(pendientes_idx)} columnas "
          f"en {len(por_tabla)} tablas")
    if saltadas_intentos:
        print(f"  Saltadas:    {saltadas_intentos} vacías con "
              f"intentos>={MAX_INTENTOS} (no se reintentan)")
    if tablas_prio:
        coincidencias = sum(1 for t in tablas_prio if t in por_tabla)
        print(f"  Prioridad:   {coincidencias}/{len(tablas_prio)} tablas de "
              f"tablas.txt con pendientes → procesadas primero")
    print(f"  Chunks:      {len(trabajos)} (chunk size {CHUNK_SIZE})")
    print(f"  Paralelismo: {MAX_WORKERS} workers · sleep {SLEEP_BETWEEN_SUBMITS}s "
          f"entre submits")
    print(f"  Principal:   {ia.base_url_activo()} · {ia.modelo_activo()}")
    if ia.hay_fallback():
        print(f"  Fallback:    {ia.base_url_fallback()} · {ia.modelo_fallback()}")
    else:
        print(f"  Fallback:    (no configurado)")
    print(f"  Cache inicial: {len(cache)} descripciones reutilizables "
          f"(clave tabla+columna+tipo)")

    print("  Verificando endpoint principal... ", end='', flush=True)
    cliente_p, modelo_p = manager.get()
    err = _verificar_endpoint(cliente_p, modelo_p)
    if err:
        print("FALLO")
        print(f"\nNo se pudo conectar al LLM en {ia.base_url_activo()}")
        print(f"  {err}\n")
        print("Comprueba:")
        print( "  1. ¿Está el endpoint corriendo? (Ollama: `ollama serve`)")
        print(f"  2. ¿Tienes el modelo? (Ollama: `ollama pull {ia.modelo_activo()}`)")
        print( "  3. ¿Es correcta ERSM_AI_BASE_URL en .env?")
        sys.exit(1)
    print("OK")

    total_input        = 0
    total_output       = 0
    desde_cache_total  = 0
    chunks_ok          = 0
    chunks_error       = 0

    try:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futuros = {}
            for tabla, chunk_idx in trabajos:
                fut = ex.submit(
                    _procesar_chunk, tabla, chunk_idx, filas,
                    cache, cache_lock, csv_lock, output, cabeceras, manager,
                )
                futuros[fut] = (tabla, len(chunk_idx))
                time.sleep(SLEEP_BETWEEN_SUBMITS)

            for fut in as_completed(futuros):
                tabla, n = futuros[fut]
                try:
                    result = fut.result()
                    llenas      = result.get('llenas', 0)
                    cache_count = result.get('desde_cache_count', 0)
                    total       = result.get('total', n)
                    usage       = result.get('usage')
                    extra = f" ({cache_count} cache)" if cache_count else ""
                    print(f"  [{tabla}] {llenas}/{total} sugeridas{extra}")
                    if usage is not None:
                        total_input  += getattr(usage, 'prompt_tokens', 0) or 0
                        total_output += getattr(usage, 'completion_tokens', 0) or 0
                    desde_cache_total += cache_count
                    chunks_ok += 1
                except _AgotadoSinFallback as e:
                    print(f"  [{tabla}] SALTADO: {e}")
                    chunks_error += 1
                except Exception as e:
                    print(f"  [{tabla}] ERROR: {type(e).__name__}: {e}")
                    chunks_error += 1

                chunks_restantes[tabla] -= 1
                if chunks_restantes[tabla] == 0:
                    _marcar_estado_final(tabla, filas, prio_lock)

    except KeyboardInterrupt:
        print("\nInterrumpido. Progreso guardado en el CSV.")

    print(f"\nTokens: {total_input:,} input / {total_output:,} output")
    print(f"Chunks OK: {chunks_ok} · Chunks con error: {chunks_error}")
    if desde_cache_total:
        print(f"Reutilizadas desde cache (sin llamada al LLM): {desde_cache_total}")

    # ----- Instrumentación de tiempo (medir ritmo real por lote) -----
    elapsed = time.perf_counter() - t_inicio
    mins = elapsed / 60
    print(f"\nTiempo total: {elapsed:.1f}s ({mins:.1f} min)")
    print(f"Procesadas: {len(pendientes_idx)} columnas en {len(por_tabla)} tablas")
    if mins > 0:
        print(f"Ritmo: {len(pendientes_idx) / mins:.0f} columnas/min · "
              f"{len(por_tabla) / mins:.1f} tablas/min")


def main():
    parser = argparse.ArgumentParser(
        description="Genera pendientes.csv con descripciones sugeridas por IA."
    )
    parser.add_argument('--output', default=OUTPUT_DEFAULT,
                        help=f'CSV de salida (default: {OUTPUT_DEFAULT})')
    args = parser.parse_args()

    filas, cabeceras = _cargar_o_crear_csv(args.output, args)
    if not filas:
        return
    _rellenar_con_ia(filas, cabeceras, args.output, args)
    print(f"\nListo. Revisa {args.output} y edita lo que haga falta.")


if __name__ == '__main__':
    main()
