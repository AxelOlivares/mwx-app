# -*- coding: utf-8 -*-
"""Reporte Excel para el CLIENTE: pedido de engagement + activaciones exitosas.

El documento se presenta como un reporte de MW Group. No incluye costos,
saldo, API keys, IDs de servicio, nombres de proveedores ni datos internos:
solo las publicaciones, las cantidades contratadas y las acciones realizadas.
Las horas se muestran en hora local de Ciudad de Mexico (UTC-6, sin horario de
verano desde 2022).

Contrato publico (defensivo: las funciones de carga nunca lanzan)
------------------------------------------------------------------
- ``pedido_desde_cantidades(links, likes, retweets, comments, views, followers)``
- ``cargar_activaciones(desde=None, hasta=None, tipos=...)``
- ``resumen_pedido(pedido)``
- ``resumen_activaciones(activaciones)``
- ``construir_excel_reporte(pedido, activaciones, ...) -> bytes``
- ``guardar_excel_reporte(...) -> dict``

El Excel se genera con ``openpyxl`` (ya requerido por el proyecto).
"""
from __future__ import annotations

import io
import os
from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

__all__ = [
    "pedido_desde_cantidades",
    "cargar_activaciones",
    "resumen_pedido",
    "resumen_activaciones",
    "construir_excel_reporte",
    "guardar_excel_reporte",
    "parse_fecha_local",
]

# America/Mexico_City: UTC-6 todo el ano desde 2022.
OFFSET_LOCAL = timedelta(hours=-6)

TIPOS_PEDIDO = ("likes", "retweets", "comments", "views", "followers")
TIPOS_PUBLICACION = ("likes", "retweets", "comments", "views")
ETIQUETAS_PEDIDO = {
    "likes": "Me gusta",
    "retweets": "Retweets",
    "comments": "Comentarios",
    "views": "Vistas",
    "followers": "Seguidores",
}
ETIQUETAS_ACTIVACION = {
    "post": "Post",
    "cita": "Cita (RT con cita)",
    "comentario": "Comentario",
    "reply": "Respuesta",
    "rt": "Retweet",
    "like": "Me gusta",
    "activacion": "Activación",
    "mantenimiento": "Mantenimiento",
    "reportar": "Reporte",
    "hilo": "Hilo",
    "calentamiento": "Calentamiento",
}

# Paleta del reporte.
AZUL = "0F172A"
AZUL_MEDIO = "1E3A8A"
AZUL_CLARO = "DBEAFE"
AZUL_ACENTO = "1D4ED8"
VERDE_CLARO = "DCFCE7"
VERDE_TEXTO = "166534"
GRIS = "F8FAFC"
GRIS_MEDIO = "F1F5F9"
GRIS_BORDE = "E2E8F0"
GRIS_TEXTO = "475569"
BLANCO = "FFFFFF"

MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


# --------------------------------------------------------------------------- #
# Utilidades de fechas / numeros
# --------------------------------------------------------------------------- #
def _a_int(valor: Any) -> int:
    """Entero no negativo tolerante (nunca lanza)."""
    try:
        if valor is None or valor == "":
            return 0
        return max(0, int(float(str(valor).strip())))
    except Exception:
        return 0


def _a_local(valor: Any) -> Optional[datetime]:
    """Convierte una fecha UTC de la BD a hora local (naive)."""
    if valor is None:
        return None
    fecha: Optional[datetime] = None
    if isinstance(valor, datetime):
        fecha = valor
    elif isinstance(valor, date):
        fecha = datetime(valor.year, valor.month, valor.day)
    else:
        texto = str(valor).strip()
        if not texto:
            return None
        try:
            fecha = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        except Exception:
            for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    fecha = datetime.strptime(texto[:19], formato)
                    break
                except Exception:
                    continue
    if fecha is None:
        return None
    if fecha.tzinfo is not None:
        fecha = fecha.astimezone(timezone.utc).replace(tzinfo=None)
    return fecha + OFFSET_LOCAL


