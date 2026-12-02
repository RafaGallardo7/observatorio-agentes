"""Tablero HTML estático: un solo archivo, sin servidor ni JavaScript externo.

Secciones: indicadores, costo por día, costo por agente y por marca, modelos, comparación de
versiones de prompts y trazas con error. Se abre con doble clic o se comparte por correo.
"""

from __future__ import annotations

import html
from datetime import UTC, datetime

from .almacen import Almacen
from .reporte import comparar_prompts, por_modelo, resumen_por, totales, trazas_recientes

COLORES = ["#2563eb", "#16a34a", "#d97706", "#9333ea", "#dc2626", "#0891b2", "#4f46e5", "#65a30d"]


def _e(x: object) -> str:
    return html.escape("" if x is None else str(x))


def _usd(x: float | None) -> str:
    if x is None:
        return '<span class="gris">sin precio</span>'
    return f"${x:,.4f}" if x < 1 else f"${x:,.2f}"


def _num(x: float | int | None, dec: int = 0) -> str:
    if x is None:
        return "—"
    return f"{x:,.{dec}f}"


def _ms(x: float | None) -> str:
    if x is None:
        return "—"
    return f"{x / 1000:.1f} s" if x >= 1000 else f"{x:.0f} ms"


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def barras(datos: list[tuple[str, float]], ancho: int = 560, alto_barra: int = 22, formato=_usd) -> str:
    """Barras horizontales en SVG (etiqueta, valor)."""
    if not datos:
        return '<p class="gris">Sin datos.</p>'
    maximo = max(v for _, v in datos) or 1
    etiqueta_w = 150
    filas = []
    for i, (etiqueta, valor) in enumerate(datos):
        y = i * (alto_barra + 6)
        w = max(2, (ancho - etiqueta_w - 110) * valor / maximo)
        color = COLORES[i % len(COLORES)]
        texto_valor = html.unescape(formato(valor)).replace('<span class="gris">', "").replace("</span>", "")
        filas.append(
            f'<text x="{etiqueta_w - 8}" y="{y + 15}" text-anchor="end" class="eje">{_e(etiqueta[:22])}</text>'
            f'<rect x="{etiqueta_w}" y="{y}" width="{w:.1f}" height="{alto_barra}" rx="3" fill="{color}"/>'
            f'<text x="{etiqueta_w + w + 6:.1f}" y="{y + 15}" class="valor">{_e(texto_valor)}</text>'
        )
    alto = len(datos) * (alto_barra + 6)
    return f'<svg viewBox="0 0 {ancho} {alto}" width="100%" role="img">{"".join(filas)}</svg>'


