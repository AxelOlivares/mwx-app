"""Página de inicio: la cabina del centro de operaciones.

Responde de un vistazo a las tres preguntas del equipo: cómo está la flota,
qué campaña está corriendo y qué se hizo recientemente. No ejecuta acciones:
solo lee la base de datos y el estado persistido de las campañas.
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st
from sqlalchemy import Text, func

from core.config import resolver_ruta
from core.database import get_db_session
from core.models import Cuenta, RegistroAccion
from core.registro import ESTADOS_EXITO
from core.secciones import SECCIONES, normalizar_seccion
from core.tiers import TIERS, normalizar_tier
from web.ui import divider

_DIAS = (
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
)
_MESES = (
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

_ICONOS_TIPO = {
    "post": "📰",
    "hashtags": "📰",
    "publicacion": "📰",
    "mantenimiento": "🗓️",
    "calentamiento": "🔥",
    "hilo": "🧵",
    "cita": "✍️",
    "quote": "✍️",
    "rt": "🔁",
    "retweet": "🔁",
    "repost": "🔁",
    "comentario": "💬",
    "respuesta": "💬",
    "reply": "💬",
    "like": "❤️",
}


def _esc(valor) -> str:
    return html.escape(str(valor if valor is not None else ""))


def _fecha_larga(momento: datetime) -> str:
    return (
        f"{_DIAS[momento.weekday()].capitalize()}, "
        f"{momento.day} de {_MESES[momento.month - 1]}"
    )


def _saludo(momento: datetime) -> str:
    hora = momento.hour
    if hora < 12:
        return "Buenos días"
    if hora < 19:
        return "Buenas tardes"
    return "Buenas noches"


def _hace(fecha) -> str:
    if not isinstance(fecha, datetime):
        return ""
    delta = datetime.utcnow() - fecha
    segundos = max(0, int(delta.total_seconds()))
    if segundos < 60:
        return "hace un momento"
    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return f"hace {horas} h"
    dias = horas // 24
    return f"hace {dias} d"


def _url_publicacion(valor) -> str:
    texto = str(valor or "").strip()
    if texto.startswith("http") and "/status/" in texto:
        return texto
    return ""


@st.cache_data(ttl=30, show_spinner=False)
def _foto_general() -> dict:
    """Conteos de la flota y de la actividad reciente (caché de 30 s)."""
    datos = {
        "ok": False,
        "activas": 0,
        "listas": 0,
        "pausadas": 0,
        "verificacion": 0,
        "acciones_24h": 0,
        "secciones": {},
        "tiers": {},
        "actividad": [],
    }
    try:
        with get_db_session() as db:
            base = db.query(Cuenta).filter(
                Cuenta.plataforma == "twitter",
                Cuenta.activa.is_(True),
            )
            datos["activas"] = base.count()
            datos["pausadas"] = base.filter(
                Cuenta.pausada_activacion.is_(True)
            ).count()
            datos["verificacion"] = base.filter(
                Cuenta.verificacion_pendiente.is_(True)
            ).count()
            datos["listas"] = (
                base.filter(Cuenta.pausada_activacion.isnot(True))
                .filter(Cuenta.verificacion_pendiente.isnot(True))
                .filter(
                    (Cuenta.auth_token.isnot(None) & (Cuenta.auth_token != ""))
                    | (
                        func.cast(Cuenta.cookies_json, Text).isnot(None)
                        & (func.cast(Cuenta.cookies_json, Text) != "")
                    )
                    | (
                        Cuenta.cookies_path.isnot(None)
                        & (Cuenta.cookies_path != "")
                    )
                )
                .count()
            )
            for seccion, total in (
                db.query(Cuenta.seccion, func.count(Cuenta.id))
                .filter(Cuenta.plataforma == "twitter", Cuenta.activa.is_(True))
                .group_by(Cuenta.seccion)
                .all()
            ):
                clave = normalizar_seccion(seccion) or ""
                datos["secciones"][clave] = datos["secciones"].get(clave, 0) + int(
                    total or 0
                )
            for tier, total in (
                db.query(Cuenta.tier_calidad, func.count(Cuenta.id))
                .filter(Cuenta.plataforma == "twitter", Cuenta.activa.is_(True))
                .group_by(Cuenta.tier_calidad)
                .all()
            ):
                clave = normalizar_tier(tier) or ""
                datos["tiers"][clave] = datos["tiers"].get(clave, 0) + int(total or 0)
            datos["acciones_24h"] = (
                db.query(RegistroAccion)
                .filter(
                    RegistroAccion.fecha >= datetime.utcnow() - timedelta(hours=24),
                    RegistroAccion.estado.in_(ESTADOS_EXITO),
                )
                .count()
            )
            recientes = (
                db.query(RegistroAccion)
                .filter(RegistroAccion.estado.in_(ESTADOS_EXITO))
                .order_by(RegistroAccion.fecha.desc())
                .limit(7)
                .all()
            )
            datos["actividad"] = [
                {
                    "usuario": accion.usuario or "",
                    "tipo": accion.tipo or "",
                    "url": _url_publicacion(accion.url_publicacion),
                    "fecha": accion.fecha,
                }
                for accion in recientes
            ]
        datos["ok"] = True
    except Exception:
        pass
    return datos


def _leer_campana() -> dict:
    """Última campaña persistida (JSON) sin lanzar excepciones."""
    try:
        ruta = Path(resolver_ruta("data/campanas/ultima_campana.json"))
        with ruta.open("r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def _campana_activa() -> bool:
    try:
        ruta = Path(resolver_ruta("data/.campana_activa"))
        return ruta.exists()
    except Exception:
        return False


def _ir_a(operacion: str):
    st.session_state["web_nav_selector"] = operacion
    st.session_state["operacion_actual"] = operacion
    try:
        st.query_params["op"] = operacion
        if not operacion.startswith("🗂️") and "tab" in st.query_params:
            del st.query_params["tab"]
    except Exception:
        pass
    st.rerun()


def _hero(usuario: dict):
    ahora = datetime.now()
    nombre = str(usuario.get("nombre") or "equipo")
    datos = _foto_general()
    activas = datos["activas"]
    listas = datos["listas"]
    st.markdown(
        f"""
        <section class="mw-hero">
            <div class="mw-hero__copy">
                <p class="mw-hero__eyebrow">{_esc(_fecha_larga(ahora))} · Centro de operaciones</p>
                <h1>{_esc(_saludo(ahora))}, {_esc(nombre)}.</h1>
                <p class="mw-hero__lead">Tu flota, tus campañas y tus resultados en una sola vista.</p>
                <div class="mw-hero__chips">
                    <span class="mw-chip mw-chip--accent"><strong>{activas}</strong> cuentas activas</span>
                    <span class="mw-chip"><strong>{listas}</strong> listas para publicar</span>
                    <span class="mw-chip mw-chip--success">Sistema operativo</span>
                </div>
            </div>
            <div class="mw-hero__panel">
                <span class="mw-live"><i aria-hidden="true"></i> En línea</span>
                <div class="mw-hero__metric">
                    <span class="mw-hero__metric-value">{listas}</span>
                    <span class="mw-hero__metric-label">cuentas listas<br> para la siguiente campaña</span>
                </div>
                <div class="mw-hero__foot">Datos al día · se actualiza cada 30 s</div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _acciones_principales(usuario: dict):
    columnas = st.columns(4, gap="small")
    acciones = [
        ("📰", "Publicar", "📰 Posts / Mantenimientos", True),
        ("🖥️", "Campaña local", "🖥️ Local (flota)", False),
        ("🚨", "Alertas", "🚨 Alertas", False),
        ("📊", "Ver reportes", "📊 Reportes", False),
    ]
    for columna, (icono, texto, operacion, primario) in zip(columnas, acciones):
        with columna:
            if st.button(
                f"{icono} {texto}",
                key=f"home_go_{operacion}",
                type="primary" if primario else "secondary",
                use_container_width=True,
            ):
                _ir_a(operacion)


