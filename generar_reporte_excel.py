# -*- coding: utf-8 -*-
"""Genera el reporte Excel para el cliente (engagement + activaciones).

Uso rapido:
    .venv/Scripts/python.exe generar_reporte_excel.py --copia-descargas

El reporte incluye:
- Hoja "Resumen": totales, hora que iniciamos, hora que terminamos y resumen
  de las activaciones.
- Hoja "Pedido": las publicaciones con las cantidades contratadas (likes,
  retweets, comentarios y vistas).
- Hoja "Activaciones": SOLO las acciones exitosas registradas en la BD local
  (posts y citas) del periodo indicado.
- Hoja "Por día": desglose diario con gráfico.

No incluye costos, saldo, API keys, IDs de servicio ni el nombre del
proveedor. Las horas se muestran en hora local de Ciudad de México.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime

RAIZ = os.path.dirname(os.path.abspath(__file__))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from core.reporte_excel import (  # noqa: E402
    cargar_activaciones,
    fecha_hora_texto,
    guardar_excel_reporte,
    parse_fecha_local,
    pedido_desde_cantidades,
    resumen_activaciones,
    resumen_pedido,
)

try:
    from web.operaciones.jap import LINKS_REDAMLO
except Exception:  # pragma: no cover - respaldo si Streamlit no esta disponible
    LINKS_REDAMLO = [
        "https://x.com/RedAMLOmx/status/2125500199543898152",
        "https://x.com/RedAMLOmx/status/2125500339696640417",
        "https://x.com/RedAMLOmx/status/2125500461528539401",
        "https://x.com/RedAMLOmx/status/2125500091960094754",
        "https://x.com/RedAMLOmx/status/2125499942428905728",
        "https://x.com/RedAMLOmx/status/2125499768696660191",
        "https://x.com/RedAMLOmx/status/2125501345058697341",
        "https://x.com/RedAMLOmx/status/2125501157942477153",
        "https://x.com/RedAMLOmx/status/2125501622289580155",
        "https://x.com/RedAMLOmx/status/2125502290547134673",
        "https://x.com/RedAMLOmx/status/2125502501663183059",
        "https://x.com/RedAMLOmx/status/2125502676150423878",
        "https://x.com/RedAMLOmx/status/2125503141340663884",
        "https://x.com/RedAMLOmx/status/2125675678301319500",
        "https://x.com/RedAMLOmx/status/2125676625668772181",
        "https://x.com/RedAMLOmx/status/2125678630961660063",
        "https://x.com/RedAMLOmx/status/2125679250619654423",
        "https://x.com/RedAMLOmx/status/2125682537393787196",
    ]


def _links_de_texto(valor: str) -> list:
    """Acepta una ruta, links separados por comas o una lista por lineas."""
    texto = str(valor or "").strip()
    if not texto:
        return list(LINKS_REDAMLO)
    if os.path.isfile(texto):
        with open(texto, "r", encoding="utf-8", errors="replace") as archivo:
            lineas = [linea.strip() for linea in archivo if linea.strip()]
    elif "\n" in texto:
        lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    else:
        lineas = [parte.strip() for parte in texto.split(",") if parte.strip()]
    return lineas


def _inicio_por_defecto() -> datetime | None:
    """Hora de registro del pedido: mtime del reporte manual, si existe."""
    candidatos = [
        os.path.join(
            os.path.expanduser("~"),
            "Downloads",
            "reporte-MANUAL-2026-11-27.csv",
        ),
        os.path.join(
            os.path.expanduser("~"),
            "Downloads",
            "reporte-MANUAL-2026-11-27.html",
        ),
    ]
    for ruta in candidatos:
        try:
            if os.path.isfile(ruta):
                return datetime.fromtimestamp(os.path.getmtime(ruta))
        except Exception:
            continue
    return None


def _resumen_texto(datos: dict) -> str:
    lineas = [
        "Reporte generado: " + datos["ruta"],
        f"Pedido: {datos['publicaciones']} publicaciones, "
        f"{datos['total_acciones']:,} acciones",
        f"Hora que iniciamos: {datos['inicio']}",
        f"Hora que terminamos: {datos['fin']}",
        f"Activaciones exitosas: {datos['activaciones']}",
    ]
    if datos.get("copia"):
        lineas.append("Copia en: " + datos["copia"])
    return "\n".join(lineas)


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Genera el Excel del reporte de acciones (cliente).",
    )
    parser.add_argument("--salida", default="", help="Ruta del .xlsx de salida.")
    parser.add_argument("--cliente", default="RedAMLOmx", help="Nombre del cliente.")
    parser.add_argument(
        "--campana", default="Difusión en X", help="Nombre de la campaña."
    )
    parser.add_argument("--folio", default="MWX-2026-11-27", help="Folio del reporte.")
    parser.add_argument(
        "--inicio",
        default="",
        help="Hora local de inicio (ej. '2026-11-27 01:44').",
    )
    parser.add_argument(
        "--fin",
        default="",
        help="Hora local de fin. Si se omite, se usa la última activación.",
    )
    parser.add_argument(
        "--links",
        default="",
        help="Archivo o links separados por comas. Por defecto, los 18 de RedAMLOmx.",
    )
    parser.add_argument("--likes", type=int, default=50, help="Me gusta por publicación.")
    parser.add_argument("--rts", type=int, default=10, help="Retweets por publicación.")
    parser.add_argument(
        "--comments", type=int, default=5, help="Comentarios por publicación."
    )
    parser.add_argument("--views", type=int, default=500, help="Vistas por publicación.")
    parser.add_argument(
        "--followers", type=int, default=0, help="Seguidores nuevos (opcional)."
    )
    parser.add_argument(
        "--perfil", default="", help="Perfil para el pedido de seguidores (opcional)."
    )
    parser.add_argument(
        "--desde", default="2026-11-11", help="Fecha local inicial de las activaciones."
    )
    parser.add_argument(
        "--hasta", default="2026-11-27", help="Fecha local final de las activaciones."
    )
    parser.add_argument(
        "--sin-activaciones",
        action="store_true",
        help="Genera el reporte solo con el pedido de engagement.",
    )
    parser.add_argument(
        "--copia-descargas",
        action="store_true",
        help="Copia el .xlsx a la carpeta Descargas del usuario.",
    )
    parser.add_argument(
        "--notas", default="", help="Texto de notas para el reporte."
    )
    parser.add_argument("--json", action="store_true", help="Salida JSON.")
    args = parser.parse_args(argv)

    links = _links_de_texto(args.links)
    pedido = pedido_desde_cantidades(
        links,
        likes=args.likes,
        retweets=args.rts,
        comments=args.comments,
        views=args.views,
        followers=args.followers,
        perfil=args.perfil,
    )
    activaciones = (
        []
        if args.sin_activaciones
        else cargar_activaciones(args.desde, args.hasta, tipos=("post", "cita", "activacion"))
    )
    resumen_p = resumen_pedido(pedido)
    resumen_a = resumen_activaciones(activaciones)
    inicio = args.inicio or _inicio_por_defecto()
    fin = args.fin or resumen_a.get("ultima")
    inicio_dt = parse_fecha_local(inicio)
    fin_dt = parse_fecha_local(fin)
    if fin_dt is None:
        fin_dt = resumen_a.get("ultima")

    if not args.salida:
        fecha_nombre = (
            fin_dt.strftime("%Y-%m-%d")
            if isinstance(fin_dt, datetime)
            else datetime.now().strftime("%Y-%m-%d")
        )
        args.salida = os.path.join(
            RAIZ, "data", "reportes", f"Reporte_Acciones_MWX_{fecha_nombre}.xlsx"
        )

    resultado = guardar_excel_reporte(
        args.salida,
        pedido,
        activaciones,
        cliente=args.cliente,
        campana=args.campana,
        folio=args.folio,
        inicio=inicio_dt,
        fin=fin_dt,
        notas=args.notas,
    )
    if not resultado.get("ok"):
        mensaje = "No se pudo generar el Excel: " + str(resultado.get("error") or "")
        if args.json:
            print(json.dumps({"ok": False, "error": mensaje}, ensure_ascii=False))
        else:
            print(mensaje, file=sys.stderr)
        return 1

    copia = ""
    if args.copia_descargas:
        try:
            descargas = os.path.join(os.path.expanduser("~"), "Downloads")
            if os.path.isdir(descargas):
                destino = os.path.join(
                    descargas,
                    os.path.basename(resultado["ruta"]),
                )
                shutil.copy2(resultado["ruta"], destino)
                copia = destino
        except Exception as error:
            copia = "no se pudo copiar: " + str(error)

    datos = {
        "ok": True,
        "ruta": resultado["ruta"],
        "copia": copia,
        "bytes": resultado.get("bytes", 0),
        "publicaciones": resumen_p["publicaciones"],
        "total_acciones": resumen_p["total_acciones"],
        "likes": resumen_p["totales"]["likes"],
        "retweets": resumen_p["totales"]["retweets"],
        "comments": resumen_p["totales"]["comments"],
        "views": resumen_p["totales"]["views"],
        "activaciones": resumen_a["total"],
        "posts": resumen_a["posts"],
        "citas": resumen_a["citas"],
        "inicio": fecha_hora_texto(inicio_dt),
        "fin": fecha_hora_texto(fin_dt),
    }
    if args.json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
    else:
        print(_resumen_texto(datos))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
