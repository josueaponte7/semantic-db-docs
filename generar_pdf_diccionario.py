"""
Genera el PDF de referencia del diccionario de datos de ERSM.

Lee `ersm_diccionario_completo.json`, descarta las tablas listadas en
`descartar.txt` (case-insensitive) y produce un PDF navegable con portada,
índice alfabético con número de página, y una sección por tabla (columnas +
relaciones FK salientes/entrantes).

No toca la base de datos ni el JSON: solo lee y escribe el PDF.

Salida: ersm_diccionario_referencia.pdf
        ersm_diccionario_referencia_prueba.pdf  (si LIMITE_TABLAS > 0)
"""

import json
import time
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Frame, HRFlowable, LongTable,
    NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import IndexingFlowable
from reportlab.platypus.tableofcontents import TableOfContents

from pdf_render import AZUL_MEDIO, AZUL_OSCURO, GRIS_BORDE, GRIS_FILA, estilos as estilos_base


# --- Configuración editable -------------------------------------------------

LIMITE_TABLAS = 0        # 0 = todas las tablas de negocio. >0 = prueba de formato.
SALTO_POR_TABLA = False  # True = cada tabla empieza en página nueva.

JSON_ENTRADA = Path('ersm_diccionario_completo.json')
DESCARTAR    = Path('descartar.txt')
PDF_SALIDA   = Path('ersm_diccionario_referencia.pdf')
PDF_PRUEBA   = Path('ersm_diccionario_referencia_prueba.pdf')

SIN_DOC = '— sin documentar —'

# El PDF no usa siglas de base de datos: PK y FK se nombran por lo que hacen.
TXT_DEDUCIDA = (
    'deducida: el sistema la supone por el nombre del campo, '
    'no está confirmada en la base de datos'
)

# Caracteres presentes en el JSON que Helvetica/WinAnsi no representa.
EQUIVALENCIAS = {
    '‑': '-',   # non-breaking hyphen
    ' ': ' ',   # narrow no-break space
    '⁠': '',    # word joiner
    '﻿': '',    # BOM suelto
}

GRIS_TEXTO = colors.HexColor('#64748b')
GRIS_SUAVE = colors.HexColor('#94a3b8')

# Geometría de página (A4). El chrome se dibuja fuera de los frames.
MARGEN_X   = 1.5 * cm
FRAME_Y    = 1.8 * cm
FRAME_ALTO = 26.2 * cm
FRAME_ANCHO = A4[0] - 2 * MARGEN_X
GUTTER     = 0.6 * cm
COL_ANCHO  = (FRAME_ANCHO - GUTTER) / 2

# Anchos de la tabla de campos (suman FRAME_ANCHO = 18 cm). La tercera columna
# necesita sitio para «Enlace a otra tabla», que ya no cabe en una sigla.
ANCHOS_COLS = [4.0 * cm, 2.4 * cm, 2.9 * cm, 8.7 * cm]


# --- Utilidades -------------------------------------------------------------

def _txt(valor):
    """Normaliza a texto seguro para Paragraph (WinAnsi + escape XML)."""
    s = '' if valor is None else str(valor)
    for malo, bueno in EQUIVALENCIAS.items():
        s = s.replace(malo, bueno)
    return escape(s)


def _tipo_completo(col):
    """Fusiona tipo y tamaño: varchar + '255 b' -> 'varchar(255)'."""
    tipo = (col.get('tipo') or '').strip()
    tam = (col.get('tamano') or '').strip()
    if not tam or tam == '-':
        return tipo
    return f'{tipo}({tam.replace(" b", "")})'


def _nombre_bd(meta):
    """Nombre de BD para mostrar: SE4458_DEV -> SE4458.

    El sufijo de entorno no aporta nada al documento: el esquema y las
    descripciones son los mismos en DEV y en producción.
    """
    return (meta.get('base_datos') or 'SE4458').removesuffix('_DEV')


def _plural(n, singular, plural):
    return f'{n} {singular if n == 1 else plural}'


def _tipo_de_campo(col):
    """Rol del campo en lenguaje llano. El PDF no usa las siglas PK/FK."""
    es_id = col.get('pk') == 'PK'
    es_enlace = col.get('fk') == 'FK'
    if es_id and es_enlace:
        return 'Identificador y enlace a otra tabla'
    if es_id:
        return 'Identificador'
    if es_enlace:
        return 'Enlace a otra tabla'
    return ''


