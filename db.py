"""
Capa de acceso de SOLO LECTURA a la base de datos ERSM.

Responsabilidades:
- Cargar configuración (.env) y construir la conexión.
- Definir las consultas SQL de lectura (auditoría y diccionario).
- Resolver el filtro de tablas (CLI args + tablas.txt).

No tiene CLI ni genera salida. Nunca ejecuta UPDATE/INSERT/EXEC.
"""

import os
import sys
from collections import defaultdict

import pyodbc
from dotenv import load_dotenv


load_dotenv()

SERVIDOR   = os.environ.get('ERSM_DB_SERVER')
BASE_DATOS = os.environ.get('ERSM_DB_NAME')
USUARIO    = os.environ.get('ERSM_DB_USER')
PASSWORD   = os.environ.get('ERSM_DB_PASSWORD')


def conectar():
    if not USUARIO or not PASSWORD:
        sys.exit(
            "ERROR: faltan credenciales. Define ERSM_DB_USER y ERSM_DB_PASSWORD "
            "como variables de entorno o en un archivo .env (ver .env.example)."
        )
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVIDOR};"
        f"DATABASE={BASE_DATOS};"
        f"UID={USUARIO};"
        f"PWD={PASSWORD};"
        f"TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)


def _filtro_ruido(alias):
    return f"""
      AND {alias}.name NOT LIKE 'BCK[_]%'
      AND {alias}.name NOT LIKE 'BK[_]%'
      AND {alias}.name NOT LIKE 'BACK[_]%'
      AND {alias}.name NOT LIKE 'back[_]%'
      AND {alias}.name NOT LIKE 'bak[_]%'
      AND {alias}.name NOT LIKE 'INTRA[_]%'
      AND {alias}.name NOT LIKE 'intra[_]%'
      AND {alias}.name NOT LIKE 'Tmp%'
      AND {alias}.name NOT LIKE 'TMP%'
      AND {alias}.name NOT LIKE 'tmp%'
      AND {alias}.name NOT LIKE '%[_]tmp'
      AND {alias}.name NOT LIKE '%[_]temp'
      AND {alias}.name NOT LIKE '%[_]cache'
      AND {alias}.name NOT LIKE '%[_]bak'
      AND {alias}.name NOT LIKE '%[_]BAK'
      AND {alias}.name NOT LIKE '%[_]backup'
      AND {alias}.name NOT LIKE '%[_]Backup'
      AND {alias}.name NOT LIKE '%Eliminar'
      AND {alias}.name NOT LIKE '%[_]recuperado'
      AND {alias}.name NOT LIKE '%[_]ayer'
      AND {alias}.name NOT LIKE 'temporal[_]%'
      AND {alias}.name NOT LIKE 'MODULESBAK%'
      AND {alias}.name NOT LIKE 'LISTADOS[_]%'
      AND {alias}.name NOT LIKE 'GCN[_]MANDATOS[_]%'
      AND {alias}.name NOT LIKE 'Renta%'
      AND {alias}.name NOT LIKE '%[_]20[0-9][0-9]%'
      -- Versionado: old/antiguo, new (en migración)
      AND {alias}.name NOT LIKE 'OLD[_]%'
      AND {alias}.name NOT LIKE 'old[_]%'
      AND {alias}.name NOT LIKE '%[_]OLD'
      AND {alias}.name NOT LIKE '%[_]old'
      AND {alias}.name NOT LIKE '%[_]ANTIGUO'
      AND {alias}.name NOT LIKE '%[_]NEW'
      AND {alias}.name NOT LIKE '%[_]new'
      -- Pruebas / tests (cuidado: 'TESTIGOS' es legítima → solo con [_])
      AND {alias}.name NOT LIKE 'TEST[_]%'
      AND {alias}.name NOT LIKE 'test[_]%'
      AND {alias}.name NOT LIKE '%[_]TEST'
      AND {alias}.name NOT LIKE '%[_]test'
      AND {alias}.name NOT LIKE 'PRUEBA[_]%'
      AND {alias}.name NOT LIKE 'prueba[_]%'
      AND {alias}.name NOT LIKE '%[_]PRUEBA'
      AND {alias}.name NOT LIKE '%[_]prueba'
      -- Tablas que empiezan con underscore (convención de "sucia")
      AND {alias}.name NOT LIKE '[_]%'
      -- Sufijo "borrar"
      AND {alias}.name NOT LIKE '%borrar'
      AND {alias}.name NOT IN
          ('prueba','tirar','temp','texto','grab','TEMPORAL','DTAOBJ','sysdiagrams',
           'doccontroldupl','smsprueba','LOCKEDITEMSDELETED')
    """


