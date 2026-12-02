"""API principal: trazas, spans, llamadas a LLM, versiones de prompts y puntuaciones.

    obs = Observatorio("observatorio.db")
    prompt = obs.prompt("guionista", TEXTO_DEL_PROMPT)          # versión = hash del texto

    with obs.traza("guion-diario", agente="guionista", marca="asombrometro") as t:
        with t.span("investigar", tipo="herramienta"):
            ...
        respuesta = cliente.messages.create(...)
        t.llamada(respuesta, prompt=prompt)                      # tokens + costo
        t.puntuar("aprobado_por_editor", 1)

La traza activa vive en un `contextvar`: código más profundo (p. ej. una función común que llama al
modelo) puede registrar con `registrar_llamada(...)` sin recibir la traza como parámetro. Si no hay
traza activa, no registra nada y nunca lanza errores: la observabilidad no debe romper al agente.
"""

from __future__ import annotations

import contextvars
import functools
import hashlib
import json
import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from .almacen import Almacen
from .integraciones import extraer_uso
from .precios import Precios

log = logging.getLogger("observatorio")
F = TypeVar("F", bound=Callable[..., Any])

_traza_actual: contextvars.ContextVar[Traza | None] = contextvars.ContextVar("traza_actual", default=None)
_span_actual: contextvars.ContextVar[Span | None] = contextvars.ContextVar("span_actual", default=None)