# --- Carga y filtrado -------------------------------------------------------

def cargar_json(ruta):
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


def cargar_descartadas(ruta):
    if not ruta.exists():
        return set()
    with open(ruta, encoding='utf-8') as f:
        return {
            linea.strip().lower()
            for linea in f
            if linea.strip() and not linea.startswith('#')
        }


def filtrar_negocio(diccionario, descartadas):
    """Todas las tablas del JSON menos las de descartar.txt (case-insensitive)."""
    return {
        nombre: cols
        for nombre, cols in sorted(diccionario.items(), key=lambda kv: kv[0].lower())
        if nombre.lower() not in descartadas
    }


def construir_relaciones(negocio):
    """FKs salientes y entrantes por tabla, dentro del universo filtrado.

    Salientes: todas las declaradas en el JSON, incluso si apuntan a una tabla
    descartada (se marcan como fuera del documento).
    Entrantes: solo las que nacen en tablas del universo filtrado.
    """
    real = {nombre.lower(): nombre for nombre in negocio}
    salientes = {nombre: [] for nombre in negocio}
    entrantes = {nombre: [] for nombre in negocio}
    fuera = 0

    for tabla, cols in negocio.items():
        for col in cols:
            if col.get('fk') != 'FK':
                continue
            destino = (col.get('relacionada') or '').strip()
            destino_real = real.get(destino.lower())
            inferida = bool(col.get('fk_inferida'))
            salientes[tabla].append({
                'columna': col.get('columna', ''),
                'destino': destino_real or destino,
                'inferida': inferida,
                'en_documento': destino_real is not None,
            })
            if destino_real is None:
                fuera += 1
            else:
                entrantes[destino_real].append({
                    'origen': tabla,
                    'columna': col.get('columna', ''),
                    'inferida': inferida,
                })

    for lista in entrantes.values():
        lista.sort(key=lambda r: (r['origen'].lower(), r['columna'].lower()))
    return salientes, entrantes, fuera


def resumen(negocio):
    total_cols = sum(len(c) for c in negocio.values())
    docs = sum(
        1 for cols in negocio.values()
        for col in cols if (col.get('descripcion') or '').strip()
    )
    return {
        'tablas': len(negocio),
        'cols': total_cols,
        'docs': docs,
        'sin_doc': total_cols - docs,
        'cobertura': round(100.0 * docs / total_cols, 2) if total_cols else 0.0,
    }


# --- Estilos ----------------------------------------------------------------

def estilos():
    st = estilos_base()
    st['portada_titulo'] = ParagraphStyle(
        'pt', fontSize=26, fontName='Helvetica-Bold', textColor=AZUL_OSCURO,
        leading=30, spaceAfter=6,
    )
    st['portada_sub'] = ParagraphStyle(
        'ps', fontSize=13, fontName='Helvetica', textColor=colors.HexColor('#475569'),
        leading=17, spaceAfter=3,
    )
    st['toc'] = ParagraphStyle(
        'toc', fontSize=7.5, fontName='Helvetica', leading=10.6,
        textColor=colors.HexColor('#1e293b'),
    )
    st['tabla_h'] = ParagraphStyle(
        'th', fontSize=14, fontName='Helvetica-Bold', textColor=AZUL_OSCURO,
        leading=17, spaceAfter=2,
    )
    st['nodoc'] = ParagraphStyle(
        'nd', fontSize=8, fontName='Helvetica-Oblique', textColor=GRIS_SUAVE,
        leading=11,
    )
    st['rol'] = ParagraphStyle(
        'rol', fontSize=7.5, fontName='Helvetica', leading=9.5, alignment=1,
        textColor=colors.HexColor('#334155'),
    )
    st['rel_h'] = ParagraphStyle(
        'rh', fontSize=9, fontName='Helvetica-Bold', textColor=AZUL_MEDIO,
        leading=12, spaceBefore=6, spaceAfter=2,
    )
    st['rel'] = ParagraphStyle(
        'rel', fontSize=8, fontName='Helvetica', textColor=colors.HexColor('#1e293b'),
        leading=11, leftIndent=8,
    )
    st['nota'] = ParagraphStyle(
        'nota', fontSize=7.5, fontName='Helvetica-Oblique', textColor=GRIS_TEXTO,
        leading=10,
    )
    st['recuadro_h'] = ParagraphStyle(
        'rch', fontSize=10.5, fontName='Helvetica-Bold', textColor=AZUL_OSCURO,
        leading=13, spaceAfter=5,
    )
    st['recuadro'] = ParagraphStyle(
        'rc', fontSize=8, fontName='Helvetica', textColor=colors.HexColor('#334155'),
        leading=11.5, spaceAfter=3, leftIndent=8, bulletIndent=0,
    )
    return st