_QUERY_AUDITORIA = f"""
SELECT
    t.name                                                              AS tabla,
    COUNT(c.column_id)                                                  AS total_cols,
    SUM(CASE WHEN ep.value IS NOT NULL THEN 1 ELSE 0 END)               AS documentadas,
    SUM(CASE WHEN ep.value IS NULL     THEN 1 ELSE 0 END)               AS sin_doc,
    CAST(100.0 * SUM(CASE WHEN ep.value IS NOT NULL THEN 1 ELSE 0 END)
        / NULLIF(COUNT(c.column_id), 0) AS DECIMAL(5,2))                AS cobertura_pct,
    CASE
        WHEN COUNT(c.column_id) =
             SUM(CASE WHEN ep.value IS NOT NULL THEN 1 ELSE 0 END)
            THEN 'Completa'
        WHEN SUM(CASE WHEN ep.value IS NOT NULL THEN 1 ELSE 0 END) = 0
            THEN 'Sin documentar'
        ELSE 'Parcial'
    END                                                                 AS estado
FROM sys.tables t
JOIN sys.columns c ON c.object_id = t.object_id
LEFT JOIN sys.extended_properties ep
    ON ep.major_id = c.object_id AND ep.minor_id = c.column_id
    AND ep.name = 'MS_Description' AND ep.class = 1
WHERE t.is_ms_shipped = 0
{_filtro_ruido('t')}
GROUP BY t.schema_id, t.name
ORDER BY cobertura_pct ASC, total_cols DESC;
"""


_QUERY_DICCIONARIO_BASE = f"""
SELECT
    SCHEMA_NAME(o.schema_id)                    AS Esquema,
    o.name                                      AS Tabla,
    c.column_id                                 AS Orden,
    c.name                                      AS Columna,
    ty.name                                     AS Tipo,
    CASE
        WHEN ty.name = 'decimal'
            THEN CAST(c.precision AS VARCHAR) + ',' + CAST(c.scale AS VARCHAR)
        WHEN ty.name IN ('varchar','nvarchar','char','nchar')
            THEN CAST(c.max_length AS VARCHAR) + ' b'
        ELSE '-'
    END                                         AS Tamano,
    CASE c.is_nullable WHEN 0 THEN 'No' ELSE 'Si' END AS Nulo,
    ISNULL((
        SELECT TOP 1 'PK'
        FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
        JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kc
            ON tc.TABLE_NAME = kc.TABLE_NAME
            AND tc.CONSTRAINT_NAME = kc.CONSTRAINT_NAME
        WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
          AND tc.TABLE_NAME = o.name
          AND kc.COLUMN_NAME = c.name
    ), '') AS EsPK,
    ISNULL((
        SELECT TOP 1 'FK'
        FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
        JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kc
            ON tc.TABLE_NAME = kc.TABLE_NAME
            AND tc.CONSTRAINT_NAME = kc.CONSTRAINT_NAME
        WHERE tc.CONSTRAINT_TYPE = 'FOREIGN KEY'
          AND tc.TABLE_NAME = o.name
          AND kc.COLUMN_NAME = c.name
    ), '') AS EsFK,
    ISNULL((
        SELECT TOP 1 ccu.TABLE_NAME
        FROM INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rc
        JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
            ON rc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
        JOIN INFORMATION_SCHEMA.CONSTRAINT_COLUMN_USAGE ccu
            ON rc.UNIQUE_CONSTRAINT_NAME = ccu.CONSTRAINT_NAME
        WHERE kcu.TABLE_NAME = o.name
          AND kcu.COLUMN_NAME = c.name
    ), '') AS Relacionada,
    ISNULL(CAST(ep.value AS NVARCHAR(400)), '') AS Descripcion
FROM sys.tables o
JOIN sys.columns c ON o.object_id = c.object_id
JOIN sys.types ty
    ON c.system_type_id = ty.system_type_id
    AND c.system_type_id = ty.user_type_id
LEFT JOIN sys.extended_properties ep
    ON ep.major_id = c.object_id AND ep.minor_id = c.column_id
    AND ep.name = 'MS_Description' AND ep.class = 1
WHERE o.is_ms_shipped = 0
{_filtro_ruido('o')}
{{filtro_tablas}}
{{filtro_doc}}
ORDER BY o.name, c.column_id;
"""


