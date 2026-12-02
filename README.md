# observatorio-agentes

Observabilidad para agentes de IA en producción: **trazas, tokens y costo por agente o marca, y un tablero que compara versiones de prompts**.

Lo construí para operar mis agentes de contenido (un radar de tendencias, un guionista, un revisor y un publicador que trabajan para varios canales). Con varios agentes y varias marcas corriendo todos los días, las preguntas de operación son concretas:

- ¿Cuánto me cuesta cada marca y cada agente, por día?
- ¿Estoy aprovechando el caché de prompts?
- Cambié el prompt del guionista: ¿la versión nueva es más barata, más rápida, falla menos y **el editor la aprueba más**?
- ¿Qué trazas fallaron hoy y en qué paso?

![Tablero con los datos de la demo](docs/tablero-demo.png)

*Tablero generado con `observatorio demo` (datos sintéticos y precios de ejemplo).*

## Pruébalo en un minuto

```bash
pip install -e .
observatorio --db demo.db demo                 # 21 días simulados, 4 marcas, 2 versiones del prompt del guionista
observatorio --db demo.db resumen --por marca
observatorio --db demo.db prompts guionista
observatorio --db demo.db tablero --salida tablero.html
```

## Cómo se usa

```python
from observatorio import Observatorio

obs = Observatorio("observatorio.db")  # precios: precios.json o OBSERVATORIO_PRECIOS

GUIONISTA = obs.prompt("guionista", open("prompts/guionista.md").read(), etiqueta="v2")

with obs.traza("guion", agente="guionista", marca="asombrometro-lab", tema=tema) as t:
    with t.span("escribir", tipo="llm"):
        r = cliente.messages.create(model="claude-sonnet-5-5", system=str(GUIONISTA), messages=[...])
        t.llamada(r, prompt=GUIONISTA)          # tokens, caché, costo y versión del prompt
    with t.span("revisar", tipo="llm"):
        ...
    t.puntuar("aprobado_por_editor", True)       # o más tarde: obs.puntuar(traza_id, ...)
```

Otras formas de registrar, según cuánto quieras tocar tu código:

| Forma | Para qué |
|---|---|
| `t.llamada(respuesta, prompt=...)` | Explícito, dentro de la traza. |
| `registrar_llamada(uso, modelo=...)` | Desde una función que no recibe la traza: usa la traza activa (`contextvars`). Si no hay traza, no hace nada y **nunca lanza errores**: la observabilidad no debe tumbar al agente. |
| `instrumentar_anthropic(cliente)` | Envuelve `cliente.messages.create`: cada llamada dentro de una traza queda registrada sin cambiar nada más. |
| `@obs.observar(agente="radar")` | Decorador: la función es una traza, o un span si ya hay una traza activa. |

`extraer_uso` entiende respuestas del SDK de Anthropic, del formato de OpenAI (separa los tokens en caché) y diccionarios con `entrada / salida / cache_leida / cache_creada`.

### Integración con un cliente propio

Si tus agentes ya pasan por una función común (en mi caso `core/llm.py`, que devuelve el uso como diccionario), basta una línea en esa función y una traza en el punto de entrada de cada agente:

```python
# core/llm.py
from observatorio import registrar_llamada

def pedir(contenido, *, model, system, ...):
    ...
    registrar_llamada(respuesta.uso, modelo=model, duracion_ms=ms)
    return respuesta

# agentes/guionista.py
with obs.traza("guion", agente="guionista", marca=marca):
    guion = pedir(...)
```

## Diseño

```
agente ──► Observatorio ──► SQLite (WAL) ──► reporte.py ──► CLI / tablero HTML
             │  traza ─ span ─ span            trazas, spans, llamadas,
             │     └─ llamada (tokens, costo,  prompts, puntuaciones
             │         versión del prompt)
             └─ prompt(nombre, texto) → versión = sha256(texto)[:12]
```

Decisiones que vale la pena explicar:

- **La versión de un prompt es el hash de su texto**, no un nombre que alguien tiene que acordarse de subir. Cambiar una coma crea una versión nueva, así que el tablero compara lo que de verdad corrió. La etiqueta (`v1`, `v2`) es opcional y solo sirve para leer.
- **La comparación de prompts une costo y calidad.** Por cada versión: llamadas, tokens promedio, costo por llamada, latencia, tasa de error y las puntuaciones de las trazas (aprobación del editor, retención, un juez LLM…), con su `n`. Una versión más barata que el editor rechaza no es mejor.
- **Los costos se calculan al registrar**, con una tabla de precios configurable (`precios.ejemplo.json`). No trae precios "por defecto": un modelo sin tarifa guarda el costo como vacío y se muestra *sin precio*, en vez de inventar un número. El tablero aclara que el costo es una estimación.
- **Caché de prompts**: se registran por separado los tokens leídos y escritos en caché, porque cuestan distinto (la escritura usa `_factor_cache_creada`, 1,25 × entrada por defecto) y la tasa de aciertos de caché es de las primeras cosas que hay que mirar.
- **Sin dependencias**: Python estándar + SQLite en modo WAL, seguro entre hilos. El tablero es un único HTML estático con SVG, sin JavaScript, que puedes abrir, versionar o publicar.
- **Reloj inyectable**: `Observatorio(..., reloj=...)`. Los tests y la demo usan un reloj simulado, así las duraciones son deterministas.

## CLI

```
observatorio [--db RUTA] resumen [--por agente|marca|nombre|dia] [--desde AAAA-MM-DD] [--hasta ...]
observatorio [--db RUTA] prompts [NOMBRE]
observatorio [--db RUTA] traza [ID] [--limite N]      # sin ID: recientes; con ID (o prefijo): árbol de spans
observatorio [--db RUTA] tablero [--salida tablero.html] [--titulo ...] [--desde ...] [--hasta ...]
observatorio [--db RUTA] demo [--dias N]
```

## Desarrollo

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && pytest
```

## Próximos pasos

- Exportar a OpenTelemetry (convenciones `gen_ai.*`) para mandar las mismas trazas a Langfuse, Phoenix o Grafana.
- Alertas de presupuesto por marca y por día.
- Juez LLM opcional para puntuar trazas automáticamente y cerrar el ciclo de evaluación de prompts.

## Licencia

MIT
