"""Datos sintéticos para ver el tablero sin conectar nada: `observatorio demo --db demo.db`.

Simula un sistema de agentes de contenido (radar de tendencias, guionista, revisor, publicador) para
varias marcas durante N días, con dos versiones del prompt del guionista: a mitad del periodo se cambia
a la v2, que genera guiones más cortos (más barata y rápida) y que el editor aprueba más seguido.
Usa un reloj simulado, así las fechas y las duraciones son realistas. Los precios son de ejemplo.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from .precios import Precios, Tarifa
from .trazas import Observatorio

MARCAS = ["asombrometro-lab", "gol-space-trend", "rayos-x-lab", "curiosidades-de-milo"]

PRECIOS_DEMO = Precios(
    {
        "claude-opus-5-5": Tarifa(4.0, 20.0, 0.2),
        "claude-sonnet-5-5": Tarifa(2.0, 10.0, 0.1),
        "claude-haiku-5-5": Tarifa(0.1, 0.5, 0.01),
    }
)

GUIONISTA_V1 = """Eres el guionista de la marca. Escribe un guion de 60 segundos sobre el tema indicado.
Incluye gancho, desarrollo y cierre. Explica todo con detalle."""

GUIONISTA_V2 = """Eres el guionista de la marca. Escribe un guion de 45 segundos sobre el tema indicado.
Gancho en los primeros 3 segundos, una sola idea central y cierre con pregunta. Máximo 120 palabras."""


class RelojSimulado:
    def __init__(self, inicio: datetime):
        self.ahora = inicio

    def __call__(self) -> datetime:
        return self.ahora

    def avanzar(self, ms: float) -> None:
        self.ahora += timedelta(milliseconds=ms)


def poblar_demo(ruta: str, dias: int = 21, semilla: int = 7) -> int:
    rnd = random.Random(semilla)
    hoy = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    reloj = RelojSimulado(hoy - timedelta(days=dias))
    obs = Observatorio(ruta, precios=PRECIOS_DEMO, reloj=reloj)
    v1 = obs.prompt("guionista", GUIONISTA_V1, etiqueta="v1")
    radar = obs.prompt("radar", "Detecta tendencias del nicho y devuelve 5 temas con su evidencia.", etiqueta="v1")
    v2 = None
    total = 0

    def llamada(t, ms: float, **kw) -> None:
        reloj.avanzar(ms)
        t.llamada(duracion_ms=round(ms, 1), **kw)

    for d in range(dias, 0, -1):
        reloj.ahora = hoy - timedelta(days=d) + timedelta(hours=7)
        if d == dias // 2:
            v2 = obs.prompt("guionista", GUIONISTA_V2, etiqueta="v2")
        prompt_guion = v2 or v1
        for marca in MARCAS:
            with obs.traza("radar-diario", agente="radar", marca=marca) as t:
                with t.span("recolectar", tipo="herramienta"):
                    reloj.avanzar(rnd.uniform(20_000, 60_000))
                with t.span("analizar", tipo="llm"):
                    llamada(
                        t,
                        rnd.uniform(9000, 16000),
                        modelo="claude-sonnet-5-5",
                        prompt=radar,
                        entrada=rnd.randint(1500, 4000),
                        cache_leida=rnd.randint(18000, 26000),
                        cache_creada=rnd.choice([0, 0, 0, 22000]),
                        salida=rnd.randint(900, 1600),
                    )
            total += 1

            for _ in range(rnd.randint(1, 2)):
                es_v1 = prompt_guion is v1
                try:
                    with obs.traza("guion", agente="guionista", marca=marca) as t:
                        with t.span("escribir", tipo="llm"):
                            llamada(
                                t,
                                rnd.uniform(14000, 26000) * (1 if es_v1 else 0.65),
                                modelo="claude-opus-5-5",
                                prompt=prompt_guion,
                                entrada=rnd.randint(2500, 3500),
                                cache_leida=rnd.randint(4000, 6000),
                                salida=rnd.randint(1400, 2200) if es_v1 else rnd.randint(700, 1100),
                            )
                        with t.span("revisar", tipo="llm"):
                            llamada(
                                t,
                                rnd.uniform(1500, 3000),
                                modelo="claude-haiku-5-5",
                                entrada=rnd.randint(1800, 2600),
                                salida=rnd.randint(150, 300),
                            )
                        if rnd.random() < (0.08 if es_v1 else 0.04):
                            raise TimeoutError("La API tardó demasiado en responder")
                        t.puntuar("aprobado_por_editor", rnd.random() < (0.62 if es_v1 else 0.81))
                        t.puntuar(
                            "retencion_3s", rnd.uniform(0.45, 0.62) if es_v1 else rnd.uniform(0.55, 0.72), fuente="auto"
                        )
                except TimeoutError:
                    pass
                total += 1

            with (
                obs.traza("publicar", agente="publicador", marca=marca) as t,
                t.span("subir_video", tipo="herramienta"),
            ):
                reloj.avanzar(rnd.uniform(5000, 15000))
            total += 1
    obs.almacen.cerrar()
    return total