def _parse_local(valor: Any, por_defecto: Optional[datetime] = None) -> Optional[datetime]:
    """Interpreta una fecha/hora como LOCAL (para argumentos de la CLI)."""
    if valor is None or valor == "":
        return por_defecto
    if isinstance(valor, datetime):
        resultado = valor
    elif isinstance(valor, date):
        resultado = datetime(valor.year, valor.month, valor.day)
    else:
        texto = str(valor).strip()
        resultado = None
        for formato in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y",
            "%Y-%m-%d",
        ):
            try:
                resultado = datetime.strptime(texto, formato)
                break
            except Exception:
                continue
        if resultado is None:
            try:
                resultado = datetime.fromisoformat(texto)
            except Exception:
                return por_defecto
    if isinstance(resultado, datetime) and resultado.tzinfo is not None:
        resultado = resultado.astimezone(timezone.utc).replace(tzinfo=None) + OFFSET_LOCAL
    return resultado


# Alias publico para la CLI y futuros consumidores.
parse_fecha_local = _parse_local


def fecha_texto(valor: Optional[datetime]) -> str:
    return valor.strftime("%d/%m/%Y") if valor else ""


def hora_texto(valor: Optional[datetime]) -> str:
    return valor.strftime("%H:%M") if valor else ""


def fecha_hora_texto(valor: Optional[datetime]) -> str:
    return valor.strftime("%d/%m/%Y %H:%M") if valor else ""


def _resultado_activacion(tipo: Any) -> str:
    clave = str(tipo or "").strip().lower()
    if clave in ETIQUETAS_ACTIVACION:
        return ETIQUETAS_ACTIVACION[clave]
    return clave.replace("_", " ").capitalize() or "Acción"


# --------------------------------------------------------------------------- #
# Datos del pedido
# --------------------------------------------------------------------------- #
def pedido_desde_cantidades(
    links: Sequence[Any],
    likes: int = 0,
    retweets: int = 0,
    comments: int = 0,
    views: int = 0,
    followers: int = 0,
    perfil: str = "",
) -> List[Dict[str, Any]]:
    """Acciones de un pedido a partir de los enlaces y las cantidades.

    Devuelve una lista de ``{"tipo","link","cantidad","exito": True}``.
    Deduplica enlaces conservando el orden y omite cantidades en 0.
    """
    enlaces: List[str] = []
    vistos = set()
    for link in links or []:
        texto = str(link or "").strip()
        if not texto or texto in vistos:
            continue
        vistos.add(texto)
        enlaces.append(texto)
    cantidades = {
        "likes": _a_int(likes),
        "retweets": _a_int(retweets),
        "comments": _a_int(comments),
        "views": _a_int(views),
    }
    pedido: List[Dict[str, Any]] = []
    for tipo in TIPOS_PUBLICACION:
        cantidad = cantidades[tipo]
        if cantidad <= 0:
            continue
        for link in enlaces:
            pedido.append(
                {"tipo": tipo, "link": link, "cantidad": cantidad, "exito": True}
            )
    seguidores = _a_int(followers)
    if seguidores > 0:
        pedido.append(
            {
                "tipo": "followers",
                "link": str(perfil or "").strip(),
                "cantidad": seguidores,
                "exito": True,
            }
        )
    return pedido


def resumen_pedido(pedido: Iterable[Any]) -> Dict[str, Any]:
    """Agrega un pedido por publicacion y por tipo de accion."""
    por_link: "OrderedDict[str, Dict[str, int]]" = OrderedDict()
    totales = {tipo: 0 for tipo in TIPOS_PEDIDO}
    for accion in pedido or []:
        if not isinstance(accion, dict):
            continue
        tipo = str(accion.get("tipo") or "").strip().lower()
        if tipo not in TIPOS_PEDIDO:
            continue
        cantidad = _a_int(accion.get("cantidad"))
        if cantidad <= 0:
            continue
        totales[tipo] += cantidad
        link = str(accion.get("link") or "").strip()
        if tipo == "followers" or not link:
            continue
        fila = por_link.setdefault(link, {t: 0 for t in TIPOS_PUBLICACION})
        fila[tipo] += cantidad
    publicaciones = len(por_link)
    total_acciones = sum(totales.values())
    return {
        "por_link": por_link,
        "publicaciones": publicaciones,
        "totales": totales,
        "total_acciones": total_acciones,
        "total_por_publicacion": sum(
            sum(fila.values()) for fila in por_link.values()
        ),
    }