def obtener_auditoria(conn):
    cursor = conn.cursor()
    cursor.execute(_QUERY_AUDITORIA)
    return cursor.fetchall()


_QUERY_FKS_COUNTS = f"""
WITH tablas_validas AS (
    SELECT t.object_id, t.name
    FROM sys.tables t
    WHERE t.is_ms_shipped = 0
    {_filtro_ruido('t')}
)
SELECT
    tv.name AS tabla,
    (SELECT COUNT(*)
       FROM sys.foreign_keys fk
      WHERE fk.parent_object_id     = tv.object_id
        AND fk.referenced_object_id IN (SELECT object_id FROM tablas_validas)
    ) AS salientes,
    (SELECT COUNT(*)
       FROM sys.foreign_keys fk
      WHERE fk.referenced_object_id = tv.object_id
        AND fk.parent_object_id     IN (SELECT object_id FROM tablas_validas)
    ) AS entrantes
FROM tablas_validas tv
ORDER BY tv.name;
"""


def obtener_fks_counts(conn):
    """Devuelve {tabla: {'entrantes': N, 'salientes': M}} para las tablas
    no filtradas por el ruido. Solo cuenta FKs cuyos dos extremos están
    también dentro del conjunto filtrado (para no inflar con backups, etc.).
    """
    cursor = conn.cursor()
    cursor.execute(_QUERY_FKS_COUNTS)
    return {
        row.tabla: {'entrantes': row.entrantes, 'salientes': row.salientes}
        for row in cursor.fetchall()
    }


def obtener_diccionario(conn, tablas_filtro=None, solo_sin_doc=False):
    cursor = conn.cursor()
    filtro_doc_sql = "AND ep.value IS NULL" if solo_sin_doc else ""
    if tablas_filtro:
        placeholders = ', '.join('?' for _ in tablas_filtro)
        filtro_tablas_sql = f"AND o.name IN ({placeholders})"
        cursor.execute(
            _QUERY_DICCIONARIO_BASE.format(
                filtro_tablas=filtro_tablas_sql,
                filtro_doc=filtro_doc_sql,
            ),
            list(tablas_filtro),
        )
    else:
        cursor.execute(_QUERY_DICCIONARIO_BASE.format(
            filtro_tablas='',
            filtro_doc=filtro_doc_sql,
        ))

    tablas = defaultdict(list)
    for row in cursor.fetchall():
        tablas[row.Tabla].append(row)
    return tablas


def cargar_tablas(args):
    """Resuelve la lista de tablas a partir de los args del CLI.

    Precedencia: --tabla (CLI) > --tablas-file > 'tablas.txt' del cwd.
    Devuelve None = todas las tablas (solo filtro de ruido).
    """
    if getattr(args, 'tabla', None):
        return args.tabla

    path = getattr(args, 'tablas_file', None) or 'tablas.txt'
    if not os.path.exists(path):
        return None

    with open(path, encoding='utf-8') as f:
        tablas = [
            linea.strip() for linea in f
            if linea.strip() and not linea.strip().startswith('#')
        ]
    return tablas or None