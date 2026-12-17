"""Barra lateral: identidad, sesión, estado, accesos rápidos y ayuda.

Deliberadamente corta: el asistente IA y el inventario viven en sus
operaciones (Posts / Cuentas) y no se duplican aquí.
"""

import html

import streamlit as st

from core.database import get_db_session
from core.models import Cliente, Cuenta
from ia.celulas import CelulasManager
from web.ui import divider

ROLES = {"admin": "Administrador", "operador": "Operador"}


@st.cache_data(ttl=60, show_spinner=False)
def _estado_sistema() -> dict:
    """Cuentas activas y pendientes de verificación (caché de 60 s)."""
    try:
        with get_db_session() as db:
            activas = db.query(Cuenta).filter(Cuenta.activa.is_(True)).count()
            pendientes = (
                db.query(Cuenta)
                .filter(Cuenta.verificacion_pendiente.is_(True))
                .count()
            )
        return {
            "ok": True,
            "activas": int(activas or 0),
            "pendientes": int(pendientes or 0),
        }
    except Exception:
        return {"ok": False, "activas": 0, "pendientes": 0}


def _ir_a(operacion: str):
    """Acceso rápido: fija la operación y la refleja en `?op=`."""
    st.session_state["web_nav_selector"] = operacion
    st.session_state["operacion_actual"] = operacion
    try:
        st.query_params["op"] = operacion
        if not operacion.startswith("🗂️"):
            st.query_params.pop("tab", None)
    except Exception:
        pass
    st.rerun()


def render_sidebar(usuario: dict):
    _identidad()
    _tarjeta_usuario(usuario)
    _estado()
    _accesos_rapidos(usuario)
    _seccion_gestion_clientes(usuario)
    _guia_rapida()