# --------------------------------------------------------------------------- #
# Activaciones exitosas
# --------------------------------------------------------------------------- #
def cargar_activaciones(
    desde: Any = None,
    hasta: Any = None,
    tipos: Sequence[str] = ("post", "cita", "activacion"),
) -> List[Dict[str, Any]]:
    """Acciones exitosas de la BD local en el rango de fechas local.

    ``desde``/``hasta`` son fechas u horas locales (inclusive). Sin rango,
    devuelve todas las exitosas de los tipos pedidos. Nunca lanza: si la BD
    falla devuelve ``[]``.
    """
    try:
        from core.database import get_db_session
        from core.models import RegistroAccion

        desde_dt = _parse_local(desde)
        hasta_dt = _parse_local(hasta)
        with get_db_session() as db:
            consulta = db.query(RegistroAccion).filter(
                RegistroAccion.estado.in_(("exito", "exitoso", "ok"))
            )
            if desde_dt:
                # Se amplia el rango en UTC y se filtra fino en local.
                consulta = consulta.filter(
                    RegistroAccion.fecha >= desde_dt + timedelta(hours=6) - timedelta(days=1)
                )
            if hasta_dt:
                consulta = consulta.filter(
                    RegistroAccion.fecha <= hasta_dt + timedelta(hours=6) + timedelta(days=2)
                )
            filas = consulta.order_by(RegistroAccion.fecha.asc()).all()
        tipos_normalizados = {str(t).strip().lower() for t in (tipos or ())}
        salida: List[Dict[str, Any]] = []
        for fila in filas:
            fecha_local = _a_local(getattr(fila, "fecha", None))
            if fecha_local is None:
                continue
            if desde_dt and fecha_local.date() < desde_dt.date():
                continue
            if hasta_dt and fecha_local.date() > hasta_dt.date():
                continue
            tipo = str(getattr(fila, "tipo", "") or "").strip().lower()
            if tipos_normalizados and tipo not in tipos_normalizados:
                continue
            salida.append(
                {
                    "fecha": fecha_local,
                    "usuario": str(getattr(fila, "usuario", "") or ""),
                    "tipo": tipo,
                    "url": str(getattr(fila, "url_publicacion", "") or ""),
                    "resultado": _resultado_activacion(tipo),
                    "detalle": str(getattr(fila, "detalle", "") or ""),
                }
            )
        return salida
    except Exception:
        return []


def resumen_activaciones(activaciones: Iterable[Any]) -> Dict[str, Any]:
    """Totales y desglose diario de las activaciones exitosas."""
    lista = [a for a in (activaciones or []) if isinstance(a, dict)]
    por_tipo = Counter(str(a.get("tipo") or "") for a in lista)
    por_dia: "OrderedDict[date, Counter]" = OrderedDict()
    for accion in lista:
        fecha = accion.get("fecha")
        if not isinstance(fecha, datetime):
            continue
        dia = fecha.date()
        por_dia.setdefault(dia, Counter())[str(accion.get("tipo") or "")] += 1
    primera = min((a["fecha"] for a in lista if isinstance(a.get("fecha"), datetime)), default=None)
    ultima = max((a["fecha"] for a in lista if isinstance(a.get("fecha"), datetime)), default=None)
    return {
        "total": len(lista),
        "por_tipo": dict(por_tipo),
        "posts": int(por_tipo.get("post", 0)),
        "citas": int(por_tipo.get("cita", 0)),
        "otras": len(lista) - int(por_tipo.get("post", 0)) - int(por_tipo.get("cita", 0)),
        "por_dia": por_dia,
        "primera": primera,
        "ultima": ultima,
    }


# --------------------------------------------------------------------------- #
# Estilos de Excel
# --------------------------------------------------------------------------- #
def _borde(inferior: bool = True, color: str = GRIS_BORDE) -> Border:
    if not inferior:
        return Border()
    return Border(bottom=Side(style="thin", color=color))


def _llenar(celda, color: str) -> None:
    celda.fill = PatternFill("solid", fgColor=color)


def _titulo(ws, fila: int, texto: str, columnas: int = 7) -> None:
    for columna in range(1, max(1, columnas) + 1):
        _llenar(ws.cell(row=fila, column=columna), AZUL)
    celda = ws.cell(row=fila, column=1, value=texto)
    celda.font = Font(name="Calibri", size=18, bold=True, color=BLANCO)
    celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells(
        start_row=fila, start_column=1, end_row=fila, end_column=max(1, columnas)
    )


def _subtitulo(ws, fila: int, texto: str, columnas: int = 7) -> None:
    for columna in range(1, max(1, columnas) + 1):
        _llenar(ws.cell(row=fila, column=columna), AZUL)
    celda = ws.cell(row=fila, column=1, value=texto)
    celda.font = Font(name="Calibri", size=9, color="CBD5E1", italic=True)
    celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells(
        start_row=fila, start_column=1, end_row=fila, end_column=max(1, columnas)
    )


