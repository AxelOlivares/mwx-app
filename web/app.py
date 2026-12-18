import streamlit as st
import sys
import os

# Asegurar que la raiz del proyecto este en el path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import init_db
from web.auth import (
    asegurar_admin_por_defecto,
    crear_token_sesion,
    verificar_login_web,
    verificar_token_sesion,
)
from web.ui import inyectar_css
from web.sidebar import render_sidebar

# Configuración de la página
st.set_page_config(
    page_title="MWX · Centro de operaciones",
    page_icon="⚙️",
    layout="wide",
    initial_sidebar_state="auto",
)


@st.cache_resource(show_spinner=False)
def _init_app():
    """Inicializa la base de datos y el admin por defecto UNA sola vez por
    proceso (cache_resource). Antes corria en cada rerun/interaccion y con
    PostgreSQL/Supabase agregaba latencia a todas las paginas."""
    init_db()
    asegurar_admin_por_defecto()


_init_app()
inyectar_css()


OPCIONES = [
    "🏠 Inicio",
    "📰 Posts / Mantenimientos",
    "⏰ Reparto por Hora",
    "📅 Calendario: Programación",
    "🖼️ Multimedia",
    "🖥️ Local (flota)",
    "🚩 Reportar Posts",
    "🚨 Alertas",
    "💬 Crisis: Respuestas",
    "👥 Grupos: Reciprocidad",
    "📋 Resúmenes Ejecutivos",
    "✍️ Change.org: Reportes",
    "📊 Reportes",
    "📈 Monitor: Actividad",
]

OPCIONES_ADMIN = [
    "👑 Admin: Usuarios",
    "📲 MWX APP: Usuarios y Acceso",
    "🛒 JAP: Comprar Engagement",
]
OPCIONES_CREAR = ["🗂️ Cuentas: Perfiles, Secciones & Nombres"]

# Navegación en 2 niveles (categoría -> operación): evita mostrar ~20 botones
# a la vez. Cada operación aparece en UNA sola categoría y las categorías sin
# operaciones visibles para el rol (p.ej. un operador no ve Cuentas/Admin) se
# ocultan. `?op=` sigue funcionando: si la URL trae una operación se
# preselecciona su categoría.
CATEGORIAS = [
    (
        "🏠 Inicio",
        [
            "🏠 Inicio",
        ],
    ),
    (
        "✍️ Publicar y programar",
        [
            "📰 Posts / Mantenimientos",
            "⏰ Reparto por Hora",
            "📅 Calendario: Programación",
            "🖼️ Multimedia",
            "🖥️ Local (flota)",
        ],
    ),
    (
        "📡 Monitoreo y respuesta",
        [
            "🚩 Reportar Posts",
            "🚨 Alertas",
            "💬 Crisis: Respuestas",
            "👥 Grupos: Reciprocidad",
            "📋 Resúmenes Ejecutivos",
            "✍️ Change.org: Reportes",
        ],
    ),
    (
        "📊 Datos y cuentas",
        [
            "📊 Reportes",
            "📈 Monitor: Actividad",
            "📲 MWX APP: Usuarios y Acceso",
            "🛒 JAP: Comprar Engagement",
            "🗂️ Cuentas: Perfiles, Secciones & Nombres",
            "👑 Admin: Usuarios",
        ],
    ),
]

# Operación que se abre al entrar sin `?op=` (la cabina del dashboard).
OPERACION_POR_DEFECTO = "🏠 Inicio"

