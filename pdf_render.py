"""
Primitivas puras de renderizado para los PDFs ERSM.

Responsabilidades:
- Estilos y colores compartidos.
- Construcción de secciones reutilizables (portada, auditoría, diccionario, footer).
- Ningún acceso a base de datos ni a CLI.

Recibe datos ya consultados (filas de pyodbc) y arma una `story` de reportlab.
"""

from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle,
)


AZUL_OSCURO = colors.HexColor('#1a2f4e')
AZUL_MEDIO  = colors.HexColor('#2563a8')
GRIS_FILA   = colors.HexColor('#f1f5f9')
GRIS_BORDE  = colors.HexColor('#cbd5e1')


def estilos():
    def s(nombre, **kw):
        return ParagraphStyle(nombre, **kw)
    return {
        'titulo':      s('t1', fontSize=22, fontName='Helvetica-Bold',
                         textColor=AZUL_OSCURO, spaceAfter=4, leading=26),
        'sub':         s('t2', fontSize=11, fontName='Helvetica',
                         textColor=colors.HexColor('#475569'), spaceAfter=2),
        'meta':        s('meta', fontSize=9, fontName='Helvetica',
                         textColor=colors.HexColor('#64748b')),
        'h2':          s('h2', fontSize=15, fontName='Helvetica-Bold',
                         textColor=AZUL_OSCURO, spaceBefore=10, spaceAfter=6),
        'tabla_title': s('tt', fontSize=12, fontName='Helvetica-Bold',
                         textColor=AZUL_OSCURO, spaceBefore=12, spaceAfter=3),
        'cab':         s('cab', fontSize=9, fontName='Helvetica-Bold',
                         textColor=colors.white),
        'cel':         s('cel', fontSize=8, fontName='Helvetica',
                         textColor=colors.HexColor('#1e293b'), leading=11),
        'col':         s('col', fontSize=8, fontName='Helvetica-Bold',
                         textColor=AZUL_OSCURO),
    }


def documento(output):
    return SimpleDocTemplate(
        output, pagesize=A4,
        leftMargin=1.5*cm, rightMargin=1.5*cm,
        topMargin=2*cm,    bottomMargin=2*cm,
    )


def portada(story, st, titulo, base_datos, extras=''):
    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(titulo, st['titulo']))
    story.append(Paragraph(f"ERSM Grupo · {base_datos}", st['sub']))
    meta = f"Generado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}"
    if extras:
        meta += f"  ·  {extras}"
    story.append(Paragraph(meta, st['meta']))
    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width='100%', thickness=2, color=AZUL_MEDIO))
    story.append(Spacer(1, 0.5*cm))


