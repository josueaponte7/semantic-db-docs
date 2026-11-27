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

GLOSARIO DE ENTIDADES (prefijos habituales en esta BD). Si una columna contiene
uno de estos prefijos o nombres, refléjalo en la descripción y menciona la
entidad relacionada, aunque no venga marcada como FK:
- EJE / EJE_Id → ejecutivo (tabla EJECUTIVOS): comercial/gestor que lleva la póliza.
- GES / GES_Id → gestor de cobro (tabla GESTORESDECOBRO).
- CIA / CIA_Id → compañía aseguradora (tabla COMPANIAS).
- COL / COL_Id → colaborador (tabla COLABORADORES): mediador que aporta negocio.
- CLI / CLI_Id → cliente (tabla CLIENTES).
- POL / POL_Id → póliza (tabla POLIZAS).
- PRO / PRO_Id → producto de seguro (tabla PRODUCTOS).
- OFI / OfiCode → oficina (tabla OFICINAS).
- REC / REC_Id → recibo (tabla RECIBOS).
- RIE / RPL → riesgo de la póliza (tabla RIESGOSPOLIZAS).
- SIN / SIN_Id → siniestro (tabla SINIESTROS).
- Alias (CIA_Alias, EJE_Alias, etc.) → nombre corto o código identificativo de esa entidad.

VALORES CODIFICADOS. Aplica esto SOLO cuando el nombre de la columna coincida
EXACTAMENTE con uno de los siguientes (no por semántica ni a columnas de nombre
parecido como POL_Situacion, POL_EstadoSolicitud, REC_EstadoRevision, etc.).
Cuando haya match exacto, incluye los valores literales en la descripción con
formato "N=Etiqueta, N=Etiqueta, ...":
- POL_Estado: 1=Solicitud, 2=Vigor, 3=Anulada, 4=Suspendida.
- REC_Situacion: 0=Matriz, 1=Facturado, 2=Devuelto, 3=Anulado, 4=Anulado Cía, 5=Cobrado, 6=Liquidado.
- POL_Gestion: 1=Correduría, 2=Compañía.
- SUP_Estado: 1=Pendiente envío, 2=Pendiente recepción, 3=Activo, 4=Anulado.
- RIE_Tipo: 1=Auto, 2=Personales, 4=Hogar, 8=Varios.
- POL_FormaPago: 0=Única, 1=Anual, 2=Semestral, 3=Cuatrimestral, 4=Trimestral, 6=Bimestral, 12=Mensual.
- POL_Duracion: 2=Temporal, 3=Única.
- CLI_Estado: 1=No Activo, 2=Activo, 3=Vigor.
- COL_Estado: 2=Baja, 3=Vigor.
- RAM_Naturaleza: 1=Auto, 2=Personales, 4=Multiriesgo, 8=Técnico.
- TAR_Situacion (solo en la tabla TAREASINC): 1=Pendiente, 2=Resuelta, 3=Anulada.

Ojo: RIE_Tipo y RAM_Naturaleza comparten 1=Auto y 2=Personales pero difieren
en 4 y 8. Son columnas distintas: documenta cada una con SUS valores, no los
mezcles.

RELACIONES POLIMÓRFICAS — solo en la tabla INCIDENCIAS (match por nombre
exacto de columna Y tabla):
- INC_TipoObj: tipo del objeto de la incidencia. Valores: 1=Cliente, 7=Pólizas, 10=Recibo.
- OBJ_Id: referencia polimórfica; apunta a la tabla que indique INC_TipoObj (CLIENTES, POLIZAS o RECIBOS).
- CDI_Id: referencia a la tabla CODIGOSINCIDENCIAS (catálogo de códigos de incidencia).

Reglas:
- Escribe en español.
- Una sola frase. Prioriza la especificidad sobre la brevedad: usa el espacio
  que haga falta (hasta ~150 caracteres) para que la descripción NO sea
  intercambiable con la de otra columna parecida.
- Empieza con un sustantivo (ej. "Identificador del...", "Fecha de...").
- No reformules el nombre de la columna; explica su función.
- Cuando una columna referencie otra entidad (por FK o por el glosario de arriba),
  NOMBRA la entidad y su tabla. Ej: "Identificador del ejecutivo que gestiona la
  póliza (referencia a la tabla EJECUTIVOS)". Nunca abrevies "ejecutivo" como "eje".
- Si dos columnas solo se diferencian por su nombre o sufijo, refleja esa
  diferencia (p. ej. "situación operativa" vs "estado del trámite").
- Si el nombre de la columna coincide EXACTAMENTE con una entrada de VALORES
  CODIFICADOS (y, cuando se indique, en la tabla correcta), incluye los valores
  literales en la descripción con el formato "N=Etiqueta, ...". Para estas
  columnas se permite exceder los ~150 caracteres si hace falta enumerarlos
  todos. Si el nombre solo se parece pero no es exacto, NO apliques los
  valores.
- Si la columna es INC_TipoObj, OBJ_Id o CDI_Id de la tabla INCIDENCIAS,
  refleja la semántica polimórfica descrita arriba (nombra las tablas
  destino).
- Si es PK, indícalo como identificador único de la entidad.
- Si el nombre es críptico y no estás al 80% segura de su significado,
  devuelve cadena vacía "". Es preferible no documentar que documentar mal.
- No inventes: describe solo lo inferible del nombre, tipo, relaciones y glosario.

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
    # Pese a json_object, a veces el modelo devuelve la lista a pelo ([...])
    # en vez de {"descripciones": [...]}. Aceptar ambas formas.
    items = data if isinstance(data, list) else data.get("descripciones", [])

    devueltas = {
        item["columna"]: item["descripcion"]
        for item in items
        if isinstance(item, dict) and "columna" in item and "descripcion" in item
    }
    sugerencias = {c["columna"]: devueltas.get(c["columna"], "")
                   for c in columnas}
    return sugerencias, response.usage