# Etiquetas cortas y legibles para las píldoras de operación. Las claves
# reales NO cambian (dispatch, `?op=` y `web_nav_selector` siguen usándolas).
ETIQUETAS_OPERACION = {
    "🏠 Inicio": "Inicio",
    "📰 Posts / Mantenimientos": "Publicar",
    "⏰ Reparto por Hora": "Reparto por hora",
    "📅 Calendario: Programación": "Calendario",
    "🖼️ Multimedia": "Multimedia",
    "🖥️ Local (flota)": "Local",
    "🚩 Reportar Posts": "Reportar",
    "🚨 Alertas": "Alertas",
    "💬 Crisis: Respuestas": "Crisis",
    "👥 Grupos: Reciprocidad": "Grupos",
    "📋 Resúmenes Ejecutivos": "Resúmenes",
    "✍️ Change.org: Reportes": "Change.org",
    "📊 Reportes": "Reportes",
    "📈 Monitor: Actividad": "Monitor",
    "👑 Admin: Usuarios": "Usuarios web",
    "📲 MWX APP: Usuarios y Acceso": "MWX APP",
    "🛒 JAP: Comprar Engagement": "JAP",
    "🗂️ Cuentas: Perfiles, Secciones & Nombres": "Cuentas",
}


ETIQUETAS_INVERSAS = {etiqueta: op for op, etiqueta in ETIQUETAS_OPERACION.items()}


def _etiqueta_operacion(operacion: str) -> str:
    return ETIQUETAS_OPERACION.get(operacion, operacion)


# Etiquetas cortas de las categorías: caben en una sola línea y el panel se
# entiende sin leer frases largas. Las operaciones mantienen sus claves.
ETIQUETAS_CATEGORIA = {
    "🏠 Inicio": "Inicio",
    "✍️ Publicar y programar": "Publicar",
    "📡 Monitoreo y respuesta": "Monitorear",
    "📊 Datos y cuentas": "Datos",
}


def _etiqueta_categoria(nombre: str) -> str:
    """Etiqueta corta de una categoría (sin emoji)."""
    if nombre in ETIQUETAS_CATEGORIA:
        return ETIQUETAS_CATEGORIA[nombre]
    partes = str(nombre or "").strip().split(" ", 1)
    if len(partes) == 2 and partes[0] and not partes[0][0].isalnum():
        return partes[1].strip()
    return str(nombre or "").strip()


def _leer_query_param(nombre: str):
    """Devuelve el valor del query param `nombre` (o None)."""
    try:
        valor = st.query_params.get(nombre)
    except Exception:
        return None
    if isinstance(valor, (list, tuple)):
        valor = valor[0] if valor else None
    return valor or None


def _leer_token_query_params():
    """Devuelve el token de sesion del query param `s` (o None)."""
    return _leer_query_param("s")


def _op_desde_query_param(opciones: list) -> str | None:
    """Restaura la operación seleccionada desde `?op=`.

    Acepta coincidencia exacta o por prefijo (tolerante a URLs viejas).
    Devuelve None si no hay `?op=` o no es válido para este rol (ej. un
    operador abriendo un link de una operación de admin)."""
    crudo = _leer_query_param("op")
    if not crudo:
        return None
    crudo = str(crudo)
    if crudo in opciones:
        return crudo
    for op in opciones:
        if op.startswith(crudo) or crudo.startswith(op):
            return op
    return None


def _categorias_para(rol: str) -> list:
    """[ (categoria, [operaciones]) ] visibles para el rol.

    Un operador no ve las operaciones de admin (Cuentas/Admin): la categoría
    "📊 Datos y cuentas" sigue visible con Reportes y Monitor. Las categorías
    sin ninguna operación visible se omiten.
    """
    visibles = set(OPCIONES)
    if rol == "admin":
        visibles.update(OPCIONES_ADMIN + OPCIONES_CREAR)
    categorias = []
    for nombre, operaciones in CATEGORIAS:
        filtradas = [op for op in operaciones if op in visibles]
        if filtradas:
            categorias.append((nombre, filtradas))
    return categorias


def _categoria_de(operacion: str, categorias: list) -> str:
    """Categoría que contiene `operacion` (la primera si no está en ninguna)."""
    for nombre, operaciones in categorias:
        if operacion in operaciones:
            return nombre
    return categorias[0][0]


