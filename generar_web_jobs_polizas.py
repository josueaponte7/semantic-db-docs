"""
Genera `arreglar_num_poliza_diccionario.html` desde los .md de la carpeta JOBS
del Obsidian Vault.

Lee los .md de C:\\Users\\jdaponte\\Obsidian Vault\\ERSM\\JOBS\\arreglar_num_poliza_*.md
y el .md global "Jobs cambiar numero de polizas.md" (para el estado: en-produccion,
eliminado, pendiente).

Salida: HTML autocontenido (CSS + JS inline, JSON embebido en <script>).
Mismo patron visual que ersm_diccionario.html (3 paneles + splitters).

Uso (sin args -- Run en PyCharm):
    python generar_web_jobs_polizas.py
"""

import json
import os
import re
import sys
import datetime


# Ruta a la carpeta del Obsidian Vault con los .md de los SPs
CARPETA_JOBS = r'C:\Users\jdaponte\Obsidian Vault\ERSM\JOBS'
ARCHIVO_INDICE = 'Jobs cambiar número de polizas.md'

# Salida
_AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA_HTML = os.path.join(_AQUI, 'arreglar_num_poliza_diccionario.html')


# ----------------------------------------------------------------------------
#  Parseo del .md global de indice (extrae estado por SP)
# ----------------------------------------------------------------------------

def normalizar_nombre_indice(texto):
    """Convierte 'arreglar num_poliza MM CETELEM' -> 'arreglar_num_poliza_mm_cetelem'.
    Maneja variantes con guion bajo/espacio/guion y mayusculas."""
    t = texto.lower().strip()
    # Quitar marcadores y emojis residuales
    t = re.sub(r'[✅🔥⛔]', '', t)
    t = re.sub(r'#[\w\-]+', '', t)
    t = re.sub(r'\d{4}-\d{2}-\d{2}', '', t)
    t = t.strip(' -·')
    # Normalizar separadores
    t = t.replace(' - ', '_').replace('-', '_').replace(' ', '_')
    t = re.sub(r'_+', '_', t).strip('_')
    return t


def parsear_indice(ruta):
    """Parsea 'Jobs cambiar numero de polizas.md' y devuelve dict por nombre normalizado:
       { 'arreglar_num_poliza_allianz': {'estado': 'en-produccion', 'fecha': '2026-06-05'}, ... }
    """
    if not os.path.exists(ruta):
        return {}

    with open(ruta, encoding='utf-8') as f:
        texto = f.read()

    estados = {}
    # Lineas tipo:  - [x] arreglar num_poliza ALLIANZ #en-produccion ✅ 2026-06-05
    #               - [ ] arreglar num_poliza DAS
    patron = re.compile(r'^\s*-\s*\[(.)\]\s*(.+?)\s*$', re.MULTILINE)
    for m in patron.finditer(texto):
        marca, contenido = m.group(1), m.group(2)
        # Detectar tags y fechas
        tag_match = re.search(r'#([\w\-]+)', contenido)
        fecha_match = re.search(r'(\d{4}-\d{2}-\d{2})', contenido)
        nombre = normalizar_nombre_indice(contenido)
        if marca.lower() == 'x':
            estado = tag_match.group(1) if tag_match else 'en-produccion'
        else:
            estado = 'pendiente'
        estados[nombre] = {
            'estado': estado,
            'fecha': fecha_match.group(1) if fecha_match else '',
            'linea': contenido.strip(),
        }
    return estados


# ----------------------------------------------------------------------------
#  Parseo de cada .md de SP
# ----------------------------------------------------------------------------

def _parsear_tabla_kv(bloque):
    """Parsea un bloque markdown estilo:
       | Campo | Valor |
       |-------|-------|
       | Job   | foo   |
       Devuelve dict {campo_lower_normalizado: valor}.

       Tambien acepta el formato simple sin cabecera:
       | | |
       |---|---|
       | **clave** | valor |
    """
    out = {}
    lineas = [l.strip() for l in bloque.splitlines() if l.strip().startswith('|')]
    # Saltar separadores ---
    for linea in lineas:
        if re.match(r'\|\s*-+', linea):
            continue
        celdas = [c.strip() for c in linea.strip('|').split('|')]
        if len(celdas) < 2:
            continue
        clave = celdas[0]
        valor = '|'.join(celdas[1:]) if len(celdas) > 2 else celdas[1]
        # Saltar cabecera ("Campo" / "Valor")
        clave_l = clave.lower().strip('* ')
        if clave_l in ('campo', '', 'fecha') and not valor:
            continue
        if clave_l in ('campo',) and valor.lower() in ('valor',):
            continue
        # Limpiar negritas markdown
        clave_limpia = clave.strip('* ').strip()
        valor_limpio = valor.strip()
        if clave_limpia and valor_limpio:
            out[clave_limpia] = valor_limpio
    return out


def _parsear_tabla_filas(bloque, columnas_esperadas):
    """Para tablas con N columnas (Patrón, Historial). Devuelve lista de dict
       con las columnas tipadas por 'columnas_esperadas' (cabecera lower)."""
    filas = []
    lineas = [l.strip() for l in bloque.splitlines() if l.strip().startswith('|')]
    cabecera = None
    for linea in lineas:
        if re.match(r'\|\s*-+', linea):
            continue
        celdas = [c.strip() for c in linea.strip('|').split('|')]
        if cabecera is None:
            cabecera = [c.lower().strip('* ') for c in celdas]
            continue
        if len(celdas) != len(cabecera):
            continue
        fila = {cabecera[i]: celdas[i] for i in range(len(cabecera))}
        # Saltar si todas las celdas estan vacias
        if any(v.strip('* ') for v in fila.values()):
            filas.append(fila)
    return filas