def _kpis():
    datos = _foto_general()
    columnas = st.columns(4, gap="small")
    tarjetas = [
        ("Activas", datos["activas"], "Cuentas conectadas", "👥", "accent"),
        ("Listas", datos["listas"], "Sin pausa ni verificación", "✅", "success"),
        ("Últimas 24 h", datos["acciones_24h"], "Acciones exitosas", "⚡", "violet"),
        ("Verificación", datos["verificacion"], "Pendientes de revisar", "🚦", "warning"),
    ]
    for columna, (etiqueta, valor, detalle, icono, tono) in zip(columnas, tarjetas):
        with columna:
            st.markdown(
                f"""
                <div class="mw-stat mw-stat--{tono}">
                    <div class="mw-stat__top">
                        <span class="mw-stat__icon" aria-hidden="true">{icono}</span>
                        <span class="etiqueta">{_esc(etiqueta)}</span>
                    </div>
                    <div class="valor">{_esc(valor)}</div>
                    <div class="mw-stat__detail">{_esc(detalle)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _titulo_seccion(titulo: str, detalle: str = ""):
    detalle_html = f"<p>{_esc(detalle)}</p>" if detalle else ""
    st.markdown(
        f'<div class="mw-section-title"><h2>{_esc(titulo)}</h2>{detalle_html}</div>',
        unsafe_allow_html=True,
    )


def _formato_momento(valor) -> str:
    """Formatea epoch/ISO para la tarjeta de campaña ('' si no hay dato)."""
    try:
        if isinstance(valor, (int, float)):
            return datetime.fromtimestamp(float(valor)).strftime("%d/%m %H:%M")
        texto = str(valor or "").strip()
        if not texto:
            return ""
        if texto.endswith("Z"):
            texto = texto[:-1]
        return datetime.fromisoformat(texto[:19]).strftime("%d/%m %H:%M")
    except Exception:
        return ""


def _campana_card():
    datos = _leer_campana()
    activa = _campana_activa()
    resumen = datos.get("resumen") if isinstance(datos.get("resumen"), dict) else {}
    total = int(resumen.get("total") or 0)
    exitosas = int(resumen.get("exitosas") or 0)
    fallidas = int(resumen.get("fallidas") or 0)
    hechas = exitosas + fallidas
    porcentaje = int(round((hechas / total) * 100)) if total else 0
    if activa:
        estado, chip = "En curso", "mw-chip--accent"
    elif datos:
        estado = str(datos.get("estado") or "terminada").capitalize()
        chip = "mw-chip--success" if estado.lower().startswith("termin") else ""
    else:
        estado, chip = "Sin campañas", ""

    if (not datos and not activa) or (not activa and total <= 0 and exitosas <= 0):
        st.markdown(
            """
            <div class="mw-empty">
                Aún no hay campañas registradas en este servidor.<br>
                El mantenimiento automático corre cada dos días con un navegador.
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Programar mantenimiento", key="home_camp_empty", use_container_width=True):
            _ir_a("📰 Posts / Mantenimientos")
        return

    tipo = str(datos.get("tipo") or "campaña").replace("_", " ").capitalize()
    actualizado = _formato_momento(
        datos.get("actualizado") or datos.get("fin") or datos.get("inicio")
    )
    st.markdown(
        f"""
        <div class="mw-campaign">
            <div class="mw-campaign__head">
                <span class="mw-chip {chip}">{_esc(estado)}</span>
                <span class="mw-campaign__type">{_esc(tipo)}</span>
            </div>
            <div class="mw-campaign__numbers">
                <div><strong>{exitosas}</strong><span>exitosas</span></div>
                <div><strong>{fallidas}</strong><span>fallidas</span></div>
                <div><strong>{total}</strong><span>planeadas</span></div>
            </div>
            <div class="mw-progress" role="progressbar" aria-valuenow="{porcentaje}" aria-valuemin="0" aria-valuemax="100">
                <span style="width:{max(0, min(100, porcentaje))}%"></span>
            </div>
            <div class="mw-campaign__foot">
                <span>{porcentaje}% completado</span>
                <span>{_esc(actualizado) or "Sin fecha"}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Ver reportes", key="home_camp_open", use_container_width=True):
        _ir_a("📊 Reportes")


def _actividad():
    datos = _foto_general()
    filas = datos.get("actividad") or []
    if not filas:
        st.markdown(
            '<div class="mw-empty">Todavía no hay acciones registradas. '
            "Las publicaciones y campañas exitosas aparecerán aquí.</div>",
            unsafe_allow_html=True,
        )
        return
    piezas = []
    for accion in filas:
        tipo = str(accion.get("tipo") or "").strip()
        icono = _ICONOS_TIPO.get(tipo.lower(), "•")
        titulo = {
            "post": "Publicación",
            "hashtags": "Publicación",
            "publicacion": "Publicación",
            "mantenimiento": "Mantenimiento",
            "calentamiento": "Calentamiento",
            "hilo": "Hilo",
            "cita": "RT con cita",
            "quote": "RT con cita",
            "rt": "Retweet",
            "retweet": "Retweet",
            "repost": "Retweet",
            "comentario": "Comentario",
            "respuesta": "Respuesta",
            "reply": "Respuesta",
            "like": "Like",
        }.get(tipo.lower(), tipo or "Acción")
        usuario = _esc(accion.get("usuario") or "")
        enlace = _url_publicacion(accion.get("url"))
        accion_html = (
            f'<a href="{_esc(enlace)}" target="_blank" rel="noopener">Ver publicación</a>'
            if enlace
            else ""
        )
        piezas.append(
            f"""
            <div class="mw-feed__item">
                <span class="mw-feed__icon" aria-hidden="true">{icono}</span>
                <div class="mw-feed__body">
                    <strong>@{usuario}</strong>
                    <span>{_esc(titulo)}</span>
                </div>
                <div class="mw-feed__meta">
                    <span>{_esc(_hace(accion.get("fecha")))}</span>
                    {accion_html}
                </div>
            </div>
            """
        )
    st.markdown(
        '<div class="mw-feed">'
        + "".join(piezas).replace("\n", "")
        + "</div>",
        unsafe_allow_html=True,
    )
    if st.button("Ver todos los reportes", key="home_reports", use_container_width=True):
        _ir_a("📊 Reportes")


def _flota():
    datos = _foto_general()
    activas = max(1, datos["activas"])
    orden = [("CI", "Ciudadanía", "#2DD4BF"), ("JUS", "Justicia", "#8B7CF6"),
             ("LIB", "Libertad", "#FBBF24"), ("IP", "Institución", "#60A5FA")]
    barras = []
    leyendas = []
    for clave, nombre, color in orden:
        total = int(datos["secciones"].get(clave) or 0)
        if total <= 0:
            continue
        ancho = max(2, round(total / activas * 100))
        barras.append(
            f'<span style="width:{ancho}%;background:{color}" '
            f'title="{_esc(nombre)}: {total}"></span>'
        )
        leyendas.append(
            f'<span class="mw-legend__item"><i style="background:{color}"></i>'
            f"{_esc(nombre)} <strong>{total}</strong></span>"
        )
    sin_asignar = int(datos["secciones"].get("") or 0)
    if sin_asignar:
        leyendas.append(
            f'<span class="mw-legend__item"><i style="background:#475569"></i>'
            f"Sin sección <strong>{sin_asignar}</strong></span>"
        )
    tiers = datos["tiers"]
    st.markdown(
        f"""
        <div class="mw-fleet">
            <div class="mw-fleet__head">
                <div><strong>{datos["activas"]}</strong><span>cuentas activas</span></div>
                <div class="mw-fleet__muted">{datos["pausadas"]} en pausa</div>
            </div>
            <div class="mw-meter" aria-hidden="true">{"".join(barras)}</div>
            <div class="mw-legend">{"".join(leyendas)}</div>
            <div class="mw-fleet__tiers">
                <span>Tier 1 <strong>{int(tiers.get("tier1") or 0)}</strong></span>
                <span>Tier 2 <strong>{int(tiers.get("tier2") or 0)}</strong></span>
                <span>Sin tier <strong>{int(tiers.get("") or 0)}</strong></span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Gestionar cuentas", key="home_accounts", use_container_width=True):
        _ir_a("🗂️ Cuentas: Perfiles, Secciones & Nombres")


def _pasos():
    pasos = [
        (
            "1",
            "Prepara la flota",
            "Revisa secciones, tiers y sesiones antes de publicar.",
            "Abrir cuentas",
            "🗂️ Cuentas: Perfiles, Secciones & Nombres",
        ),
        (
            "2",
            "Programa mantenimientos",
            "Publica o programa el mantenimiento orgánico de la flota.",
            "Publicar",
            "📰 Posts / Mantenimientos",
        ),
        (
            "3",
            "Mide y ajusta",
            "Links, éxitos y fallos de cada cuenta en un solo reporte.",
            "Ver reportes",
            "📊 Reportes",
        ),
    ]
    columnas = st.columns(3, gap="small")
    for columna, (numero, titulo, detalle, boton, operacion) in zip(columnas, pasos):
        with columna:
            with st.container(key=f"home_step_{numero}"):
                st.markdown(
                    f"""
                    <div class="mw-step">
                        <span class="mw-step__num">{numero}</span>
                        <h3>{_esc(titulo)}</h3>
                        <p>{_esc(detalle)}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    boton,
                    key=f"home_step_btn_{numero}",
                    use_container_width=True,
                ):
                    _ir_a(operacion)


def render(usuario: dict):
    _hero(usuario)
    _acciones_principales(usuario)
    _kpis()

    izquierda, derecha = st.columns([1.5, 1], gap="large")
    with izquierda:
        _titulo_seccion(
            "Mantenimiento",
            "Estado de la última campaña registrada y acceso a reportes.",
        )
        _campana_card()
        divider()
        _titulo_seccion("Actividad reciente", "Las últimas acciones exitosas de la flota.")
        _actividad()
    with derecha:
        _titulo_seccion("Flota", "Distribución por sección y nivel de calidad.")
        _flota()

    divider()
    _titulo_seccion("Cómo trabajar hoy", "Tres pasos, sin vueltas.")
    _pasos()
