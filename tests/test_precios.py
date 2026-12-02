import json

import pytest

from observatorio import Precios, Tarifa


def test_costo_con_cache(precios):
    # 1M entrada × 2 + 1M salida × 10 + 1M caché leída × 0.1 + 1M caché creada × 2 × 1.25
    assert precios.costo("claude-sonnet-5-5", 1_000_000, 1_000_000, 1_000_000, 1_000_000) == pytest.approx(14.6)


def test_prefijo_mas_largo_gana():
    p = Precios({"claude": Tarifa(1, 1), "claude-sonnet-5-5": Tarifa(2, 10)})
    assert p.costo("claude-sonnet-5-5-20261001", 1_000_000) == 2.0
    assert p.costo("claude-otro", 1_000_000) == 1.0


def test_modelo_sin_precio_es_none(precios):
    assert precios.costo("gpt-desconocido", 100, 100) is None


def test_desde_archivo_ignora_notas(tmp_path):
    ruta = tmp_path / "p.json"
    ruta.write_text(
        json.dumps({"_nota": "x", "_factor_cache_creada": 2, "m": {"entrada": 1, "salida": 2, "cache_creada": 3}})
    )
    p = Precios.desde_archivo(ruta)
    assert p.factor_cache_creada == 2
    assert p.costo("m", cache_creada=1_000_000) == 3.0


def test_el_ejemplo_del_repo_es_valido():
    from pathlib import Path

    p = Precios.desde_archivo(Path(__file__).parent.parent / "precios.ejemplo.json")
    assert p.tarifa("claude-sonnet-5-5") is not None