def _extraer_bloque_sql(texto):
    """Devuelve el primer bloque ```sql ... ``` o ``` ... ``` encontrado, o ''."""
    m = re.search(r'```(?:sql)?\s*\n(.*?)```', texto, re.DOTALL)
    return m.group(1).strip() if m else ''


def _quitar_bloques_codigo(texto):
    """Elimina bloques ``` ``` para obtener el texto descriptivo."""
    return re.sub(r'```.*?```', '', texto, flags=re.DOTALL).strip()


def _split_secciones(md):
    """Devuelve dict {titulo_seccion_lower: contenido} a partir de un md
       que usa '## titulo' como separador. La cabecera global (titulo H1 +
       tabla de metadatos) va bajo la clave '__cabecera__'."""
    partes = re.split(r'(?m)^##\s+(.+?)\s*$', md)
    out = {'__cabecera__': partes[0]}
    for i in range(1, len(partes), 2):
        titulo = partes[i].strip().lower()
        contenido = partes[i + 1] if i + 1 < len(partes) else ''
        # Quitar separadores --- al final
        contenido = re.sub(r'\n---\s*$', '', contenido.strip())
        out[titulo] = contenido.strip()
    return out


def derivar_familia(nombre):
    n = nombre.lower()
    if 'allianz' in n: return 'ALLIANZ'
    if 'axa' in n: return 'AXA'
    if 'generali' in n: return 'GENERALI'
    if 'mmglobalis' in n: return 'MMGLOBALIS'
    if 'pelayo' in n: return 'PELAYO'
    if 'catalana' in n: return 'CATALANA'
    if 'mm_' in n or n.endswith('_mm') or '_mm_' in n: return 'MM'
    if 'das' in n: return 'DAS'
    if 'mapfre' in n or 'mafpre' in n: return 'MAPFRE'
    return 'OTROS'


def parsear_md_sp(ruta):
    """Parsea un .md de SP en estructura."""
    with open(ruta, encoding='utf-8') as f:
        md = f.read()

    nombre_archivo = os.path.splitext(os.path.basename(ruta))[0]

    # Titulo (primera linea con #)
    titulo_m = re.search(r'^#\s+(.+?)\s*$', md, re.MULTILINE)
    nombre = titulo_m.group(1).strip() if titulo_m else nombre_archivo

    secciones = _split_secciones(md)

    # Cabecera: tabla de metadatos (Ultima actualizacion / Actualizado por)
    meta_kv = _parsear_tabla_kv(secciones.get('__cabecera__', ''))
    ultima_act = meta_kv.get('Última actualización') or meta_kv.get('Ultima actualizacion') or ''
    actualizado_por = meta_kv.get('Actualizado por') or ''

    # Descripcion
    desc_seccion = secciones.get('descripción', '') or secciones.get('descripcion', '')
    descripcion = _quitar_bloques_codigo(desc_seccion)

    # Job de ejecucion
    job_kv = _parsear_tabla_kv(secciones.get('job de ejecución', '') or secciones.get('job de ejecucion', ''))

    # Datos de la compañia
    compania_kv = _parsear_tabla_kv(secciones.get('datos de la compañía', '') or secciones.get('datos de la compania', ''))

    # Logica de transformacion
    logica_seccion = secciones.get('lógica de transformación', '') or secciones.get('logica de transformacion', '')
    logica_sql = _extraer_bloque_sql(logica_seccion)
    logica_texto = _quitar_bloques_codigo(logica_seccion)

    # Patron de ejecucion (tabla con columnas Paso/Accion)
    patron_seccion = secciones.get('patrón de ejecución (pelayo pattern)', '') \
        or secciones.get('patron de ejecucion (pelayo pattern)', '') \
        or secciones.get('patrón de ejecución', '') \
        or secciones.get('patron de ejecucion', '')
    patron = _parsear_tabla_filas(patron_seccion, ['paso', 'accion']) if patron_seccion else []

    # Notificacion por email
    email_seccion = secciones.get('notificación por email', '') or secciones.get('notificacion por email', '')
    email_kv = _parsear_tabla_kv(email_seccion)
    # El texto despues de la tabla (cuerpo del email descrito)
    email_body = _quitar_bloques_codigo(email_seccion)
    # Quitar la parte que ya capturamos como tabla (lineas que empiezan por |)
    email_body = '\n'.join(l for l in email_body.splitlines() if not l.strip().startswith('|')).strip()

    # Historial
    hist_seccion = secciones.get('historial de cambios', '')
    historial = _parsear_tabla_filas(hist_seccion, ['fecha', 'autor', 'descripción']) if hist_seccion else []

    return {
        'nombre': nombre,
        'archivo': nombre_archivo,
        'familia': derivar_familia(nombre_archivo),
        'ultima_actualizacion': ultima_act,
        'actualizado_por': actualizado_por,
        'descripcion': descripcion,
        'job': job_kv,
        'compania': compania_kv,
        'logica_texto': logica_texto,
        'logica_sql': logica_sql,
        'patron': patron,
        'email': email_kv,
        'email_body': email_body,
        'historial': historial,
        'tiene_md': True,
    }


# ----------------------------------------------------------------------------
#  Recoleccion + merge con el indice global
# ----------------------------------------------------------------------------

