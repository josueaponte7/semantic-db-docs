"""
Genera `ersm_diccionario.html` desde `ersm_data.json`.

HTML autocontenido (CSS + JS inline, JSON embebido en `<script>`) —
abrir con doble click en el navegador, no necesita servidor.

Layout de tres paneles:
- Izquierda: lista de tablas con badge de cobertura % y buscador.
- Centro: tabla seleccionada con sus columnas y panel de relaciones.
- Derecha: detalle completo de la columna clickada.

Uso (sin args — pulsa Run en PyCharm):
    python generar_web_desde_json.py
"""

import json
import os
import sys


ENTRADA_JSON_PREFERIDA = 'ersm_diccionario_completo.json'
ENTRADA_JSON_FALLBACK  = 'ersm_data.json'
SALIDA_HTML            = 'ersm_diccionario.html'


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Diccionario de Datos — __BASE_DATOS__</title>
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

.busq-unificado { margin-top: 8px; padding: 8px 10px; background: #0f172a; border: 1px solid #2563a8; border-radius: 4px; }
.modo-selector { display: flex; gap: 14px; margin-bottom: 6px; font-size: 12px; color: #cbd5e1; }
.modo-selector label { cursor: pointer; user-select: none; }
.modo-selector input { margin-right: 4px; vertical-align: middle; }
#buscador-unificado { margin-top: 0; }
.busq-estado { font-size: 11px; color: #94a3b8; margin-top: 4px; min-height: 14px; }
.busq-estado.error { color: #fca5a5; }
.busq-estado.ok    { color: #86efac; }

.resultados-busqueda { margin-top: 4px; }
.resultados-busqueda .meta { font-size: 12px; color: #64748b; margin-bottom: 8px; }
.resultados-busqueda .oos { background: #fef3c7; color: #92400e; padding: 10px 14px; border-radius: 4px; font-size: 13px; }
.resultados-busqueda table { width: 100%; border-collapse: collapse; font-size: 12px; }
.resultados-busqueda th { background: #2563a8; color: white; padding: 8px 10px; text-align: left; font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.3px; }
.resultados-busqueda td { padding: 8px 10px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
.resultados-busqueda tr { cursor: pointer; }
.resultados-busqueda tr:hover { background: #f8fafc; }

main { flex: 1; display: grid; grid-template-columns: var(--tablas-w, 280px) 5px 1fr 5px var(--columna-w, 320px); overflow: hidden; }
main.tablas-oculto    { grid-template-columns: 0 5px 1fr 5px var(--columna-w, 320px); }
main.columna-oculto   { grid-template-columns: var(--tablas-w, 280px) 5px 1fr 5px 0; }
main.ambos-ocultos    { grid-template-columns: 0 5px 1fr 5px 0; }

.splitter { background: #e2e8f0; cursor: col-resize; user-select: none; transition: background 0.15s; }
.splitter:hover, .splitter.activo { background: #2563a8; }
main.tablas-oculto > .splitter-left,
main.columna-oculto > .splitter-right,
main.ambos-ocultos > .splitter-left,
main.ambos-ocultos > .splitter-right { cursor: default; pointer-events: none; opacity: 0.3; }

.toggles { margin-top: 6px; display: flex; gap: 6px; }
.toggle-btn { background: #334155; border: 1px solid #475569; color: #cbd5e1; padding: 3px 10px; border-radius: 4px; font-size: 11px; cursor: pointer; font-family: inherit; }
.toggle-btn:hover { background: #475569; color: white; }
.toggle-btn.activo { background: #2563a8; border-color: #2563a8; color: white; }

aside.panel-tablas { background: white; border-right: 1px solid #cbd5e1; overflow-y: auto; overflow-x: hidden; min-width: 0; }
.filtros-tablas { position: sticky; top: 0; background: white; padding: 8px 10px; border-bottom: 1px solid #e2e8f0; display: flex; flex-wrap: wrap; gap: 4px; z-index: 2; }
.filtro-btn { padding: 3px 9px; border: 1px solid #cbd5e1; border-radius: 12px; font-size: 11px; cursor: pointer; background: white; color: #475569; font-family: inherit; transition: background 0.12s, color 0.12s; }
.filtro-btn:hover { background: #f1f5f9; }
.filtro-btn.activo { background: #1a2f4e; color: white; border-color: #1a2f4e; }
.filtro-btn.activo.filtro-completa { background: #16a34a; border-color: #16a34a; }
.filtro-btn.activo.filtro-parcial  { background: #ca8a04; border-color: #ca8a04; }
.filtro-btn.activo.filtro-sin      { background: #dc2626; border-color: #dc2626; }
.filtro-count { opacity: 0.8; margin-left: 3px; font-weight: 500; }
main.tablas-oculto > aside.panel-tablas,
main.ambos-ocultos > aside.panel-tablas { display: none; }
main.columna-oculto > aside.panel-columna,
main.ambos-ocultos > aside.panel-columna { display: none; }
aside.panel-tablas ul { list-style: none; margin: 0; padding: 0; }
.tabla-item { padding: 10px 14px; cursor: pointer; border-bottom: 1px solid #f1f5f9; display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.tabla-item:hover { background: #f8fafc; }
.tabla-item.activa { background: #dbeafe; border-left: 3px solid #2563a8; padding-left: 11px; }
.tabla-nombre { font-weight: 600; font-size: 13px; color: #1a2f4e; word-break: break-word; }
.tabla-badge { padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 600; color: white; flex-shrink: 0; }
.badge-completa { background: #16a34a; }
.badge-parcial { background: #ca8a04; }
.badge-sin { background: #dc2626; }

section.panel-detalle { overflow-y: auto; padding: 20px 24px; background: white; }
section.panel-detalle h2 { margin: 0 0 6px 0; color: #1a2f4e; font-size: 22px; }
section.panel-detalle .resumen { color: #64748b; font-size: 13px; margin-bottom: 16px; }
.relaciones { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 20px; }
.relaciones details { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 4px; padding: 4px 8px; }
.relaciones details[open] { background: white; }
.relaciones summary { cursor: pointer; font-size: 12px; color: #1a2f4e; text-transform: uppercase; letter-spacing: 0.5px; font-weight: 600; padding: 4px 0; list-style: none; user-select: none; }
.relaciones summary::-webkit-details-marker { display: none; }
.relaciones summary::before { content: '▶'; display: inline-block; margin-right: 6px; font-size: 9px; transition: transform 0.15s; color: #64748b; }
.relaciones details[open] > summary::before { transform: rotate(90deg); }
.relaciones summary .count { color: #2563a8; font-weight: 700; }
.relaciones .lista-rel { margin: 6px 0 4px 0; padding: 0; list-style: none; max-height: 240px; overflow-y: auto; }
.relaciones .lista-rel li { background: #f1f5f9; padding: 4px 10px; margin-bottom: 4px; border-radius: 3px; font-size: 12px; cursor: pointer; font-family: ui-monospace, Menlo, Consolas, monospace; color: #1a2f4e; }
.relaciones .lista-rel li:hover { background: #dbeafe; }
.relaciones .vacio { color: #94a3b8; font-size: 12px; font-style: italic; padding: 4px 0; }

.buscador-columnas { width: 100%; padding: 6px 10px; margin-bottom: 10px; border: 1px solid #cbd5e1; border-radius: 4px; background: white; color: #1e293b; font-size: 13px; box-sizing: border-box; }
.buscador-columnas:focus { outline: none; border-color: #2563a8; box-shadow: 0 0 0 2px rgba(37,99,168,0.12); }
.buscador-columnas::placeholder { color: #94a3b8; }
.contador-columnas { font-size: 11px; color: #64748b; margin-bottom: 6px; }
tr.col-oculta { display: none; }

table.columnas { width: 100%; border-collapse: collapse; font-size: 12px; }
table.columnas th { background: #2563a8; color: white; padding: 8px 10px; text-align: left; font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.3px; }
table.columnas td { padding: 8px 10px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
table.columnas tr { cursor: pointer; }
table.columnas tr:hover { background: #f8fafc; }
table.columnas tr.activa { background: #dbeafe; }
.col-nombre { font-family: ui-monospace, Menlo, Consolas, monospace; color: #1a2f4e; font-weight: 600; }
.col-tipo { color: #64748b; font-family: ui-monospace, Menlo, Consolas, monospace; }
.col-llave { display: inline-block; padding: 1px 6px; border-radius: 3px; font-size: 10px; font-weight: 600; margin-right: 3px; }
.llave-pk { background: #fef3c7; color: #92400e; }
.llave-fk { background: #dbeafe; color: #1e40af; }
.col-desc { color: #1e293b; }
.col-desc.vacia { color: #cbd5e1; font-style: italic; }
.col-rel { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11px; color: #1e40af; }

aside.panel-columna { background: #f8fafc; border-left: 1px solid #cbd5e1; padding: 18px; overflow-y: auto; }
aside.panel-columna h3 { margin: 0 0 12px 0; color: #1a2f4e; font-size: 13px; text-transform: uppercase; letter-spacing: 0.5px; }
.detalle-fila { margin-bottom: 10px; }
.detalle-fila label { display: block; font-size: 10px; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px; margin-bottom: 2px; }
.detalle-fila .valor { font-size: 13px; color: #1e293b; word-break: break-word; }
.detalle-fila .valor.mono { font-family: ui-monospace, Menlo, Consolas, monospace; }
.detalle-vacio { color: #94a3b8; font-style: italic; font-size: 13px; padding: 20px 0; text-align: center; }

.micro-pill { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 10px; font-weight: 600; margin-left: 4px; color: white; }
.micro-pill-completa { background: #16a34a; }
.micro-pill-parcial { background: #ca8a04; }
.micro-pill-sin { background: #dc2626; }
.stats-line { margin: 2px 0; }
</style>
</head>
<body>
<header>
  <h1>Diccionario de Datos — __BASE_DATOS__</h1>
  <div class="meta">Generado el __GENERADO__ · Fuente: __FUENTE__</div>
  <div class="stats">
    <div class="stats-line">
      Tablas: <b>__TOTAL_TABLAS__</b> · Con datos: <b>__T_CON_DATOS__</b>
      <span class="micro-pill micro-pill-completa">__T_COMPLETAS__ completas</span>
      <span class="micro-pill micro-pill-parcial">__T_PARCIALES__ parciales</span>
      <span class="micro-pill micro-pill-sin">__T_SIN_DOC__ sin doc</span>
    </div>
    <div class="stats-line">
      Columnas: <b>__TOTAL_COLS__</b> · <b>__TOTAL_DOCS__</b> documentadas · Cobertura <b>__COBERTURA_PCT__%</b>
    </div>
  </div>
  <input type="text" id="buscador" class="buscador" placeholder="Filtrar lista de tablas (cliente)...">
  <div class="busq-unificado">
    <div class="modo-selector">
      <label><input type="radio" name="modo-busqueda" value="natural" checked> Lenguaje natural</label>
      <label><input type="radio" name="modo-busqueda" value="campo"> Por tabla/campo</label>
    </div>
    <input type="text" id="buscador-unificado" class="buscador" placeholder="Búsqueda global vía servidor (requiere servidor_buscador.py corriendo)...">
    <div id="busq-estado" class="busq-estado"></div>
  </div>
  <div class="toggles">
    <button class="toggle-btn activo" id="toggle-tablas">‹ Ocultar tablas</button>
    <button class="toggle-btn activo" id="toggle-columna">Ocultar detalle ›</button>
    <button class="toggle-btn" id="reset-layout" title="Restablecer anchos por defecto">Reset layout</button>
  </div>
</header>
<main id="main">
  <aside class="panel-tablas">
    <div class="filtros-tablas">
      <button class="filtro-btn activo" data-filtro="todas">Todas <span class="filtro-count" id="ct-todas">__TOTAL_TABLAS__</span></button>
      <button class="filtro-btn filtro-completa" data-filtro="Completa">Completas <span class="filtro-count">__T_COMPLETAS__</span></button>
      <button class="filtro-btn filtro-parcial"  data-filtro="Parcial">Parciales <span class="filtro-count">__T_PARCIALES__</span></button>
      <button class="filtro-btn filtro-sin"      data-filtro="Sin documentar">Sin doc <span class="filtro-count">__T_SIN_DOC__</span></button>
    </div>
    <ul id="lista-tablas"></ul>
  </aside>
  <div class="splitter splitter-left" id="splitter-left" title="Arrastrar para redimensionar"></div>
  <section class="panel-detalle" id="panel-detalle">
    <h2>Selecciona una tabla</h2>
    <div class="resumen">Haz click en una tabla del panel izquierdo para ver sus columnas.</div>
  </section>
  <div class="splitter splitter-right" id="splitter-right" title="Arrastrar para redimensionar"></div>
  <aside class="panel-columna" id="panel-columna">
    <h3>Detalle de columna</h3>
    <div class="detalle-vacio">Selecciona una columna para ver su detalle</div>
  </aside>
</main>
<script>
const DATA = __DATA_JSON__;
const DESCARTAR = new Set(__DESCARTAR_JSON__.map(s => s.toLowerCase()));

const lista = document.getElementById('lista-tablas');
const buscador = document.getElementById('buscador');
const panelDetalle = document.getElementById('panel-detalle');
const panelColumna = document.getElementById('panel-columna');

const auditByTable = Object.fromEntries(DATA.auditoria.map(a => [a.tabla, a]));
const ORDEN_ESTADO = { 'Completa': 0, 'Parcial': 1, 'Sin documentar': 2 };
const tablasOrdenadas = Object.keys(DATA.diccionario)
  .filter(t => !DESCARTAR.has(t.toLowerCase()))
  .sort((a, b) => {
    const ea = (auditByTable[a] || {}).estado || 'Sin documentar';
    const eb = (auditByTable[b] || {}).estado || 'Sin documentar';
    const da = ORDEN_ESTADO[ea] ?? 2;
    const db = ORDEN_ESTADO[eb] ?? 2;
    if (da !== db) return da - db;
    return a.localeCompare(b);
  });
let tablaActiva = null;
let filtroEstado = 'todas';

function badgeClase(estado) {
  if (estado === 'Completa') return 'badge-completa';
  if (estado === 'Parcial')  return 'badge-parcial';
  return 'badge-sin';
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

function renderLista(filtro) {
  const f = (filtro || '').toLowerCase().trim();
  lista.innerHTML = '';
  let visibles = 0;
  for (const t of tablasOrdenadas) {
    if (f && !t.toLowerCase().includes(f)) continue;
    const aud = auditByTable[t] || { cobertura_pct: 0, estado: 'Sin documentar' };
    if (filtroEstado !== 'todas' && aud.estado !== filtroEstado) continue;
    const li = document.createElement('li');
    li.className = 'tabla-item' + (t === tablaActiva ? ' activa' : '');
    li.dataset.tabla = t;
    li.innerHTML =
      '<span class="tabla-nombre">' + esc(t) + '</span>' +
      '<span class="tabla-badge ' + badgeClase(aud.estado) + '">' + aud.cobertura_pct + '%</span>';
    li.addEventListener('click', () => seleccionarTabla(t));
    lista.appendChild(li);
    visibles++;
  }
  // Actualizar el contador "todas" para reflejar lo visible si hay filtros activos
  const ctTodas = document.getElementById('ct-todas');
  if (ctTodas) {
    const hayFiltro = f || filtroEstado !== 'todas';
    ctTodas.textContent = hayFiltro
      ? visibles + '/' + tablasOrdenadas.length
      : tablasOrdenadas.length;
  }
}

function seleccionarTabla(tabla) {
  tablaActiva = tabla;
  document.querySelectorAll('.tabla-item').forEach(el =>
    el.classList.toggle('activa', el.dataset.tabla === tabla)
  );

  const columnas = DATA.diccionario[tabla] || [];
  const aud = auditByTable[tabla] || {};

  const padres = [...new Set(
    columnas.filter(c => c.fk === 'FK' && c.relacionada).map(c => c.relacionada)
  )].sort();
  const hijos = [];
  for (const [t, cols] of Object.entries(DATA.diccionario)) {
    if (t === tabla) continue;
    if (cols.some(c => c.relacionada === tabla)) hijos.push(t);
  }
  hijos.sort();

  // Detalles plegables: abierto por defecto si <= 6, plegado si más.
  const padresAbierto = padres.length > 0 && padres.length <= 6;
  const hijosAbierto  = hijos.length  > 0 && hijos.length  <= 6;

  const relacionesHtml =
    '<div class="relaciones">' +
      '<details' + (padresAbierto ? ' open' : '') + '>' +
        '<summary>Referencia a (padres) <span class="count">[' + padres.length + ']</span></summary>' +
        (padres.length
          ? '<ul class="lista-rel">' + padres.map(p => '<li data-tabla="' + esc(p) + '">' + esc(p) + '</li>').join('') + '</ul>'
          : '<div class="vacio">Ninguna referencia detectada</div>') +
      '</details>' +
      '<details' + (hijosAbierto ? ' open' : '') + '>' +
        '<summary>Referenciada por (hijos) <span class="count">[' + hijos.length + ']</span></summary>' +
        (hijos.length
          ? '<ul class="lista-rel">' + hijos.map(h => '<li data-tabla="' + esc(h) + '">' + esc(h) + '</li>').join('') + '</ul>'
          : '<div class="vacio">Ninguna referencia detectada</div>') +
      '</details>' +
    '</div>';

  let filasHtml = '';
  columnas.forEach((c, i) => {
    let llave = '';
    if (c.pk) llave += '<span class="col-llave llave-pk">PK</span>';
    if (c.fk) llave += '<span class="col-llave llave-fk">FK</span>';
    const descCls = c.descripcion ? 'col-desc' : 'col-desc vacia';
    const descTxt = c.descripcion || '(sin descripción)';
    const search = (c.columna + ' ' + c.tipo + ' ' + (c.descripcion || '') + ' ' + (c.relacionada || '')).toLowerCase();
    filasHtml +=
      '<tr data-idx="' + i + '" data-search="' + esc(search) + '">' +
        '<td class="col-nombre">' + esc(c.columna) + '</td>' +
        '<td class="col-tipo">' + esc(c.tipo) + '</td>' +
        '<td>' + esc(c.tamano) + '</td>' +
        '<td>' + llave + '</td>' +
        '<td class="col-rel">' + esc(c.relacionada) + '</td>' +
        '<td class="' + descCls + '">' + esc(descTxt) + '</td>' +
      '</tr>';
  });

  panelDetalle.innerHTML =
    '<h2>' + esc(tabla) + '</h2>' +
    '<div class="resumen">' +
      columnas.length + ' columnas · ' +
      (aud.documentadas || 0) + ' documentadas · ' +
      'cobertura ' + (aud.cobertura_pct || 0) + '% · ' +
      'estado ' + esc(aud.estado || '—') +
    '</div>' +
    relacionesHtml +
    '<input type="text" id="buscador-columnas" class="buscador-columnas" placeholder="Filtrar columnas por nombre, tipo, relacionada o descripción...">' +
    '<div id="contador-columnas" class="contador-columnas">' + columnas.length + ' columnas</div>' +
    '<table class="columnas"><thead><tr>' +
      '<th>Columna</th><th>Tipo</th><th>Tam.</th><th>Llave</th><th>Relacionada</th><th>Descripción</th>' +
    '</tr></thead><tbody>' + filasHtml + '</tbody></table>';

  const buscadorCols = panelDetalle.querySelector('#buscador-columnas');
  const contadorCols = panelDetalle.querySelector('#contador-columnas');
  buscadorCols.addEventListener('input', e => {
    const f = e.target.value.toLowerCase().trim();
    let visibles = 0;
    panelDetalle.querySelectorAll('tbody tr').forEach(tr => {
      const match = !f || tr.dataset.search.includes(f);
      tr.classList.toggle('col-oculta', !match);
      if (match) visibles++;
    });
    contadorCols.textContent = f
      ? `${visibles} de ${columnas.length} columnas (filtro: "${f}")`
      : `${columnas.length} columnas`;
  });

  panelDetalle.querySelectorAll('.relaciones li').forEach(li => {
    li.addEventListener('click', () => {
      const t = li.dataset.tabla;
      if (DATA.diccionario[t]) seleccionarTabla(t);
    });
  });

  panelDetalle.querySelectorAll('tbody tr').forEach(tr => {
    tr.addEventListener('click', () => {
      panelDetalle.querySelectorAll('tbody tr').forEach(r => r.classList.remove('activa'));
      tr.classList.add('activa');
      const idx = parseInt(tr.dataset.idx, 10);
      renderColumna(tabla, columnas[idx]);
    });
  });

  panelColumna.innerHTML =
    '<h3>Detalle de columna</h3>' +
    '<div class="detalle-vacio">Selecciona una columna para ver su detalle</div>';
}

function renderColumna(tabla, col) {
  let llave = '—';
  if (col.pk && col.fk) llave = 'PK, FK';
  else if (col.pk)      llave = 'PK';
  else if (col.fk)      llave = 'FK';

  const filas = [
    ['Tabla',        tabla,                                 true ],
    ['Columna',      col.columna,                           true ],
    ['Tipo',         col.tipo,                              true ],
    ['Tamaño',       col.tamano || '—',                     false],
    ['Llave',        llave,                                 false],
    ['Relacionada',  col.relacionada || '—',                true ],
    ['Descripción',  col.descripcion || '(sin descripción)',false],
  ];
  panelColumna.innerHTML =
    '<h3>Detalle de columna</h3>' +
    filas.map(([k, v, mono]) =>
      '<div class="detalle-fila">' +
        '<label>' + k + '</label>' +
        '<div class="valor' + (mono ? ' mono' : '') + '">' + esc(v) + '</div>' +
      '</div>'
    ).join('');
}

buscador.addEventListener('input', e => renderLista(e.target.value));

// Filtros por estado
document.querySelectorAll('.filtros-tablas .filtro-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    filtroEstado = btn.dataset.filtro;
    document.querySelectorAll('.filtros-tablas .filtro-btn').forEach(b =>
      b.classList.toggle('activo', b === btn)
    );
    renderLista(buscador.value);
  });
});

// ============ Layout: toggles + splitters + persistencia ============

const mainEl = document.getElementById('main');
const splitterLeft  = document.getElementById('splitter-left');
const splitterRight = document.getElementById('splitter-right');
const btnTablas  = document.getElementById('toggle-tablas');
const btnColumna = document.getElementById('toggle-columna');
const btnReset   = document.getElementById('reset-layout');

const LS_KEYS = {
  tablasW:  'ersmDicc.tablas-w',
  columnaW: 'ersmDicc.columna-w',
  tablasOculto:  'ersmDicc.tablas-oculto',
  columnaOculto: 'ersmDicc.columna-oculto',
};
const DEFAULTS = { tablasW: 280, columnaW: 320 };

function aplicarLayout() {
  const savedTW  = parseInt(localStorage.getItem(LS_KEYS.tablasW))  || DEFAULTS.tablasW;
  const savedCW  = parseInt(localStorage.getItem(LS_KEYS.columnaW)) || DEFAULTS.columnaW;
  const ocultoT  = localStorage.getItem(LS_KEYS.tablasOculto)  === '1';
  const ocultoC  = localStorage.getItem(LS_KEYS.columnaOculto) === '1';
  mainEl.style.setProperty('--tablas-w',  savedTW + 'px');
  mainEl.style.setProperty('--columna-w', savedCW + 'px');
  mainEl.classList.toggle('tablas-oculto',  ocultoT && !ocultoC);
  mainEl.classList.toggle('columna-oculto', ocultoC && !ocultoT);
  mainEl.classList.toggle('ambos-ocultos',  ocultoT && ocultoC);
  btnTablas.classList.toggle('activo',  !ocultoT);
  btnColumna.classList.toggle('activo', !ocultoC);
  btnTablas.textContent  = ocultoT ? '› Mostrar tablas'   : '‹ Ocultar tablas';
  btnColumna.textContent = ocultoC ? 'Mostrar detalle ‹' : 'Ocultar detalle ›';
}

btnTablas.addEventListener('click', () => {
  const oculto = localStorage.getItem(LS_KEYS.tablasOculto) === '1';
  localStorage.setItem(LS_KEYS.tablasOculto, oculto ? '0' : '1');
  aplicarLayout();
});
btnColumna.addEventListener('click', () => {
  const oculto = localStorage.getItem(LS_KEYS.columnaOculto) === '1';
  localStorage.setItem(LS_KEYS.columnaOculto, oculto ? '0' : '1');
  aplicarLayout();
});
btnReset.addEventListener('click', () => {
  localStorage.removeItem(LS_KEYS.tablasW);
  localStorage.removeItem(LS_KEYS.columnaW);
  localStorage.removeItem(LS_KEYS.tablasOculto);
  localStorage.removeItem(LS_KEYS.columnaOculto);
  aplicarLayout();
});

function setupSplitter(handle, lado) {
  let arrastrando = false;
  let startX = 0;
  let startW = 0;
  const cssVar = lado === 'izq' ? '--tablas-w' : '--columna-w';
  const lsKey  = lado === 'izq' ? LS_KEYS.tablasW : LS_KEYS.columnaW;
  const ocultoKey = lado === 'izq' ? LS_KEYS.tablasOculto : LS_KEYS.columnaOculto;

  handle.addEventListener('mousedown', e => {
    if (localStorage.getItem(ocultoKey) === '1') return; // si está oculto, no arrastrar
    arrastrando = true;
    startX = e.clientX;
    const cur = getComputedStyle(mainEl).getPropertyValue(cssVar).trim();
    startW = parseInt(cur) || (lado === 'izq' ? DEFAULTS.tablasW : DEFAULTS.columnaW);
    handle.classList.add('activo');
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
  });

  document.addEventListener('mousemove', e => {
    if (!arrastrando) return;
    const delta = e.clientX - startX;
    let newW = lado === 'izq' ? startW + delta : startW - delta;
    newW = Math.max(120, Math.min(700, newW)); // límites razonables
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

setupSplitter(splitterLeft,  'izq');
setupSplitter(splitterRight, 'der');
aplicarLayout();

// ============ Buscador unificado (servidor: /buscar) ============

const inputUnificado = document.getElementById('buscador-unificado');
const radiosModo     = document.querySelectorAll('input[name="modo-busqueda"]');
const estadoBusq     = document.getElementById('busq-estado');
let busquedaTimer    = null;
let busquedaSeq      = 0;   // para descartar respuestas tardias fuera de orden

function modoActual() {
  const r = document.querySelector('input[name="modo-busqueda"]:checked');
  return r ? r.value : 'natural';
}

function setEstadoBusq(texto, clase) {
  estadoBusq.textContent = texto || '';
  estadoBusq.className = 'busq-estado' + (clase ? ' ' + clase : '');
}

function restaurarDetallePorDefecto() {
  if (tablaActiva && DATA.diccionario[tablaActiva]) {
    seleccionarTabla(tablaActiva);
  } else {
    panelDetalle.innerHTML =
      '<h2>Selecciona una tabla</h2>' +
      '<div class="resumen">Haz click en una tabla del panel izquierdo, o usa el buscador unificado.</div>';
  }
}

async function buscarServidor(query) {
  const modo = modoActual();
  const seq  = ++busquedaSeq;
  setEstadoBusq('Buscando...', '');
  try {
    const url = '/buscar?modo=' + encodeURIComponent(modo) +
                '&q='   + encodeURIComponent(query);
    const r = await fetch(url);
    if (seq !== busquedaSeq) return;          // llego una respuesta mas nueva
    if (!r.ok) {
      const detalle = await r.text();
      throw new Error('HTTP ' + r.status + ': ' + detalle);
    }
    const data = await r.json();
    if (seq !== busquedaSeq) return;
    renderResultadosBusqueda(data);
  } catch (e) {
    if (seq !== busquedaSeq) return;
    setEstadoBusq('Error: ' + e.message + ' (¿esta corriendo servidor_buscador.py?)', 'error');
  }
}

function renderResultadosBusqueda(data) {
  const res = data.resultados || [];

  if (data.indice_vacio) {
    setEstadoBusq('Indice vacio en Postgres.', 'error');
    panelDetalle.innerHTML =
      '<div class="resultados-busqueda">' +
        '<h2>Sin resultados</h2>' +
        '<div class="oos">El indice de embeddings esta vacio. Ejecuta <code>generar_embeddings_columnas.py</code>.</div>' +
      '</div>';
    return;
  }

  if (data.out_of_scope) {
    setEstadoBusq('Sin resultados.', '');
    panelDetalle.innerHTML =
      '<div class="resultados-busqueda">' +
        '<h2>Sin resultados</h2>' +
        '<div class="oos">' +
          'No se encontró ninguna columna que coincida con tu búsqueda.<br>' +
          'Prueba con otras palabras o cambia a <b>"Por tabla/campo"</b>.' +
        '</div>' +
      '</div>';
    return;
  }

  if (res.length === 0) {
    setEstadoBusq('0 resultados.', '');
    panelDetalle.innerHTML =
      '<div class="resultados-busqueda">' +
        '<h2>Sin resultados</h2>' +
        '<div class="meta">Ningun campo coincide con esos terminos.</div>' +
      '</div>';
    return;
  }

  const totalTxt = data.modo === 'campo'
    ? (data.total + (data.truncado ? ' (mostrando ' + data.max_resultados + ')' : '') + ' coincidencia(s)')
    : (res.length + ' resultado(s)');
  setEstadoBusq(totalTxt, 'ok');

  let html =
    '<div class="resultados-busqueda">' +
      '<h2>Resultados (' + esc(data.modo) + ')</h2>' +
      '<div class="meta">' + esc(totalTxt) + '. Click en una fila para abrir la tabla.</div>' +
      '<table><thead><tr>' +
        '<th>Tabla</th><th>Columna</th><th>Tipo</th><th>Descripcion</th>' +
      '</tr></thead><tbody>';

  for (const r of res) {
    html +=
      '<tr data-tabla="' + esc(r.tabla) + '" data-columna="' + esc(r.columna) + '">' +
        '<td class="col-nombre">' + esc(r.tabla)   + '</td>' +
        '<td class="col-nombre">' + esc(r.columna) + '</td>' +
        '<td class="col-tipo">'   + esc(r.tipo)    + '</td>' +
        '<td class="col-desc">'   + esc(r.descripcion || '') + '</td>' +
      '</tr>';
  }
  html += '</tbody></table></div>';
  panelDetalle.innerHTML = html;

  panelDetalle.querySelectorAll('.resultados-busqueda tbody tr').forEach(tr => {
    tr.addEventListener('click', () => {
      const t   = tr.dataset.tabla;
      const col = tr.dataset.columna;
      if (!DATA.diccionario[t]) return;
      seleccionarTabla(t);
      const cols = DATA.diccionario[t];
      const idx  = cols.findIndex(c => c.columna === col);
      if (idx < 0) return;
      const filaCol = panelDetalle.querySelector('table.columnas tbody tr[data-idx="' + idx + '"]');
      if (filaCol) {
        panelDetalle.querySelectorAll('table.columnas tbody tr').forEach(r => r.classList.remove('activa'));
        filaCol.classList.add('activa');
        filaCol.scrollIntoView({ block: 'center', behavior: 'smooth' });
        renderColumna(t, cols[idx]);
      }
    });
  });
}

inputUnificado.addEventListener('input', e => {
  clearTimeout(busquedaTimer);
  const q = e.target.value.trim();
  if (!q) {
    busquedaSeq++;                            // cancela respuestas en vuelo
    setEstadoBusq('', '');
    restaurarDetallePorDefecto();
    return;
  }
  busquedaTimer = setTimeout(() => buscarServidor(q), 250);
});

radiosModo.forEach(r => r.addEventListener('change', () => {
  const q = inputUnificado.value.trim();
  if (q) buscarServidor(q);
}));

renderLista();
</script>
</body>
</html>
"""


def cargar_descartar(ruta='descartar.txt'):
    if not os.path.exists(ruta):
        return set()
    with open(ruta, encoding='utf-8') as f:
        return {ln.strip().lower() for ln in f if ln.strip() and not ln.strip().startswith('#')}


def main():
    if os.path.exists(ENTRADA_JSON_PREFERIDA):
        entrada = ENTRADA_JSON_PREFERIDA
    elif os.path.exists(ENTRADA_JSON_FALLBACK):
        entrada = ENTRADA_JSON_FALLBACK
    else:
        sys.exit(
            f"ERROR: no existe {ENTRADA_JSON_PREFERIDA} ni {ENTRADA_JSON_FALLBACK}.\n"
            f"Ejecuta primero `python exportar_diccionario_completo.py` "
            f"(para el JSON completo)\n"
            f"o `python generar_json_desde_csv.py` (para el parcial desde CSV)."
        )

    print(f"Leyendo {entrada}...")
    with open(entrada, encoding='utf-8') as f:
        data = json.load(f)

    meta = data.get('metadata', {})

    descartar = cargar_descartar()

    # Podar el universo en origen: las descartadas desaparecen de TODO
    # (lista, contadores, buscador semántico y modo por campo comen del mismo data filtrado)
    data['diccionario'] = {
        t: v for t, v in data.get('diccionario', {}).items()
        if t.lower() not in descartar
    }
    data['auditoria'] = [
        a for a in data.get('auditoria', [])
        if a.get('tabla', '').lower() not in descartar
    ]

    # Contar tablas por estado a partir de la auditoria, excluyendo descartadas
    # para que el header cuadre con la lista visible del panel izquierdo.
    estados = {'Completa': 0, 'Parcial': 0, 'Sin documentar': 0}
    total_tablas_visibles = 0
    total_cols_visibles = 0
    total_docs_visibles = 0
    for a in data.get('auditoria', []):
        if a.get('tabla', '').lower() in descartar:
            continue
        e = a.get('estado', '')
        if e in estados:
            estados[e] += 1
        total_tablas_visibles += 1
        total_cols_visibles += a.get('total_cols', 0)
        total_docs_visibles += a.get('documentadas', 0)

    cobertura_visible = (
        round(100 * total_docs_visibles / total_cols_visibles, 1)
        if total_cols_visibles else 0
    )

    fuente = meta.get('fuente_descripciones') or os.path.basename(entrada)

    data_json = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    descartar_json = json.dumps(sorted(descartar), ensure_ascii=False)

    html = (HTML_TEMPLATE
            .replace('__BASE_DATOS__',    str(meta.get('base_datos', '?')))
            .replace('__GENERADO__',      str(meta.get('generado', '?')))
            .replace('__FUENTE__',        str(fuente))
            .replace('__TOTAL_TABLAS__',  str(total_tablas_visibles))
            .replace('__T_COMPLETAS__',   str(estados['Completa']))
            .replace('__T_PARCIALES__',   str(estados['Parcial']))
            .replace('__T_SIN_DOC__',     str(estados['Sin documentar']))
            .replace('__T_CON_DATOS__',   str(estados['Completa'] + estados['Parcial']))
            .replace('__TOTAL_COLS__',    str(total_cols_visibles))
            .replace('__TOTAL_DOCS__',    str(total_docs_visibles))
            .replace('__COBERTURA_PCT__', str(cobertura_visible))
            .replace('__DESCARTAR_JSON__', descartar_json)
            .replace('__DATA_JSON__',     data_json))

    with open(SALIDA_HTML, 'w', encoding='utf-8') as f:
        f.write(html)

    print(f"\nHTML generado: {SALIDA_HTML}")
    print("Abre con doble click — no necesita servidor.")


if __name__ == '__main__':
    main()