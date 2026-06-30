"""
Sincroniza `tablas_priorizadas.txt` con `tablas_inventario.json`.

- Lee el inventario JSON (sin BD).
- Añade tablas nuevas (que estén en JSON pero no en el txt) como `pendiente`
  con razón vacía.
- Conserva las líneas existentes intactas — no pisa razón ni estado.

El análisis y reordenado los hace Claude Code en otra conversación,
leyendo el JSON y reescribiendo el txt con el orden definitivo.

Formato del txt: NOMBRE_TABLA | razon_breve | estado
Estados válidos: pendiente | parcial | completada

Uso (sin args — Run en PyCharm):
    python priorizar_tablas.py
"""

import json
import os
import sys


ENTRADA_JSON = 'tablas_inventario.json'
SALIDA_TXT   = 'tablas_priorizadas.txt'
SEP          = ' | '
ESTADO_INICIAL = 'pendiente'


def _parse_linea(linea):
    """Devuelve (nombre, razon, estado) o None si la línea no parsea."""
    if not linea.strip() or linea.lstrip().startswith('#'):
        return None
    partes = [p.strip() for p in linea.split('|')]
    if len(partes) < 3:
        return None
    return partes[0], partes[1], partes[2]


def _leer_txt(path):
    """Devuelve (tablas_existentes_set, lineas_originales)."""
    if not os.path.exists(path):
        return set(), []
    existentes = set()
    lineas = []
    with open(path, encoding='utf-8') as f:
        for linea in f:
            linea = linea.rstrip('\n')
            lineas.append(linea)
            parsed = _parse_linea(linea)
            if parsed:
                existentes.add(parsed[0])
    return existentes, lineas


def _formatear(nombre, razon, estado):
    return f"{nombre}{SEP}{razon}{SEP}{estado}"


def main():
    if not os.path.exists(ENTRADA_JSON):
        sys.exit(
            f"ERROR: no existe {ENTRADA_JSON}.\n"
            f"Ejecuta primero `python exportar_tablas.py`."
        )

    with open(ENTRADA_JSON, encoding='utf-8') as f:
        data = json.load(f)

    tablas_inv = {t['nombre'] for t in data.get('tablas', [])}
    if not tablas_inv:
        sys.exit(f"{ENTRADA_JSON} no contiene tablas.")

    existentes, lineas_originales = _leer_txt(SALIDA_TXT)

    nuevas    = sorted(tablas_inv - existentes)
    obsoletas = sorted(existentes - tablas_inv)

    if not lineas_originales:
        # Primera vez: crear con header + todas las tablas como pendiente
        with open(SALIDA_TXT, 'w', encoding='utf-8') as f:
            f.write(f"# Formato: NOMBRE_TABLA{SEP}razon_breve{SEP}estado\n")
            f.write(f"# Estados: pendiente | parcial | completada\n")
            f.write(f"# El orden y la razón los rellena Claude Code analizando "
                    f"tablas_inventario.json.\n\n")
            for nombre in sorted(tablas_inv):
                f.write(_formatear(nombre, '', ESTADO_INICIAL) + '\n')
        print(f"{SALIDA_TXT} creado: {len(tablas_inv)} tablas como `pendiente`.")
        return

    if not nuevas and not obsoletas:
        print(f"{SALIDA_TXT} ya está sincronizado con el inventario "
              f"({len(existentes)} tablas).")
        return

    # Conservar líneas existentes y añadir nuevas al final
    with open(SALIDA_TXT, 'w', encoding='utf-8') as f:
        for linea in lineas_originales:
            f.write(linea + '\n')
        if nuevas:
            f.write(f"\n# Sincronización: tablas nuevas detectadas en el inventario\n")
            for nombre in nuevas:
                f.write(_formatear(nombre, '', ESTADO_INICIAL) + '\n')

    print(f"{SALIDA_TXT} actualizado:")
    print(f"  Tablas existentes preservadas: {len(existentes)}")
    if nuevas:
        print(f"  Tablas nuevas añadidas como `pendiente`: {len(nuevas)}")
        for n in nuevas:
            print(f"    + {n}")
    if obsoletas:
        print(f"  Tablas en txt que YA NO están en el inventario: {len(obsoletas)}")
        print(f"  (no se eliminan automáticamente — revisa manualmente):")
        for o in obsoletas:
            print(f"    ? {o}")


if __name__ == '__main__':
    main()