def recolectar_sps(carpeta):
    indice = parsear_indice(os.path.join(carpeta, ARCHIVO_INDICE))
    sps_por_nombre = {}

    # Parsear cada .md de SP
    for nombre in os.listdir(carpeta):
        if not nombre.endswith('.md'):
            continue
        if nombre == ARCHIVO_INDICE:
            continue
        if not nombre.startswith('arreglar_num_poliza'):
            continue
        ruta = os.path.join(carpeta, nombre)
        sp = parsear_md_sp(ruta)
        sps_por_nombre[sp['archivo'].lower()] = sp

    # Indice fuzzy: clave sin guiones bajos -> meta (para casos como sg_marcos vs sgmarcos)
    def _sin_guiones(s):
        return s.replace('_', '')

    indice_fuzzy = {_sin_guiones(k): (k, v) for k, v in indice.items()}
    indice_usado = set()

    # Merge con el indice global -> estado/fecha
    for clave_sp, sp in sps_por_nombre.items():
        meta = indice.get(clave_sp)
        if meta:
            indice_usado.add(clave_sp)
        else:
            # Intentar match fuzzy (ignorando guiones bajos)
            fuzzy = indice_fuzzy.get(_sin_guiones(clave_sp))
            if fuzzy:
                k_orig, meta = fuzzy
                indice_usado.add(k_orig)
        if meta:
            sp['estado'] = meta['estado']
            sp['fecha_estado'] = meta['fecha']
        else:
            sp['estado'] = 'desconocido'
            sp['fecha_estado'] = ''

    # Añadir SPs que aparecen en el indice pero no tienen .md (pendientes sin doc)
    for clave_indice, meta in indice.items():
        if clave_indice in sps_por_nombre or clave_indice in indice_usado:
            continue
        sps_por_nombre[clave_indice] = {
            'nombre': clave_indice,
            'archivo': clave_indice,
            'familia': derivar_familia(clave_indice),
            'estado': meta['estado'],
            'fecha_estado': meta['fecha'],
            'ultima_actualizacion': '',
            'actualizado_por': '',
            'descripcion': '',
            'job': {},
            'compania': {},
            'logica_texto': '',
            'logica_sql': '',
            'patron': [],
            'email': {},
            'email_body': '',
            'historial': [],
            'tiene_md': False,
        }

    # Ordenar por nombre
    return sorted(sps_por_nombre.values(), key=lambda s: s['archivo'])