def columnas(datos: list[tuple[str, float]], ancho: int = 900, alto: int = 180) -> str:
    """Columnas verticales en SVG para series por día."""
    if not datos:
        return '<p class="gris">Sin datos.</p>'
    maximo = max(v for _, v in datos) or 1
    n = len(datos)
    paso = (ancho - 40) / n
    piezas = []
    for i, (dia, valor) in enumerate(datos):
        h = (alto - 40) * valor / maximo
        x = 30 + i * paso
        piezas.append(
            f'<rect x="{x:.1f}" y="{alto - 25 - h:.1f}" width="{max(2, paso * 0.7):.1f}" height="{h:.1f}" '
            f'fill="#2563eb" rx="2"><title>{_e(dia)}: ${valor:,.4f}</title></rect>'
        )
        if n <= 15 or i % max(1, n // 10) == 0:
            piezas.append(f'<text x="{x:.1f}" y="{alto - 8}" class="eje">{_e(dia[5:])}</text>')
    piezas.append(f'<text x="0" y="12" class="eje">${maximo:,.2f}</text>')
    return f'<svg viewBox="0 0 {ancho} {alto}" width="100%" role="img">{"".join(piezas)}</svg>'


def _tabla(encabezados: list[str], filas: list[list[str]], texto: set[int] | None = None) -> str:
    """Tabla HTML. Las columnas de `texto` van a la izquierda; el resto (números), a la derecha."""
    texto = texto if texto is not None else {0}

    def celda(etiqueta: str, i: int, c: str) -> str:
        return f'<{etiqueta} class="{"izq" if i in texto else ""}">{c}</{etiqueta}>'

    th = "".join(celda("th", i, h) for i, h in enumerate(encabezados))
    tr = "".join("<tr>" + "".join(celda("td", i, c) for i, c in enumerate(f)) + "</tr>" for f in filas)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _seccion_prompts(a: Almacen) -> str:
    comparacion = comparar_prompts(a)
    if not comparacion:
        return '<p class="gris">Aún no hay prompts registrados (usa <code>obs.prompt("nombre", texto)</code>).</p>'
    bloques = []
    for nombre, versiones in comparacion.items():
        metricas = sorted({m for v in versiones for m in v["puntuaciones"]})
        usadas = [v for v in versiones if v["llamadas"]]
        # Mejor valor de cada columna entre las versiones usadas (menor costo/latencia/error, mayor puntuación).
        mejor = {
            "costo_prom": min((v["costo_prom"] for v in usadas if v["costo_prom"] is not None), default=None),
            "latencia_prom": min((v["latencia_prom"] for v in usadas if v["latencia_prom"] is not None), default=None),
            "tasa_error": min((v["tasa_error"] for v in usadas if v["tasa_error"] is not None), default=None),
        }
        for m in metricas:
            mejor[m] = max((v["puntuaciones"][m]["promedio"] for v in usadas if m in v["puntuaciones"]), default=None)

        def marcar(valor, clave, texto, mejor=mejor, usadas=usadas):
            return f"<b>{texto}</b> ★" if valor is not None and valor == mejor.get(clave) and len(usadas) > 1 else texto

        filas = []
        for v in versiones:
            fila = [
                f"<code>{_e(v['version'])}</code>"
                + (f" <span class='etiqueta'>{_e(v['etiqueta'])}</span>" if v["etiqueta"] else ""),
                _e((v["creado"] or "")[:10]),
                _num(v["llamadas"]),
                _num(v["entrada_prom"]),
                _num(v["salida_prom"]),
                marcar(v["costo_prom"], "costo_prom", _usd(v["costo_prom"]) if v["llamadas"] else "—"),
                marcar(v["latencia_prom"], "latencia_prom", _ms(v["latencia_prom"])),
                marcar(v["tasa_error"], "tasa_error", _pct(v["tasa_error"])),
            ]
            for m in metricas:
                p = v["puntuaciones"].get(m)
                fila.append(
                    marcar(
                        p["promedio"] if p else None,
                        m,
                        f"{p['promedio']:.2f} <span class='gris'>(n={p['n']})</span>" if p else "—",
                    )
                )
            filas.append(fila)
        enc = [
            "Versión",
            "Desde",
            "Llamadas",
            "Tokens entrada",
            "Tokens salida",
            "Costo / llamada",
            "Latencia",
            "Errores",
        ]
        bloques.append(f"<h3>{_e(nombre)}</h3>" + _tabla(enc + [_e(m) for m in metricas], filas, texto={0, 1}))
    return "".join(bloques) + '<p class="gris">★ mejor valor entre las versiones usadas.</p>'


def generar_tablero(
    a: Almacen, titulo: str = "Observatorio de agentes", desde: str | None = None, hasta: str | None = None
) -> str:
    t = totales(a, desde, hasta)
    por_dia = resumen_por(a, "dia", desde, hasta)
    por_agente = resumen_por(a, "agente", desde, hasta)
    por_marca = resumen_por(a, "marca", desde, hasta)
    modelos = por_modelo(a, desde, hasta)
    errores = trazas_recientes(a, 15, solo_errores=True)

    kpis = [
        (
            "Costo",
            _usd(t["costo"]) + (f"<small>{t['sin_precio']} llamadas sin precio</small>" if t["sin_precio"] else ""),
        ),
        ("Trazas", _num(t["trazas"]) + (f"<small>{t['errores']} con error</small>" if t["errores"] else "")),
        ("Llamadas al modelo", _num(t["llamadas"])),
        (
            "Tokens",
            _num(t["entrada"] + t["salida"] + t["cache_leida"] + t["cache_creada"])
            + f"<small>{_num(t['salida'])} de salida</small>",
        ),
        ("Caché leída", _pct(t["tasa_cache"]) + "<small>del contexto de entrada</small>"),
    ]

    def tabla_grupo(filas: list[dict], dim: str) -> str:
        return _tabla(
            [
                dim.capitalize(),
                "Trazas",
                "Errores",
                "Llamadas",
                "Tokens entrada",
                "Tokens salida",
                "Costo",
                "Costo / traza",
                "p50",
                "p95",
            ],
            [
                [
                    _e(f[dim]),
                    _num(f["trazas"]),
                    _pct(f["tasa_error"]),
                    _num(f["llamadas"]),
                    _num(f["entrada"]),
                    _num(f["salida"]),
                    _usd(f["costo"]),
                    _usd(f["costo_por_traza"]),
                    _ms(f["p50_ms"]),
                    _ms(f["p95_ms"]),
                ]
                for f in filas
            ],
        )

    rango = f"{desde or 'inicio'} → {hasta or 'hoy'}"
    generado = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    secciones = f"""
<div class="kpis">{"".join(f'<div class="kpi"><span>{k}</span><strong>{v}</strong></div>' for k, v in kpis)}</div>
<h2>Costo por día</h2>{columnas([(f["dia"], f["costo"] or 0) for f in por_dia])}
<div class="dos">
  <section><h2>Costo por agente</h2>{barras([(f["agente"], f["costo"] or 0) for f in por_agente[:10]])}</section>
  <section><h2>Costo por marca</h2>{barras([(f["marca"], f["costo"] or 0) for f in por_marca[:10]])}</section>
</div>
<h2>Agentes</h2>{tabla_grupo(por_agente, "agente")}
<h2>Marcas</h2>{tabla_grupo(por_marca, "marca")}
<h2>Modelos</h2>{
        _tabla(
            ["Modelo", "Llamadas", "Tokens entrada", "Tokens salida", "Caché leída", "Caché creada", "Costo"],
            [
                [
                    f"<code>{_e(m['modelo'])}</code>",
                    _num(m["llamadas"]),
                    _num(m["entrada"]),
                    _num(m["salida"]),
                    _num(m["cache_leida"]),
                    _num(m["cache_creada"]),
                    _usd(m["costo"]) if not m["sin_precio"] else _usd(None),
                ]
                for m in modelos
            ],
        )
    }
<h2>Versiones de prompts</h2>{_seccion_prompts(a)}
<h2>Trazas con error</h2>{
        _tabla(
            ["Inicio", "Traza", "Agente", "Marca", "Duración", "Error"],
            [
                [
                    _e(e["inicio"][:19].replace("T", " ")),
                    f"{_e(e['nombre'])} <code>{_e(e['id'][:8])}</code>",
                    _e(e["agente"]),
                    _e(e["marca"]),
                    _ms(e["duracion_ms"]),
                    f"<code>{_e((e['error'] or '')[:160])}</code>",
                ]
                for e in errores
            ],
            texto={0, 1, 2, 3, 5},
        )
        if errores
        else '<p class="gris">Sin errores. 🎉</p>'
    }
"""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(titulo)}</title>
<style>
:root{{--borde:#e5e7eb;--texto:#111827;--gris:#6b7280;--fondo:#f9fafb}}
body{{font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--texto);max-width:1100px;margin:32px auto;padding:0 20px}}
h1{{margin:0 0 4px}}h2{{margin:32px 0 10px;font-size:1.15rem}}h3{{margin:18px 0 6px;font-size:1rem}}
.gris{{color:var(--gris)}}code{{background:var(--fondo);padding:1px 5px;border-radius:4px;font-size:12px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}}
.kpi{{border:1px solid var(--borde);border-radius:10px;padding:12px 14px;background:#fff}}
.kpi span{{display:block;color:var(--gris);font-size:12px}}.kpi strong{{font-size:1.4rem}}.kpi small{{display:block;color:var(--gris);font-weight:400;font-size:12px}}
.dos{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}@media(max-width:800px){{.dos{{grid-template-columns:1fr}}}}
table{{width:100%;border-collapse:collapse;font-size:13px}}th,td{{padding:6px 8px;border-bottom:1px solid var(--borde);text-align:right}}
.izq{{text-align:left}}th{{color:var(--gris);font-weight:600;background:var(--fondo)}}
.eje{{font-size:11px;fill:var(--gris)}}.valor{{font-size:11px;fill:var(--texto)}}
.etiqueta{{background:#dbeafe;color:#1e40af;border-radius:10px;padding:0 7px;font-size:11px}}
</style></head><body>
<h1>{_e(titulo)}</h1><div class="gris">Periodo: {_e(rango)} · generado {generado}</div>
{secciones}
<p class="gris" style="margin-top:40px">observatorio-agentes · los costos son estimados con la tabla de precios configurada.</p>
</body></html>"""
