"""
Sugerencias de MS_Description vía un endpoint compatible con la API de OpenAI.

Funciona con cualquier proveedor que exponga el dialecto OpenAI:
    - Ollama (local)    base_url=http://localhost:11434/v1
    - Groq              base_url=https://api.groq.com/openai/v1
    - LM Studio (local) base_url=http://localhost:1234/v1
    - OpenAI            base_url=https://api.openai.com/v1
    - ...

Variables de entorno (principal):
    ERSM_AI_BASE_URL  default: http://localhost:11434/v1  (Ollama)
    ERSM_AI_API_KEY   default: ollama  (Ollama acepta cualquier string)
    ERSM_AI_MODEL     default: qwen2.5-coder:7b

Variables de entorno (fallback automático ante 429 persistente):
    ERSM_AI_FALLBACK_BASE_URL   sin default
    ERSM_AI_FALLBACK_API_KEY    sin default
    ERSM_AI_FALLBACK_MODEL      sin default

Si las tres están vacías → no hay fallback configurado.

Responsabilidad única: dada una tabla y sus columnas pendientes, devuelve
sugerencias de descripción generadas por el LLM.

No accede a SQL Server ni al CSV.
"""

import json
import os

from openai import OpenAI


BASE_URL_DEFAULT = 'http://localhost:11434/v1'
API_KEY_DEFAULT  = 'ollama'
MODELO_DEFAULT   = 'qwen2.5-coder:7b'

SISTEMA = """Eres una persona experta en bases de datos del sector asegurador español.
Tu tarea es redactar descripciones MS_Description para columnas de SQL Server
del sistema ERSM Grupo (correduría de seguros).

Objetivo: explicar QUÉ representa cada columna en el negocio y, cuando haya
columnas de propósito parecido, QUÉ la distingue de ellas. No basta con
reformular el nombre.

Reglas:
- Escribe en español.
- Una sola frase. Prioriza la especificidad sobre la brevedad: usa el espacio
  que haga falta (hasta ~150 caracteres) para que la descripción NO sea
  intercambiable con la de otra columna parecida.
- Empieza con un sustantivo (ej. "Identificador del...", "Fecha de...").
- No reformules el nombre de la columna; explica su función.
- Si dos columnas solo se diferencian por su nombre o sufijo, refleja esa
  diferencia (p. ej. "situación operativa" vs "estado del trámite").
- Si es PK, indícalo como identificador único de la entidad.
- Si es FK, indica a qué entidad referencia.
- Si el nombre es críptico y no estás al 80% segura de su significado,
  devuelve cadena vacía "". Es preferible no documentar que documentar mal.
- No inventes: describe solo lo inferible del nombre, tipo y relaciones.

Responde EXCLUSIVAMENTE con un JSON válido con esta forma:
{
  "descripciones": [
    {"columna": "<nombre>", "descripcion": "<texto o cadena vacía>"},
    ...
  ]
}

Incluye una entrada por CADA columna que se te pase, manteniendo el orden.
"""


def _construir_prompt(tabla, columnas):
    lineas = [f"Tabla: {tabla}", "", "Columnas pendientes de documentar:", ""]
    for c in columnas:
        linea = f"- {c['columna']} ({c['tipo']}"
        tamano = c.get('tamano')
        if tamano and tamano not in ('-', ''):
            linea += f" {tamano}"
        linea += ")"
        if c.get('pk'):
            linea += " [PK]"
        if c.get('fk'):
            ref = c.get('relacionada') or '?'
            linea += f" [FK → {ref}]"
        lineas.append(linea)
    lineas.append("")
    lineas.append(
        "Devuelve el JSON con una descripción MS_Description para CADA "
        "columna listada. Si no estás segura de alguna, devuelve cadena "
        "vacía para esa columna."
    )
    return "\n".join(lineas)


def base_url_activo():
    return os.environ.get('ERSM_AI_BASE_URL', BASE_URL_DEFAULT)


def modelo_activo():
    return os.environ.get('ERSM_AI_MODEL', MODELO_DEFAULT)


def crear_cliente():
    return OpenAI(
        base_url=base_url_activo(),
        api_key=os.environ.get('ERSM_AI_API_KEY', API_KEY_DEFAULT),
    )


def base_url_fallback():
    return (os.environ.get('ERSM_AI_FALLBACK_BASE_URL') or '').strip() or None


def modelo_fallback():
    return (os.environ.get('ERSM_AI_FALLBACK_MODEL') or '').strip() or None


def hay_fallback():
    return bool(base_url_fallback() and modelo_fallback())


def crear_cliente_fallback():
    """Devuelve un cliente para el endpoint secundario, o None si no hay
    fallback configurado. Requiere las 3 vars ERSM_AI_FALLBACK_* no vacías
    (la API_KEY admite cualquier string, p.ej. 'ollama')."""
    if not hay_fallback():
        return None
    api_key = (os.environ.get('ERSM_AI_FALLBACK_API_KEY') or '').strip() or 'ollama'
    return OpenAI(base_url=base_url_fallback(), api_key=api_key)


def sugerir_para_tabla(tabla, columnas, client=None, modelo=None):
    """Sugiere descripciones para una tabla.

    Args:
        tabla:    nombre de la tabla.
        columnas: lista de dicts con 'columna', 'tipo', 'tamano', 'pk', 'fk',
                  'relacionada'.
        client:   instancia de OpenAI (default: una nueva con vars de entorno).
        modelo:   ID del modelo (default: ERSM_AI_MODEL o llama3.1:8b).

    Returns:
        (sugerencias, usage): sugerencias es {columna: descripcion} con
        TODAS las columnas pedidas (las dudosas vienen con cadena vacía).
        usage es response.usage para tracking de tokens.
    """
    if client is None:
        client = crear_cliente()
    if modelo is None:
        modelo = modelo_activo()

    response = client.chat.completions.create(
        model=modelo,
        messages=[
            {"role": "system", "content": SISTEMA},
            {"role": "user",   "content": _construir_prompt(tabla, columnas)},
        ],
        response_format={"type": "json_object"},
        max_tokens=4096,
        temperature=0.2,
    )

    text = response.choices[0].message.content
    data = json.loads(text)

    devueltas = {
        item["columna"]: item["descripcion"]
        for item in data.get("descripciones", [])
        if isinstance(item, dict) and "columna" in item and "descripcion" in item
    }
    sugerencias = {c["columna"]: devueltas.get(c["columna"], "")
                   for c in columnas}
    return sugerencias, response.usage