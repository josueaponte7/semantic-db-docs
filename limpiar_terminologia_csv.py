"""
Reemplaza terminología técnica de base de datos por lenguaje llano dentro del
texto de las descripciones de `pendientes.csv`.

- "clave primaria" -> "identificador único"
- "clave foránea"  -> "enlace a otra tabla"  (o "enlace a" cuando ya sigue un "a la ...")
- "clave ajena"    -> "enlace a otra tabla"

Ajusta la concordancia de género: "clave" es femenino y sus sustitutos son
masculinos, así que "parte de la clave primaria" pasa a "parte del identificador
único", no a "parte de la identificador único".

Trabaja sobre el texto crudo del archivo para no reformatear el CSV (BOM, CRLF y
comillas quedan intactos). Es seguro porque el patrón solo puede aparecer en las
descripciones: el resto de columnas son identificadores y valores fijos.

No toca la base de datos. Con DRY_RUN = True no escribe nada.
"""

import csv
import re
import shutil
from pathlib import Path

# --- Configuración editable -------------------------------------------------

DRY_RUN = False                   # True = solo informa. False = escribe el CSV.
CSV = Path('pendientes.csv')
BACKUP = Path('pendientes.csv.bak_terminologia')
EJEMPLOS = 3                      # cuántos antes/después mostrar por regla

# Orden significativo: las variantes más largas primero, para que la regla
# general no se coma el contexto que necesitan las específicas.
#
# Se usa la forma verbal "identifica cada registro" en vez del sustantivo
# "identificador único" porque 437 de las 450 descripciones ya empiezan por
# "Identificador...", y el sustantivo producía un eco: "Identificador único de
# la póliza (identificador único de la tabla POLIZAS)".
REGLAS = [
    # Aposición: el texto ya explica la función, sobra repetirla como verbo.
    (r'clave primaria que identifica de forma única',
     'campo que identifica de forma única'),
    # Claves compuestas: el campo es una parte de lo que identifica, no el todo.
    (r'parte de la clave primaria compuesta', 'parte de lo que identifica cada registro'),
    (r'parte de la clave primaria del registro',
     'parte de lo que identifica cada registro'),
    (r'parte de la clave primaria',      'parte de lo que identifica cada registro'),
    # Respaldo por si quedara un "la clave primaria" sin "parte de" delante:
    # sin él, la regla general dejaría "la identifica cada registro".
    (r'la clave primaria',               'el campo que identifica cada registro'),
    (r'clave primaria compuesta',        'parte de lo que identifica cada registro'),
    # "del registro" sobra: el reemplazo ya nombra el registro.
    (r'clave primaria del registro',     'identifica cada registro'),
    # El "de la tabla X" que sigue en el texto se conserva tal cual:
    # "(clave primaria de la tabla POLIZAS)" -> "(identifica cada registro de la
    # tabla POLIZAS)".
    (r'clave primaria',                  'identifica cada registro'),
    # "clave foránea a la tabla X" -> "enlace a la tabla X": el destino ya va
    # explícito, así que "enlace a otra tabla a la tabla X" sería redundante.
    (r'clave for[aá]nea a ',             'enlace a '),
    (r'clave ajena a ',                  'enlace a '),
    (r'clave for[aá]nea',                'enlace a otra tabla'),
    (r'clave ajena',                     'enlace a otra tabla'),
]

COMPILADAS = [(re.compile(pat, re.I), rep) for pat, rep in REGLAS]


def _con_caja_de(original, reemplazo):
    """Si el texto sustituido empezaba en mayúscula, el nuevo también."""
    if original[:1].isupper():
        return reemplazo[:1].upper() + reemplazo[1:]
    return reemplazo


def transformar(texto):
    """Aplica todas las reglas. Devuelve (texto_nuevo, [nombres de reglas usadas])."""
    usadas = []
    for patron, reemplazo in COMPILADAS:
        def _sub(m):
            return _con_caja_de(m.group(0), reemplazo)
        nuevo, n = patron.subn(_sub, texto)
        if n:
            usadas.append((patron.pattern, n))
            texto = nuevo
    return texto, usadas


