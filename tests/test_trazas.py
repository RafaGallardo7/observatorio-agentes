import threading

import pytest

from observatorio import Observatorio, hash_prompt, registrar_llamada, traza_actual


def test_traza_con_spans_anidados_y_duraciones(obs, reloj):
    with obs.traza("guion", agente="guionista", marca="m1", tema="espacio") as t:
        with t.span("escribir", tipo="llm") as s1:
            reloj.avanzar(1500)
            t.llamada(modelo="claude-sonnet-5-5", entrada=1000, salida=500, duracion_ms=1500)
            with t.span("subpaso") as s2:
                reloj.avanzar(500)
        reloj.avanzar(100)
    traza = obs.almacen.consultar("SELECT * FROM trazas")[0]
    assert traza["estado"] == "ok" and traza["duracion_ms"] == 2100 and '"tema": "espacio"' in traza["metadatos"]
    spans = {s["nombre"]: s for s in obs.almacen.consultar("SELECT * FROM spans")}
    assert spans["subpaso"]["padre_id"] == s1.id and spans["escribir"]["padre_id"] is None
    assert spans["escribir"]["duracion_ms"] == 2000 and s2.id == spans["subpaso"]["id"]
    llamada = obs.almacen.consultar("SELECT * FROM llamadas")[0]
    assert llamada["span_id"] == s1.id and llamada["agente"] == "guionista" and llamada["marca"] == "m1"
    assert llamada["costo_usd"] == pytest.approx((1000 * 2 + 500 * 10) / 1e6)


def test_error_marca_traza_y_span_y_se_propaga(obs):
    with pytest.raises(ValueError), obs.traza("x") as t, t.span("falla"):
        raise ValueError("boom")
    assert obs.almacen.consultar("SELECT estado, error FROM trazas")[0]["estado"] == "error"
    span = obs.almacen.consultar("SELECT estado, error FROM spans")[0]
    assert span["estado"] == "error" and "boom" in span["error"]


def test_registrar_sin_traza_no_falla(obs):
    assert traza_actual() is None
    assert registrar_llamada({"entrada": 10}) is None
    with obs.traza("x") as t:
        assert traza_actual() is t
        assert registrar_llamada({"entrada": 1000, "salida": 0}, modelo="claude-sonnet-5-5") == pytest.approx(0.002)
    assert traza_actual() is None


def test_modelo_sin_precio_registra_costo_vacio(obs, caplog):
    with obs.traza("x") as t:
        assert t.llamada(modelo="otro-modelo", entrada=10) is None
        t.llamada(modelo="otro-modelo", entrada=10)
    assert obs.almacen.consultar("SELECT COUNT(*) AS n FROM llamadas WHERE costo_usd IS NULL")[0]["n"] == 2
    assert sum("Sin precio" in r.message for r in caplog.records) == 1  # avisa una sola vez por modelo


def test_versiones_de_prompt_por_hash(obs):
    a = obs.prompt("guionista", "Escribe un guion.\nCorto.  ")
    b = obs.prompt("guionista", "Escribe un guion.\nCorto.")  # espacios finales no cambian la versión
    c = obs.prompt("guionista", "Escribe un guion.\nLargo.", etiqueta="v2")
    assert a.version == b.version == hash_prompt("Escribe un guion.\nCorto.") and c.version != a.version
    assert len(obs.almacen.consultar("SELECT * FROM prompts")) == 2
    assert str(c) == c.texto


def test_decorador_crea_traza_o_span(obs):
    @obs.observar(agente="radar")
    def radar():
        return paso()

    @obs.observar()
    def paso():
        return 42

    assert radar() == 42
    assert [t["nombre"] for t in obs.almacen.consultar("SELECT nombre FROM trazas")] == ["radar"]
    assert [s["nombre"] for s in obs.almacen.consultar("SELECT nombre FROM spans")] == ["paso"]


def test_puntuar_despues(obs):
    with obs.traza("guion") as t:
        pass
    obs.puntuar(t.id, "aprobado", True, comentario="buen gancho")
    p = obs.almacen.consultar("SELECT * FROM puntuaciones")[0]
    assert p["valor"] == 1.0 and p["fuente"] == "humano" and p["comentario"] == "buen gancho"


def test_escritura_concurrente(tmp_path, precios):
    obs = Observatorio(tmp_path / "c.db", precios=precios)

    def trabajo(i):
        with obs.traza(f"t{i}") as t:
            for _ in range(10):
                t.llamada(modelo="claude-haiku-5-5", entrada=10, salida=1)

    hilos = [threading.Thread(target=trabajo, args=(i,)) for i in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert obs.almacen.consultar("SELECT COUNT(*) AS n FROM llamadas")[0]["n"] == 80
    assert obs.almacen.consultar("SELECT COUNT(*) AS n FROM trazas WHERE estado='ok'")[0]["n"] == 8
