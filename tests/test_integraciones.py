from types import SimpleNamespace

from observatorio import extraer_uso, instrumentar_anthropic


def test_respuesta_de_anthropic():
    msg = SimpleNamespace(
        model="claude-sonnet-5-5",
        stop_reason="end_turn",
        usage=SimpleNamespace(
            input_tokens=100, output_tokens=50, cache_read_input_tokens=900, cache_creation_input_tokens=None
        ),
    )
    assert extraer_uso(msg) == {
        "entrada": 100,
        "salida": 50,
        "cache_leida": 900,
        "cache_creada": 0,
        "modelo": "claude-sonnet-5-5",
        "stop_reason": "end_turn",
    }


def test_dict_en_espanol_de_claude_console_agents():
    uso = {"entrada": 10, "salida": 5, "cache_leida": 3, "cache_creada": 2}
    assert extraer_uso(uso) == uso


def test_formato_openai_separa_la_cache():
    r = {
        "model": "gpt-x",
        "usage": {"prompt_tokens": 1000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 800}},
    }
    d = extraer_uso(r)
    assert (d["entrada"], d["cache_leida"], d["salida"]) == (200, 800, 10)


def test_argumentos_sueltos():
    assert extraer_uso(None, {"entrada": 7, "salida": 3})["entrada"] == 7


def test_instrumentar_registra_en_la_traza_activa(obs):
    respuesta = SimpleNamespace(model="claude-haiku-5-5", usage=SimpleNamespace(input_tokens=1000, output_tokens=100))
    cliente = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: respuesta))
    instrumentar_anthropic(cliente)
    cliente.messages.create(model="claude-haiku-5-5", messages=[])  # sin traza: no registra ni falla
    with obs.traza("x"):
        cliente.messages.create(model="claude-haiku-5-5", messages=[])
    filas = obs.almacen.consultar("SELECT modelo, tokens_entrada, costo_usd FROM llamadas")
    assert len(filas) == 1 and filas[0]["tokens_entrada"] == 1000 and filas[0]["costo_usd"] > 0