def _identidad():
    st.markdown(
        """
        <div class="mw-brand">
            <div class="mw-brand__mark" aria-hidden="true">M</div>
            <div>
                <div class="mw-brand__name">MWX</div>
                <div class="mw-brand__sub">Centro de operaciones</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _tarjeta_usuario(usuario: dict):
    rol = ROLES.get(usuario.get("rol", ""), "Operador")
    nombre = html.escape(str(usuario.get("nombre") or "Usuario"))
    st.markdown(
        f"""
        <div class="mw-user">
            <div>
                <div class="mw-user__name">{nombre}</div>
                <div class="mw-user__role">{html.escape(rol)}</div>
            </div>
            <span class="mw-user__dot" aria-hidden="true"></span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("↩  Cerrar sesión", key="btn_logout_web", use_container_width=True):
        claves = [
            "web_autenticado",
            "web_usuario",
            "web_nav_selector",
            "web_nav_categoria",
            "web_nav_ultima_op",
            "operacion_actual",
            "cuentas_pestana_selector",
            "web_contexto",
        ]
        claves += [
            clave
            for clave in list(st.session_state.keys())
            if clave.startswith("web_nav_pills::")
        ]
        for clave in claves:
            try:
                del st.session_state[clave]
            except Exception:
                pass
        for param in ("s", "op", "tab"):
            try:
                del st.query_params[param]
            except Exception:
                pass
        st.rerun()


def _estado():
    estado = _estado_sistema()
    if not estado["ok"]:
        st.caption("No pudimos leer el estado. Revisa la conexión con la base de datos.")
        return
    st.markdown(
        f"""
        <div class="mw-status">
            <div class="mw-status__title">Estado del sistema</div>
            <div class="mw-status__row">
                <strong>{estado["activas"]}</strong> cuentas activas
            </div>
            <div class="mw-status__row">
                <strong>{estado["pendientes"]}</strong> pendientes de verificación
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _accesos_rapidos(usuario: dict):
    divider()
    st.caption("Accesos rápidos")
    actual = st.session_state.get("web_nav_selector")
    if actual != "🏠 Inicio" and st.button(
        "Inicio", key="sb_ir_inicio", use_container_width=True
    ):
        _ir_a("🏠 Inicio")
    if actual != "🚨 Alertas" and st.button(
        "Alertas", key="sb_ir_alertas", use_container_width=True
    ):
        _ir_a("🚨 Alertas")
    if (
        usuario.get("rol") == "admin"
        and actual != "🗂️ Cuentas: Perfiles, Secciones & Nombres"
        and st.button("Cuentas", key="sb_ir_cuentas", use_container_width=True)
    ):
        _ir_a("🗂️ Cuentas: Perfiles, Secciones & Nombres")
    if actual != "📊 Reportes" and st.button(
        "Reportes", key="sb_ir_reportes", use_container_width=True
    ):
        _ir_a("📊 Reportes")


def _seccion_gestion_clientes(usuario: dict):
    with st.expander("Clientes y células", expanded=False):
        st.caption("Agrupa la narrativa y el entrenamiento de cada cliente.")
        manager = CelulasManager()
        celulas = manager.obtener_celulas()

        if not celulas:
            st.caption("Aún no hay células. Crea la primera:")
            nombre = st.text_input("Nombre de la célula", key="sb_cel_nombre")
            narrativa = st.text_area(
                "Narrativa", key="sb_cel_narrativa", height=70
            )
            if st.button("Crear célula", key="sb_btn_crear_celula"):
                if not nombre.strip():
                    st.warning("Escribe un nombre para la célula.")
                elif manager.crear_celula(nombre.strip(), narrativa):
                    st.success(f"Célula «{nombre.strip()}» creada.")
                    st.rerun()
                else:
                    st.error("Ya existe una célula con ese nombre.")
            return

        st.markdown("**Células**")
        for celula in celulas:
            with get_db_session() as db:
                n_clientes = (
                    db.query(Cliente)
                    .filter(Cliente.celula_id == celula.id)
                    .count()
                )
            st.markdown(
                f"**{html.escape(str(celula.nombre))}** · "
                f"{n_clientes} clientes"
            )
            if st.checkbox(
                "Ver narrativa", key=f"sb_ver_narrativa_{celula.id}"
            ):
                st.caption(celula.narrativa or "Sin narrativa.")
            if usuario.get("rol") == "admin":
                if st.button(
                    "Eliminar célula", key=f"del_cel_{celula.id}"
                ):
                    manager.eliminar_celula(celula.id)
                    st.rerun()

        divider()
        st.markdown("**Crear cliente**")
        celula_opts = {c.nombre: c.id for c in celulas}
        sel_celula = st.selectbox(
            "Célula", list(celula_opts), key="sb_cli_celula"
        )
        nombre_cli = st.text_input("Nombre del cliente", key="sb_cli_nombre")
        if st.button("Crear cliente", key="sb_btn_crear_cliente"):
            if not nombre_cli.strip():
                st.warning("Escribe el nombre del cliente.")
            elif manager.crear_cliente(
                nombre_cli.strip(), celula_opts[sel_celula]
            ):
                st.success(f"Cliente «{nombre_cli.strip()}» creado.")
                st.rerun()

        divider()
        st.markdown("**Entrenar cliente**")
        clientes = manager.obtener_clientes()
        if clientes:
            cli_opts = {c.nombre: c.id for c in clientes}
            sel_cli = st.selectbox(
                "Cliente", list(cli_opts), key="sb_ent_cliente"
            )
            entrenamiento = st.text_area(
                "Instrucciones", height=90, key="sb_ent_texto"
            )
            if st.button(
                "Guardar entrenamiento", key="sb_btn_entrenar"
            ):
                if manager.entrenar_cliente(
                    cli_opts[sel_cli], entrenamiento
                ):
                    st.success("Entrenamiento guardado.")
                    st.rerun()
        else:
            st.caption("Aún no hay clientes.")


def _guia_rapida():
    with st.expander("Guía rápida", expanded=False):
        st.markdown(
            """
            <ol class="mw-guide">
                <li>Elige una categoría y una operación arriba.</li>
                <li>Configura la acción y revisa la vista previa.</li>
                <li>Ejecuta y sigue el progreso en pantalla.</li>
                <li>Consulta los resultados en Reportes.</li>
            </ol>
            """,
            unsafe_allow_html=True,
        )
