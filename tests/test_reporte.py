import pytest

from observatorio.reporte import arbol_traza, comparar_prompts, por_modelo, resumen_por, totales
from observatorio.tablero import generar_tablero


@pytest.fixture
def datos(obs, reloj):
    v1 = obs.prompt("guionista", "v1 largo", etiqueta="v1")
    v2 = obs.prompt("guionista", "v2 corto", etiqueta="v2")
    for prompt, salida, aprobado, falla in [
        (v1, 2000, 0, False),
        (v1, 2000, 1, True),
        (v2, 1000, 1, False),
        (v2, 1000, 1, False),
    ]:
        try:
            with obs.traza("guion", agente="guionista", marca="m1") as t:
                reloj.avanzar(1000)
                t.llamada(
                    modelo="claude-sonnet-5-5",
                    prompt=prompt,
                    entrada=1000,
                    cache_leida=3000,
                    salida=salida,
                    duracion_ms=1000,
                )
                if falla:
                    raise RuntimeError("x")
                t.puntuar("aprobado", aprobado)
        except RuntimeError:
            pass
    with obs.traza("publicar", agente="publicador", marca="m2"):
        reloj.avanzar(200)
    return v1, v2


def test_totales(obs, datos):
    t = totales(obs.almacen)
    assert (t["trazas"], t["errores"], t["llamadas"]) == (5, 1, 4)
    assert t["tasa_cache"] == pytest.approx(0.75)
    assert t["costo"] == pytest.approx(4 * (1000 * 2 + 3000 * 0.1) / 1e6 + (2 * 2000 + 2 * 1000) * 10 / 1e6)


def test_resumen_por_agente_marca_y_dia(obs, datos):
    agentes = {f["agente"]: f for f in resumen_por(obs.almacen, "agente")}
    assert agentes["guionista"]["trazas"] == 4 and agentes["guionista"]["tasa_error"] == 0.25
    assert agentes["publicador"]["costo"] == 0.0  # sin llamadas: 0, no "sin precio"
    assert agentes["guionista"]["p50_ms"] == 1000
    assert {f["marca"] for f in resumen_por(obs.almacen, "marca")} == {"m1", "m2"}
    assert resumen_por(obs.almacen, "dia")[0]["dia"] == "2026-12-01"
    with pytest.raises(ValueError):
        resumen_por(obs.almacen, "inventada")


def test_filtro_por_fechas(obs, datos):
    assert totales(obs.almacen, desde="2026-12-02")["trazas"] == 0
    assert totales(obs.almacen, desde="2026-12-01", hasta="2026-12-02")["trazas"] == 5


def test_comparar_versiones_de_prompt(obs, datos):
    v1, v2 = datos
    versiones = {v["etiqueta"]: v for v in comparar_prompts(obs.almacen)["guionista"]}
    assert versiones["v1"]["salida_prom"] == 2000 and versiones["v2"]["salida_prom"] == 1000
    assert versiones["v2"]["costo_prom"] < versiones["v1"]["costo_prom"]
    assert versiones["v1"]["tasa_error"] == 0.5 and versiones["v2"]["tasa_error"] == 0.0
    assert versiones["v1"]["puntuaciones"]["aprobado"] == {"promedio": 0.0, "n": 1}
    assert versiones["v2"]["puntuaciones"]["aprobado"] == {"promedio": 1.0, "n": 2}


def test_por_modelo_y_arbol(obs, datos):
    assert por_modelo(obs.almacen)[0]["llamadas"] == 4
    traza = obs.almacen.consultar("SELECT id FROM trazas WHERE estado='ok' AND agente='guionista' LIMIT 1")[0]["id"]
    arbol = arbol_traza(obs.almacen, traza[:8])
    assert arbol["id"] == traza and len(arbol["llamadas"]) == 1 and arbol["puntuaciones"][0]["nombre"] == "aprobado"
    with pytest.raises(KeyError):
        arbol_traza(obs.almacen, "no-existe")


def test_tablero_html(obs, datos):
    with obs.traza("<script>alert(1)</script>", agente="<b>x</b>"):
        pass
    html = generar_tablero(obs.almacen, titulo="Prueba")
    for seccion in ("Costo por día", "Costo por agente", "Versiones de prompts", "Trazas con error", "★"):
        assert seccion in html
    assert "<script>alert" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_tablero_vacio(obs):
    html = generar_tablero(obs.almacen)
    assert "Sin datos." in html and "Aún no hay prompts" in html