def _seccion(ws, fila: int, texto: str, columnas: int = 7) -> None:
    for columna in range(1, max(1, columnas) + 1):
        _llenar(ws.cell(row=fila, column=columna), AZUL_CLARO)
    celda = ws.cell(row=fila, column=1, value=texto)
    celda.font = Font(name="Calibri", size=11, bold=True, color=AZUL)
    celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells(
        start_row=fila, start_column=1, end_row=fila, end_column=max(1, columnas)
    )


def _encabezado_tabla(ws, fila: int, valores: Sequence[str], columnas: int) -> None:
    for indice, valor in enumerate(valores, start=1):
        celda = ws.cell(row=fila, column=indice, value=valor)
        celda.font = Font(name="Calibri", size=10, bold=True, color=BLANCO)
        celda.fill = PatternFill("solid", fgColor=AZUL_MEDIO)
        celda.alignment = Alignment(
            horizontal="center" if indice > 1 else "left", vertical="center"
        )
        celda.border = _borde(color=AZUL_MEDIO)


def _celda_meta(ws, fila: int, etiqueta: str, valor: Any) -> None:
    celda_etiqueta = ws.cell(row=fila, column=2, value=etiqueta)
    celda_etiqueta.font = Font(name="Calibri", size=10, bold=True, color=GRIS_TEXTO)
    celda_valor = ws.cell(row=fila, column=3, value=valor)
    celda_valor.font = Font(name="Calibri", size=10, color=AZUL)
    celda_valor.alignment = Alignment(horizontal="left")


def _formato_fecha(ws, fila: int, columna: int, formato: str = "dd/mm/yyyy") -> None:
    ws.cell(row=fila, column=columna).number_format = formato
    ws.cell(row=fila, column=columna).alignment = Alignment(horizontal="center")


def _anchos(ws, anchos: Dict[str, int]) -> None:
    for columna, ancho in anchos.items():
        ws.column_dimensions[columna].width = ancho


