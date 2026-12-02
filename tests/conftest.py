from datetime import UTC, datetime, timedelta

import pytest

from observatorio import Observatorio, Precios, Tarifa


class Reloj:
    def __init__(self):
        self.ahora = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.ahora

    def avanzar(self, ms):
        self.ahora += timedelta(milliseconds=ms)


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def precios():
    return Precios({"claude-sonnet-5-5": Tarifa(2.0, 10.0, 0.1), "claude-haiku-5-5": Tarifa(0.1, 0.5, 0.01)})


@pytest.fixture
def obs(tmp_path, precios, reloj):
    return Observatorio(tmp_path / "obs.db", precios=precios, reloj=reloj)
