"""Costo de una llamada a partir de sus tokens.

Los precios cambian y dependen del proveedor, así que **no vienen incluidos**: se cargan de un JSON
(ver `precios.ejemplo.json`). Si un modelo no tiene precio, el costo queda en `None` en vez de
inventarse; el tablero lo muestra como "sin precio".

Formato (USD por millón de tokens):

    {"claude-sonnet-5-5": {"entrada": 3.0, "salida": 15.0, "cache_leida": 0.3, "cache_creada": 3.75}}

`cache_creada` es opcional: si falta, se usa `entrada × factor_cache_creada` (1.25 por defecto).
Las claves se comparan por prefijo, así "claude-sonnet-5-5" cubre "claude-sonnet-5-5-20261001".
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Tarifa:
    entrada: float
    salida: float
    cache_leida: float = 0.0
    cache_creada: float | None = None


class Precios:
    def __init__(self, tarifas: dict[str, Tarifa] | None = None, factor_cache_creada: float = 1.25):
        self.tarifas = dict(tarifas or {})
        self.factor_cache_creada = factor_cache_creada

    @classmethod
    def desde_dict(cls, datos: dict) -> Precios:
        factor = float(datos.pop("_factor_cache_creada", 1.25)) if "_factor_cache_creada" in datos else 1.25
        tarifas = {m: Tarifa(**v) for m, v in datos.items() if not m.startswith("_")}
        return cls(tarifas, factor)

    @classmethod
    def desde_archivo(cls, ruta: str | Path) -> Precios:
        return cls.desde_dict(json.loads(Path(ruta).read_text(encoding="utf-8")))

    @classmethod
    def por_defecto(cls) -> Precios:
        """Usa OBSERVATORIO_PRECIOS (ruta a un JSON) o `precios.json` en la carpeta actual, si existen."""
        ruta = os.environ.get("OBSERVATORIO_PRECIOS") or "precios.json"
        return cls.desde_archivo(ruta) if Path(ruta).exists() else cls()

    def tarifa(self, modelo: str) -> Tarifa | None:
        # El prefijo más largo gana ("claude-sonnet-5-5" antes que "claude-sonnet").
        for clave in sorted(self.tarifas, key=len, reverse=True):
            if modelo.startswith(clave):
                return self.tarifas[clave]
        return None

    def costo(
        self, modelo: str, entrada: int = 0, salida: int = 0, cache_leida: int = 0, cache_creada: int = 0
    ) -> float | None:
        t = self.tarifa(modelo)
        if t is None:
            return None
        escritura = t.cache_creada if t.cache_creada is not None else t.entrada * self.factor_cache_creada
        usd = (entrada * t.entrada + salida * t.salida + cache_leida * t.cache_leida + cache_creada * escritura) / 1e6
        return round(usd, 8)
