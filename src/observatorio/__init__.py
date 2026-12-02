"""Observabilidad para agentes de IA: trazas, tokens, costo y versiones de prompts."""

from .integraciones import extraer_uso, instrumentar_anthropic
from .precios import Precios, Tarifa
from .trazas import Observatorio, Prompt, Traza, hash_prompt, registrar_llamada, traza_actual

__version__ = "0.1.0"
__all__ = [
    "Observatorio",
    "Precios",
    "Prompt",
    "Tarifa",
    "Traza",
    "extraer_uso",
    "hash_prompt",
    "instrumentar_anthropic",
    "registrar_llamada",
    "traza_actual",
]
