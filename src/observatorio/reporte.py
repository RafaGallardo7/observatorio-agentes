"""Agregados para el tablero y la línea de comandos."""

from __future__ import annotations

from collections import defaultdict

from .almacen import Almacen

DIMENSIONES = {"agente": "t.agente", "marca": "t.marca", "nombre": "t.nombre", "dia": "substr(t.inicio, 1, 10)"}


def _percentil(valores: list[float], p: float) -> float | None:
    v = sorted(x for x in valores if x is not None)
    if not v:
        return None
    i = (len(v) - 1) * p
    bajo, alto = int(i), min(int(i) + 1, len(v) - 1)
    return round(v[bajo] + (v[alto] - v[bajo]) * (i - bajo), 2)


def _filtro(desde: str | None, hasta: str | None, alias: str = "t") -> tuple[str, list]:
    condiciones, params = [], []
    if desde:
        condiciones.append(f"{alias}.inicio >= ?")
        params.append(desde)
    if hasta:
        condiciones.append(f"{alias}.inicio < ?")
        params.append(hasta)
    return (" WHERE " + " AND ".join(condiciones)) if condiciones else "", params


def totales(a: Almacen, desde: str | None = None, hasta: str | None = None) -> dict:
    where, params = _filtro(desde, hasta)
    t = a.consultar(f"SELECT COUNT(*) AS trazas, SUM(t.estado='error') AS errores FROM trazas t{where}", tuple(params))[
        0
    ]
    ll = a.consultar(
        f"""SELECT COUNT(l.id) AS llamadas, COALESCE(SUM(l.tokens_entrada),0) AS entrada,
            COALESCE(SUM(l.tokens_salida),0) AS salida, COALESCE(SUM(l.cache_leida),0) AS cache_leida,
            COALESCE(SUM(l.cache_creada),0) AS cache_creada, SUM(l.costo_usd) AS costo,
            SUM(l.costo_usd IS NULL) AS sin_precio
            FROM llamadas l JOIN trazas t ON t.id = l.traza_id{where}""",
        tuple(params),
    )[0]
    contexto = ll["entrada"] + ll["cache_leida"] + ll["cache_creada"]
    return {
        **t,
        **ll,
        "errores": t["errores"] or 0,
        "tasa_cache": round(ll["cache_leida"] / contexto, 4) if contexto else None,
        "costo": round(ll["costo"], 6) if ll["costo"] is not None else None,
    }


def resumen_por(a: Almacen, dimension: str, desde: str | None = None, hasta: str | None = None) -> list[dict]:
    """Trazas, errores, tokens, costo y latencia (p50/p95) agrupados por agente, marca, nombre o día."""
    if dimension not in DIMENSIONES:
        raise ValueError(f"dimensión desconocida: {dimension} (usa {', '.join(DIMENSIONES)})")
    expr = DIMENSIONES[dimension]
    where, params = _filtro(desde, hasta)
    trazas = a.consultar(f"SELECT {expr} AS clave, t.estado, t.duracion_ms FROM trazas t{where}", tuple(params))
    llamadas = a.consultar(
        f"""SELECT {expr} AS clave, COUNT(l.id) AS llamadas, SUM(l.tokens_entrada) AS entrada,
            SUM(l.tokens_salida) AS salida, SUM(l.cache_leida) AS cache_leida, SUM(l.cache_creada) AS cache_creada,
            SUM(l.costo_usd) AS costo FROM llamadas l JOIN trazas t ON t.id = l.traza_id{where} GROUP BY clave""",
        tuple(params),
    )
    por_clave: dict = defaultdict(lambda: {"trazas": 0, "errores": 0, "duraciones": []})
    for t in trazas:
        g = por_clave[t["clave"] or "(sin dato)"]
        g["trazas"] += 1
        g["errores"] += t["estado"] == "error"
        g["duraciones"].append(t["duracion_ms"])
    filas = []
    ll_por_clave = {(ll["clave"] or "(sin dato)"): ll for ll in llamadas}
    for clave, g in por_clave.items():
        ll = ll_por_clave.get(clave, {})
        # Sin llamadas al modelo el costo es 0; "sin precio" (None) solo si hubo llamadas sin tarifa.
        costo = ll.get("costo") if ll.get("llamadas") else 0.0
        filas.append(
            {
                dimension: clave,
                "trazas": g["trazas"],
                "errores": g["errores"],
                "tasa_error": round(g["errores"] / g["trazas"], 4),
                "llamadas": ll.get("llamadas", 0) or 0,
                "entrada": ll.get("entrada") or 0,
                "salida": ll.get("salida") or 0,
                "cache_leida": ll.get("cache_leida") or 0,
                "costo": round(costo, 6) if costo is not None else None,
                "costo_por_traza": round(costo / g["trazas"], 6) if costo is not None else None,
                "p50_ms": _percentil(g["duraciones"], 0.5),
                "p95_ms": _percentil(g["duraciones"], 0.95),
            }
        )
    clave_orden = (lambda f: f[dimension]) if dimension == "dia" else (lambda f: -(f["costo"] or 0))
    return sorted(filas, key=clave_orden)


