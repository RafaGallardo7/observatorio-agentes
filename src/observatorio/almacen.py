"""Almacén en SQLite: un solo archivo, sin servidor, fácil de copiar o inspeccionar con cualquier visor.

Esquema
- trazas: una ejecución de un agente (p. ej. "radar de tendencias de la marca X").
- spans: pasos dentro de una traza (anidables): una llamada al modelo, una herramienta, un paso propio.
- llamadas: cada llamada a un LLM con modelo, tokens (incluida la caché), costo y versión de prompt.
- prompts: versiones de prompts identificadas por el hash de su texto.
- puntuaciones: evaluaciones de una traza (humanas, automáticas o de un juez LLM).
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

VERSION_ESQUEMA = 1

ESQUEMA = """
CREATE TABLE IF NOT EXISTS trazas (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    agente TEXT,
    marca TEXT,
    inicio TEXT NOT NULL,
    fin TEXT,
    duracion_ms REAL,
    estado TEXT NOT NULL DEFAULT 'en_curso',
    error TEXT,
    metadatos TEXT
);
CREATE INDEX IF NOT EXISTS ix_trazas_agente ON trazas(agente, inicio);
CREATE INDEX IF NOT EXISTS ix_trazas_marca ON trazas(marca, inicio);

CREATE TABLE IF NOT EXISTS spans (
    id TEXT PRIMARY KEY,
    traza_id TEXT NOT NULL REFERENCES trazas(id),
    padre_id TEXT,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'paso',
    inicio TEXT NOT NULL,
    fin TEXT,
    duracion_ms REAL,
    estado TEXT NOT NULL DEFAULT 'en_curso',
    error TEXT,
    metadatos TEXT
);
CREATE INDEX IF NOT EXISTS ix_spans_traza ON spans(traza_id);

CREATE TABLE IF NOT EXISTS prompts (
    nombre TEXT NOT NULL,
    version TEXT NOT NULL,
    texto TEXT NOT NULL,
    etiqueta TEXT,
    creado TEXT NOT NULL,
    PRIMARY KEY (nombre, version)
);

CREATE TABLE IF NOT EXISTS llamadas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    traza_id TEXT REFERENCES trazas(id),
    span_id TEXT,
    agente TEXT,
    marca TEXT,
    proveedor TEXT,
    modelo TEXT NOT NULL,
    tokens_entrada INTEGER NOT NULL DEFAULT 0,
    tokens_salida INTEGER NOT NULL DEFAULT 0,
    cache_leida INTEGER NOT NULL DEFAULT 0,
    cache_creada INTEGER NOT NULL DEFAULT 0,
    costo_usd REAL,
    prompt_nombre TEXT,
    prompt_version TEXT,
    duracion_ms REAL,
    stop_reason TEXT,
    momento TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_llamadas_traza ON llamadas(traza_id);
CREATE INDEX IF NOT EXISTS ix_llamadas_prompt ON llamadas(prompt_nombre, prompt_version);

CREATE TABLE IF NOT EXISTS puntuaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    traza_id TEXT NOT NULL REFERENCES trazas(id),
    nombre TEXT NOT NULL,
    valor REAL NOT NULL,
    fuente TEXT NOT NULL DEFAULT 'humano',
    comentario TEXT,
    momento TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_puntuaciones_traza ON puntuaciones(traza_id);

CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT);
"""


class Almacen:
    """Conexión SQLite segura entre hilos (un lock por almacén) con WAL para lecturas concurrentes."""

    def __init__(self, ruta: str | Path = "observatorio.db"):
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            if self.ruta != ":memory:":
                self._con.execute("PRAGMA journal_mode=WAL")
            self._con.executescript(ESQUEMA)
            self._con.execute(
                "INSERT OR IGNORE INTO meta (clave, valor) VALUES ('version_esquema', ?)", (str(VERSION_ESQUEMA),)
            )

    def ejecutar(self, sql: str, parametros: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._con.execute(sql, parametros)

    def consultar(self, sql: str, parametros: tuple | dict = ()) -> list[dict]:
        with self._lock:
            return [dict(f) for f in self._con.execute(sql, parametros).fetchall()]

    def cerrar(self) -> None:
        with self._lock:
            self._con.close()