def analizar(ruta):
    """Recorre el CSV celda a celda y devuelve el informe del cambio."""
    with open(ruta, encoding='utf-8-sig', newline='') as f:
        filas = list(csv.DictReader(f, delimiter=';'))

    celdas = 0
    por_regla = {}
    ejemplos = {}
    for fila in filas:
        original = fila.get('descripcion') or ''
        nuevo, usadas = transformar(original)
        if not usadas:
            continue
        celdas += 1
        for patron, n in usadas:
            por_regla[patron] = por_regla.get(patron, 0) + n
            muestras = ejemplos.setdefault(patron, [])
            if len(muestras) < EJEMPLOS:
                muestras.append((
                    f"{fila['tabla']}.{fila['columna']}", original, nuevo,
                ))
    return filas, celdas, por_regla, ejemplos


def respaldar(origen, destino):
    """Copia byte a byte antes de tocar nada. El CSV no está en git."""
    if destino.exists():
        raise SystemExit(
            f'{destino} ya existe. Bórralo o cambia BACKUP antes de continuar: '
            f'sobrescribirlo perdería el respaldo anterior.'
        )
    shutil.copy2(origen, destino)
    igual = destino.read_bytes() == origen.read_bytes()
    print(f'Backup: {destino}  ({destino.stat().st_size:,} bytes)'.replace(',', '.'))
    print(f'  copia idéntica al original: {"sí" if igual else "NO — ABORTA"}')
    return igual


def aplicar(ruta):
    """Reescribe el archivo sobre su texto crudo, preservando el formato."""
    crudo = ruta.read_text(encoding='utf-8-sig')
    nuevo, _ = transformar(crudo)
    ruta.write_text(nuevo, encoding='utf-8-sig', newline='')
    return nuevo


def validar(ruta, filas_esperadas, columnas_esperadas):
    """Comprueba que el CSV sigue siendo válido y con la misma forma."""
    with open(ruta, encoding='utf-8-sig', newline='') as f:
        lector = csv.DictReader(f, delimiter=';')
        columnas = lector.fieldnames
        filas = list(lector)
    ok_cols = columnas == columnas_esperadas
    ok_filas = len(filas) == filas_esperadas
    print(f'  columnas    : {len(columnas)}  {"OK" if ok_cols else "DISTINTAS!"}')
    print(f'  filas       : {len(filas)}  {"OK" if ok_filas else "DISTINTAS!"}')
    restos = sum(
        1 for fila in filas
        if re.search(r'clave\s+(primaria|for[aá]nea|ajena)',
                     fila.get('descripcion') or '', re.I)
    )
    print(f'  restos      : {restos}  {"OK" if restos == 0 else "QUEDAN!"}')
    return ok_cols and ok_filas and restos == 0


def main():
    if not CSV.exists():
        raise SystemExit(f'No encuentro {CSV}.')

    filas, celdas, por_regla, ejemplos = analizar(CSV)
    columnas = list(filas[0].keys()) if filas else []

    modo = 'DRY-RUN (no se escribe nada)' if DRY_RUN else 'APLICANDO CAMBIOS'
    print(f'== {modo} ==')
    print(f'Archivo: {CSV}  ({len(filas)} filas)')
    print(f'Celdas de `descripcion` que cambian: {celdas}')
    print()
    print('Sustituciones por regla:')
    for patron, reemplazo in REGLAS:
        n = por_regla.get(patron, 0)
        marca = '' if n else '   (sin casos)'
        print(f'  {n:4d}  "{patron}" -> "{reemplazo}"{marca}')
    print()

    for patron, muestras in ejemplos.items():
        print(f'--- ejemplos de "{patron}" ---')
        for ref, antes, despues in muestras:
            print(f'  [{ref}]')
            print(f'    ANTES  : {antes}')
            print(f'    DESPUÉS: {despues}')
        print()

    if DRY_RUN:
        print('Nada escrito. Pon DRY_RUN = False para aplicar.')
        return

    if not respaldar(CSV, BACKUP):
        raise SystemExit('El backup no coincide con el original. No se escribe nada.')
    aplicar(CSV)
    print('Escrito. Validando estructura:')
    if validar(CSV, len(filas), columnas):
        print('  resultado   : CSV válido, sin terminología pendiente.')
    else:
        print('  resultado   : REVISAR — la validación ha encontrado diferencias.')


if __name__ == '__main__':
    main()