def por_modelo(a: Almacen, desde: str | None = None, hasta: str | None = None) -> list[dict]:
    where, params = _filtro(desde, hasta)
    return a.consultar(
        f"""SELECT l.modelo, COUNT(*) AS llamadas, SUM(l.tokens_entrada) AS entrada, SUM(l.tokens_salida) AS salida,
            SUM(l.cache_leida) AS cache_leida, SUM(l.cache_creada) AS cache_creada, SUM(l.costo_usd) AS costo,
            SUM(l.costo_usd IS NULL) AS sin_precio
            FROM llamadas l JOIN trazas t ON t.id = l.traza_id{where} GROUP BY l.modelo ORDER BY costo DESC""",
        tuple(params),
    )


def comparar_prompts(a: Almacen, nombre: str | None = None) -> dict[str, list[dict]]:
    """Por cada prompt, sus versiones lado a lado: uso, tokens, costo, latencia, errores y puntuaciones.
    Es lo que responde "¿la versión nueva del guionista es mejor, más barata o más lenta?"."""
    filtro, params = ("WHERE p.nombre = ?", (nombre,)) if nombre else ("", ())
    versiones = a.consultar(
        f"""SELECT p.nombre, p.version, p.etiqueta, p.creado,
               COUNT(l.id) AS llamadas, COUNT(DISTINCT l.traza_id) AS trazas,
               AVG(l.tokens_entrada + l.cache_leida + l.cache_creada) AS entrada_prom,
               AVG(l.tokens_salida) AS salida_prom, AVG(l.costo_usd) AS costo_prom, SUM(l.costo_usd) AS costo_total,
               AVG(l.duracion_ms) AS latencia_prom, MIN(l.momento) AS primera, MAX(l.momento) AS ultima
            FROM prompts p LEFT JOIN llamadas l ON l.prompt_nombre = p.nombre AND l.prompt_version = p.version
            {filtro} GROUP BY p.nombre, p.version ORDER BY p.nombre, p.creado""",
        params,
    )
    errores = {
        (r["nombre"], r["version"]): r
        for r in a.consultar(
            """SELECT l.prompt_nombre AS nombre, l.prompt_version AS version,
                      COUNT(DISTINCT t.id) AS trazas,
                      COUNT(DISTINCT CASE WHEN t.estado='error' THEN t.id END) AS errores
               FROM llamadas l JOIN trazas t ON t.id = l.traza_id
               WHERE l.prompt_nombre IS NOT NULL GROUP BY l.prompt_nombre, l.prompt_version"""
        )
    }
    puntajes: dict = defaultdict(dict)
    for r in a.consultar(
        """SELECT v.nombre, v.version, s.nombre AS metrica, AVG(s.valor) AS promedio, COUNT(*) AS n
           FROM (SELECT DISTINCT prompt_nombre AS nombre, prompt_version AS version, traza_id FROM llamadas
                 WHERE prompt_nombre IS NOT NULL) v
           JOIN puntuaciones s ON s.traza_id = v.traza_id
           GROUP BY v.nombre, v.version, s.nombre"""
    ):
        puntajes[(r["nombre"], r["version"])][r["metrica"]] = {"promedio": round(r["promedio"], 4), "n": r["n"]}

    resultado: dict[str, list[dict]] = defaultdict(list)
    for v in versiones:
        e = errores.get((v["nombre"], v["version"]), {"trazas": 0, "errores": 0})
        resultado[v["nombre"]].append(
            {
                **{k: (round(x, 6) if isinstance(x, float) else x) for k, x in v.items()},
                "tasa_error": round(e["errores"] / e["trazas"], 4) if e["trazas"] else None,
                "puntuaciones": puntajes.get((v["nombre"], v["version"]), {}),
            }
        )
    return dict(resultado)


def trazas_recientes(a: Almacen, limite: int = 20, solo_errores: bool = False) -> list[dict]:
    filtro = "WHERE t.estado = 'error'" if solo_errores else ""
    return a.consultar(
        f"""SELECT t.id, t.nombre, t.agente, t.marca, t.inicio, t.duracion_ms, t.estado, t.error,
               (SELECT COUNT(*) FROM llamadas l WHERE l.traza_id = t.id) AS llamadas,
               (SELECT SUM(costo_usd) FROM llamadas l WHERE l.traza_id = t.id) AS costo
            FROM trazas t {filtro} ORDER BY t.inicio DESC LIMIT ?""",
        (limite,),
    )


def arbol_traza(a: Almacen, traza_id: str) -> dict:
    """Una traza con sus spans anidados y las llamadas de cada uno (para depurar una ejecución)."""
    traza = a.consultar("SELECT * FROM trazas WHERE id = ? OR id LIKE ?", (traza_id, f"{traza_id}%"))
    if not traza:
        raise KeyError(f"No existe la traza {traza_id}")
    t = traza[0]
    spans = a.consultar("SELECT * FROM spans WHERE traza_id = ? ORDER BY inicio", (t["id"],))
    llamadas = a.consultar("SELECT * FROM llamadas WHERE traza_id = ? ORDER BY momento", (t["id"],))
    nodos = {s["id"]: {**s, "hijos": [], "llamadas": []} for s in spans}
    raiz: dict = {**t, "hijos": [], "llamadas": []}
    for ll in llamadas:
        (nodos.get(ll["span_id"]) or raiz)["llamadas"].append(ll)
    for s in nodos.values():
        (nodos.get(s["padre_id"]) or raiz)["hijos"].append(s)
    raiz["puntuaciones"] = a.consultar(
        "SELECT nombre, valor, fuente, comentario FROM puntuaciones WHERE traza_id = ?", (t["id"],)
    )
    return raiz