# --------------------------------------------------------------------------- #
# Constructor del Excel
# --------------------------------------------------------------------------- #
def construir_excel_reporte(
    pedido: Iterable[Any],
    activaciones: Iterable[Any],
    *,
    cliente: str = "",
    campana: str = "",
    folio: str = "",
    inicio: Any = None,
    fin: Any = None,
    notas: str = "",
) -> bytes:
    """Genera el .xlsx en memoria y devuelve los bytes.

    ``pedido`` es una lista de acciones (``tipo``/``link``/``cantidad``) y
    ``activaciones`` la salida de :func:`cargar_activaciones`. ``inicio`` y
    ``fin`` se interpretan como hora LOCAL. Si ``fin`` no se indica, se usa la
    ultima activacion registrada. Nunca incluye costos ni datos del proveedor.
    """
    pedido_lista = [p for p in (pedido or []) if isinstance(p, dict)]
    activaciones_lista = [a for a in (activaciones or []) if isinstance(a, dict)]
    pedido_resumen = resumen_pedido(pedido_lista)
    activaciones_resumen = resumen_activaciones(activaciones_lista)
    inicio_dt = _parse_local(inicio)
    fin_dt = _parse_local(fin) or activaciones_resumen.get("ultima")
    if inicio_dt is None:
        inicio_dt = activaciones_resumen.get("primera") or datetime.now()
    if fin_dt is None:
        fin_dt = inicio_dt

    wb = Workbook()
    wb.properties.creator = "MW Group"
    wb.properties.title = "Reporte de acciones realizadas"
    wb.properties.subject = "Reporte de engagement y activaciones"
    wb.properties.description = "Documento para el cliente."

    # ------------------------------------------------------------------ #
    # Hoja 1: Resumen
    # ------------------------------------------------------------------ #
    ws = wb.active
    ws.title = "Resumen"
    ws.sheet_view.showGridLines = False
    _anchos(ws, {"A": 3, "B": 24, "C": 20, "D": 20, "E": 20, "F": 20, "G": 20, "H": 10})
    for fila in range(1, 4):
        for columna in range(2, 9):
            _llenar(ws.cell(row=fila, column=columna), AZUL)
    ws.merge_cells("B1:H1")
    ws.merge_cells("B2:H2")
    ws.merge_cells("B3:H3")
    ws["B1"].value = "MW GROUP"
    ws["B2"].value = "Reporte de acciones realizadas"
    ws["B3"].value = "Documento para el cliente"
    for celda, fuente, color in (
        (ws["B1"], Font(size=22, bold=True, color=BLANCO), AZUL),
        (ws["B2"], Font(size=14, bold=True, color=BLANCO), AZUL),
        (ws["B3"], Font(size=9, italic=True, color="CBD5E1"), AZUL),
    ):
        celda.font = fuente
        celda.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 40
    ws.row_dimensions[2].height = 24

    _celda_meta(ws, 5, "Cliente", cliente or "—")
    ws.cell(row=5, column=5, value="Fecha del reporte").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    fecha_gen = fin_dt or datetime.now()
    ws.cell(row=5, column=6, value=fecha_gen.date()).number_format = "dd/mm/yyyy"
    ws.cell(row=5, column=6).font = Font(size=10, color=AZUL)
    _celda_meta(ws, 6, "Campaña", campana or "—")
    ws.cell(row=6, column=5, value="Folio").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    ws.cell(row=6, column=6, value=folio or "—").font = Font(size=10, color=AZUL)

    _seccion(ws, 8, "Cronología", 8)
    etiquetas_tiempo = (
        (9, "Hora que iniciamos el pedido", inicio_dt),
        (10, "Hora que terminamos la campaña", fin_dt),
    )
    for fila, etiqueta, valor in etiquetas_tiempo:
        ws.cell(row=fila, column=2, value=etiqueta).font = Font(
            size=10, bold=True, color=GRIS_TEXTO
        )
        celda = ws.cell(row=fila, column=3, value=valor)
        celda.number_format = "dd/mm/yyyy hh:mm"
        celda.font = Font(size=12, bold=True, color=AZUL_ACENTO)
        celda.alignment = Alignment(horizontal="left")
        _llenar(celda, GRIS_MEDIO)
        ws.merge_cells(start_row=fila, start_column=3, end_row=fila, end_column=4)
    ws.cell(row=9, column=6, value="Primera activación").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    primera = activaciones_resumen.get("primera")
    celda = ws.cell(row=9, column=7, value=primera)
    celda.number_format = "dd/mm/yyyy hh:mm"
    celda.font = Font(size=10, color=AZUL)
    ws.cell(row=10, column=6, value="Última activación").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    ultima = activaciones_resumen.get("ultima")
    celda = ws.cell(row=10, column=7, value=ultima)
    celda.number_format = "dd/mm/yyyy hh:mm"
    celda.font = Font(size=10, color=AZUL)

    _seccion(ws, 12, "Acciones contratadas", 8)
    encabezados = ["Publicaciones", "Me gusta", "Retweets", "Comentarios", "Vistas", "Total de acciones"]
    for indice, texto in enumerate(encabezados, start=2):
        celda = ws.cell(row=13, column=indice, value=texto)
        celda.font = Font(size=9, bold=True, color=GRIS_TEXTO)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        _llenar(celda, GRIS_MEDIO)
    valores = [
        pedido_resumen["publicaciones"],
        pedido_resumen["totales"]["likes"],
        pedido_resumen["totales"]["retweets"],
        pedido_resumen["totales"]["comments"],
        pedido_resumen["totales"]["views"],
        pedido_resumen["total_acciones"],
    ]
    for indice, valor in enumerate(valores, start=2):
        celda = ws.cell(row=14, column=indice, value=int(valor))
        celda.font = Font(size=18, bold=True, color=AZUL)
        celda.alignment = Alignment(horizontal="center", vertical="center")
        celda.number_format = "#,##0"
        celda.border = _borde()
        _llenar(celda, BLANCO)
    ws.row_dimensions[13].height = 30
    ws.row_dimensions[14].height = 34

    _seccion(ws, 16, "Activaciones orgánicas", 8)
    encabezados_act = ["Total de acciones", "Posts", "Citas", "Otras acciones"]
    for indice, texto in enumerate(encabezados_act, start=2):
        celda = ws.cell(row=17, column=indice, value=texto)
        celda.font = Font(size=9, bold=True, color=GRIS_TEXTO)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        _llenar(celda, VERDE_CLARO)
    valores_act = [
        activaciones_resumen["total"],
        activaciones_resumen["posts"],
        activaciones_resumen["citas"],
        activaciones_resumen["otras"],
    ]
    for indice, valor in enumerate(valores_act, start=2):
        celda = ws.cell(row=18, column=indice, value=int(valor))
        celda.font = Font(size=15, bold=True, color=VERDE_TEXTO)
        celda.alignment = Alignment(horizontal="center", vertical="center")
        celda.number_format = "#,##0"
        celda.border = _borde()
    ws.row_dimensions[17].height = 26
    ws.row_dimensions[18].height = 30

    _seccion(ws, 20, "Notas", 8)
    texto_notas = notas or (
        "Reporte de acciones realizadas. Las publicaciones incluidas son las "
        "que recibieron las acciones contratadas y las activaciones exitosas "
        "registradas en el periodo. Las horas se muestran en hora local de "
        "Ciudad de México (UTC-6); el fin corresponde a la última acción "
        "registrada. No se incluye información interna."
    )
    celda = ws.cell(row=21, column=2, value=texto_notas)
    ws.merge_cells(start_row=21, start_column=2, end_row=23, end_column=8)
    celda.font = Font(size=10, color=GRIS_TEXTO)
    celda.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    ws.row_dimensions[21].height = 18

    ws.merge_cells("B26:H26")
    ws["B26"].value = "Reporte generado por MW Group"
    ws["B26"].font = Font(size=9, italic=True, color="94A3B8")
    ws["B26"].alignment = Alignment(horizontal="left")

    # ------------------------------------------------------------------ #
    # Hoja 2: Pedido
    # ------------------------------------------------------------------ #
    ws2 = wb.create_sheet("Pedido")
    ws2.sheet_view.showGridLines = False
    _anchos(ws2, {"A": 5, "B": 64, "C": 12, "D": 12, "E": 14, "F": 12, "G": 12})
    _titulo(ws2, 1, "Pedido de engagement", 7)
    _subtitulo(ws2, 2, "Detalle de las acciones contratadas por publicación", 7)
    _celda_meta(ws2, 4, "Folio", folio or "—")
    _celda_meta(ws2, 5, "Cliente", cliente or "—")
    ws2.cell(row=4, column=5, value="Hora que iniciamos el pedido").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    celda = ws2.cell(row=4, column=6, value=inicio_dt)
    celda.number_format = "dd/mm/yyyy hh:mm"
    celda.font = Font(size=10, bold=True, color=AZUL_ACENTO)
    ws2.cell(row=5, column=5, value="Hora que terminamos la campaña").font = Font(
        size=10, bold=True, color=GRIS_TEXTO
    )
    celda = ws2.cell(row=5, column=6, value=fin_dt)
    celda.number_format = "dd/mm/yyyy hh:mm"
    celda.font = Font(size=10, bold=True, color=AZUL_ACENTO)

    encabezados_pedido = ["#", "Publicación", "Me gusta", "Retweets", "Comentarios", "Vistas", "Total"]
    _encabezado_tabla(ws2, 7, encabezados_pedido, 7)
    fila = 8
    for indice, (link, acciones) in enumerate(pedido_resumen["por_link"].items(), start=1):
        ws2.cell(row=fila, column=1, value=indice).alignment = Alignment(horizontal="center")
        celda_link = ws2.cell(row=fila, column=2, value=link)
        celda_link.hyperlink = link
        celda_link.font = Font(size=10, color=AZUL_ACENTO, underline="single")
        for columna, tipo in (
            (3, "likes"),
            (4, "retweets"),
            (5, "comments"),
            (6, "views"),
        ):
            celda = ws2.cell(row=fila, column=columna, value=int(acciones.get(tipo, 0)))
            celda.number_format = "#,##0"
            celda.alignment = Alignment(horizontal="center")
        celda_total = ws2.cell(row=fila, column=7, value=int(sum(acciones.values())))
        celda_total.number_format = "#,##0"
        celda_total.font = Font(size=10, bold=True, color=AZUL)
        celda_total.alignment = Alignment(horizontal="center")
        for columna in range(1, 8):
            ws2.cell(row=fila, column=columna).border = _borde()
            if indice % 2 == 0:
                _llenar(ws2.cell(row=fila, column=columna), GRIS)
        fila += 1
    ultima_fila_pedido = fila - 1
    ws2.cell(row=fila, column=2, value="Total").font = Font(size=10, bold=True, color=BLANCO)
    totales_pedido = pedido_resumen["totales"]
    valores_totales = [
        None,
        None,
        totales_pedido["likes"],
        totales_pedido["retweets"],
        totales_pedido["comments"],
        totales_pedido["views"],
        pedido_resumen["total_por_publicacion"],
    ]
    for columna, valor in enumerate(valores_totales, start=1):
        celda = ws2.cell(row=fila, column=columna, value=valor)
        celda.font = Font(size=11, bold=True, color=BLANCO)
        celda.fill = PatternFill("solid", fgColor=AZUL_MEDIO)
        celda.alignment = Alignment(horizontal="center" if columna > 2 else "left")
        if isinstance(valor, int):
            celda.number_format = "#,##0"
    if pedido_resumen["publicaciones"]:
        ws2.auto_filter.ref = f"A7:G{ultima_fila_pedido}"
        ws2.freeze_panes = "A8"
    if totales_pedido["followers"]:
        ws2.cell(
            row=fila + 2,
            column=2,
            value=f"Seguidores nuevos: {totales_pedido['followers']:,}",
        ).font = Font(size=10, bold=True, color=AZUL)
    ws2.cell(row=fila + 3, column=2, value="Acciones realizadas").font = Font(
        size=9, italic=True, color="94A3B8"
    )

    # ------------------------------------------------------------------ #
    # Hoja 3: Activaciones
    # ------------------------------------------------------------------ #
    ws3 = wb.create_sheet("Activaciones")
    ws3.sheet_view.showGridLines = False
    _anchos(ws3, {"A": 12, "B": 8, "C": 26, "D": 20, "E": 74, "F": 14})
    _titulo(ws3, 1, "Activaciones", 6)
    _subtitulo(ws3, 2, "Publicaciones, citas y acciones exitosas registradas", 6)
    ws3.cell(row=4, column=1, value="Periodo").font = Font(size=10, bold=True, color=GRIS_TEXTO)
    periodo = ""
    if activaciones_resumen.get("primera") and activaciones_resumen.get("ultima"):
        periodo = (
            f"{fecha_texto(activaciones_resumen['primera'])} a "
            f"{fecha_texto(activaciones_resumen['ultima'])}"
        )
    ws3.cell(row=4, column=2, value=periodo or "—").font = Font(size=10, color=AZUL)
    ws3.merge_cells(start_row=4, start_column=2, end_row=4, end_column=3)
    ws3.cell(row=4, column=4, value="Total de acciones").font = Font(size=10, bold=True, color=GRIS_TEXTO)
    celda = ws3.cell(row=4, column=5, value=activaciones_resumen["total"])
    celda.font = Font(size=10, bold=True, color=VERDE_TEXTO)
    celda.number_format = "#,##0"
    encabezados_act = ["Fecha", "Hora", "Cuenta", "Acción", "Publicación", "Resultado"]
    _encabezado_tabla(ws3, 6, encabezados_act, 6)
    fila = 7
    for indice, accion in enumerate(activaciones_lista):
        fecha = accion.get("fecha")
        celda = ws3.cell(row=fila, column=1, value=fecha.date() if isinstance(fecha, datetime) else None)
        celda.number_format = "dd/mm/yyyy"
        celda.alignment = Alignment(horizontal="center")
        celda_hora = ws3.cell(row=fila, column=2, value=fecha.time() if isinstance(fecha, datetime) else None)
        celda_hora.number_format = "hh:mm"
        celda_hora.alignment = Alignment(horizontal="center")
        ws3.cell(row=fila, column=3, value=str(accion.get("usuario") or "")).font = Font(size=9)
        ws3.cell(row=fila, column=4, value=str(accion.get("resultado") or "Acción")).font = Font(size=9)
        url = str(accion.get("url") or "").strip()
        celda_url = ws3.cell(row=fila, column=5, value=url or "—")
        if url.startswith("http"):
            celda_url.hyperlink = url
            celda_url.font = Font(size=9, color=AZUL_ACENTO, underline="single")
        else:
            celda_url.font = Font(size=9, color="94A3B8")
        ws3.cell(row=fila, column=6, value="Realizado").font = Font(
            size=9, bold=True, color=VERDE_TEXTO
        )
        for columna in range(1, 7):
            ws3.cell(row=fila, column=columna).border = _borde()
            if indice % 2 == 1:
                _llenar(ws3.cell(row=fila, column=columna), GRIS)
        fila += 1
    ultima_fila_act = fila - 1
    if activaciones_lista:
        ws3.auto_filter.ref = f"A6:F{ultima_fila_act}"
        ws3.freeze_panes = "A7"
    ws3.cell(row=fila + 1, column=1, value="Acciones realizadas").font = Font(
        size=9, italic=True, color="94A3B8"
    )

    # ------------------------------------------------------------------ #
    # Hoja 4: Por dia
    # ------------------------------------------------------------------ #
    ws4 = wb.create_sheet("Por día")
    ws4.sheet_view.showGridLines = False
    _anchos(ws4, {"A": 16, "B": 12, "C": 12, "D": 14, "E": 12})
    _titulo(ws4, 1, "Resumen por día", 5)
    _subtitulo(ws4, 2, "Acciones exitosas registradas por fecha", 5)
    _encabezado_tabla(ws4, 4, ["Día", "Posts", "Citas", "Otras", "Total"], 5)
    fila = 5
    totales_dia = Counter()
    for dia, conteo in activaciones_resumen["por_dia"].items():
        posts = int(conteo.get("post", 0))
        citas = int(conteo.get("cita", 0))
        otras = int(sum(conteo.values()) - posts - citas)
        total = int(sum(conteo.values()))
        totales_dia.update({"posts": posts, "citas": citas, "otras": otras, "total": total})
        ws4.cell(row=fila, column=1, value=dia.strftime("%d/%m/%Y")).alignment = Alignment(horizontal="center")
        for columna, valor in ((2, posts), (3, citas), (4, otras), (5, total)):
            celda = ws4.cell(row=fila, column=columna, value=valor)
            celda.number_format = "#,##0"
            celda.alignment = Alignment(horizontal="center")
        for columna in range(1, 6):
            ws4.cell(row=fila, column=columna).border = _borde()
            if (fila - 5) % 2 == 1:
                _llenar(ws4.cell(row=fila, column=columna), GRIS)
        fila += 1
    if fila > 5:
        ws4.cell(row=fila, column=1, value="Total").font = Font(size=10, bold=True, color=BLANCO)
        for columna, clave in ((2, "posts"), (3, "citas"), (4, "otras"), (5, "total")):
            celda = ws4.cell(row=fila, column=columna, value=int(totales_dia.get(clave, 0)))
            celda.font = Font(size=10, bold=True, color=BLANCO)
            celda.fill = PatternFill("solid", fgColor=AZUL_MEDIO)
            celda.number_format = "#,##0"
            celda.alignment = Alignment(horizontal="center")
        ws4.cell(row=fila, column=1).fill = PatternFill("solid", fgColor=AZUL_MEDIO)
        # Grafico de barras.
        grafico = BarChart()
        grafico.type = "col"
        grafico.style = 10
        grafico.title = "Acciones por día"
        grafico.y_axis.title = "Acciones"
        grafico.x_axis.title = "Día"
        datos = Reference(ws4, min_col=2, max_col=4, min_row=4, max_row=fila - 1)
        categorias = Reference(ws4, min_col=1, min_row=5, max_row=fila - 1)
        grafico.add_data(datos, titles_from_data=True)
        grafico.set_categories(categorias)
        grafico.height = 8.5
        grafico.width = 18
        ws4.add_chart(grafico, "G4")

    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def guardar_excel_reporte(
    ruta: Any,
    pedido: Iterable[Any],
    activaciones: Iterable[Any],
    *,
    cliente: str = "",
    campana: str = "",
    folio: str = "",
    inicio: Any = None,
    fin: Any = None,
    notas: str = "",
) -> Dict[str, Any]:
    """Construye y guarda el .xlsx. Devuelve ``{"ok","ruta","bytes","error"}``.

    Nunca lanza: si la escritura falla devuelve ``ok=False`` con el motivo.
    """
    resultado = {"ok": False, "ruta": "", "bytes": 0, "error": ""}
    try:
        contenido = construir_excel_reporte(
            pedido,
            activaciones,
            cliente=cliente,
            campana=campana,
            folio=folio,
            inicio=inicio,
            fin=fin,
            notas=notas,
        )
        destino = str(ruta or "").strip()
        if not destino:
            resultado["error"] = "ruta vacia"
            return resultado
        carpeta = os.path.dirname(os.path.abspath(destino))
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        with open(destino, "wb") as archivo:
            archivo.write(contenido)
        resultado.update({"ok": True, "ruta": destino, "bytes": len(contenido)})
        return resultado
    except Exception as error:
        resultado["error"] = str(error)
        return resultado
