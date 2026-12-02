"""observatorio resumen | tablero | prompts | traza | demo."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .almacen import Almacen
from .reporte import arbol_traza, comparar_prompts, resumen_por, totales, trazas_recientes
from .tablero import generar_tablero

DB = os.environ.get("OBSERVATORIO_DB", "observatorio.db")


def _almacen(args: argparse.Namespace) -> Almacen:
    if args.db != ":memory:" and not Path(args.db).exists() and args.comando != "demo":
        sys.exit(f"No existe {args.db}. Define OBSERVATORIO_DB o usa --db.")
    return Almacen(args.db)


def _tabla(filas: list[dict], columnas: list[str]) -> str:
    if not filas:
        return "(sin datos)"
    texto = [
        [("" if f.get(c) is None else (f"{f[c]:.4f}" if isinstance(f.get(c), float) else str(f[c]))) for c in columnas]
        for f in filas
    ]
    anchos = [max(len(c), *(len(t[i]) for t in texto)) for i, c in enumerate(columnas)]
    lineas = ["  ".join(c.ljust(a) for c, a in zip(columnas, anchos, strict=True))]
    lineas.append("  ".join("-" * a for a in anchos))
    lineas += ["  ".join(v.ljust(a) for v, a in zip(t, anchos, strict=True)) for t in texto]
    return "\n".join(lineas)


def cmd_resumen(args: argparse.Namespace) -> None:
    a = _almacen(args)
    t = totales(a, args.desde, args.hasta)
    costo = "sin precio" if t["costo"] is None else f"${t['costo']:.4f}"
    print(f"Trazas: {t['trazas']} ({t['errores']} con error) · Llamadas: {t['llamadas']} · Costo: {costo}")
    print(
        f"Tokens: entrada {t['entrada']:,} · salida {t['salida']:,} · "
        f"caché leída {t['cache_leida']:,} ({(t['tasa_cache'] or 0) * 100:.1f}%)\n"
    )
    print(
        _tabla(
            resumen_por(a, args.por, args.desde, args.hasta),
            [
                args.por,
                "trazas",
                "errores",
                "llamadas",
                "entrada",
                "salida",
                "costo",
                "costo_por_traza",
                "p50_ms",
                "p95_ms",
            ],
        )
    )


def cmd_tablero(args: argparse.Namespace) -> None:
    salida = Path(args.salida)
    salida.write_text(generar_tablero(_almacen(args), args.titulo, args.desde, args.hasta), encoding="utf-8")
    print(f"Tablero: {salida.resolve()}")


def cmd_prompts(args: argparse.Namespace) -> None:
    for nombre, versiones in comparar_prompts(_almacen(args), args.nombre).items():
        print(f"\n{nombre}")
        filas = [
            {**v, "puntuaciones": ", ".join(f"{k}={p['promedio']:.2f}" for k, p in v["puntuaciones"].items())}
            for v in versiones
        ]
        print(
            _tabla(
                filas,
                [
                    "version",
                    "etiqueta",
                    "llamadas",
                    "entrada_prom",
                    "salida_prom",
                    "costo_prom",
                    "latencia_prom",
                    "tasa_error",
                    "puntuaciones",
                ],
            )
        )


def cmd_traza(args: argparse.Namespace) -> None:
    a = _almacen(args)
    if not args.id:
        print(
            _tabla(
                trazas_recientes(a, args.limite, args.errores),
                ["id", "nombre", "agente", "marca", "inicio", "estado", "llamadas", "costo"],
            )
        )
        return
    print(json.dumps(arbol_traza(a, args.id), ensure_ascii=False, indent=2, default=str))


def cmd_demo(args: argparse.Namespace) -> None:
    from .demo import poblar_demo

    n = poblar_demo(args.db, dias=args.dias)
    print(f"Base de demostración con {n} trazas en {args.db}. Ahora: observatorio tablero --db {args.db}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="observatorio", description="Observabilidad para agentes de IA")
    p.add_argument("--db", default=DB, help="ruta de la base SQLite (o OBSERVATORIO_DB)")
    sub = p.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("resumen", help="totales y tabla por agente, marca, nombre o día")
    s.add_argument("--por", default="agente", choices=["agente", "marca", "nombre", "dia"])
    s.add_argument("--desde")
    s.add_argument("--hasta")
    s.set_defaults(func=cmd_resumen)

    s = sub.add_parser("tablero", help="genera el tablero HTML")
    s.add_argument("--salida", default="tablero.html")
    s.add_argument("--titulo", default="Observatorio de agentes")
    s.add_argument("--desde")
    s.add_argument("--hasta")
    s.set_defaults(func=cmd_tablero)

    s = sub.add_parser("prompts", help="compara las versiones de los prompts")
    s.add_argument("nombre", nargs="?")
    s.set_defaults(func=cmd_prompts)

    s = sub.add_parser("traza", help="lista trazas recientes o muestra una con sus spans y llamadas")
    s.add_argument("id", nargs="?")
    s.add_argument("--limite", type=int, default=20)
    s.add_argument("--errores", action="store_true")
    s.set_defaults(func=cmd_traza)

    s = sub.add_parser("demo", help="crea una base con datos sintéticos para ver el tablero")
    s.add_argument("--dias", type=int, default=21)
    s.set_defaults(func=cmd_demo)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