ESTILO_TABLA_COLS = TableStyle([
    ('BACKGROUND',     (0, 0), (-1, 0),  AZUL_MEDIO),
    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, GRIS_FILA]),
    ('GRID',           (0, 0), (-1, -1), 0.35, GRIS_BORDE),
    ('LINEBELOW',      (0, 0), (-1, 0),  1.2,  AZUL_OSCURO),
    ('BOX',            (0, 0), (-1, -1), 0.8,  AZUL_MEDIO),
    ('FONT',           (1, 1), (1, -1), 'Helvetica', 8),
    ('TEXTCOLOR',      (1, 1), (1, -1),  colors.HexColor('#1e293b')),
    ('TOPPADDING',     (0, 0), (-1, -1), 4),
    ('BOTTOMPADDING',  (0, 0), (-1, -1), 4),
    ('LEFTPADDING',    (0, 0), (-1, -1), 6),
    ('RIGHTPADDING',   (0, 0), (-1, -1), 6),
    ('LEFTPADDING',    (2, 0), (2, -1), 3),
    ('RIGHTPADDING',   (2, 0), (2, -1), 3),
    ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
])


# --- Documento --------------------------------------------------------------

class _TotalPaginas(IndexingFlowable):
    """Fuerza una pasada extra de multiBuild hasta que el total converge."""

    def __init__(self):
        IndexingFlowable.__init__(self)
        self.total = 0
        self.observado = 0

    def isIndexing(self):
        return 1

    def isSatisfied(self):
        return self.total == self.observado

    def afterBuild(self):
        self.total = self.observado

    def wrap(self, *args):
        return (0, 0)

    def draw(self):
        pass


class DocDiccionario(BaseDocTemplate):
    """Doc con índice resuelto por multiBuild, marcadores PDF y chrome propio."""

    def __init__(self, ruta, titulo_corto):
        BaseDocTemplate.__init__(
            self, str(ruta), pagesize=A4,
            leftMargin=MARGEN_X, rightMargin=MARGEN_X,
            topMargin=2.2 * cm, bottomMargin=FRAME_Y,
            title=titulo_corto, author='ERSM Grupo',
        )
        self.titulo_corto = titulo_corto
        self.total_pag = _TotalPaginas()
        self._rotulo = ''
        completo = Frame(MARGEN_X, FRAME_Y, FRAME_ANCHO, FRAME_ALTO, id='full')
        izq = Frame(MARGEN_X, FRAME_Y, COL_ANCHO, FRAME_ALTO, id='izq')
        der = Frame(MARGEN_X + COL_ANCHO + GUTTER, FRAME_Y, COL_ANCHO, FRAME_ALTO, id='der')
        self.addPageTemplates([
            PageTemplate('portada', [completo]),
            PageTemplate('indice', [izq, der]),
            PageTemplate('cuerpo', [completo]),
        ])

    def beforeDocument(self):
        # multiBuild reutiliza el doc entre pasadas: sin reset, el rótulo y el
        # contador de páginas arrastran el estado de la pasada anterior.
        self._rotulo = 'Índice de tablas'
        self.total_pag.observado = 0

    def afterFlowable(self, flowable):
        nombre = getattr(flowable, '_tabla_ersm', None)
        if not nombre:
            return
        clave = getattr(flowable, '_clave_ersm')
        self._rotulo = nombre
        self.canv.bookmarkPage(clave)
        self.canv.addOutlineEntry(nombre, clave, level=0)
        self.notify('TOCEntry', (0, nombre, self.page, clave))

    def afterPage(self):
        self.total_pag.observado = max(self.total_pag.observado, self.page)
        if self.page == 1:
            return
        c = self.canv
        c.saveState()
        c.setFont('Helvetica', 7)
        c.setFillColor(GRIS_TEXTO)
        c.setStrokeColor(GRIS_BORDE)
        c.setLineWidth(0.5)

        y = A4[1] - 1.35 * cm
        c.drawString(MARGEN_X, y, self.titulo_corto)
        if self._rotulo:
            c.drawRightString(A4[0] - MARGEN_X, y, self._rotulo)
        c.line(MARGEN_X, y - 0.16 * cm, A4[0] - MARGEN_X, y - 0.16 * cm)

        c.line(MARGEN_X, 1.5 * cm, A4[0] - MARGEN_X, 1.5 * cm)
        c.drawString(MARGEN_X, 1.15 * cm, 'ERSM Grupo · diccionario de datos')
        total = self.total_pag.total
        pie = f'Página {self.page} de {total}' if total else f'Página {self.page}'
        c.drawRightString(A4[0] - MARGEN_X, 1.15 * cm, pie)
        c.restoreState()