def seccion_auditoria(story, st, auditoria):
    """Añade la sección de auditoría. Devuelve dict con stats globales."""
    total_tablas = len(auditoria)
    total_cols   = sum(r.total_cols for r in auditoria)
    total_docs   = sum(r.documentadas for r in auditoria)
    cobertura    = round(100.0 * total_docs / total_cols, 2) if total_cols else 0
    sin_doc      = sum(1 for r in auditoria if r.estado == 'Sin documentar')
    parcial      = sum(1 for r in auditoria if r.estado == 'Parcial')
    completa     = sum(1 for r in auditoria if r.estado == 'Completa')

    story.append(Paragraph("1. Resumen de Auditoría", st['h2']))
    resumen = [
        [Paragraph('<b>Métrica</b>', st['cab']), Paragraph('<b>Valor</b>', st['cab'])],
        [Paragraph('Total tablas analizadas',    st['cel']), Paragraph(str(total_tablas), st['cel'])],
        [Paragraph('Total columnas',             st['cel']), Paragraph(str(total_cols),   st['cel'])],
        [Paragraph('Columnas documentadas',      st['cel']), Paragraph(str(total_docs),   st['cel'])],
        [Paragraph('Columnas sin documentar',    st['cel']), Paragraph(str(total_cols - total_docs), st['cel'])],
        [Paragraph('Cobertura global',           st['cel']), Paragraph(f'{cobertura}%',   st['cel'])],
        [Paragraph('Tablas sin documentar',      st['cel']), Paragraph(str(sin_doc),      st['cel'])],
        [Paragraph('Tablas parcialmente doc.',   st['cel']), Paragraph(str(parcial),      st['cel'])],
        [Paragraph('Tablas completamente doc.',  st['cel']), Paragraph(str(completa),     st['cel'])],
    ]
    t = Table(resumen, colWidths=[10*cm, 7.5*cm])
    t.setStyle(TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0),  AZUL_MEDIO),
        ('ROWBACKGROUNDS',(0, 1), (-1, -1), [GRIS_FILA, colors.white]),
        ('GRID',          (0, 0), (-1, -1), 0.4, GRIS_BORDE),
        ('BOX',           (0, 0), (-1, -1), 1,   AZUL_MEDIO),
        ('TOPPADDING',    (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LEFTPADDING',   (0, 0), (-1, -1), 10),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.5*cm))

    story.append(Paragraph("Top 20 tablas prioritarias (más columnas sin documentar)", st['h2']))
    top20 = sorted(auditoria, key=lambda r: r.sin_doc, reverse=True)[:20]
    cabecera = [
        Paragraph('<b>Tabla</b>',        st['cab']),
        Paragraph('<b>Total cols</b>',   st['cab']),
        Paragraph('<b>Documentadas</b>', st['cab']),
        Paragraph('<b>Sin doc</b>',      st['cab']),
        Paragraph('<b>Cobertura</b>',    st['cab']),
        Paragraph('<b>Estado</b>',       st['cab']),
    ]
    filas = [cabecera]
    for r in top20:
        filas.append([
            Paragraph(r.tabla,               st['col']),
            Paragraph(str(r.total_cols),     st['cel']),
            Paragraph(str(r.documentadas),   st['cel']),
            Paragraph(str(r.sin_doc),        st['cel']),
            Paragraph(f'{r.cobertura_pct}%', st['cel']),
            Paragraph(r.estado,              st['cel']),
        ])
    t = Table(filas, colWidths=[5.5*cm, 2.0*cm, 2.5*cm, 2.0*cm, 2.2*cm, 3.3*cm])
    t.setStyle(TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0),  AZUL_MEDIO),
        ('ROWBACKGROUNDS',(0, 1), (-1, -1), [GRIS_FILA, colors.white]),
        ('GRID',          (0, 0), (-1, -1), 0.4, GRIS_BORDE),
        ('BOX',           (0, 0), (-1, -1), 1,   AZUL_MEDIO),
        ('TOPPADDING',    (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING',   (0, 0), (-1, -1), 8),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(t)

    return {
        'total_tablas': total_tablas,
        'total_cols':   total_cols,
        'total_docs':   total_docs,
        'cobertura':    cobertura,
    }


def seccion_diccionario(story, st, diccionario, solo_documentadas=False):
    anchos = [4.5*cm, 1.7*cm, 1.2*cm, 1.0*cm, 1.2*cm, 2.5*cm, 5.9*cm]

    if solo_documentadas:
        items = {k: v for k, v in diccionario.items()
                 if any(r.Descripcion for r in v)}
    else:
        items = diccionario

    if not items:
        story.append(Paragraph(
            "No hay tablas que mostrar con los filtros actuales.",
            st['meta'],
        ))
        return

    for nombre_tabla, columnas in sorted(items.items()):
        docs_tabla = sum(1 for r in columnas if r.Descripcion)
        pct = int(100 * docs_tabla / len(columnas)) if columnas else 0

        story.append(Paragraph(f"Tabla: {nombre_tabla}", st['tabla_title']))
        story.append(Paragraph(
            f"{len(columnas)} columnas  ·  {docs_tabla} documentadas  ·  "
            f"cobertura {pct}%",
            st['meta'],
        ))
        story.append(Spacer(1, 0.2*cm))

        cabecera = [
            Paragraph('<b>Columna</b>',     st['cab']),
            Paragraph('<b>Tipo</b>',        st['cab']),
            Paragraph('<b>Tam.</b>',        st['cab']),
            Paragraph('<b>Nulo</b>',        st['cab']),
            Paragraph('<b>Llave</b>',       st['cab']),
            Paragraph('<b>Relacionada</b>', st['cab']),
            Paragraph('<b>Descripción</b>', st['cab']),
        ]
        filas = [cabecera]
        for row in columnas:
            llave = ''
            if row.EsPK and row.EsFK:
                llave = 'PK, FK'
            elif row.EsPK:
                llave = 'PK'
            elif row.EsFK:
                llave = 'FK'
            filas.append([
                Paragraph(row.Columna,     st['col']),
                Paragraph(row.Tipo,        st['cel']),
                Paragraph(str(row.Tamano), st['cel']),
                Paragraph(row.Nulo,        st['cel']),
                Paragraph(llave,           st['cel']),
                Paragraph(row.Relacionada, st['cel']),
                Paragraph(row.Descripcion, st['cel']),
            ])

        t = Table(filas, colWidths=anchos, repeatRows=1)
        t.setStyle(TableStyle([
            ('BACKGROUND',    (0, 0), (-1, 0),  AZUL_MEDIO),
            ('ROWBACKGROUNDS',(0, 1), (-1, -1), [GRIS_FILA, colors.white]),
            ('GRID',          (0, 0), (-1, -1), 0.4, GRIS_BORDE),
            ('LINEBELOW',     (0, 0), (-1, 0),  1.5, AZUL_OSCURO),
            ('BOX',           (0, 0), (-1, -1), 1,   AZUL_MEDIO),
            ('TOPPADDING',    (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING',   (0, 0), (-1, -1), 8),
            ('RIGHTPADDING',  (0, 0), (-1, -1), 8),
            ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.4*cm))


def cabecera_diccionario_secundaria(story, st):
    """Cabecera de la sección de diccionario cuando va detrás de la auditoría."""
    story.append(PageBreak())
    story.append(Paragraph("2. Diccionario de Datos", st['h2']))
    story.append(Paragraph(
        "Columnas con descripción MS_Description registrada. "
        "PKs y FKs detectadas automáticamente desde constraints.",
        st['meta'],
    ))
    story.append(Spacer(1, 0.4*cm))


def footer(story, st, base_datos):
    story.append(HRFlowable(width='100%', thickness=1, color=GRIS_BORDE))
    story.append(Spacer(1, 0.2*cm))
    story.append(Paragraph(
        f"PKs y FKs detectadas automáticamente · MS_Description · "
        f"ERSM Grupo · {base_datos}",
        st['meta'],
    ))