"""Extrae el uso de tokens de respuestas de distintos SDK y formatos, sin depender de ellos.

Formatos aceptados:
- Respuesta del SDK de Anthropic (`Message`) o su `usage`: input_tokens, output_tokens,
  cache_read_input_tokens, cache_creation_input_tokens, más `model` y `stop_reason`.
- Respuesta tipo OpenAI: usage.prompt_tokens / completion_tokens (y prompt_tokens_details.cached_tokens).
- Un dict en español (como el que devuelve `core/llm.py` de ClaudeConsoleAgents):
  {"entrada": …, "salida": …, "cache_leida": …, "cache_creada": …}.
- Argumentos sueltos: entrada=…, salida=…, cache_leida=…, cache_creada=….
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

_ALIAS = {
    "entrada": ("entrada", "input_tokens", "prompt_tokens"),
    "salida": ("salida", "output_tokens", "completion_tokens"),
    "cache_leida": ("cache_leida", "cache_read_input_tokens"),
    "cache_creada": ("cache_creada", "cache_creation_input_tokens"),
}


def _leer(obj: Any, clave: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(clave)
    return getattr(obj, clave, None)


def extraer_uso(respuesta: Any = None, extra: dict | None = None) -> dict:
    """Normaliza el uso a {entrada, salida, cache_leida, cache_creada, modelo?, stop_reason?}."""
    uso = _leer(respuesta, "usage")
    fuente = uso if uso is not None else respuesta
    datos: dict[str, Any] = {}
    for clave, alias in _ALIAS.items():
        valor = next((v for a in alias if (v := _leer(fuente, a)) is not None), None)
        if valor is None and extra:
            valor = extra.get(clave)
        datos[clave] = int(valor or 0)
    # OpenAI cuenta la caché dentro de prompt_tokens: se separa para no cobrarla dos veces.
    detalles = _leer(fuente, "prompt_tokens_details")
    cacheados = _leer(detalles, "cached_tokens")
    if cacheados and not datos["cache_leida"]:
        datos["cache_leida"] = int(cacheados)
        datos["entrada"] = max(0, datos["entrada"] - int(cacheados))
    for campo in ("model", "modelo"):
        if (m := _leer(respuesta, campo)) and isinstance(m, str):
            datos["modelo"] = m
            break
    if (sr := _leer(respuesta, "stop_reason")) and isinstance(sr, str):
        datos["stop_reason"] = sr
    return datos


def instrumentar_anthropic(cliente: Any, prompt_de: Callable[[dict], Any] | None = None) -> Any:
    """Envuelve `cliente.messages.create` para registrar cada llamada en la traza activa (si la hay).

    `prompt_de(kwargs)` puede devolver el `Prompt` usado en esa llamada (p. ej. a partir de `system`).
    Para streaming, registra a mano con `registrar_llamada(stream.get_final_message())`.
    """
    from .trazas import registrar_llamada

    original = cliente.messages.create

    def create(*args: Any, **kwargs: Any) -> Any:
        t0 = time.perf_counter()
        respuesta = original(*args, **kwargs)
        if not kwargs.get("stream"):
            registrar_llamada(
                respuesta,
                modelo=kwargs.get("model"),
                prompt=prompt_de(kwargs) if prompt_de else None,
                duracion_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        return respuesta

    cliente.messages.create = create
    return cliente