def _sincronizar_op_en_url(seleccion: str):
    """Escribe `?op=` en la URL sin disparar rerun (actualizar query params
    no re-ejecuta el script). Así una recarga del navegador vuelve a la
    misma operación en vez de caer a Alertas por defecto."""
    try:
        if _leer_query_param("op") != seleccion:
            st.query_params["op"] = seleccion
    except Exception:
        pass


def _guardar_token_sesion(usuario: dict):
    """Escribe el token firmado en el query param `s` para que una recarga
    del navegador o una reconexion del WebSocket no boten al login."""
    try:
        token = crear_token_sesion(usuario)
        if token:
            st.query_params["s"] = token
    except Exception:
        pass


def _recuperar_sesion() -> bool:
    """Reautentica desde el token del query param. True si lo logro."""
    token = _leer_token_query_params()
    if not token:
        return False
    usuario = verificar_token_sesion(token)
    if not usuario:
        return False
    st.session_state["web_autenticado"] = True
    st.session_state["web_usuario"] = usuario
    return True


def _login():
    st.markdown('<div class="mw-auth-spacer"></div>', unsafe_allow_html=True)
    hero, acceso = st.columns([1.12, 1], gap="large", vertical_alignment="center")
    with hero:
        st.markdown(
            """
            <section class="mw-login-hero">
                <p class="mw-login-hero__eyebrow">MWX · Centro de operaciones</p>
                <h1>Toda tu operación de X, en una sola cabina.</h1>
                <p class="mw-login-hero__lead">
                    Publica, programa y mide tu flota sin saltar entre
                    herramientas. Un panel, un equipo, una sola verdad.
                </p>
                <div class="mw-login-features">
                    <div class="mw-login-feature">
                        <span aria-hidden="true">👥</span>
                        <div><strong>Flota conectada</strong>
                        <p>Cuentas por sección, tier y estado de sesión.</p></div>
                    </div>
                    <div class="mw-login-feature">
                        <span aria-hidden="true">⚡</span>
                        <div><strong>Mantenimiento al día</strong>
                        <p>Publicaciones programadas y alertas en un solo lugar.</p></div>
                    </div>
                    <div class="mw-login-feature">
                        <span aria-hidden="true">📊</span>
                        <div><strong>Decisiones con datos</strong>
                        <p>Reportes, links y verificación cuenta por cuenta.</p></div>
                    </div>
                </div>
                <p class="mw-login-hero__foot">MWX · Acceso restringido</p>
            </section>
            """,
            unsafe_allow_html=True,
        )

    with acceso:
        with st.container(key="login_card"):
            st.markdown(
                """
                <div class="mw-auth-brand">
                    <div class="mw-brand__mark" aria-hidden="true">M</div>
                    <div>
                        <div class="mw-brand__name">MWX</div>
                        <div class="mw-brand__sub">Centro de operaciones</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div class="mw-auth-title">Entra a tu panel</div>',
                unsafe_allow_html=True,
            )
            st.caption("Usa el usuario que te asignó el administrador.")

            with st.form("login_form_web"):
                username = st.text_input(
                    "Usuario",
                    placeholder="Tu usuario",
                    help="El usuario que te asignó el administrador.",
                )
                password = st.text_input(
                    "Contraseña",
                    type="password",
                    placeholder="Tu contraseña",
                    help="Si no la recuerdas, pide a un administrador que la restablezca.",
                )
                submitted = st.form_submit_button(
                    "Entrar al panel", type="primary", use_container_width=True
                )

            if submitted:
                if not username.strip() or not password:
                    st.error("Escribe tu usuario y contraseña para continuar.")
                    return
                usuario = verificar_login_web(username.strip(), password)
                if usuario:
                    st.session_state["web_autenticado"] = True
                    st.session_state["web_usuario"] = usuario
                    _guardar_token_sesion(usuario)
                    st.rerun()
                else:
                    st.error(
                        "No pudimos iniciar sesión. Revisa el usuario y la "
                        "contraseña e inténtalo de nuevo."
                    )

            st.markdown(
                '<p class="mw-auth-help">¿No tienes acceso? Pide a un '
                "administrador que cree tu usuario.</p>",
                unsafe_allow_html=True,
            )


def main():
    if not st.session_state.get("web_autenticado"):
        if _recuperar_sesion():
            st.rerun()
        _login()
        return
    
    usuario = st.session_state["web_usuario"]

    # Si ya esta autenticado y no hay token en la URL, generarlo para que
    # una recarga del navegador no bote la sesion.
    if not _leer_token_query_params():
        _guardar_token_sesion(usuario)
    
    categorias = _categorias_para(usuario["rol"])
    mapa_categorias = dict(categorias)
    opciones = [op for _, ops in categorias for op in ops]
    default_op = (
        OPERACION_POR_DEFECTO if OPERACION_POR_DEFECTO in opciones else opciones[0]
    )

    def _categoria_de_op(op: str) -> str:
        return _categoria_de(op, categorias)

    # --- Navegación persistente (?op= + session_state) ---
    # Se resuelve ANTES del sidebar para que los accesos rápidos conozcan la
    # operación activa y no repitan el acceso a la página actual.
    if "web_nav_selector" not in st.session_state:
        st.session_state["web_nav_selector"] = (
            _op_desde_query_param(opciones) or default_op
        )
    if st.session_state["web_nav_selector"] not in opciones:
        st.session_state["web_nav_selector"] = default_op

    with st.sidebar:
        render_sidebar(usuario)

    etiquetas_por_categoria = {
        nombre: [_etiqueta_operacion(op) for op in operaciones]
        for nombre, operaciones in categorias
    }
    categoria_por_etiqueta = {
        _etiqueta_categoria(nombre): nombre for nombre, _ in categorias
    }

    # Marca compacta para móvil (cuando el sidebar arranca colapsado).
    st.markdown(
        """
        <div class="mw-mobile-brand">
            <div class="mw-brand__mark" aria-hidden="true">M</div>
            <div>
                <div class="mw-brand__name">MWX</div>
                <div class="mw-brand__sub">Centro de operaciones</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Si la operación cambió fuera de las píldoras (deep-link o accesos
    # rápidos del sidebar), la categoría se recalcula. Al pulsar una píldora
    # el selector todavía no cambió, así que no se pisa la selección.
    actual = st.session_state["web_nav_selector"]
    ultima = st.session_state.get("web_nav_ultima_op")
    cambio_externo = ultima is not None and actual != ultima
    if cambio_externo:
        st.session_state["web_nav_categoria"] = _etiqueta_categoria(
            _categoria_de_op(actual)
        )

    # Migra sesiones viejas que guardaban la categoría con emoji.
    categoria_guardada = st.session_state.get("web_nav_categoria")
    if categoria_guardada in mapa_categorias:
        categoria_guardada = _etiqueta_categoria(categoria_guardada)
    if categoria_guardada not in categoria_por_etiqueta:
        categoria_guardada = _etiqueta_categoria(_categoria_de_op(actual))
    st.session_state["web_nav_categoria"] = categoria_guardada

    categoria_etiqueta = st.segmented_control(
        "Categoría",
        list(categoria_por_etiqueta),
        key="web_nav_categoria",
        selection_mode="single",
        label_visibility="collapsed",
    )
    categoria = categoria_por_etiqueta.get(
        categoria_etiqueta or categoria_guardada,
        _categoria_de_op(actual),
    )
    opciones_categoria = mapa_categorias[categoria]

    # Operaciones como píldoras. Se usa una clave por categoría para no
    # mezclar opciones al cambiar de categoría; `web_nav_selector` sigue
    # siendo la fuente de verdad para `?op=` y los contratos existentes.
    pills_key = f"web_nav_pills::{categoria}"
    actual = st.session_state["web_nav_selector"]
    if actual not in opciones_categoria:
        # Cambió la categoría: abrir la primera operación de la nueva.
        actual = opciones_categoria[0]
        st.session_state["web_nav_selector"] = actual
        st.session_state[pills_key] = _etiqueta_operacion(actual)
    elif cambio_externo or st.session_state.get(pills_key) is None:
        # La operación vino de fuera (sidebar/URL): sincroniza la píldora.
        st.session_state[pills_key] = _etiqueta_operacion(actual)

    # Las categorías con una sola operación (Inicio) no repiten la píldora.
    if len(opciones_categoria) > 1:
        etiqueta_seleccionada = st.pills(
            "Operación",
            etiquetas_por_categoria[categoria],
            key=pills_key,
            selection_mode="single",
            label_visibility="collapsed",
        )
        if etiqueta_seleccionada:
            operacion_seleccionada = ETIQUETAS_INVERSAS.get(etiqueta_seleccionada)
            if operacion_seleccionada in opciones_categoria:
                st.session_state["web_nav_selector"] = operacion_seleccionada

    seleccion = st.session_state["web_nav_selector"]
    st.session_state["operacion_actual"] = seleccion
    st.session_state["web_nav_ultima_op"] = seleccion
    st.session_state["web_contexto"] = categoria
    _sincronizar_op_en_url(seleccion)

    if not seleccion.startswith("🗂️"):
        # La pestaña ?tab= solo aplica a Cuentas: limpiar restos viejos.
        try:
            if "tab" in st.query_params:
                del st.query_params["tab"]
        except Exception:
            pass
    
    if seleccion.startswith("🏠"):
        from web.operaciones.inicio import render
        render(usuario)
    elif seleccion.startswith("📰"):
        from web.operaciones.posts import render
        render(usuario)
    elif seleccion.startswith("⏰"):
        from web.operaciones.reparto_hora import render
        render(usuario)
    elif seleccion.startswith("🖥️"):
        from web.operaciones.local import render
        render(usuario)
    elif seleccion.startswith("🚨"):
        from web.operaciones.alertas import render
        render(usuario)
    elif seleccion.startswith("👥"):
        from web.operaciones.grupos import render
        render(usuario)
    elif seleccion.startswith("💬"):
        from web.operaciones.crisis import render
        render(usuario)
    elif seleccion.startswith("📋"):
        from web.operaciones.resumenes import render
        render(usuario)
    elif seleccion.startswith("✍️"):
        from web.operaciones.change import render
        render(usuario)
    elif seleccion.startswith("🚩"):
        from web.operaciones.reportar import render
        render(usuario)
    elif seleccion.startswith("📅"):
        from web.operaciones.calendario import render
        render(usuario)
    elif seleccion.startswith("📊"):
        from web.operaciones.reportes import render
        render(usuario)
    elif seleccion.startswith("📈"):
        from web.operaciones.monitor import render
        render(usuario)
    elif seleccion.startswith("📲"):
        from web.operaciones.mwx_app import render
        render(usuario)
    elif seleccion.startswith("🛒"):
        # SOLO admin: los pedidos gastan saldo real de JAP.
        from web.operaciones.jap import render
        render(usuario)
    elif seleccion.startswith("🖼️"):
        from web.operaciones.multimedia import render
        render(usuario)
    elif seleccion.startswith("👑"):
        from web.operaciones.admin import render
        render(usuario)
    elif seleccion.startswith("🗂️"):
        # Pre-carga la pestaña interna desde ?tab= ANTES del render para
        # que una recarga no caiga a "Importar" (ver cuentas.py).
        try:
            from web.operaciones.cuentas import TABS as CUENTAS_TABS
            tab_qp = _leer_query_param("tab")
            if (
                tab_qp
                and "cuentas_pestana_selector" not in st.session_state
                and str(tab_qp) in CUENTAS_TABS
            ):
                st.session_state["cuentas_pestana_selector"] = str(tab_qp)
        except Exception:
            pass
        from web.operaciones.cuentas import render
        render(usuario)


main()