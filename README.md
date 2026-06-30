# semantic-db-docs

Pipeline de documentación semántica de bases de datos legacy con LLMs.

Convierte el esquema de una base de datos heredada —tablas y columnas sin documentar— en una base de conocimiento consultable en lenguaje natural. Usa un LLM para generar las descripciones y un modelo de embeddings para permitir búsqueda por significado en lugar de coincidencia de texto.

## El problema

Una base de datos legacy de gran tamaño (en el caso real de origen: ~1.000 tablas y ~19.000 columnas) suele estar prácticamente sin documentar. Documentarla a mano, columna por columna, es inviable y nadie lo hace. El resultado es que nadie sabe qué significa cada campo, y esa información se pierde con las personas que se van.

Este proyecto aborda dos necesidades:

1. **Generar documentación a escala** sobre columnas sin describir.
2. **Consultar el esquema en lenguaje natural** — por ejemplo, *"¿qué columna guarda el estado de la póliza?"*— sin conocer de antemano los nombres de tablas ni columnas.

## Arquitectura

El sistema separa dos tipos de IA que se confunden con frecuencia:

| Etapa | Componente | Función |
|-------|------------|---------|
| 1 | **IA generativa (LLM)** | Lee el nombre, tipo y relaciones de cada columna y genera una descripción en español. |
| 2 | **IA de embeddings** | Convierte cada descripción en un vector que captura su significado. |
| 3 | **Base de datos vectorial** | Almacena los vectores y permite búsqueda por similitud (capa matemática pura). |

La generación (paso 1) y la representación vectorial (paso 2) son modelos distintos con propósitos distintos. La búsqueda (paso 3) no usa ningún LLM: solo compara vectores.

## Stack

- **Python**
- **LLM generador:** endpoint compatible con la API de OpenAI — funciona con Ollama (local), Groq, LM Studio, etc. El proyecto usa `qwen2.5-coder` en local y `llama-3.x` vía Groq de forma intercambiable.
- **Embeddings:** `intfloat/multilingual-e5-large` (1024 dimensiones, multilingüe, ejecutado en local).
- **Vector store:** PostgreSQL + extensión `pgvector`.
- **Fuente del esquema:** SQL Server (solo lectura).

Los embeddings se generan en local, por lo que ningún dato del esquema sale a una API externa — relevante cuando la base de datos contiene información sensible.

## Cómo funciona

```
SQL Server (esquema)
      │
      ▼
descripciones.py        → genera descripciones con el LLM (incremental, reanudable)
      │
      ▼
pendientes.csv          → descripciones generadas + ediciones manuales
      │
      ▼
generar_corpus_columnas.py  → filtra y construye el corpus a indexar
      │
      ▼
generar_embeddings_columnas.py  → embeddings + carga en PostgreSQL (incremental)
      │
      ▼
buscar_columnas.py      → consulta semántica en lenguaje natural
```

Dos principios de diseño del pipeline:

- **Incremental e idempotente.** Tanto la generación como el embebido procesan solo lo que falta o ha cambiado, y pueden re-ejecutarse sin duplicar trabajo. Permite procesar la base de datos por lotes.
- **La documentación humana prevalece.** Cuando una descripción se edita a mano, el sistema la respeta sobre la generada por el LLM.

## Detección de consultas fuera de dominio

La similitud absoluta de los embeddings no distingue una pregunta con respuesta real de una que no la tiene: ambas pueden puntuar alto. El sistema usa en su lugar una señal relativa —cuánto destaca el primer resultado sobre el resto del corpus— para detectar consultas fuera de dominio y evitar devolver respuestas falsas con apariencia de buenas. (Mecanismo en calibración; ver *Estado*.)

## Instalación

```bash
pip install -r requirements.txt
```

Requiere además el `ODBC Driver 17 for SQL Server` para la lectura del esquema, y una instancia de PostgreSQL con la extensión `pgvector`.

Copia `.env.example` a `.env` y rellena las credenciales de SQL Server, PostgreSQL y el endpoint del LLM. El archivo `.env` no se versiona.

## Uso

```bash
# 1. Generar descripciones con el LLM (respeta tablas.txt como filtro de lote)
python descripciones.py

# 2. Construir el corpus a indexar
python generar_corpus_columnas.py

# 3. Generar embeddings y cargarlos en PostgreSQL
python generar_embeddings_columnas.py

# 4. Consultar en lenguaje natural
python buscar_columnas.py "estado actual de la póliza"
```

## Estado del proyecto

Trabajo en curso. Funciona end-to-end sobre un subconjunto del esquema.

Hecho:
- Generación de descripciones a escala, incremental y reanudable.
- Indexado vectorial incremental en PostgreSQL.
- Búsqueda semántica funcional con detección preliminar de fuera de dominio.

Pendiente:
- Calibrar formalmente el umbral de detección de fuera de dominio con un conjunto de evaluación etiquetado (el umbral no es transferible entre corpus distintos).
- Medir la relevancia del primer resultado, no solo su saliencia.
- Escalar la generación al esquema completo (la cobertura actual es parcial).

## Notas de ingeniería

Algunas decisiones y hallazgos documentados durante el desarrollo:

- **La calidad de la búsqueda está acotada por la calidad de las descripciones, no por el modelo de embeddings.** Descripciones genéricas e intercambiables degradan la capacidad de distinguir columnas parecidas. Mejorar las instrucciones del LLM produce descripciones más distintivas y una búsqueda más precisa.
- **Subir una métrica no equivale a mejorar la respuesta.** Mejorar la separación entre resultados puede, a la vez, alejar el resultado más correcto si el modelo de embeddings premia la coincidencia léxica sobre el significado. La mejora real se mide por la fidelidad semántica, no por un número.
- **Los fallos suelen estar en la ingeniería alrededor del modelo, no en el modelo.** Un caso concreto durante el desarrollo: una clave de caché incompleta hacía que columnas con el mismo nombre en tablas distintas heredaran la misma descripción. El LLM no fallaba; la tubería que lo rodeaba sí.