# --- Secciones --------------------------------------------------------------

def bloque_como_leer(st, res, meta, limite):
    """Recuadro de la portada: cómo interpretar cada etiqueta del documento."""
    universo = meta.get('total_tablas')
    universo = f'{universo:,}'.replace(',', '.') if isinstance(universo, int) else '?'
    puntos = [
        (
            f"<b>Qué incluye.</b> Las {res['tablas']} tablas de negocio, es decir "
            f"las {universo} del inventario menos las listadas en descartar.txt. "
            f"Lo excluido son copias de seguridad, temporales, pruebas y cargas "
            f"puntuales."
        ),
        (
            "<b>Cómo buscar una tabla.</b> Por el índice alfabético de las páginas "
            "siguientes, que da el número de página, o por el panel de marcadores "
            "del lector de PDF, con una entrada por tabla."
        ),
        (
            f"<b>«{SIN_DOC}».</b> El campo existe en la base de datos pero nadie "
            f"ha registrado todavía qué guarda. No se rellena con suposiciones: si "
            f"no lo sabemos, lo dice."
        ),
        (
            "<b>«Tipo de campo».</b> <b>Identificador</b>: el campo que "
            "distingue cada registro de forma única. <b>Enlace a otra tabla</b>: un "
            "campo que apunta a datos guardados en otra tabla. En blanco: un campo "
            "de datos normal."
        ),
        (
            "<b>Enlaces salientes y entrantes.</b> Salientes: esta tabla apunta a "
            "otras. Entrantes: otras tablas apuntan a esta. Sirven para saber qué "
            "se rompe si se toca un registro."
        ),
        (
            "<b>«(deducida…)».</b> El enlace no está confirmado en la base de datos: "
            "el sistema lo supone por el nombre del campo. Es una pista fiable, no un "
            "hecho, así que conviene comprobarlo antes de apoyarse en él."
        ),
        (
            "<b>«(tabla fuera de este documento)».</b> El destino del enlace existe "
            "en la base de datos, pero es una de las tablas excluidas, así que no "
            "tiene ficha aquí."
        ),
    ]
    if limite:
        puntos.append(
            f"<b>ATENCIÓN:</b> documento de PRUEBA limitado a las primeras {limite} "
            f"tablas (LIMITE_TABLAS={limite}); las cifras del resumen corresponden "
            f"solo a esas tablas."
        )

    contenido = [Paragraph('Cómo leer este documento', st['recuadro_h'])]
    for texto in puntos:
        contenido.append(Paragraph(texto, st['recuadro'], bulletText='·'))

    marco = Table([[contenido]], colWidths=[FRAME_ANCHO])
    marco.setStyle(TableStyle([
        ('BACKGROUND',    (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BOX',           (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ('LINEBEFORE',    (0, 0), (0, -1),  3,   AZUL_MEDIO),
        ('TOPPADDING',    (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ('LEFTPADDING',   (0, 0), (-1, -1), 12),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 12),
    ]))
    return marco


def seccion_portada(story, st, meta, res, rel_stats, limite):
    story.append(Spacer(1, 3.5 * cm))
    story.append(Paragraph(
        f"Diccionario de Datos — {_txt(_nombre_bd(meta))}",
        st['portada_titulo'],
    ))
    story.append(Paragraph('ERSM Grupo · Referencia de tablas de negocio', st['portada_sub']))
    story.append(Spacer(1, 0.3 * cm))
    story.append(HRFlowable(width='100%', thickness=2, color=AZUL_MEDIO))
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(
        f"Generado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}",
        st['sub'],
    ))
    story.append(Paragraph(
        f"Datos extraídos el {_txt(meta.get('generado', 'n/d'))} · "
        f"fuente: {_txt(meta.get('fuente_descripciones', 'n/d'))}",
        st['meta'],
    ))
    story.append(Spacer(1, 1.0 * cm))

    lineas = [
        ('Tablas de negocio incluidas', f"{res['tablas']:,}".replace(',', '.')),
        ('Campos documentados', f"{res['columnas_txt']}"),
        ('Cobertura de descripciones', f"{res['cobertura']}%"),
        ('Enlaces entre tablas', f"{rel_stats['salientes']:,}".replace(',', '.')),
        ('De ellos, deducidos sin confirmar',
         f"{rel_stats['inferidas']:,}".replace(',', '.')),
    ]
    for etiqueta, valor in lineas:
        story.append(Paragraph(
            f"<font color='#475569'>{etiqueta}:</font> <b>{valor}</b>",
            st['portada_sub'],
        ))

    story.append(Spacer(1, 1.2 * cm))
    story.append(bloque_como_leer(st, res, meta, limite))


def seccion_indice(story, st):
    story.append(NextPageTemplate('indice'))
    story.append(PageBreak())
    story.append(Paragraph('Índice de tablas', st['h2']))
    story.append(Spacer(1, 0.2 * cm))
    toc = TableOfContents()
    toc.levelStyles = [st['toc']]
    toc.dotsMinLevel = 0
    story.append(toc)


def _filas_columnas(st, columnas):
    cabecera = [
        Paragraph('<b>Campo</b>', st['cab']),
        Paragraph('<b>Tipo de dato</b>', st['cab']),
        Paragraph('<b>Tipo de campo</b>', st['cab']),
        Paragraph('<b>Descripción</b>', st['cab']),
    ]
    filas = [cabecera]
    for col in columnas:
        desc = (col.get('descripcion') or '').strip()
        celda_desc = (
            Paragraph(_txt(desc), st['cel']) if desc
            else Paragraph(SIN_DOC, st['nodoc'])
        )
        rol = _tipo_de_campo(col)
        filas.append([
            Paragraph(_txt(col.get('columna', '')), st['col']),
            _txt(_tipo_completo(col)),
            Paragraph(rol, st['rol']) if rol else '',
            celda_desc,
        ])
    return filas


def _marcas(inferida, en_documento=True):
    """Aclaraciones entre paréntesis que siguen a un enlace."""
    marcas = []
    if inferida:
        marcas.append(TXT_DEDUCIDA)
    if not en_documento:
        marcas.append('tabla fuera de este documento')
    if not marcas:
        return ''
    return f" <font color='#94a3b8'><i>({'; '.join(marcas)})</i></font>"


def _bloque_relaciones(story, st, salientes, entrantes):
    if not salientes and not entrantes:
        story.append(Paragraph('Enlaces con otras tablas', st['rel_h']))
        story.append(Paragraph(
            'Esta tabla no tiene ningún enlace registrado con otras tablas.',
            st['nota'],
        ))
        return

    if salientes:
        story.append(Paragraph(
            f'Enlaces salientes ({len(salientes)}) — esta tabla apunta a:',
            st['rel_h'],
        ))
        for fk in salientes:
            story.append(Paragraph(
                f"{_txt(fk['columna'])} &#8594; <b>{_txt(fk['destino'])}</b>"
                f"{_marcas(fk['inferida'], fk['en_documento'])}",
                st['rel'],
            ))

    if entrantes:
        story.append(Paragraph(
            f'Enlaces entrantes ({len(entrantes)}) — otras tablas apuntan a esta:',
            st['rel_h'],
        ))
        for fk in entrantes:
            story.append(Paragraph(
                f"<b>{_txt(fk['origen'])}</b>.{_txt(fk['columna'])} &#8594; "
                f"esta tabla{_marcas(fk['inferida'])}",
                st['rel'],
            ))


def seccion_tablas(story, st, negocio, salientes, entrantes):
    story.append(NextPageTemplate('cuerpo'))
    story.append(PageBreak())

    for indice, (nombre, columnas) in enumerate(negocio.items()):
        if indice:
            if SALTO_POR_TABLA:
                story.append(PageBreak())
            else:
                # Modo compacto: separador visual y salto solo si el encabezado
                # de la tabla no cabría con sus primeras filas en esta página.
                story.append(Spacer(1, 0.55 * cm))
                story.append(HRFlowable(width='100%', thickness=0.6, color=GRIS_BORDE))
                story.append(Spacer(1, 0.45 * cm))
                story.append(CondPageBreak(5 * cm))

        titulo = Paragraph(_txt(nombre), st['tabla_h'])
        titulo._tabla_ersm = nombre
        titulo._clave_ersm = f'tbl{indice}'
        story.append(titulo)

        docs = sum(1 for c in columnas if (c.get('descripcion') or '').strip())
        ids = sum(1 for c in columnas if c.get('pk') == 'PK')
        pct = round(100.0 * docs / len(columnas), 1) if columnas else 0.0
        n_sal = len(salientes.get(nombre, []))
        n_ent = len(entrantes.get(nombre, []))
        story.append(Paragraph(
            f"{_plural(len(columnas), 'campo', 'campos')} · "
            f"{_plural(docs, 'documentado', 'documentados')} · cobertura {pct}% · "
            f"{_plural(ids, 'de identificación', 'de identificación')} · "
            f"{_plural(n_sal, 'enlace a otra tabla', 'enlaces a otras tablas')} · "
            f"{_plural(n_ent, 'enlace recibido', 'enlaces recibidos')}",
            st['meta'],
        ))
        story.append(Spacer(1, 0.25 * cm))

        tabla = LongTable(
            _filas_columnas(st, columnas),
            colWidths=ANCHOS_COLS, repeatRows=1,
        )
        tabla.setStyle(ESTILO_TABLA_COLS)
        story.append(tabla)

        _bloque_relaciones(
            story, st, salientes.get(nombre, []), entrantes.get(nombre, []),
        )


# --- Orquestación -----------------------------------------------------------

def main():
    t0 = time.time()
    if not JSON_ENTRADA.exists():
        raise SystemExit(f'No encuentro {JSON_ENTRADA}. Ejecuta exportar_diccionario_completo.py primero.')

    datos = cargar_json(JSON_ENTRADA)
    meta = datos.get('metadata', {})
    descartadas = cargar_descartadas(DESCARTAR)
    negocio = filtrar_negocio(datos.get('diccionario', {}), descartadas)

    total_negocio = len(negocio)
    if LIMITE_TABLAS:
        negocio = dict(list(negocio.items())[:LIMITE_TABLAS])

    salientes, entrantes, fk_fuera = construir_relaciones(negocio)
    res = resumen(negocio)
    res['columnas_txt'] = (
        f"{res['docs']:,} de {res['cols']:,}".replace(',', '.')
    )
    rel_stats = {
        'salientes': sum(len(v) for v in salientes.values()),
        'entrantes': sum(len(v) for v in entrantes.values()),
        'inferidas': sum(
            1 for v in salientes.values() for fk in v if fk['inferida']
        ),
    }

    salida = PDF_PRUEBA if LIMITE_TABLAS else PDF_SALIDA
    titulo = f"Diccionario de Datos — {_nombre_bd(meta)}"

    doc = DocDiccionario(salida, titulo)
    st = estilos()
    story = []
    seccion_portada(story, st, meta, res, rel_stats, LIMITE_TABLAS)
    seccion_indice(story, st)
    seccion_tablas(story, st, negocio, salientes, entrantes)
    story.append(doc.total_pag)
    doc.multiBuild(story)

    seg = time.time() - t0
    print(f'PDF: {salida}')
    print(f'  tablas del JSON        : {meta.get("total_tablas", "?")}')
    print(f'  descartadas (lista)    : {len(descartadas)}')
    print(f'  tablas de negocio      : {total_negocio}')
    if LIMITE_TABLAS:
        print(f'  incluidas (PRUEBA)     : {len(negocio)}  (LIMITE_TABLAS={LIMITE_TABLAS})')
    print(f'  columnas               : {res["cols"]}  ({res["docs"]} documentadas, '
          f'{res["sin_doc"]} sin documentar, cobertura {res["cobertura"]}%)')
    print(f'  FK salientes           : {rel_stats["salientes"]}  '
          f'({rel_stats["inferidas"]} inferidas, {fk_fuera} hacia tablas fuera del documento)')
    print(f'  FK entrantes resueltas : {rel_stats["entrantes"]}')
    print(f'  páginas                : {doc.total_pag.total}')
    print(f'  tiempo                 : {seg:.1f}s')


if __name__ == '__main__':
    main()