# ----------------------------------------------------------------------------
#  HTML
# ----------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Jobs — Arreglar número de pólizas</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f1f5f9; color: #1e293b; height: 100vh; display: flex; flex-direction: column; }
header { background: #1a2f4e; color: white; padding: 12px 20px; border-bottom: 3px solid #2563a8; flex-shrink: 0; }
header h1 { margin: 0 0 4px 0; font-size: 18px; font-weight: 600; }
header .meta { font-size: 12px; color: #94a3b8; }
header .stats { margin-top: 8px; font-size: 12px; }
header .stats span { display: inline-block; margin-right: 16px; }
header .stats b { color: #93c5fd; }
.buscador { margin-top: 8px; width: 100%; padding: 6px 10px; border: 1px solid #475569; border-radius: 4px; background: #0f172a; color: white; font-size: 13px; }
.buscador::placeholder { color: #64748b; }

main { flex: 1; display: grid; grid-template-columns: var(--lista-w, 320px) 5px 1fr 5px var(--rel-w, 300px); overflow: hidden; }
main.lista-oculto    { grid-template-columns: 0 5px 1fr 5px var(--rel-w, 300px); }
main.rel-oculto      { grid-template-columns: var(--lista-w, 320px) 5px 1fr 5px 0; }
main.ambos-ocultos   { grid-template-columns: 0 5px 1fr 5px 0; }

.splitter { background: #e2e8f0; cursor: col-resize; user-select: none; transition: background 0.15s; }
.splitter:hover, .splitter.activo { background: #2563a8; }
main.lista-oculto > .splitter-left,
main.rel-oculto > .splitter-right,
main.ambos-ocultos > .splitter-left,
main.ambos-ocultos > .splitter-right { cursor: default; pointer-events: none; opacity: 0.3; }

.toggles { margin-top: 6px; display: flex; gap: 6px; }
.toggle-btn { background: #334155; border: 1px solid #475569; color: #cbd5e1; padding: 3px 10px; border-radius: 4px; font-size: 11px; cursor: pointer; font-family: inherit; }
.toggle-btn:hover { background: #475569; color: white; }
.toggle-btn.activo { background: #2563a8; border-color: #2563a8; color: white; }

aside.panel-lista { background: white; border-right: 1px solid #cbd5e1; overflow-y: auto; overflow-x: hidden; min-width: 0; }
.filtros-bloque { position: sticky; top: 0; background: white; padding: 8px 10px; border-bottom: 1px solid #e2e8f0; z-index: 2; }
.filtros-fila { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 6px; }
.filtros-fila:last-child { margin-bottom: 0; }
.filtros-label { font-size: 10px; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; margin: 4px 0 3px 0; font-weight: 600; }
.filtro-btn { padding: 3px 9px; border: 1px solid #cbd5e1; border-radius: 12px; font-size: 11px; cursor: pointer; background: white; color: #475569; font-family: inherit; transition: background 0.12s, color 0.12s; }
.filtro-btn:hover { background: #f1f5f9; }
.filtro-btn.activo { background: #1a2f4e; color: white; border-color: #1a2f4e; }
.filtro-btn.activo.filtro-en-produccion { background: #16a34a; border-color: #16a34a; }
.filtro-btn.activo.filtro-pendiente     { background: #ca8a04; border-color: #ca8a04; }
.filtro-btn.activo.filtro-eliminado     { background: #dc2626; border-color: #dc2626; }
.filtro-count { opacity: 0.8; margin-left: 3px; font-weight: 500; }
aside.panel-lista ul { list-style: none; margin: 0; padding: 0; }
.sp-item { padding: 10px 14px; cursor: pointer; border-bottom: 1px solid #f1f5f9; display: flex; flex-direction: column; gap: 4px; }
.sp-item:hover { background: #f8fafc; }
.sp-item.activa { background: #dbeafe; border-left: 3px solid #2563a8; padding-left: 11px; }
.sp-item .sp-nombre { font-family: ui-monospace, Menlo, Consolas, monospace; font-weight: 600; font-size: 12px; color: #1a2f4e; word-break: break-all; }
.sp-item .sp-meta-line { display: flex; gap: 4px; flex-wrap: wrap; align-items: center; font-size: 10px; color: #64748b; }
.badge { padding: 1px 7px; border-radius: 10px; font-size: 10px; font-weight: 600; color: white; letter-spacing: 0.2px; white-space: nowrap; }
.badge-en-produccion { background: #16a34a; }
.badge-pendiente     { background: #ca8a04; }
.badge-eliminado     { background: #dc2626; }
.badge-desconocido   { background: #94a3b8; }
.badge-fam-ALLIANZ    { background: #1e40af; }
.badge-fam-AXA        { background: #0e7490; }
.badge-fam-GENERALI   { background: #b91c1c; }
.badge-fam-MMGLOBALIS { background: #7c3aed; }
.badge-fam-PELAYO     { background: #ca8a04; }
.badge-fam-CATALANA   { background: #be185d; }
.badge-fam-MM         { background: #475569; }
.badge-fam-DAS        { background: #047857; }
.badge-fam-MAPFRE     { background: #c2410c; }
.badge-fam-OTROS      { background: #64748b; }

main.lista-oculto > aside.panel-lista,
main.ambos-ocultos > aside.panel-lista { display: none; }
main.rel-oculto > aside.panel-relacionados,
main.ambos-ocultos > aside.panel-relacionados { display: none; }

section.panel-detalle { overflow-y: auto; padding: 20px 28px; background: white; }
section.panel-detalle h2 { margin: 0 0 6px 0; color: #1a2f4e; font-size: 22px; font-family: ui-monospace, Menlo, Consolas, monospace; word-break: break-all; }
section.panel-detalle .resumen { color: #64748b; font-size: 12px; margin-bottom: 16px; display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
.descripcion-block { background: #f8fafc; border-left: 3px solid #2563a8; padding: 12px 14px; margin-bottom: 18px; font-size: 14px; color: #1e293b; line-height: 1.55; border-radius: 0 4px 4px 0; }
.descripcion-block.vacia { color: #94a3b8; font-style: italic; border-left-color: #cbd5e1; }
.descripcion-block code { background: #e2e8f0; padding: 1px 5px; border-radius: 3px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12px; }

.bloque-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }
.bloque { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px 14px; }
.bloque-full { grid-column: 1 / -1; }
.bloque h3 { margin: 0 0 8px 0; color: #1a2f4e; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; }
.kv-tabla { width: 100%; border-collapse: collapse; font-size: 12px; }
.kv-tabla td { padding: 4px 0; border-bottom: 1px dashed #e2e8f0; vertical-align: top; }
.kv-tabla td:first-child { width: 40%; color: #64748b; font-weight: 600; font-size: 11px; padding-right: 10px; }
.kv-tabla td:last-child { color: #1e293b; word-break: break-word; }
.kv-tabla tr:last-child td { border-bottom: none; }
.kv-tabla .mono { font-family: ui-monospace, Menlo, Consolas, monospace; }

.logica-pre, .codigo-pre { margin: 0; padding: 12px 14px; background: #0f172a; color: #e2e8f0; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12px; line-height: 1.55; overflow-x: auto; border-radius: 4px; }
.logica-texto { font-size: 13px; line-height: 1.55; color: #1e293b; margin-bottom: 10px; }
.logica-texto p { margin: 6px 0; }
.logica-texto code { background: #e2e8f0; padding: 1px 5px; border-radius: 3px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; }

table.tabla-datos { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }
table.tabla-datos th { background: #2563a8; color: white; padding: 6px 10px; text-align: left; font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.3px; }
table.tabla-datos td { padding: 6px 10px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
table.tabla-datos tr:hover { background: #f8fafc; }
table.tabla-datos .col-paso { font-family: ui-monospace, Menlo, Consolas, monospace; font-weight: 600; color: #1a2f4e; width: 50px; text-align: center; }
table.tabla-datos .col-fecha { font-family: ui-monospace, Menlo, Consolas, monospace; color: #475569; white-space: nowrap; width: 100px; }
table.tabla-datos .col-autor { color: #64748b; width: 90px; }
table.tabla-datos code { background: #f1f5f9; padding: 1px 5px; border-radius: 3px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; color: #1e40af; }

.detalle-vacio { color: #94a3b8; font-style: italic; font-size: 13px; padding: 40px 0; text-align: center; }
.sin-doc { color: #94a3b8; font-style: italic; padding: 6px 0; font-size: 12px; }

aside.panel-relacionados { background: #f8fafc; border-left: 1px solid #cbd5e1; padding: 16px 14px; overflow-y: auto; }
aside.panel-relacionados h3 { margin: 0 0 10px 0; color: #1a2f4e; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }
.rel-section { margin-bottom: 18px; }
.rel-section h4 { margin: 0 0 6px 0; font-size: 11px; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; }
.rel-item { padding: 7px 10px; background: white; border: 1px solid #e2e8f0; border-radius: 4px; margin-bottom: 4px; cursor: pointer; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11px; color: #1e293b; display: flex; justify-content: space-between; align-items: center; gap: 6px; }
.rel-item:hover { background: #dbeafe; border-color: #2563a8; }
.rel-item.activa { background: #dbeafe; border-color: #2563a8; }
.rel-item .nombre { word-break: break-all; }
.rel-info { font-size: 11px; color: #64748b; padding: 6px 0; }

.micro-pill { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 10px; font-weight: 600; margin-left: 4px; color: white; }
.micro-pill-en-produccion { background: #16a34a; }
.micro-pill-pendiente { background: #ca8a04; }
.micro-pill-eliminado { background: #dc2626; }
.stats-line { margin: 2px 0; }
.sp-oculto { display: none; }
</style>
</head>
<body>
<header>
  <h1>Jobs — Arreglar número de pólizas</h1>
  <div class="meta">Generado el __GENERADO__ · Fuente: Obsidian Vault / ERSM / JOBS</div>
  <div class="stats">
    <div class="stats-line">
      SPs: <b>__TOTAL__</b> · Documentados: <b>__DOCUMENTADOS__</b>
      <span class="micro-pill micro-pill-en-produccion">__N_PRODUCCION__ en producción</span>
      <span class="micro-pill micro-pill-pendiente">__N_PENDIENTE__ pendientes</span>
      <span class="micro-pill micro-pill-eliminado">__N_ELIMINADO__ eliminados</span>
    </div>
  </div>
  <input type="text" id="buscador" class="buscador" placeholder="Buscar por nombre, compañía, descripción...">
  <div class="toggles">
    <button class="toggle-btn activo" id="toggle-lista">‹ Ocultar lista</button>
    <button class="toggle-btn activo" id="toggle-rel">Ocultar relacionados ›</button>
    <button class="toggle-btn" id="reset-layout" title="Restablecer anchos por defecto">Reset layout</button>
  </div>
</header>
<main id="main">
  <aside class="panel-lista">
    <div class="filtros-bloque">
      <div class="filtros-label">Estado</div>
      <div class="filtros-fila" id="filtros-estado">
        <button class="filtro-btn activo" data-filtro-estado="todos">Todos <span class="filtro-count" id="ct-todos">__TOTAL__</span></button>
        <button class="filtro-btn filtro-en-produccion" data-filtro-estado="en-producción">Producción <span class="filtro-count">__N_PRODUCCION__</span></button>
        <button class="filtro-btn filtro-pendiente"     data-filtro-estado="pendiente">Pendientes <span class="filtro-count">__N_PENDIENTE__</span></button>
        <button class="filtro-btn filtro-eliminado"     data-filtro-estado="eliminado">Eliminados <span class="filtro-count">__N_ELIMINADO__</span></button>
      </div>
      <div class="filtros-label">Familia</div>
      <div class="filtros-fila" id="filtros-familia">__FILTROS_FAMILIA__</div>
    </div>
    <ul id="lista-sps"></ul>
  </aside>
  <div class="splitter splitter-left" id="splitter-left" title="Arrastrar para redimensionar"></div>
  <section class="panel-detalle" id="panel-detalle">
    <div class="detalle-vacio">Selecciona un SP del panel izquierdo para ver su detalle.</div>
  </section>
  <div class="splitter splitter-right" id="splitter-right" title="Arrastrar para redimensionar"></div>
  <aside class="panel-relacionados" id="panel-relacionados">
    <h3>Misma familia</h3>
    <div class="detalle-vacio">Selecciona un SP</div>
  </aside>
</main>
<script>
const DATA = __DATA_JSON__;

const lista          = document.getElementById('lista-sps');
const buscador       = document.getElementById('buscador');
const panelDetalle   = document.getElementById('panel-detalle');
const panelRel       = document.getElementById('panel-relacionados');

const sps = DATA.sps || [];
let spActivo = null;
let filtroEstado  = 'todos';
let filtroFamilia = 'todas';

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

// Markdown muy minimo: solo **bold**, `code` y conserva saltos como <br>
function md(s) {
  if (!s) return '';
  let t = esc(s);
  t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/\n{2,}/g, '</p><p>');
  t = t.replace(/\n/g, '<br>');
  return '<p>' + t + '</p>';
}

function claseEstado(estado) {
  return 'badge-' + (estado || 'desconocido');
}

function textoBusqueda(sp) {
  const partes = [
    sp.nombre,
    sp.archivo,
    sp.descripcion || '',
    sp.familia || '',
    (sp.compania && sp.compania['Compañía']) || '',
    (sp.job && sp.job.Job) || '',
    sp.logica_texto || '',
  ];
  return partes.join(' ').toLowerCase();
}

function renderLista() {
  const q = (buscador.value || '').toLowerCase().trim();
  lista.innerHTML = '';
  let visibles = 0;
  for (const sp of sps) {
    if (filtroEstado  !== 'todos'  && sp.estado  !== filtroEstado) continue;
    if (filtroFamilia !== 'todas' && sp.familia !== filtroFamilia) continue;
    if (q && !textoBusqueda(sp).includes(q)) continue;

    const li = document.createElement('li');
    li.className = 'sp-item' + (sp.archivo === spActivo ? ' activa' : '');
    li.dataset.archivo = sp.archivo;
    li.innerHTML =
      '<div class="sp-nombre">' + esc(sp.archivo) + '</div>' +
      '<div class="sp-meta-line">' +
        '<span class="badge ' + claseEstado(sp.estado) + '">' + esc(sp.estado || 'desconocido') + '</span>' +
        '<span class="badge badge-fam-' + esc(sp.familia) + '">' + esc(sp.familia) + '</span>' +
        (sp.ultima_actualizacion ? '<span>' + esc(sp.ultima_actualizacion) + '</span>' : '') +
      '</div>';
    li.addEventListener('click', () => seleccionarSp(sp.archivo));
    lista.appendChild(li);
    visibles++;
  }
  const ctTodos = document.getElementById('ct-todos');
  if (ctTodos) {
    const hayFiltro = q || filtroEstado !== 'todos' || filtroFamilia !== 'todas';
    ctTodos.textContent = hayFiltro ? (visibles + '/' + sps.length) : sps.length;
  }
}

function kvTabla(obj, monoKeys) {
  const claves = Object.keys(obj || {});
  if (!claves.length) return '<div class="sin-doc">(sin datos)</div>';
  return '<table class="kv-tabla">' + claves.map(k => {
    const v = obj[k];
    const cls = (monoKeys && monoKeys.includes(k)) ? ' class="mono"' : '';
    return '<tr><td>' + esc(k) + '</td><td' + cls + '>' + esc(v) + '</td></tr>';
  }).join('') + '</table>';
}

function tablaFilas(filas, columnas, clasesCols) {
  if (!filas || !filas.length) return '<div class="sin-doc">(sin datos)</div>';
  const heads = columnas.map(c => '<th>' + esc(c.label) + '</th>').join('');
  const rows = filas.map(f => '<tr>' + columnas.map((c, i) => {
    const cls = clasesCols && clasesCols[i] ? ' class="' + clasesCols[i] + '"' : '';
    const val = f[c.key] || '';
    return '<td' + cls + '>' + md(val).replace(/^<p>|<\/p>$/g, '') + '</td>';
  }).join('') + '</tr>').join('');
  return '<table class="tabla-datos"><thead><tr>' + heads + '</tr></thead><tbody>' + rows + '</tbody></table>';
}

function seleccionarSp(archivo) {
  const sp = sps.find(s => s.archivo === archivo);
  if (!sp) return;
  spActivo = archivo;
  document.querySelectorAll('.sp-item').forEach(el =>
    el.classList.toggle('activa', el.dataset.archivo === archivo)
  );

  // Resumen header
  const resumenHtml =
    '<span class="badge ' + claseEstado(sp.estado) + '">' + esc(sp.estado || 'desconocido') + '</span>' +
    '<span class="badge badge-fam-' + esc(sp.familia) + '">' + esc(sp.familia) + '</span>' +
    (sp.ultima_actualizacion ? '<span>Última actualización: ' + esc(sp.ultima_actualizacion) + '</span>' : '') +
    (sp.actualizado_por ? '<span>Por: ' + esc(sp.actualizado_por) + '</span>' : '') +
    (sp.fecha_estado ? '<span>Marcado: ' + esc(sp.fecha_estado) + '</span>' : '');

  if (!sp.tiene_md) {
    panelDetalle.innerHTML =
      '<h2>' + esc(sp.archivo) + '</h2>' +
      '<div class="resumen">' + resumenHtml + '</div>' +
      '<div class="descripcion-block vacia">Este SP aparece en el índice global pero todavía no tiene documentación dedicada (.md) en la carpeta JOBS.</div>';
    renderRelacionados(sp);
    return;
  }

  const descCls = sp.descripcion ? 'descripcion-block' : 'descripcion-block vacia';
  const descHtml = sp.descripcion ? md(sp.descripcion) : '<em>(sin descripción)</em>';

  const jobHtml = kvTabla(sp.job, []);
  const compHtml = kvTabla(sp.compania, ['GCI_Id', 'OfiCode', 'OfiCodes', 'POL_Estado']);

  const logicaHtml =
    (sp.logica_texto ? '<div class="logica-texto">' + md(sp.logica_texto) + '</div>' : '') +
    (sp.logica_sql ? '<pre class="logica-pre">' + esc(sp.logica_sql) + '</pre>' : '');

  const patronHtml = tablaFilas(
    sp.patron,
    [{key: 'paso', label: 'Paso'}, {key: 'acción', label: 'Acción'}],
    ['col-paso', '']
  );

  const emailHtml = kvTabla(sp.email, []) +
    (sp.email_body ? '<div class="logica-texto" style="margin-top:8px;">' + md(sp.email_body) + '</div>' : '');

  const histHtml = tablaFilas(
    sp.historial,
    [{key: 'fecha', label: 'Fecha'}, {key: 'autor', label: 'Autor'}, {key: 'descripción', label: 'Descripción'}],
    ['col-fecha', 'col-autor', '']
  );

  panelDetalle.innerHTML =
    '<h2>' + esc(sp.archivo) + '</h2>' +
    '<div class="resumen">' + resumenHtml + '</div>' +
    '<div class="' + descCls + '">' + descHtml + '</div>' +
    '<div class="bloque-grid">' +
      '<div class="bloque"><h3>Job de ejecución</h3>' + jobHtml + '</div>' +
      '<div class="bloque"><h3>Datos de la compañía</h3>' + compHtml + '</div>' +
    '</div>' +
    '<div class="bloque bloque-full" style="margin-bottom:18px;"><h3>Lógica de transformación</h3>' + logicaHtml + '</div>' +
    (sp.patron && sp.patron.length ? '<div class="bloque bloque-full" style="margin-bottom:18px;"><h3>Patrón de ejecución (Pelayo Pattern)</h3>' + patronHtml + '</div>' : '') +
    '<div class="bloque-grid">' +
      '<div class="bloque bloque-full"><h3>Notificación por email</h3>' + emailHtml + '</div>' +
    '</div>' +
    (sp.historial && sp.historial.length ? '<div class="bloque bloque-full" style="margin-top:18px;"><h3>Historial de cambios</h3>' + histHtml + '</div>' : '');

  renderRelacionados(sp);
}

function renderRelacionados(sp) {
  const familia = sp.familia;
  const mismaFamilia = sps.filter(s => s.familia === familia && s.archivo !== sp.archivo);
  const totalFam = sps.filter(s => s.familia === familia).length;

  let html = '<h3>Familia: ' + esc(familia) + ' <span style="color:#64748b;font-weight:400;">(' + totalFam + ')</span></h3>';

  if (!mismaFamilia.length) {
    html += '<div class="rel-info">No hay otros SPs en esta familia.</div>';
  } else {
    html += '<div class="rel-section">' +
      mismaFamilia.map(s =>
        '<div class="rel-item" data-archivo="' + esc(s.archivo) + '">' +
          '<span class="nombre">' + esc(s.archivo) + '</span>' +
          '<span class="badge ' + claseEstado(s.estado) + '" style="font-size:9px;">' + esc(s.estado || '?') + '</span>' +
        '</div>'
      ).join('') +
    '</div>';
  }

  // Misma compañía (si la conocemos)
  const comp = sp.compania && sp.compania['Compañía'];
  if (comp) {
    const mismaCompania = sps.filter(s =>
      s.archivo !== sp.archivo &&
      s.compania && s.compania['Compañía'] === comp
    );
    if (mismaCompania.length) {
      html += '<h3 style="margin-top:14px;">Misma compañía</h3>' +
        '<div class="rel-section">' +
          mismaCompania.map(s =>
            '<div class="rel-item" data-archivo="' + esc(s.archivo) + '">' +
              '<span class="nombre">' + esc(s.archivo) + '</span>' +
            '</div>'
          ).join('') +
        '</div>';
    }
  }

  panelRel.innerHTML = html;

  panelRel.querySelectorAll('.rel-item').forEach(el => {
    el.addEventListener('click', () => seleccionarSp(el.dataset.archivo));
  });
}

buscador.addEventListener('input', renderLista);

document.querySelectorAll('[data-filtro-estado]').forEach(btn => {
  btn.addEventListener('click', () => {
    filtroEstado = btn.dataset.filtroEstado;
    document.querySelectorAll('[data-filtro-estado]').forEach(b =>
      b.classList.toggle('activo', b === btn)
    );
    renderLista();
  });
});

document.querySelectorAll('[data-filtro-familia]').forEach(btn => {
  btn.addEventListener('click', () => {
    filtroFamilia = btn.dataset.filtroFamilia;
    document.querySelectorAll('[data-filtro-familia]').forEach(b =>
      b.classList.toggle('activo', b === btn)
    );
    renderLista();
  });
});

// ============ Layout: toggles + splitters + persistencia ============
const mainEl = document.getElementById('main');
const splitterLeft  = document.getElementById('splitter-left');
const splitterRight = document.getElementById('splitter-right');
const btnLista = document.getElementById('toggle-lista');
const btnRel   = document.getElementById('toggle-rel');
const btnReset = document.getElementById('reset-layout');

const LS_KEYS = {
  listaW: 'ersmJobs.lista-w',
  relW:   'ersmJobs.rel-w',
  listaOculto: 'ersmJobs.lista-oculto',
  relOculto:   'ersmJobs.rel-oculto',
};
const DEFAULTS = { listaW: 320, relW: 300 };

function aplicarLayout() {
  const lw = parseInt(localStorage.getItem(LS_KEYS.listaW)) || DEFAULTS.listaW;
  const rw = parseInt(localStorage.getItem(LS_KEYS.relW))   || DEFAULTS.relW;
  const ol = localStorage.getItem(LS_KEYS.listaOculto) === '1';
  const orl= localStorage.getItem(LS_KEYS.relOculto)   === '1';
  mainEl.style.setProperty('--lista-w', lw + 'px');
  mainEl.style.setProperty('--rel-w',   rw + 'px');
  mainEl.classList.toggle('lista-oculto',  ol && !orl);
  mainEl.classList.toggle('rel-oculto',    orl && !ol);
  mainEl.classList.toggle('ambos-ocultos', ol && orl);
  btnLista.classList.toggle('activo', !ol);
  btnRel.classList.toggle('activo',   !orl);
  btnLista.textContent = ol ? '› Mostrar lista' : '‹ Ocultar lista';
  btnRel.textContent   = orl? 'Mostrar relacionados ‹' : 'Ocultar relacionados ›';
}

btnLista.addEventListener('click', () => {
  const oculto = localStorage.getItem(LS_KEYS.listaOculto) === '1';
  localStorage.setItem(LS_KEYS.listaOculto, oculto ? '0' : '1');
  aplicarLayout();
});
btnRel.addEventListener('click', () => {
  const oculto = localStorage.getItem(LS_KEYS.relOculto) === '1';
  localStorage.setItem(LS_KEYS.relOculto, oculto ? '0' : '1');
  aplicarLayout();
});
btnReset.addEventListener('click', () => {
  Object.values(LS_KEYS).forEach(k => localStorage.removeItem(k));
  aplicarLayout();
});

function setupSplitter(handle, lado) {
  let arrastrando = false;
  let startX = 0, startW = 0;
  const cssVar  = lado === 'izq' ? '--lista-w' : '--rel-w';
  const lsKey   = lado === 'izq' ? LS_KEYS.listaW : LS_KEYS.relW;
  const ocultoK = lado === 'izq' ? LS_KEYS.listaOculto : LS_KEYS.relOculto;

  handle.addEventListener('mousedown', e => {
    if (localStorage.getItem(ocultoK) === '1') return;
    arrastrando = true;
    startX = e.clientX;
    const cur = getComputedStyle(mainEl).getPropertyValue(cssVar).trim();
    startW = parseInt(cur) || (lado === 'izq' ? DEFAULTS.listaW : DEFAULTS.relW);
    handle.classList.add('activo');
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
  });

  document.addEventListener('mousemove', e => {
    if (!arrastrando) return;
    const delta = e.clientX - startX;
    let newW = lado === 'izq' ? startW + delta : startW - delta;
    newW = Math.max(140, Math.min(700, newW));
    mainEl.style.setProperty(cssVar, newW + 'px');
  });

  document.addEventListener('mouseup', () => {
    if (!arrastrando) return;
    arrastrando = false;
    handle.classList.remove('activo');
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
    const cur = getComputedStyle(mainEl).getPropertyValue(cssVar).trim();
    localStorage.setItem(lsKey, parseInt(cur));
  });
}

setupSplitter(splitterLeft, 'izq');
setupSplitter(splitterRight,'der');
aplicarLayout();
renderLista();
</script>
</body>
</html>
"""


def main():
    if not os.path.isdir(CARPETA_JOBS):
        sys.exit(f'ERROR: no existe la carpeta {CARPETA_JOBS}')

    print(f'Leyendo .md de {CARPETA_JOBS}...')
    sps = recolectar_sps(CARPETA_JOBS)
    print(f'  {len(sps)} SPs (con o sin .md)')

    # Contadores por estado
    n_prod  = sum(1 for s in sps if s['estado'] == 'en-producción' or s['estado'] == 'en-produccion')
    n_pend  = sum(1 for s in sps if s['estado'] == 'pendiente')
    n_elim  = sum(1 for s in sps if s['estado'] == 'eliminado')
    n_doc   = sum(1 for s in sps if s['tiene_md'])

    # Familias (para los filtros)
    familias_count = {}
    for s in sps:
        familias_count[s['familia']] = familias_count.get(s['familia'], 0) + 1
    familias_orden = sorted(familias_count.keys(), key=lambda f: (-familias_count[f], f))

    filtros_familia_html = (
        '<button class="filtro-btn activo" data-filtro-familia="todas">Todas</button>'
        + ''.join(
            f'<button class="filtro-btn" data-filtro-familia="{fam}">{fam} <span class="filtro-count">{familias_count[fam]}</span></button>'
            for fam in familias_orden
        )
    )

    data = {
        'metadata': {
            'generado': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
            'total': len(sps),
            'documentados': n_doc,
            'en_produccion': n_prod,
            'pendientes': n_pend,
            'eliminados': n_elim,
        },
        'sps': sps,
    }

    data_json = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')

    # Normalizar el estado para el filtro (el patron de filtro CSS usa "en-produccion")
    # El estado guardado puede ser "en-producción" (acento) o "en-produccion".
    # Para que el filtro coincida, lo dejamos tal cual viene del indice (acento) y
    # comparamos por ambos en el botón:
    estado_prod_label = 'en-producción' if any(s['estado'] == 'en-producción' for s in sps) else 'en-produccion'

    html = (HTML_TEMPLATE
            .replace('__GENERADO__',       data['metadata']['generado'])
            .replace('__TOTAL__',          str(data['metadata']['total']))
            .replace('__DOCUMENTADOS__',   str(data['metadata']['documentados']))
            .replace('__N_PRODUCCION__',   str(n_prod))
            .replace('__N_PENDIENTE__',    str(n_pend))
            .replace('__N_ELIMINADO__',    str(n_elim))
            .replace('__FILTROS_FAMILIA__', filtros_familia_html)
            .replace('__DATA_JSON__',      data_json))

    # Ajustar el atributo data-filtro-estado del boton "Producción"
    html = html.replace('data-filtro-estado="en-producción"', f'data-filtro-estado="{estado_prod_label}"')

    with open(SALIDA_HTML, 'w', encoding='utf-8') as f:
        f.write(html)

    print(f'\nHTML generado: {SALIDA_HTML}')
    print(f'  {len(sps)} SPs · {n_doc} con .md · {n_prod} en producción · {n_pend} pendientes · {n_elim} eliminados')
    print('Abre con doble click — no necesita servidor.')


if __name__ == '__main__':
    main()