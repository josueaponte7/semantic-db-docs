"""
CLI para generar PDFs de auditoría y diccionario de datos.

Subcomandos:
    dictionary  Solo el diccionario de datos.
    audit       Solo la auditoría de cobertura.
    full        Auditoría + diccionario (default si no se pasa nada).

Uso:
    python generar_pdf.py                          # = full
    python generar_pdf.py dictionary
    python generar_pdf.py audit
    python generar_pdf.py full [--tabla X] [--output salida.pdf]

Este script NUNCA modifica la base de datos. Para escribir descripciones,
ver `descripciones.py`.
"""

import argparse
import sys

import db
import pdf_render as render


def cmd_dictionary(args):
    tablas = db.cargar_tablas(args)
    print("Conectando a SQL Server...")
    conn = db.conectar()
    print("Leyendo diccionario...")
    diccionario = db.obtener_diccionario(conn, tablas)
    conn.close()

    if not diccionario:
        print("No hay tablas que coincidan con el filtro.")
        return

    st = render.estilos()
    story = []
    total_cols = sum(len(v) for v in diccionario.values())
    docs = sum(1 for rows in diccionario.values() for r in rows if r.Descripcion)
    render.portada(
        story, st, "Diccionario de Datos", db.BASE_DATOS,
        extras=f"{len(diccionario)} tablas  ·  {total_cols} columnas  ·  "
               f"{docs} documentadas",
    )
    render.seccion_diccionario(story, st, diccionario, solo_documentadas=False)
    render.footer(story, st, db.BASE_DATOS)
    render.documento(args.output).build(story)

    print(f"\nPDF generado: {args.output}")
    print(f"Tablas: {len(diccionario)}")
    print(f"Columnas totales: {total_cols}")
    print(f"Columnas documentadas: {docs}")


def cmd_audit(args):
    print("Conectando a SQL Server...")
    conn = db.conectar()
    print("Obteniendo auditoría...")
    auditoria = db.obtener_auditoria(conn)
    conn.close()

    st = render.estilos()
    story = []
    render.portada(story, st, "Auditoría de Documentación", db.BASE_DATOS)
    stats = render.seccion_auditoria(story, st, auditoria)
    render.footer(story, st, db.BASE_DATOS)
    render.documento(args.output).build(story)

    print(f"\nPDF generado: {args.output}")
    print(f"Cobertura global: {stats['cobertura']}%")
    print(f"Tablas analizadas: {stats['total_tablas']}")
    print(f"Columnas documentadas: {stats['total_docs']} / {stats['total_cols']}")


def cmd_full(args):
    tablas = db.cargar_tablas(args)
    print("Conectando a SQL Server...")
    conn = db.conectar()
    print("Obteniendo auditoría...")
    auditoria = db.obtener_auditoria(conn)
    print("Leyendo diccionario...")
    diccionario = db.obtener_diccionario(conn, tablas)
    conn.close()

    st = render.estilos()
    story = []
    render.portada(story, st, "Diccionario de Datos", db.BASE_DATOS)
    stats = render.seccion_auditoria(story, st, auditoria)
    render.cabecera_diccionario_secundaria(story, st)
    render.seccion_diccionario(story, st, diccionario, solo_documentadas=True)
    render.footer(story, st, db.BASE_DATOS)
    render.documento(args.output).build(story)

    print(f"\nPDF generado: {args.output}")
    print(f"Cobertura global: {stats['cobertura']}%")
    print(f"Tablas analizadas: {stats['total_tablas']}")
    print(f"Columnas documentadas: {stats['total_docs']} / {stats['total_cols']}")


def _agregar_args_filtro(parser):
    parser.add_argument('--tabla', action='append',
                        help='Nombre de tabla a incluir (repetible). Sin esto, '
                             'lee tablas.txt o usa todas.')
    parser.add_argument('--tablas-file', default=None,
                        help='Ruta a archivo de tablas (default: tablas.txt en el cwd).')


def main():
    parser = argparse.ArgumentParser(description="Generador de PDFs ERSM (solo lectura).")
    sub = parser.add_subparsers(dest='cmd')

    p_dict = sub.add_parser('dictionary', help='Diccionario de datos (solo)')
    _agregar_args_filtro(p_dict)
    p_dict.add_argument('--output', default='diccionario_datos_ERSM.pdf')
    p_dict.set_defaults(func=cmd_dictionary)

    p_audit = sub.add_parser('audit', help='Auditoría de cobertura (solo)')
    p_audit.add_argument('--output', default='ersm_auditoria.pdf')
    p_audit.set_defaults(func=cmd_audit)

    p_full = sub.add_parser('full', help='Auditoría + diccionario')
    _agregar_args_filtro(p_full)
    p_full.add_argument('--output', default='ersm_diccionario_datos.pdf')
    p_full.set_defaults(func=cmd_full)

    if len(sys.argv) == 1:
        sys.argv.append('full')
    args = parser.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()