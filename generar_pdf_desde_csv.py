"""
Genera el PDF del diccionario de datos a partir de `pendientes.csv`.

A diferencia de `generar_pdf.py` (que lee de SQL Server), este script
no requiere conexión a la BD — solo el CSV en el directorio actual.

El CSV lo produce `descripciones.py` y contiene únicamente las columnas
que estaban SIN `MS_Description` en SQL (con la sugerencia del LLM o
vacías para editar a mano). Por tanto el PDF resultante es PARCIAL: solo
muestra esas columnas, no el diccionario completo de la BD.

Uso (sin args — pulsa Run en PyCharm):
    python generar_pdf_desde_csv.py
"""

import os
import sys

from dotenv import load_dotenv

import csv_loader
import pdf_render as render


load_dotenv()

ENTRADA_CSV = 'pendientes.csv'
SALIDA_PDF  = 'ersm_diccionario_pendientes.pdf'
BASE_DATOS  = os.environ.get('ERSM_DB_NAME', 'SE4458_DEV')


def main():
    if not os.path.exists(ENTRADA_CSV):
        sys.exit(
            f"ERROR: no existe {ENTRADA_CSV} en el directorio actual.\n"
            f"Ejecuta primero `python descripciones.py` para generarlo."
        )

    print(f"Leyendo {ENTRADA_CSV}...")
    diccionario = csv_loader.cargar_csv(ENTRADA_CSV)
    if not diccionario:
        sys.exit(f"{ENTRADA_CSV} está vacío. Nada que renderizar.")

    auditoria = csv_loader.construir_auditoria(diccionario)

    st = render.estilos()
    story = []
    render.portada(
        story, st,
        "Diccionario de Datos (pendientes)",
        BASE_DATOS,
        extras=f"Generado desde {ENTRADA_CSV}",
    )
    stats = render.seccion_auditoria(story, st, auditoria)
    render.cabecera_diccionario_secundaria(story, st)
    render.seccion_diccionario(story, st, diccionario, solo_documentadas=False)
    render.footer(story, st, BASE_DATOS)
    render.documento(SALIDA_PDF).build(story)

    print(f"\nPDF generado: {SALIDA_PDF}")
    print(f"Cobertura sobre el CSV: {stats['cobertura']}%")
    print(f"Tablas en el CSV: {stats['total_tablas']}")
    print(f"Columnas documentadas: {stats['total_docs']} / {stats['total_cols']}")


if __name__ == '__main__':
    main()