def _iso(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat(timespec="milliseconds")


def _ms(desde: datetime, hasta: datetime) -> float:
    return round((hasta - desde).total_seconds() * 1000, 2)


def _json(d: dict | None) -> str | None:
    return json.dumps(d, ensure_ascii=False, default=str) if d else None


def hash_prompt(texto: str) -> str:
    """Versión de un prompt: 12 caracteres del SHA-256 de su texto normalizado (espacios al final de línea)."""
    normal = "\n".join(linea.rstrip() for linea in texto.strip().splitlines())
    return hashlib.sha256(normal.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Prompt:
    nombre: str
    version: str
    texto: str
    etiqueta: str | None = None

    def __str__(self) -> str:
        return self.texto


class Span:
    def __init__(self, traza: Traza, nombre: str, tipo: str, padre: Span | None, metadatos: dict | None):
        self.traza = traza
        self.id = uuid.uuid4().hex[:16]
        self.nombre = nombre
        self.tipo = tipo
        self.padre_id = padre.id if padre else None
        self._inicio = traza.obs.reloj()
        traza.obs.almacen.ejecutar(
            "INSERT INTO spans (id, traza_id, padre_id, nombre, tipo, inicio, metadatos) VALUES (?,?,?,?,?,?,?)",
            (self.id, traza.id, self.padre_id, nombre, tipo, _iso(self._inicio), _json(metadatos)),
        )

    def _cerrar(self, error: BaseException | None) -> None:
        fin = self.traza.obs.reloj()
        self.traza.obs.almacen.ejecutar(
            "UPDATE spans SET fin=?, duracion_ms=?, estado=?, error=? WHERE id=?",
            (
                _iso(fin),
                _ms(self._inicio, fin),
                "error" if error else "ok",
                repr(error)[:2000] if error else None,
                self.id,
            ),
        )


class Traza:
    def __init__(self, obs: Observatorio, nombre: str, agente: str | None, marca: str | None, metadatos: dict | None):
        self.obs = obs
        self.id = uuid.uuid4().hex
        self.nombre = nombre
        self.agente = agente
        self.marca = marca
        self._inicio = obs.reloj()
        obs.almacen.ejecutar(
            "INSERT INTO trazas (id, nombre, agente, marca, inicio, metadatos) VALUES (?,?,?,?,?,?)",
            (self.id, nombre, agente, marca, _iso(self._inicio), _json(metadatos)),
        )

    @contextmanager
    def span(self, nombre: str, tipo: str = "paso", **metadatos: Any) -> Iterator[Span]:
        """Paso dentro de la traza. Los spans se anidan solos."""
        s = Span(self, nombre, tipo, _span_actual.get(), metadatos or None)
        token = _span_actual.set(s)
        error: BaseException | None = None
        try:
            yield s
        except BaseException as e:
            error = e
            raise
        finally:
            _span_actual.reset(token)
            s._cerrar(error)

    def llamada(
        self,
        respuesta: Any = None,
        *,
        modelo: str | None = None,
        prompt: Prompt | None = None,
        duracion_ms: float | None = None,
        proveedor: str = "anthropic",
        **uso: int,
    ) -> float | None:
        """Registra una llamada al LLM. Acepta el objeto de respuesta del SDK (o su `usage`), un dict de uso
        o los tokens como argumentos (`entrada=`, `salida=`, `cache_leida=`, `cache_creada=`). Devuelve el costo."""
        datos = extraer_uso(respuesta, uso)
        modelo = modelo or datos.get("modelo") or "desconocido"
        costo = self.obs.precios.costo(
            modelo, datos["entrada"], datos["salida"], datos["cache_leida"], datos["cache_creada"]
        )
        if costo is None and modelo not in self.obs._sin_precio:
            self.obs._sin_precio.add(modelo)
            log.warning("Sin precio para el modelo %s: el costo quedará vacío (configura precios.json)", modelo)
        span = _span_actual.get()
        self.obs.almacen.ejecutar(
            """INSERT INTO llamadas (traza_id, span_id, agente, marca, proveedor, modelo, tokens_entrada, tokens_salida,
               cache_leida, cache_creada, costo_usd, prompt_nombre, prompt_version, duracion_ms, stop_reason, momento)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                self.id,
                span.id if span else None,
                self.agente,
                self.marca,
                proveedor,
                modelo,
                datos["entrada"],
                datos["salida"],
                datos["cache_leida"],
                datos["cache_creada"],
                costo,
                prompt.nombre if prompt else None,
                prompt.version if prompt else None,
                duracion_ms,
                datos.get("stop_reason"),
                _iso(self.obs.reloj()),
            ),
        )
        return costo

    def puntuar(self, nombre: str, valor: float | bool, fuente: str = "humano", comentario: str | None = None) -> None:
        """Calidad de la traza (aprobado por el editor, CTR del video, puntaje de un juez LLM…)."""
        self.obs.puntuar(self.id, nombre, valor, fuente, comentario)

    def _cerrar(self, error: BaseException | None) -> None:
        fin = self.obs.reloj()
        self.obs.almacen.ejecutar(
            "UPDATE trazas SET fin=?, duracion_ms=?, estado=?, error=? WHERE id=?",
            (
                _iso(fin),
                _ms(self._inicio, fin),
                "error" if error else "ok",
                repr(error)[:2000] if error else None,
                self.id,
            ),
        )


class Observatorio:
    def __init__(
        self,
        ruta: str | Path = "observatorio.db",
        precios: Precios | None = None,
        reloj: Callable[[], datetime] | None = None,
    ):
        """`reloj` permite fijar el tiempo (tests, importar datos históricos); por defecto, la hora actual."""
        self.almacen = Almacen(ruta)
        self.reloj = reloj or (lambda: datetime.now(UTC))
        self.precios = precios if precios is not None else Precios.por_defecto()
        self._sin_precio: set[str] = set()

    # -- prompts ---------------------------------------------------------------

    def prompt(self, nombre: str, texto: str, etiqueta: str | None = None) -> Prompt:
        """Registra (una sola vez por versión) y devuelve el prompt con su versión = hash del texto.
        Cambiar una coma crea una versión nueva: así el tablero compara versiones reales, no nombres."""
        version = hash_prompt(texto)
        self.almacen.ejecutar(
            "INSERT OR IGNORE INTO prompts (nombre, version, texto, etiqueta, creado) VALUES (?,?,?,?,?)",
            (nombre, version, texto, etiqueta, _iso(self.reloj())),
        )
        if etiqueta:
            self.almacen.ejecutar(
                "UPDATE prompts SET etiqueta=? WHERE nombre=? AND version=?", (etiqueta, nombre, version)
            )
        return Prompt(nombre, version, texto, etiqueta)

    # -- trazas ----------------------------------------------------------------

    @contextmanager
    def traza(
        self, nombre: str, agente: str | None = None, marca: str | None = None, **metadatos: Any
    ) -> Iterator[Traza]:
        t = Traza(self, nombre, agente, marca, metadatos or None)
        token = _traza_actual.set(t)
        token_span = _span_actual.set(None)
        error: BaseException | None = None
        try:
            yield t
        except BaseException as e:
            error = e
            raise
        finally:
            _span_actual.reset(token_span)
            _traza_actual.reset(token)
            t._cerrar(error)

    def observar(
        self, nombre: str | None = None, agente: str | None = None, marca: str | None = None
    ) -> Callable[[F], F]:
        """Decorador: cada llamada a la función es una traza (o un span, si ya hay una traza activa)."""

        def decorador(func: F) -> F:
            etiqueta = nombre or func.__name__

            @functools.wraps(func)
            def envoltura(*args: Any, **kwargs: Any) -> Any:
                actual = _traza_actual.get()
                if actual is not None:
                    with actual.span(etiqueta):
                        return func(*args, **kwargs)
                with self.traza(etiqueta, agente=agente, marca=marca):
                    return func(*args, **kwargs)

            return envoltura  # type: ignore[return-value]

        return decorador

    def puntuar(
        self, traza_id: str, nombre: str, valor: float | bool, fuente: str = "humano", comentario: str | None = None
    ) -> None:
        """Puntúa una traza ya cerrada (p. ej. cuando el editor aprueba el guion horas después)."""
        self.almacen.ejecutar(
            "INSERT INTO puntuaciones (traza_id, nombre, valor, fuente, comentario, momento) VALUES (?,?,?,?,?,?)",
            (traza_id, nombre, float(valor), fuente, comentario, _iso(self.reloj())),
        )


# -- API sin traza explícita --------------------------------------------------


def traza_actual() -> Traza | None:
    return _traza_actual.get()


def registrar_llamada(respuesta: Any = None, **kwargs: Any) -> float | None:
    """Registra una llamada en la traza activa, si la hay. Nunca lanza errores (solo los registra en el log)."""
    t = _traza_actual.get()
    if t is None:
        return None
    try:
        return t.llamada(respuesta, **kwargs)
    except Exception:  # noqa: BLE001 — la observabilidad no debe romper al agente
        log.exception("No se pudo registrar la llamada")
        return None
