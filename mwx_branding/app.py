# -*- coding: utf-8 -*-
"""Interfaz Tkinter de MWX BRANDING.

Flujo: login (API MWX) -> tabla de cuentas -> generacion de propuestas ->
eleccion de fotos -> ejecucion del brandeo en Chrome visible -> reporte.

Reglas de hilos: SOLO el hilo principal toca Tk. Los workers (login, IA,
brandeo, brandeo manual, recarga de perfil) escriben en ``queue.Queue`` y la
UI procesa la cola con ``root.after``.

Nunca se muestran ni registran contrasenas, cookies, tokens ni API keys.
"""
from __future__ import annotations

import inspect
import json
import logging
import os
import queue
import random
import re
import sys
import threading
import time
import traceback
import unicodedata
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Optional

from mwx_app import store, theme
from mwx_app.api_client import (
    CuentaDesactivadaError,
    MWXClient,
    SesionExpiradaError,
    mensaje_amigable,
)

from mwx_branding import __version__, config
from mwx_branding import plan as plan_mod

APP_NOMBRE = "MWX BRANDING"
URL_API_DEFECTO = config.URL_API_DEFECTO

logger = logging.getLogger(__name__)

SECCIONES_ETIQUETAS = {
    "CI": "CI — Ciudadanía",
    "IP": "IP — Institución Privada",
    "LIB": "LIB — Libertad",
    "JUS": "JUS — Justicia",
}
ORDEN_SECCIONES = ("CI", "IP", "LIB", "JUS")
FILTRO_TODAS = "Todas"
ETIQUETA_SIN_SECCION = "Sin sección"
_ALIAS_CARPETA_SECCION = {
    "ci": "CI",
    "ciudadania": "CI",
    "ciudadano": "CI",
    "ciudadana": "CI",
    "ip": "IP",
    "privada": "IP",
    "privado": "IP",
    "privados": "IP",
    "institucion": "IP",
    "institucional": "IP",
    "institucionprivada": "IP",
    "lib": "LIB",
    "libertad": "LIB",
    "jus": "JUS",
    "justicia": "JUS",
}

ESTADOS = {
    "activa": "Activa",
    "inactiva": "Inactiva",
    "suspendida": "Suspendida",
    "pausada": "Pausada",
    "verificacion": "Verificación",
    "sin_sesion": "Sin sesión",
}
FILTRO_ESTADOS = ["Todas"] + list(ESTADOS.values())

EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")
FILTRO_ARCHIVOS_IMAGEN = [
    ("Imágenes", "*.png *.jpg *.jpeg *.webp"),
    ("Todos los archivos", "*.*"),
]

ANCHO = 1320
ALTO = 900
MIN_ANCHO = 1080
MIN_ALTO = 700


def _geometria_ventana(ancho_pantalla, alto_pantalla) -> tuple:
    """Calcula (ancho, alto, x, y, min_ancho, min_alto) sin exceder la pantalla.

    En pantallas chicas el minimo y la geometria se acotan al escritorio
    disponible para que la ventana nunca quede mas grande que la pantalla.
    """
    try:
        sw = max(1, int(ancho_pantalla))
        sh = max(1, int(alto_pantalla))
    except (TypeError, ValueError):
        sw, sh = ANCHO + 40, ALTO + 80
    min_ancho = min(MIN_ANCHO, sw)
    min_alto = min(MIN_ALTO, sh)
    ancho = min(ANCHO, max(1, sw - 40))
    alto = min(ALTO, max(1, sh - 80))
    ancho = min(sw, max(min_ancho, ancho))
    alto = min(sh, max(min_alto, alto))
    x = max(0, (sw - ancho) // 2)
    y = max(0, (sh - alto) // 2)
    return int(ancho), int(alto), int(x), int(y), int(min_ancho), int(min_alto)

_CLAVES_PUBLICAS_PLAN = (
    "nombre",
    "handle",
    "bio",
    "ubicacion",
    "registro",
    "origen_ia",
)

IDENTIDAD_AUTO = "Automático (sección/tipo)"
IDENTIDAD_MEZCLA = "Mezclar activista / ciudadana / política"
IDENTIDADES_BRANDING = {
    IDENTIDAD_AUTO: "",
    IDENTIDAD_MEZCLA: "mezcla",
    "Activista": "activista",
    "Ciudadana": "ciudadana",
    "Política": "politica",
}
REGISTROS_IDENTIDAD = ("activista", "ciudadana", "politica")
IDENTIDADES_REGISTRO = {
    "activista": "activista",
    "ciudadana": "ciudadana",
    "politica": "política",
}


# ---------------------------------------------------------------------------
# Helpers de modulo
# ---------------------------------------------------------------------------
def _texto(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _sin_acentos(texto: str) -> str:
    desc = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in desc if not unicodedata.combining(c)).lower()


def _normalizar_busqueda(texto) -> str:
    return re.sub(r"\s+", " ", _sin_acentos(texto)).strip()


def _normalizar_seccion(valor) -> str:
    """Codigo canonico de seccion ("CI"/"IP"/"LIB"/"JUS") o "".

    Usa ``core.secciones`` con un fallback local para no depender de ``core``
    en el ejecutable."""
    try:
        from core.secciones import normalizar_seccion

        codigo = normalizar_seccion(valor)
        if codigo:
            return codigo
    except Exception:
        pass
    clave = re.sub(r"[^a-z0-9]", "", _sin_acentos(valor))
    if not clave:
        return ""
    return _ALIAS_CARPETA_SECCION.get(clave, "")


def _etiqueta_seccion(valor) -> str:
    """Etiqueta legible ("JUS — Justicia"); "Sin sección" si esta vacia."""
    codigo = _normalizar_seccion(valor)
    if not codigo:
        return ETIQUETA_SIN_SECCION
    try:
        from core.secciones import etiqueta_seccion

        etiqueta = etiqueta_seccion(codigo)
        if etiqueta and etiqueta != "Sin asignar":
            return etiqueta
    except Exception:
        pass
    return SECCIONES_ETIQUETAS.get(codigo, codigo)


def _seccion_de(cuenta: dict) -> str:
    if not isinstance(cuenta, dict):
        return ""
    return _normalizar_seccion(cuenta.get("seccion"))


def _codigo_carpeta_seccion(nombre) -> str:
    """Mapea una subcarpeta (CI, ciudadania, institucional, ...) a su codigo."""
    clave = re.sub(r"[^a-z0-9]", "", _sin_acentos(nombre))
    if not clave:
        return ""
    return _ALIAS_CARPETA_SECCION.get(clave) or _normalizar_seccion(clave)


def _registro_identidad(valor) -> str:
    """Registro de identidad valido ("politica"/"activista"/"ciudadana") o ""."""
    clave = re.sub(r"[^a-z]", "", _sin_acentos(valor))
    return clave if clave in REGISTROS_IDENTIDAD else ""


def _repartir_mezcla_identidad(usuarios, registros=None) -> dict:
    """Reparte las cuentas en tercios equilibrados (diferencia max <= 1)."""
    lista = []
    vistos = set()
    for usuario in usuarios or ():
        clave = _texto(usuario).lstrip("@")
        if not clave or clave.lower() in vistos:
            continue
        vistos.add(clave.lower())
        lista.append(clave)
    if not lista:
        return {}
    valores = [
        registro
        for registro in (registros or REGISTROS_IDENTIDAD)
        if registro in REGISTROS_IDENTIDAD
    ] or list(REGISTROS_IDENTIDAD)
    random.shuffle(lista)
    return {
        usuario: valores[indice % len(valores)]
        for indice, usuario in enumerate(lista)
    }


def _conteo_registros(mapa) -> dict:
    """Conteo por registro (siempre con las 3 claves)."""
    conteo = {registro: 0 for registro in REGISTROS_IDENTIDAD}
    for valor in (mapa or {}).values():
        if valor in conteo:
            conteo[valor] += 1
    return conteo


def _redactar_error(error: BaseException) -> str:
    texto = f"{type(error).__name__}: {error}"
    return re.sub(
        r"(?i)\b(https?://)[^/\s:@]+(?::[^/\s@]*)?@", r"\1***@", texto
    )[:400]


def _acepta_kwarg(funcion, nombre: str) -> bool:
    """True si la funcion acepta ``nombre`` (explicito o via **kwargs)."""
    try:
        firma = inspect.signature(funcion)
    except (TypeError, ValueError):
        return False
    if nombre in firma.parameters:
        return True
    return any(
        parametro.kind == inspect.Parameter.VAR_KEYWORD
        for parametro in firma.parameters.values()
    )


SIMBOLO_ESTADO = {
    "activa": "●",
    "inactiva": "○",
    "suspendida": "✕",
    "pausada": "⏸",
    "verificacion": "⚠",
    "sin_sesion": "·",
}
PASOS_BRANDING = (
    (1, "Cuentas"),
    (2, "Identidad"),
    (3, "Fotos"),
    (4, "Revisar y ejecutar"),
)


def _crear_tooltip(widget, texto: str, demora_ms: int = 500):
    """Tooltip discreto tras 500 ms de hover o al recibir foco."""
    estado = {"id": None, "ventana": None}

    def _ocultar(_evento=None):
        if estado["id"] is not None:
            try:
                widget.after_cancel(estado["id"])
            except tk.TclError:
                pass
            estado["id"] = None
        ventana = estado["ventana"]
        estado["ventana"] = None
        if ventana is not None:
            try:
                ventana.destroy()
            except tk.TclError:
                pass

    def _mostrar():
        estado["id"] = None
        if estado["ventana"] is not None:
            return
        try:
            x = widget.winfo_rootx() + 8
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            ventana = tk.Toplevel(widget)
            ventana.wm_overrideredirect(True)
            ventana.wm_geometry(f"+{x}+{y}")
            tk.Label(
                ventana,
                text=texto,
                bg=theme.SUPERFICIE_ALT,
                fg=theme.TEXTO,
                font=(theme.FAMILIA_PREFERIDA, 9),
                padx=8,
                pady=4,
                highlightthickness=1,
                highlightbackground=theme.BORDE,
                justify="left",
            ).pack()
            estado["ventana"] = ventana
        except tk.TclError:
            estado["ventana"] = None

    def _programar(_evento=None):
        if estado["id"] is not None:
            try:
                widget.after_cancel(estado["id"])
            except tk.TclError:
                pass
        try:
            estado["id"] = widget.after(demora_ms, _mostrar)
        except tk.TclError:
            estado["id"] = None

    try:
        widget.bind("<Enter>", _programar, add="+")
        widget.bind("<Leave>", _ocultar, add="+")
        widget.bind("<FocusIn>", _programar, add="+")
        widget.bind("<FocusOut>", _ocultar, add="+")
        widget.bind("<ButtonPress>", _ocultar, add="+")
        widget.bind("<Destroy>", _ocultar, add="+")
    except tk.TclError:
        pass
    return _ocultar


def ejecutar_app() -> None:
    """Abre la ventana principal (bloquea hasta cerrar)."""
    raiz = tk.Tk()
    BrandingApp(raiz, auto_reconectar=True)
    raiz.mainloop()


class BrandingApp:
    """Controlador y vistas de MWX BRANDING."""

    def __init__(self, root: tk.Tk, auto_reconectar: bool = True):
        self.root = root
        self.auto_reconectar = bool(auto_reconectar)
        self.familia = theme.aplicar_tema(root)

        self._configurar_ventana()
        self._cargar_icono()
        self.root.report_callback_exception = self._reportar_error_tk

        self.api_url = config.api_url() or URL_API_DEFECTO
        self.cliente: Optional[MWXClient] = None

        self.token = ""
        self.usuario = ""
        self.nombre = ""
        self.perfil: dict = {}

        self.cuentas: list = []
        self.plan: dict = {}
        self.fotos: dict = {}
        self.portadas: dict = {}
        self.seleccionados: set = set()

        self._pantalla = ""
        self._iid_usuario: dict = {}
        self._filtrados: list = []
        self._detalle_usuario = ""
        self._detalle_sucio = False
        self._cargando_detalle = False
        self._bio_ajustando = False
        self._preview_refs: dict = {}

        self._cerrando = False
        self._login_en_curso = False
        self._generando = False
        self._recargando = False
        self._manual_activo = False
        self._branding_activo = False
        self._cerrar_al_terminar = False
        self.cancelar: Optional[threading.Event] = None
        self._plan_ejecutado: dict = {}
        self._usuarios_ejecutados: list = []
        self._branding_total = 0
        self._branding_hechas = 0

        self._lbl_error = None
        self._lbl_estado = None
        self._lbl_progreso = None
        self._lbl_contador = None
        self._lbl_seleccion = None
        self._lbl_ayuda_seleccion = None
        self._seleccion_guardada: set = set()
        self._barra = None
        self._txt_log = None
        self._var_sin_proxy = None
        self._lbl_conexion = None
        self._arbol = None
        self._btn_generar = None
        self._btn_ejecutar = None
        self._btn_detener = None
        self._btn_manual = None
        self._btn_recargar = None

        self._after_busqueda = None
        self._after_banner = None
        self._banner_token = 0
        self._atajos: list = []
        self._hover_iid = ""
        self._log_visible = False
        self._btn_log = None
        self._lbl_ultimo_evento = None
        self._lbl_validaciones = None
        self._lbl_borrador = None
        self._lbl_nombre_count = None
        self._lbl_handle_validacion = None
        self._pasos_botones: dict = {}
        self._paso_actual = None
        self._menu_fotos = None
        self._btn_fotos = None
        self._entrada_busqueda = None
        self._entrada_nombre = None
        self._ancho_tabla = 0
        self._display_reducido = None
        self._rueda_bindings: list = []
        self._lienzo_detalle = None

        self._after_cola = None
        self._cola: queue.Queue = queue.Queue()

        self.contenedor = tk.Frame(root, bg=theme.FONDO)
        self.contenedor.pack(fill="both", expand=True)

        self.root.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        self._programar_cola()

        sesion = config.cargar_sesion() if self.auto_reconectar else {}
        if sesion:
            self._reconectar(sesion)
        else:
            self.mostrar_login()

    # ------------------------------------------------------------------
    # Ventana / icono / cola
    # ------------------------------------------------------------------
    def _configurar_ventana(self) -> None:
        self.root.title(APP_NOMBRE)
        try:
            self.root.configure(bg=theme.FONDO)
        except tk.TclError:
            pass
        self.root.update_idletasks()
        try:
            sw = int(self.root.winfo_screenwidth())
            sh = int(self.root.winfo_screenheight())
        except tk.TclError:
            sw, sh = ANCHO + 40, ALTO + 80
        ancho, alto, x, y, min_ancho, min_alto = _geometria_ventana(sw, sh)
        self.root.minsize(min_ancho, min_alto)
        self.root.geometry(f"{ancho}x{alto}+{x}+{y}")
        self._barra_titulo_oscura()

    def _barra_titulo_oscura(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()
            valor = ctypes.c_int(1)
            for atributo in (20, 19):
                if (
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd,
                        atributo,
                        ctypes.byref(valor),
                        ctypes.sizeof(valor),
                    )
                    == 0
                ):
                    break
        except Exception:
            pass

    def _cargar_icono(self) -> None:
        carpetas = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            carpetas.append(Path(meipass) / "assets")
        carpetas.append(Path(__file__).resolve().parent.parent / "assets")
        try:
            ejecutable = Path(sys.executable).resolve()
            carpetas.append(ejecutable.parent / "assets")
            carpetas.append(ejecutable.parent / "_internal" / "assets")
            if sys.platform == "darwin":
                carpetas.append(
                    ejecutable.parent.parent / "Resources" / "assets"
                )
                carpetas.append(ejecutable.parent.parent.parent / "assets")
        except Exception:
            pass
        vistas = set()
        for carpeta in carpetas:
            clave = str(carpeta)
            if clave in vistas:
                continue
            vistas.add(clave)
            ico = carpeta / "mwx_app.ico"
            if ico.is_file():
                try:
                    self.root.iconbitmap(default=str(ico))
                    return
                except tk.TclError:
                    pass
            png = carpeta / "mwx_logo.png"
            if png.is_file():
                try:
                    imagen = tk.PhotoImage(file=str(png))
                    self.root.iconphoto(True, imagen)
                    self._icono = imagen
                    return
                except tk.TclError:
                    pass

    def _programar_cola(self) -> None:
        if self._cerrando:
            return
        try:
            self._after_cola = self.root.after(120, self._procesar_cola)
        except tk.TclError:
            self._after_cola = None

    def _procesar_cola(self) -> None:
        try:
            for _ in range(60):
                tipo, carga = self._cola.get_nowait()
                self._despachar(tipo, carga)
        except queue.Empty:
            pass
        except Exception as error:
            self._registrar_error(error)
        finally:
            self._programar_cola()

    def _despachar(self, tipo: str, carga: Any) -> None:
        if tipo in ("login_ok", "reconectar_ok"):
            self._login_en_curso = False
            self._aplicar_sesion(carga or {})
        elif tipo in ("login_error", "reconectar_error"):
            self._login_en_curso = False
            if self._pantalla == "login":
                self._habilitar_login()
                self._mensaje_login(str(carga or mensaje_amigable(None)))
        elif tipo == "sesion_expirada":
            self._login_en_curso = False
            config.borrar_sesion()
            self.mostrar_login(str(carga or mensaje_amigable(None)))
        elif tipo == "generacion_ok":
            self._generando = False
            self._habilitar_acciones()
            self._aplicar_generacion(carga or {})
        elif tipo == "generacion_error":
            self._generando = False
            self._habilitar_acciones()
            self._mensaje(str(carga or "No se pudieron generar las propuestas."), error=True)
            messagebox.showerror(APP_NOMBRE, str(carga), parent=self.root)
        elif tipo == "branding_evento":
            self._procesar_evento_branding(carga or {})
        elif tipo == "branding_fin":
            self._finalizar_branding(carga or {})
        elif tipo == "manual_fin":
            self._finalizar_manual(carga or {})
        elif tipo == "perfil_actualizado":
            self._recargando = False
            self._habilitar_acciones()
            self._aplicar_perfil_recargado(carga or {})
        elif tipo == "perfil_error":
            self._recargando = False
            self._habilitar_acciones()
            self._mensaje(str(carga or "No se pudieron recargar las cuentas."), error=True)

    def _hilo(self, funcion, *args) -> None:
        threading.Thread(target=funcion, args=args, daemon=True).start()

    # ------------------------------------------------------------------
    # Login / sesion
    # ------------------------------------------------------------------
    def _cancelar_timers(self) -> None:
        for nombre in ("_after_busqueda", "_after_banner"):
            ident = getattr(self, nombre, None)
            if ident is not None:
                try:
                    self.root.after_cancel(ident)
                except tk.TclError:
                    pass
                setattr(self, nombre, None)

    def _registrar_atajo(self, secuencia: str, funcion) -> None:
        try:
            ident = self.root.bind(secuencia, funcion, add="+")
        except tk.TclError:
            ident = None
        if ident:
            self._atajos.append((secuencia, ident))

    def _quitar_atajos(self) -> None:
        for secuencia, ident in list(getattr(self, "_atajos", []) or []):
            try:
                self.root.unbind(secuencia, ident)
            except tk.TclError:
                pass
        self._atajos = []

    def _limpiar_rueda_detalle(self) -> None:
        """Quita los bindings de rueda del panel de detalle (sin tocar otros)."""
        for elemento in list(getattr(self, "_rueda_bindings", []) or []):
            try:
                widget, secuencia, ident = elemento
            except (TypeError, ValueError):
                continue
            try:
                widget.unbind(secuencia, ident)
            except (tk.TclError, TypeError):
                try:
                    widget.unbind(secuencia)
                except tk.TclError:
                    pass
        self._rueda_bindings = []

    def _limpiar(self) -> None:
        self._guardar_detalle_actual(avisar=False)
        self._cancelar_timers()
        self._quitar_atajos()
        self._limpiar_rueda_detalle()
        self._lienzo_detalle = None
        for hijo in list(self.contenedor.winfo_children()):
            try:
                hijo.destroy()
            except tk.TclError:
                pass
        self._arbol = None
        self._lbl_error = None
        self._lbl_estado = None
        self._lbl_progreso = None
        self._lbl_contador = None
        self._lbl_seleccion = None
        self._lbl_ayuda_seleccion = None
        self._barra = None
        self._txt_log = None
        self._txt_log_visible = False
        self._var_sin_proxy = None
        self._lbl_conexion = None
        self._btn_generar = None
        self._btn_ejecutar = None
        self._btn_detener = None
        self._btn_manual = None
        self._btn_recargar = None
        self._btn_avanzado = None
        self._marco_avanzado = None
        self._marco_acciones = None
        self._preview_refs = {}
        self._hover_iid = ""
        self._log_visible = False
        self._btn_log = None
        self._lbl_ultimo_evento = None
        self._lbl_validaciones = None
        self._lbl_borrador = None
        self._lbl_nombre_count = None
        self._lbl_handle_validacion = None
        self._pasos_botones = {}
        self._paso_actual = None
        self._menu_fotos = None
        self._btn_fotos = None
        self._entrada_busqueda = None
        self._entrada_nombre = None
        self._ancho_tabla = 0
        self._display_reducido = None
        self._iid_usuario = {}

    def _url_actual(self) -> str:
        return config.normalizar_url_api(self.api_url) or URL_API_DEFECTO

    def _hacer_login(self) -> None:
        if self._login_en_curso:
            return
        url = config.normalizar_url_api(self._var_url.get())
        usuario = self._var_usuario.get().strip()
        password = self._var_password.get()
        if not url:
            self._mensaje_login("Escribe la dirección del servidor.")
            return
        if not usuario or not password:
            self._mensaje_login("Escribe tu usuario y tu contraseña.")
            return

        config.guardar_api_url(url)
        if self._var_recordar.get():
            config.guardar_usuario_recordado(usuario)
        else:
            config.guardar_usuario_recordado("")

        self.api_url = url
        self._login_en_curso = True
        self._boton_login.configure(state="disabled", text="Entrando...")
        self._mensaje_login("Conectando con el servidor...", error=False)
        self._hilo(self._worker_login, url, usuario, password)

    def _worker_login(self, url: str, usuario: str, password: str) -> None:
        try:
            cliente = MWXClient(url)
            datos = cliente.login(usuario, password, config.machine_id())
        except Exception as error:
            self._cola.put(("login_error", mensaje_amigable(error)))
            return

        try:
            store.sincronizar_perfil(datos)
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(
                (
                    "login_error",
                    "No se pudieron preparar tus cuentas en este equipo. "
                    "Inténtalo de nuevo.",
                )
            )
            return

        token = _texto(datos.get("token"))
        perfil = datos
        try:
            completo = cliente.perfil(token, incluir_inactivas=True)
            if isinstance(completo, dict) and completo.get("cuentas") is not None:
                store.sincronizar_perfil(completo)
                perfil = completo
        except Exception as error:
            # Backend viejo o fallo puntual: se usa el payload del login.
            self._registrar_error(error)

        perfil = dict(perfil)
        perfil.setdefault("token", token)
        self._cola.put(
            (
                "login_ok",
                {"url": url, "respuesta": datos, "perfil": perfil},
            )
        )

    def _reconectar(self, sesion: dict) -> None:
        self.api_url = config.api_url() or URL_API_DEFECTO
        token = _texto(sesion.get("token"))
        usuario = _texto(sesion.get("usuario"))
        nombre = _texto(sesion.get("nombre")) or usuario
        if not token or not usuario:
            self.mostrar_login()
            return
        self._limpiar()
        self._pantalla = "login"
        self._construir_login("Reconectando tu sesión...")
        self._login_en_curso = True
        self._var_usuario.set(usuario)
        self._boton_login.configure(state="disabled", text="Conectando...")
        self._hilo(self._worker_reconectar, self._url_actual(), token, usuario, nombre)

    def _worker_reconectar(
        self, url: str, token: str, usuario: str, nombre: str
    ) -> None:
        cliente = MWXClient(url)
        try:
            cliente.estado(token)
        except (SesionExpiradaError, CuentaDesactivadaError) as error:
            config.borrar_sesion()
            self._cola.put(("reconectar_error", error.mensaje))
            return
        except Exception as error:
            self._cola.put(("reconectar_error", mensaje_amigable(error)))
            return

        try:
            perfil = cliente.perfil(token, incluir_inactivas=True)
            store.sincronizar_perfil(perfil)
        except (SesionExpiradaError, CuentaDesactivadaError) as error:
            config.borrar_sesion()
            self._cola.put(("reconectar_error", error.mensaje))
            return
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(("reconectar_error", mensaje_amigable(error)))
            return

        datos = dict(perfil)
        datos.setdefault("usuario", {"username": usuario, "nombre": nombre})
        datos["token"] = token
        self._cola.put(
            (
                "reconectar_ok",
                {"url": url, "respuesta": datos, "perfil": perfil},
            )
        )

    def _aplicar_sesion(self, carga: dict) -> None:
        respuesta = carga.get("respuesta") or {}
        perfil = carga.get("perfil") or respuesta
        usuario = respuesta.get("usuario") or {}
        if not isinstance(usuario, dict):
            usuario = {}
        self.token = _texto(respuesta.get("token")) or self.token
        self.usuario = _texto(usuario.get("username")) or self.usuario
        self.nombre = _texto(usuario.get("nombre")) or self.usuario
        self.api_url = config.normalizar_url_api(carga.get("url")) or self._url_actual()
        self.cliente = MWXClient(self.api_url)
        self.perfil = perfil if isinstance(perfil, dict) else {}
        self._inyectar_token_ia()
        config.guardar_sesion(self.token, self.usuario, self.nombre)

        self.seleccionados = set()
        self.plan = {}
        self.fotos = {}
        self.portadas = {}
        self._detalle_usuario = ""
        self._cargar_cuentas(self.perfil, cargar_plan=True)
        self.mostrar_principal()

        if not self.cuentas:
            messagebox.showinfo(
                APP_NOMBRE,
                "Tu usuario no tiene cuentas.\n\n"
                "Pide que te asignen cuentas o configura MWX_BRANDING_USERS "
                "en el API.",
                parent=self.root,
            )

    def _inyectar_token_ia(self) -> None:
        """El token de sesion se usa como key del proxy IA del API."""
        base = f"{self._url_actual()}/v1"
        try:
            from core.config import settings

            settings.openai_api_key = self.token
            settings.openai_api_base = base
        except Exception:
            pass
        try:
            os.environ["OPENAI_API_KEY"] = self.token
            os.environ["OPENAI_API_BASE"] = base
            os.environ.pop("OPENAI_BASE_URL", None)
        except Exception:
            pass

    def _restaurar_ia(self) -> None:
        try:
            from core.config import settings

            settings.openai_api_key = ""
            settings.openai_api_base = ""
        except Exception:
            pass
        try:
            os.environ["OPENAI_API_KEY"] = "mwx-branding-session"
            os.environ.pop("OPENAI_API_BASE", None)
            os.environ.pop("OPENAI_BASE_URL", None)
        except Exception:
            pass

    def _cerrar_sesion(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE,
                "Hay un brandeo en curso. Detenlo antes de cerrar la sesión.",
                parent=self.root,
            )
            return
        self._persistir_plan()
        config.borrar_sesion()
        self._restaurar_ia()
        self.token = ""
        self.usuario = ""
        self.nombre = ""
        self.perfil = {}
        self.cliente = None
        self.cuentas = []
        self.plan = {}
        self.fotos = {}
        self.portadas = {}
        self.seleccionados = set()
        self._detalle_usuario = ""
        self.mostrar_login("Sesión cerrada.")

    # ------------------------------------------------------------------
    # Pantalla de login
    # ------------------------------------------------------------------
    def mostrar_login(self, mensaje: str = "") -> None:
        self._limpiar()
        self._pantalla = "login"
        self._login_en_curso = False
        self._construir_login(mensaje)

    def _construir_login(self, mensaje: str = "") -> None:
        centro = tk.Frame(self.contenedor, bg=theme.FONDO)
        centro.place(relx=0.5, rely=0.5, anchor="center")

        tarjeta = theme.tarjeta(centro, padx=34, pady=28)
        tarjeta.pack()

        tk.Label(
            tarjeta,
            text="MWX BRANDING",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 26, "bold"),
        ).pack()
        tk.Label(
            tarjeta,
            text="Brandeo masivo de cuentas de X",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
        ).pack(pady=(4, 18))

        formulario = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        formulario.pack()

        def _etiqueta(texto: str) -> None:
            theme.etiqueta_campo(
                formulario, texto, fondo=theme.SUPERFICIE
            ).pack(fill="x", pady=(0, 4))

        def _entrada(var: tk.StringVar, oculto: bool = False) -> tk.Entry:
            entrada = theme.entrada(
                formulario,
                var,
                familia=self.familia,
                ancho=44,
                oculto=oculto,
            )
            entrada.pack(ipady=6, pady=(0, 10))
            return entrada

        # El servidor es un ajuste técnico: se oculta por defecto para que el
        # login muestre solo lo que la persona necesita (usuario/contraseña).
        self._marco_servidor = tk.Frame(formulario, bg=theme.SUPERFICIE)
        theme.etiqueta_campo(
            self._marco_servidor, "Servidor", fondo=theme.SUPERFICIE
        ).pack(fill="x", pady=(0, 4))
        self._var_url = tk.StringVar(value=self.api_url or URL_API_DEFECTO)
        theme.entrada(
            self._marco_servidor,
            self._var_url,
            familia=self.familia,
            ancho=44,
        ).pack(ipady=6, pady=(0, 10), fill="x")

        _etiqueta("Usuario")
        self._primer_campo = formulario.winfo_children()[-1]
        self._var_usuario = tk.StringVar(value=config.cargar_usuario_recordado())
        self._entrada_usuario = _entrada(self._var_usuario)

        _etiqueta("Contraseña")
        self._var_password = tk.StringVar()
        self._entrada_password = _entrada(self._var_password, oculto=True)

        self._entrada_usuario.bind("<Return>", lambda _e: self._hacer_login())
        self._entrada_password.bind("<Return>", lambda _e: self._hacer_login())

        self._var_recordar = tk.BooleanVar(value=True)
        tk.Checkbutton(
            formulario,
            text="Recordar mi usuario",
            variable=self._var_recordar,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            activebackground=theme.SUPERFICIE,
            activeforeground=theme.TEXTO,
            selectcolor=theme.SUPERFICIE_ALT,
            highlightthickness=1,
            highlightbackground=theme.SUPERFICIE,
            highlightcolor=theme.FOCO,
            font=(self.familia, 9),
        ).pack(anchor="w", pady=(0, 8))

        self._lbl_error = tk.Label(
            formulario,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.ERROR,
            font=(self.familia, 9),
            wraplength=400,
            justify="left",
            anchor="w",
        )
        self._lbl_error.pack(fill="x", pady=(0, 8))
        if mensaje:
            self._mensaje_login(mensaje, error=False)

        self._boton_login = theme.boton_primario(
            formulario,
            "Entrar",
            self._hacer_login,
            familia=self.familia,
            tamano=11,
            pady=11,
        )
        self._boton_login.pack(fill="x")

        theme.separador(tarjeta).pack(fill="x", pady=(18, 10))
        pie = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        pie.pack(fill="x")
        tk.Label(
            pie,
            text=f"MWX BRANDING {__version__}",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left")
        self._btn_servidor = theme.boton_secundario(
            pie,
            "Configurar servidor",
            self._alternar_servidor,
            familia=self.familia,
            tamano=10,
            padx=10,
            pady=8,
        )
        self._btn_servidor.pack(side="right")

        self._entrada_usuario.focus_set()

    def _alternar_servidor(self) -> None:
        """Muestra/oculta el campo técnico del servidor en el login."""
        marco = getattr(self, "_marco_servidor", None)
        boton = getattr(self, "_btn_servidor", None)
        if marco is None or boton is None:
            return
        try:
            if marco.winfo_manager():
                marco.pack_forget()
                boton.configure(text="Configurar servidor")
            else:
                marco.pack(fill="x", before=getattr(self, "_primer_campo", None))
                boton.configure(text="Ocultar servidor")
        except tk.TclError:
            pass

    def _mensaje_login(self, texto: str, error: bool = True) -> None:
        etiqueta = self._lbl_error
        if etiqueta is None:
            return
        try:
            etiqueta.configure(
                text=str(texto or ""),
                fg=theme.ERROR if error else theme.TEXTO_SEC,
            )
        except tk.TclError:
            pass

    def _habilitar_login(self) -> None:
        boton = getattr(self, "_boton_login", None)
        if boton is None:
            return
        try:
            boton.configure(state="normal", text="Entrar")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Datos de cuentas
    # ------------------------------------------------------------------
    def _cargar_cuentas(self, perfil: dict, cargar_plan: bool = False) -> None:
        crudas = (perfil or {}).get("cuentas")
        filas = []
        if isinstance(crudas, list):
            for item in crudas:
                if not isinstance(item, dict):
                    continue
                usuario = _texto(item.get("usuario")).lstrip("@")
                if not usuario:
                    continue
                filas.append(
                    {
                        "usuario": usuario,
                        "seccion": _texto(item.get("seccion")),
                        "tipo_cuenta": _texto(item.get("tipo_cuenta")),
                        "personalidad": _texto(item.get("personalidad")),
                        "perfil_personalidad": _texto(
                            item.get("perfil_personalidad")
                        ),
                        "nombre_mostrado": _texto(item.get("nombre_mostrado")),
                        "handle_actual": _texto(item.get("handle_actual")),
                        "auth_token": _texto(item.get("auth_token")),
                        "cookies_json": item.get("cookies_json"),
                        "cookies_path": _texto(item.get("cookies_path")),
                        "activa": bool(item.get("activa", True)),
                        "status": _texto(item.get("status")),
                        "pausada_activacion": bool(
                            item.get("pausada_activacion", False)
                        ),
                        "verificacion_pendiente": bool(
                            item.get("verificacion_pendiente", False)
                        ),
                    }
                )
        self.cuentas = filas
        self._iid_usuario = {}

        if cargar_plan:
            self._cargar_plan_guardado()
            existentes = {fila["usuario"] for fila in filas}
            guardados = {
                usuario
                for usuario in getattr(self, "_seleccion_guardada", set())
                if usuario in existentes
            }
            self.seleccionados = guardados or existentes
        else:
            existentes = {fila["usuario"] for fila in filas}
            self.seleccionados = {
                usuario for usuario in self.seleccionados if usuario in existentes
            }
            if not self.seleccionados and filas:
                self.seleccionados = {fila["usuario"] for fila in filas}
            self.plan = {
                usuario: entrada
                for usuario, entrada in self.plan.items()
                if usuario in existentes
            }
            self.fotos = {
                usuario: ruta
                for usuario, ruta in self.fotos.items()
                if usuario in existentes
            }
            self.portadas = {
                usuario: ruta
                for usuario, ruta in self.portadas.items()
                if usuario in existentes
            }

        if self._detalle_usuario not in {f["usuario"] for f in filas}:
            self._detalle_usuario = filas[0]["usuario"] if filas else ""

    def _cargar_plan_guardado(self) -> None:
        guardado = plan_mod.cargar_plan()
        plan = guardado.get("plan") or {}
        if not isinstance(plan, dict):
            plan = {}
        self._seleccion_guardada = {
            str(usuario)
            for usuario in (guardado.get("seleccionados") or [])
            if _texto(usuario)
        }
        por_clave = {str(clave).lower(): (clave, valor) for clave, valor in plan.items()}
        for fila in self.cuentas:
            encontrado = por_clave.get(fila["usuario"].lower())
            if not encontrado:
                continue
            _, entrada = encontrado
            if isinstance(entrada, dict):
                normalizada = {
                    "nombre": _texto(entrada.get("nombre"))[:50],
                    "handle": _texto(entrada.get("handle")).lstrip("@")[:15],
                    "bio": _texto(entrada.get("bio"))[:160],
                    "ubicacion": _texto(entrada.get("ubicacion"))[:30]
                    or "México",
                    "origen_ia": bool(entrada.get("origen_ia")),
                }
                registro = _registro_identidad(entrada.get("registro"))
                if registro:
                    normalizada["registro"] = registro
                self.plan[fila["usuario"]] = normalizada
        for origen, destino in (
            (guardado.get("fotos") or {}, self.fotos),
            (guardado.get("portadas") or {}, self.portadas),
        ):
            if not isinstance(origen, dict):
                continue
            por_usuario = {str(clave).lower(): valor for clave, valor in origen.items()}
            for fila in self.cuentas:
                ruta = por_usuario.get(fila["usuario"].lower())
                if ruta:
                    destino[fila["usuario"]] = _texto(ruta)

    def _persistir_plan(self) -> None:
        plan_mod.guardar_plan(
            self.plan,
            self.fotos,
            self.portadas,
            seleccionados=self._usuarios_marcados(),
        )

    def _cuenta_por_usuario(self, usuario: str) -> dict:
        for fila in self.cuentas:
            if fila["usuario"] == usuario:
                return fila
        return {}

    def _quitar_cuenta_suspendida(self, usuario: str) -> bool:
        """Quita una cuenta suspendida/eliminada de la tabla y del plan.

        Se usa cuando X confirma la suspensión (el runner ya la borró de la BD
        local y el callback la borró del panel). No toca Tk fuera del hilo
        principal: la llaman el procesador de eventos y el botón de limpieza.
        """
        usuario = _texto(usuario)
        if not usuario:
            return False
        antes = len(self.cuentas)
        self.cuentas = [
            fila for fila in self.cuentas if fila.get("usuario") != usuario
        ]
        if len(self.cuentas) == antes:
            return False
        self.seleccionados.discard(usuario)
        self.plan.pop(usuario, None)
        self.fotos.pop(usuario, None)
        self.portadas.pop(usuario, None)
        if self._detalle_usuario == usuario:
            self._detalle_usuario = (
                self.cuentas[0]["usuario"] if self.cuentas else ""
            )
        self._persistir_plan()
        self._refrescar_tabla()
        self._actualizar_resumen_seleccion()
        if self._detalle_usuario:
            self._cargar_detalle(self._detalle_usuario)
        return True

    def _eliminar_suspendidas(self) -> None:
        """Limpieza manual: elimina del panel y de la lista las suspendidas."""
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Hay un brandeo en curso.", parent=self.root
            )
            return
        usuarios = [
            fila["usuario"]
            for fila in self.cuentas
            if self._estado_cuenta(fila) == "suspendida"
        ]
        if not usuarios:
            messagebox.showinfo(
                APP_NOMBRE,
                "No hay cuentas marcadas como suspendidas.",
                parent=self.root,
            )
            return
        if not messagebox.askyesno(
            APP_NOMBRE,
            f"Se eliminarán {len(usuarios)} cuenta(s) suspendida(s) del "
            "panel y de esta lista.\n\nEs definitivo: se pierden cookies, "
            "historial y configuración de esas cuentas.\n\n¿Continuar?",
            parent=self.root,
        ):
            return
        cliente = self.cliente
        token = self.token
        if cliente is None or not token:
            messagebox.showwarning(
                APP_NOMBRE,
                "No hay conexión con el panel: no se pueden eliminar "
                "remotamente. Vuelve a iniciar sesión.",
                parent=self.root,
            )
            return
        try:
            resultado = cliente.marcar_suspendidas(
                token, usuarios, "limpieza manual de suspendidas"
            )
        except Exception as error:
            messagebox.showerror(
                APP_NOMBRE,
                f"No se pudieron eliminar: {_redactar_error(error)}",
                parent=self.root,
            )
            return
        if not (resultado or {}).get("ok"):
            messagebox.showerror(
                APP_NOMBRE,
                "No se pudieron eliminar: "
                f"{_texto((resultado or {}).get('error')) or 'error del panel'}",
                parent=self.root,
            )
            return
        for usuario in usuarios:
            self._quitar_cuenta_suspendida(usuario)
        self._persistir_plan()
        self._refrescar_tabla()
        self._log(f"Eliminadas por suspensión: {len(usuarios)}")
        self._mensaje(
            f"Eliminadas {len(usuarios)} cuenta(s) suspendida(s)."
        )

    def _ruta_pkl(self, usuario: str) -> str:
        try:
            from core.config import resolver_ruta

            return resolver_ruta(f"data/cookies/twitter/{usuario}.pkl")
        except Exception:
            return str(
                config.dir_datos()
                / "data"
                / "cookies"
                / "twitter"
                / f"{usuario}.pkl"
            )

    def _tiene_sesion(self, cuenta: dict) -> bool:
        if _texto(cuenta.get("auth_token")):
            return True
        cookies = cuenta.get("cookies_json")
        if cookies:
            if isinstance(cookies, str):
                if cookies.strip() not in ("", "[]", "{}", "null", "None"):
                    return True
            elif isinstance(cookies, (list, dict, tuple)):
                if cookies:
                    return True
        ruta = _texto(cuenta.get("cookies_path"))
        try:
            if ruta and os.path.isfile(ruta):
                return True
            return bool(os.path.isfile(self._ruta_pkl(cuenta["usuario"])))
        except Exception:
            return False

    def _estado_cuenta(self, cuenta: dict) -> str:
        if "suspend" in _texto(cuenta.get("status")).lower():
            return "suspendida"
        if bool(cuenta.get("verificacion_pendiente")):
            return "verificacion"
        if not bool(cuenta.get("activa", True)):
            return "inactiva"
        if bool(cuenta.get("pausada_activacion")):
            return "pausada"
        if not self._tiene_sesion(cuenta):
            return "sin_sesion"
        return "activa"

    # ------------------------------------------------------------------
    # Pantalla principal
    # ------------------------------------------------------------------
    def mostrar_principal(self) -> None:
        self._limpiar()
        self._pantalla = "principal"

        cabecera = tk.Frame(self.contenedor, bg=theme.FONDO)
        cabecera.pack(fill="x", padx=20, pady=(14, 2))

        marca = tk.Frame(cabecera, bg=theme.FONDO)
        marca.pack(side="left")
        tk.Label(
            marca,
            text="MWX BRANDING",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            marca,
            text="Brandeo masivo de cuentas de X",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(anchor="w")

        sesion = tk.Frame(cabecera, bg=theme.FONDO)
        sesion.pack(side="right")
        tk.Label(
            sesion,
            text=f"@{self.usuario}" if self.usuario else (self.nombre or ""),
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 10, "bold"),
        ).pack(side="left", padx=(0, 6))
        if self.nombre and self.usuario and self.nombre != self.usuario:
            tk.Label(
                sesion,
                text=self.nombre,
                bg=theme.FONDO,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
            ).pack(side="left", padx=(0, 10))
        theme.boton_secundario(
            sesion,
            "Cerrar sesión",
            self._cerrar_sesion,
            familia=self.familia,
            tamano=10,
            padx=12,
            pady=7,
        ).pack(side="left")

        # Franja de pasos contextuales: orienta el foco sin convertirse en
        # un asistente obligatorio (todo sigue visible en una sola pantalla).
        pasos = tk.Frame(self.contenedor, bg=theme.FONDO)
        pasos.pack(fill="x", padx=20, pady=(8, 4))
        self._pasos_botones = {}
        for numero, titulo in PASOS_BRANDING:
            boton_paso = tk.Button(
                pasos,
                text=f"{numero}  {titulo}",
                command=lambda n=numero: self._ir_a_paso(n),
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                activebackground=theme.SUPERFICIE_ALT,
                activeforeground=theme.TEXTO,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=theme.BORDE,
                highlightcolor=theme.FOCO,
                takefocus=True,
                cursor="hand2",
                font=(self.familia, 10),
                padx=12,
                pady=6,
            )
            boton_paso.pack(side="left", padx=(0, 6))
            self._pasos_botones[numero] = boton_paso

        self._lbl_estado = tk.Label(
            self.contenedor,
            text="",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            wraplength=1100,
            justify="left",
        )
        self._lbl_estado.pack(fill="x", padx=20, pady=(2, 6))

        filtros_card = theme.tarjeta(self.contenedor, padx=16, pady=10)
        filtros_card.pack(fill="x", padx=20, pady=(0, 8))

        fila_filtros = tk.Frame(filtros_card, bg=theme.SUPERFICIE)
        fila_filtros.pack(fill="x")

        grupo_buscar = tk.Frame(fila_filtros, bg=theme.SUPERFICIE)
        grupo_buscar.pack(side="left", padx=(0, 14))
        theme.etiqueta_campo(grupo_buscar, "Buscar").pack(anchor="w")
        self._var_filtro_texto = tk.StringVar()
        entrada_busqueda = theme.entrada(
            grupo_buscar,
            self._var_filtro_texto,
            familia=self.familia,
            tamano=10,
            ancho=24,
        )
        entrada_busqueda.pack(ipady=1)
        self._entrada_busqueda = entrada_busqueda
        self._var_filtro_texto.trace_add(
            "write", lambda *_a: self._programar_filtro_busqueda()
        )
        _crear_tooltip(entrada_busqueda, "Busca por @, nombre o sección (Ctrl+F)")

        grupo_seccion = tk.Frame(fila_filtros, bg=theme.SUPERFICIE)
        grupo_seccion.pack(side="left", padx=(0, 14))
        theme.etiqueta_campo(grupo_seccion, "Sección").pack(anchor="w")
        self._var_filtro_seccion = tk.StringVar(value=FILTRO_TODAS)
        self._seccion_por_etiqueta = {}
        self._combo_filtro_seccion = ttk.Combobox(
            grupo_seccion,
            textvariable=self._var_filtro_seccion,
            state="readonly",
            width=18,
            values=[FILTRO_TODAS],
        )
        self._combo_filtro_seccion.pack()
        self._combo_filtro_seccion.bind(
            "<<ComboboxSelected>>", lambda _e: self._refrescar_tabla()
        )

        grupo_estado = tk.Frame(fila_filtros, bg=theme.SUPERFICIE)
        grupo_estado.pack(side="left", padx=(0, 14))
        theme.etiqueta_campo(grupo_estado, "Estado").pack(anchor="w")
        self._var_filtro_estado = tk.StringVar(value="Todas")
        combo_estado = ttk.Combobox(
            grupo_estado,
            textvariable=self._var_filtro_estado,
            state="readonly",
            width=13,
            values=FILTRO_ESTADOS,
        )
        combo_estado.pack()
        combo_estado.bind(
            "<<ComboboxSelected>>", lambda _e: self._refrescar_tabla()
        )

        self._var_incluir_inactivas = tk.BooleanVar(value=True)
        tk.Checkbutton(
            fila_filtros,
            text="Incluir inactivas",
            variable=self._var_incluir_inactivas,
            command=self._refrescar_tabla,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            activebackground=theme.SUPERFICIE,
            activeforeground=theme.TEXTO,
            selectcolor=theme.SUPERFICIE_ALT,
            highlightthickness=1,
            highlightbackground=theme.SUPERFICIE,
            highlightcolor=theme.FOCO,
            font=(self.familia, 9),
        ).pack(side="left", padx=(4, 0), pady=(14, 0))

        self._crear_boton_secundario(
            fila_filtros, "Limpiar filtros", self._limpiar_filtros
        ).pack(side="right", pady=(14, 0))

        fila_conexion = tk.Frame(filtros_card, bg=theme.SUPERFICIE)
        fila_conexion.pack(fill="x", pady=(8, 0))
        self._var_sin_proxy = tk.BooleanVar(value=True)
        self._check(
            fila_conexion,
            "🌐 Usar mi internet (sin proxy)",
            self._var_sin_proxy,
            comando=self._al_cambiar_conexion,
        ).pack(side="left")
        self._lbl_conexion = tk.Label(
            fila_conexion,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._lbl_conexion.pack(side="left", padx=(10, 0))
        self._al_cambiar_conexion()

        fila_seleccion = tk.Frame(filtros_card, bg=theme.SUPERFICIE)
        fila_seleccion.pack(fill="x", pady=(10, 0))

        resumen_seleccion = tk.Frame(fila_seleccion, bg=theme.SUPERFICIE)
        resumen_seleccion.pack(side="left", fill="x", expand=True)
        self._lbl_seleccion = tk.Label(
            resumen_seleccion,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 10, "bold"),
            anchor="w",
        )
        self._lbl_seleccion.pack(fill="x")
        self._lbl_ayuda_seleccion = tk.Label(
            resumen_seleccion,
            text=(
                "El filtro define las cuentas visibles. Desmarca ☑ para excluir "
                "una cuenta de la generación y del brandeo."
            ),
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 8),
            anchor="w",
        )
        self._lbl_ayuda_seleccion.pack(fill="x")

        botones_seleccion = tk.Frame(fila_seleccion, bg=theme.SUPERFICIE)
        botones_seleccion.pack(side="right")

        self._crear_boton_secundario(
            botones_seleccion,
            "Seleccionar visibles",
            self._seleccionar_solo_visibles,
        ).pack(side="left", padx=(0, 6))
        self._crear_boton_secundario(
            botones_seleccion,
            "Limpiar",
            self._seleccionar_ninguna,
        ).pack(side="left", padx=(0, 6))
        self._btn_recargar = self._crear_boton_secundario(
            botones_seleccion, "Recargar", self._recargar_perfil
        )
        self._btn_recargar.pack(side="left", padx=(0, 6))

        menu_mas = tk.Menu(
            self.root,
            tearoff=0,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            activebackground=theme.BORDE,
            activeforeground=theme.TEXTO,
            bd=0,
        )
        menu_mas.add_command(
            label="Sumar visibles a la selección", command=self._sumar_visibles
        )
        menu_mas.add_command(
            label="Quitar visibles de la selección", command=self._quitar_visibles
        )
        menu_mas.add_separator()
        menu_mas.add_command(
            label="Eliminar suspendidas (irreversible)",
            command=self._eliminar_suspendidas,
        )
        self._menu_mas = menu_mas
        boton_mas = tk.Menubutton(
            botones_seleccion,
            text="Más",
            menu=menu_mas,
            indicatoron=True,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            activebackground=theme.BORDE,
            activeforeground=theme.TEXTO,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            highlightcolor=theme.FOCO,
            takefocus=True,
            cursor="hand2",
            font=(self.familia, 10, "bold"),
            padx=12,
            pady=8,
        )
        boton_mas.pack(side="left")
        _crear_tooltip(boton_mas, "Más acciones de selección y limpieza")

        # El pie se reserva ANTES del panel central: así el progreso y las
        # acciones siempre quedan visibles y el árbol se adapta al alto real.
        pie = tk.Frame(self.contenedor, bg=theme.FONDO)
        pie.pack(side="bottom", fill="x")

        paned = tk.PanedWindow(
            self.contenedor,
            orient="horizontal",
            bg=theme.FONDO,
            bd=0,
            sashwidth=8,
            sashrelief="flat",
            showhandle=False,
        )
        paned.pack(fill="both", expand=True, padx=20, pady=(0, 8))

        izquierda = tk.Frame(paned, bg=theme.FONDO)
        derecha = tk.Frame(paned, bg=theme.FONDO)
        paned.add(izquierda, stretch="always", minsize=560)
        paned.add(derecha, stretch="never", minsize=380)
        self._construir_tabla(izquierda)
        self._construir_detalle(derecha)

        acciones = theme.tarjeta(pie, padx=14, pady=10)
        acciones.pack(fill="x", padx=20, pady=(8, 8))
        self._marco_acciones = acciones

        self._btn_generar = theme.boton_secundario(
            acciones,
            "Generar propuestas",
            self._generar_propuestas,
            familia=self.familia,
            tamano=10,
            padx=14,
            pady=9,
        )
        self._btn_generar.pack(side="left", padx=(0, 8))
        _crear_tooltip(
            self._btn_generar,
            "Genera nombre, @, bio y ubicación para las cuentas marcadas. "
            "Reemplaza las propuestas actuales.",
        )

        menu_fotos = tk.Menu(
            self.root,
            tearoff=0,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            activebackground=theme.BORDE,
            activeforeground=theme.TEXTO,
            bd=0,
        )
        menu_fotos.add_command(
            label="Cargar desde una carpeta", command=self._cargar_fotos_carpeta
        )
        menu_fotos.add_command(
            label="Cargar carpeta por sección",
            command=self._cargar_fotos_por_seccion,
        )
        menu_fotos.add_command(
            label="Elegir una por una", command=self._elegir_fotos_una_por_una
        )
        self._menu_fotos = menu_fotos
        boton_fotos = tk.Menubutton(
            acciones,
            text="Fotos",
            menu=menu_fotos,
            indicatoron=True,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            activebackground=theme.BORDE,
            activeforeground=theme.TEXTO,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            highlightcolor=theme.FOCO,
            takefocus=True,
            cursor="hand2",
            font=(self.familia, 10, "bold"),
            padx=14,
            pady=8,
        )
        boton_fotos.pack(side="left", padx=(0, 8))
        self._btn_fotos = boton_fotos
        _crear_tooltip(
            boton_fotos,
            "Asigna fotos de perfil: carpeta completa, por sección o una por una",
        )

        self._btn_ejecutar = theme.boton_primario(
            acciones,
            "Ejecutar branding",
            self._ejecutar_branding,
            familia=self.familia,
            tamano=10,
            padx=16,
            pady=9,
        )
        self._btn_ejecutar.pack(side="left", padx=(0, 8))
        _crear_tooltip(
            self._btn_ejecutar,
            "Abre Chrome y aplica la identidad y foto a las cuentas marcadas",
        )

        self._btn_detener = theme.boton_peligro(
            acciones,
            "Detener",
            self._detener_branding,
            familia=self.familia,
            tamano=9,
            padx=14,
            pady=9,
        )
        self._btn_detener.pack(side="left", padx=(0, 8))
        theme.alternar_boton(
            self._btn_detener,
            False,
            color=theme.PELIGRO,
            color_hover=theme.PELIGRO_HOVER,
            color_texto=theme.TINTA_PELIGRO,
        )

        self._btn_avanzado = self._crear_boton_secundario(
            acciones,
            "Opciones avanzadas",
            self._alternar_avanzado,
        )
        self._btn_avanzado.pack(side="right")

        self._btn_manual = self._crear_boton_secundario(
            acciones,
            "Brandeo manual",
            self._abrir_brandeo_manual,
        )
        self._btn_manual.pack(side="right", padx=(0, 8))
        _crear_tooltip(
            self._btn_manual,
            "Abre Chrome 5 minutos para editar una cuenta a mano",
        )

        self._marco_avanzado = tk.Frame(pie, bg=theme.FONDO)
        self._construir_opciones(self._marco_avanzado)

        inferior = tk.Frame(pie, bg=theme.FONDO)
        inferior.pack(fill="x", padx=20, pady=(0, 10))
        self._construir_progreso(inferior)

        self._registrar_atajo("<Control-f>", self._atajo_buscar)
        self._registrar_atajo("<Control-F>", self._atajo_buscar)
        self._registrar_atajo("<Command-f>", self._atajo_buscar)

        self._refrescar_tabla()
        if self._detalle_usuario:
            self._cargar_detalle(self._detalle_usuario)
        self._actualizar_pasos()

    # ------------------------------------------------------------------
    # Pasos contextuales / atajos / filtros
    # ------------------------------------------------------------------
    def _atajo_buscar(self, _evento=None):
        entrada = getattr(self, "_entrada_busqueda", None)
        if entrada is not None:
            try:
                entrada.focus_set()
                entrada.select_range(0, "end")
            except tk.TclError:
                pass
        return "break"

    def _programar_filtro_busqueda(self, *_args) -> None:
        """Debounce de 180 ms para no refrescar la tabla en cada tecla."""
        if self._after_busqueda is not None:
            try:
                self.root.after_cancel(self._after_busqueda)
            except tk.TclError:
                pass
            self._after_busqueda = None
        try:
            self._after_busqueda = self.root.after(
                180, self._ejecutar_busqueda_diferida
            )
        except tk.TclError:
            self._after_busqueda = None

    def _ejecutar_busqueda_diferida(self) -> None:
        self._after_busqueda = None
        self._refrescar_tabla()

    def _limpiar_filtros(self) -> None:
        try:
            self._var_filtro_texto.set("")
            self._var_filtro_seccion.set(FILTRO_TODAS)
            self._var_filtro_estado.set("Todas")
            self._var_incluir_inactivas.set(True)
        except (AttributeError, tk.TclError):
            pass
        self._refrescar_tabla()

    def _ir_a_paso(self, numero: int) -> None:
        """Lleva el foco a la zona existente que corresponde al paso."""
        if numero == 1:
            entrada = getattr(self, "_entrada_busqueda", None)
            if entrada is not None:
                entrada.focus_set()
            return
        if numero == 2:
            if not self._detalle_usuario and self._filtrados:
                self._cambiar_detalle(self._filtrados[0]["usuario"])
            entrada = getattr(self, "_entrada_nombre", None)
            if entrada is not None:
                entrada.focus_set()
                entrada.select_range(0, "end")
            return
        if numero == 3:
            boton = getattr(self, "_btn_fotos", None)
            menu = getattr(self, "_menu_fotos", None)
            if boton is not None:
                boton.focus_set()
            if menu is not None and boton is not None:
                try:
                    menu.post(
                        boton.winfo_rootx(),
                        boton.winfo_rooty() + boton.winfo_height(),
                    )
                except tk.TclError:
                    pass
            return
        boton = getattr(self, "_btn_ejecutar", None)
        if boton is not None:
            try:
                boton.focus_set()
            except tk.TclError:
                pass

    def _calcular_paso_actual(self) -> int:
        if not self.cuentas:
            return 1
        if not self.plan:
            return 2
        if not any(self.fotos.get(fila["usuario"]) for fila in self.cuentas):
            return 3
        return 4

    def _actualizar_pasos(self) -> None:
        botones = getattr(self, "_pasos_botones", None) or {}
        if not botones:
            return
        paso = self._calcular_paso_actual()
        self._paso_actual = paso
        for numero, boton in botones.items():
            try:
                if numero == paso:
                    boton.configure(
                        bg=theme.SUPERFICIE_ALT,
                        fg=theme.ACENTO,
                        highlightbackground=theme.ACENTO,
                        font=(self.familia, 10, "bold"),
                    )
                elif numero < paso:
                    boton.configure(
                        bg=theme.SUPERFICIE,
                        fg=theme.TEXTO,
                        highlightbackground=theme.BORDE,
                        font=(self.familia, 10),
                    )
                else:
                    boton.configure(
                        bg=theme.SUPERFICIE,
                        fg=theme.TEXTO_SEC,
                        highlightbackground=theme.BORDE,
                        font=(self.familia, 10),
                    )
            except tk.TclError:
                pass

    def _alternar_avanzado(self) -> None:
        marco = getattr(self, "_marco_avanzado", None)
        boton = getattr(self, "_btn_avanzado", None)
        if marco is None or boton is None:
            return
        if marco.winfo_manager():
            marco.pack_forget()
            boton.configure(text="Opciones avanzadas")
            return
        marco.pack(
            fill="x",
            padx=20,
            pady=(0, 8),
            after=getattr(self, "_marco_acciones", None),
        )
        boton.configure(text="Ocultar opciones")

    def _crear_boton_accion(self, padre, texto, comando) -> tk.Button:
        return theme.boton_primario(
            padre,
            texto,
            comando,
            familia=self.familia,
            tamano=10,
            padx=16,
            pady=9,
        )

    def _crear_boton_secundario(self, padre, texto, comando) -> tk.Button:
        return theme.boton_secundario(
            padre,
            texto,
            comando,
            familia=self.familia,
            tamano=10,
            padx=12,
            pady=8,
        )

    # ------------------------------------------------------------------
    # Tabla
    # ------------------------------------------------------------------
    def _construir_tabla(self, padre: tk.Frame) -> None:
        marco = theme.tarjeta(padre, padx=0, pady=0)
        marco.pack(fill="both", expand=True)

        encabezado = tk.Frame(marco, bg=theme.SUPERFICIE)
        encabezado.pack(fill="x", padx=14, pady=(10, 6))
        theme.etiqueta_seccion(encabezado, "Cuentas").pack(side="left")
        tk.Label(
            encabezado,
            text="Marca la casilla para brandear",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="right")

        contenedor = tk.Frame(marco, bg=theme.SUPERFICIE)
        contenedor.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        columnas = (
            "sel",
            "usuario",
            "seccion",
            "identidad",
            "nombre",
            "handle",
            "foto",
            "estado",
        )
        self._arbol = ttk.Treeview(
            contenedor, columns=columnas, show="headings", selectmode="browse"
        )
        titulos = {
            "sel": "☑",
            "usuario": "Usuario",
            "seccion": "Sección",
            "identidad": "Identidad",
            "nombre": "Nombre propuesto",
            "handle": "@ propuesto",
            "foto": "Foto",
            "estado": "Estado",
        }
        anchos = {
            "sel": 42,
            "usuario": 145,
            "seccion": 104,
            "identidad": 82,
            "nombre": 200,
            "handle": 125,
            "foto": 52,
            "estado": 100,
        }
        for columna in columnas:
            self._arbol.heading(columna, text=titulos[columna])
            self._arbol.column(
                columna,
                width=anchos[columna],
                minwidth=anchos[columna] if columna != "nombre" else 120,
                anchor=(
                    "center"
                    if columna in ("sel", "foto", "seccion", "identidad")
                    else "w"
                ),
                stretch=columna in ("nombre", "usuario", "handle"),
            )

        # Diferenciación visual de filas: en edición, hover y marcadas.
        try:
            self._arbol.tag_configure("marcada", background="#12262B")
            self._arbol.tag_configure("editando", background="#173A3A")
            self._arbol.tag_configure("hover", background=theme.SUPERFICIE_ALT)
        except tk.TclError:
            pass

        barra = ttk.Scrollbar(
            contenedor, orient="vertical", command=self._arbol.yview
        )
        self._arbol.configure(yscrollcommand=barra.set)
        self._arbol.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")

        self._arbol.bind("<<TreeviewSelect>>", self._al_seleccionar_fila)
        self._arbol.bind("<Button-1>", self._clic_tabla)
        self._arbol.bind("<space>", self._toggle_fila_actual)
        self._arbol.bind("<Motion>", self._al_mover_tabla)
        self._arbol.bind("<Leave>", self._al_salir_tabla)
        self._arbol.bind("<Configure>", self._al_redimensionar_tabla)
        self._arbol.bind("<Double-1>", self._al_doble_clic_tabla)

    def _opciones_filtro_seccion(self) -> tuple:
        """Valores del combo Sección y mapa etiqueta -> código canonico."""
        codigos = []
        for fila in self.cuentas:
            codigo = _seccion_de(fila)
            if codigo and codigo not in codigos:
                codigos.append(codigo)
        codigos.sort(
            key=lambda codigo: ORDEN_SECCIONES.index(codigo)
            if codigo in ORDEN_SECCIONES
            else len(ORDEN_SECCIONES)
        )
        etiquetas = {codigo: _etiqueta_seccion(codigo) for codigo in codigos}
        valores = [FILTRO_TODAS] + [etiquetas[codigo] for codigo in codigos]
        if any(not _seccion_de(fila) for fila in self.cuentas):
            valores.append(ETIQUETA_SIN_SECCION)
        mapa = {etiquetas[codigo]: codigo for codigo in codigos}
        return valores, mapa

    def _actualizar_filtro_secciones(self) -> None:
        combo = getattr(self, "_combo_filtro_seccion", None)
        if combo is None:
            return
        valores, mapa = self._opciones_filtro_seccion()
        self._seccion_por_etiqueta = mapa
        try:
            combo.configure(values=valores)
        except tk.TclError:
            return
        if self._var_filtro_seccion.get() not in valores:
            self._var_filtro_seccion.set(FILTRO_TODAS)

    def _refrescar_tabla(self) -> None:
        if self._arbol is None:
            return
        self._guardar_detalle_actual(avisar=False)
        self._actualizar_filtro_secciones()
        texto = _normalizar_busqueda(self._var_filtro_texto.get())
        seccion_filtro = self._var_filtro_seccion.get()
        estado_filtro = self._var_filtro_estado.get()
        incluir_inactivas = bool(self._var_incluir_inactivas.get())

        filtrados = []
        for fila in self.cuentas:
            if not incluir_inactivas and not bool(fila.get("activa", True)):
                continue
            if seccion_filtro != FILTRO_TODAS:
                seccion = _seccion_de(fila)
                if seccion_filtro == ETIQUETA_SIN_SECCION:
                    if seccion:
                        continue
                elif seccion != self._seccion_por_etiqueta.get(seccion_filtro, ""):
                    continue
            estado = self._estado_cuenta(fila)
            if estado_filtro != "Todas" and ESTADOS.get(estado) != estado_filtro:
                continue
            if texto:
                entrada = self.plan.get(fila["usuario"]) or {}
                campos = " ".join(
                    [
                        fila["usuario"],
                        fila.get("nombre_mostrado", ""),
                        fila.get("handle_actual", ""),
                        fila.get("seccion", ""),
                        _texto(entrada.get("nombre")),
                        _texto(entrada.get("handle")),
                    ]
                )
                if texto not in _normalizar_busqueda(campos):
                    continue
            filtrados.append(fila)

        self._filtrados = filtrados
        self._actualizar_resumen_seleccion()

        arbol = self._arbol
        try:
            y_inicio, y_fin = arbol.yview()
            y_actual = float(y_inicio) if y_fin > y_inicio else 0.0
        except (tk.TclError, TypeError, ValueError):
            y_actual = 0.0

        deseados = []
        iid_por_usuario = {}
        for indice, fila in enumerate(filtrados):
            usuario = fila["usuario"]
            iid = f"u_{usuario}"
            if iid in iid_por_usuario.values():
                iid = f"u_{usuario}_{indice}"
            iid_por_usuario[usuario] = iid
            deseados.append((indice, iid, usuario, fila))

        # Reconciliación en sitio: conserva selección, foco y scroll.
        deseados_iids = {item[1] for item in deseados}
        try:
            sobrantes = [
                iid for iid in arbol.get_children() if iid not in deseados_iids
            ]
            if sobrantes:
                arbol.delete(*sobrantes)
        except tk.TclError:
            return

        for indice, iid, usuario, fila in deseados:
            valores = self._valores_fila(fila)
            tags = self._tags_fila(usuario, iid)
            try:
                if arbol.exists(iid):
                    arbol.item(iid, values=valores, tags=tags)
                    arbol.move(iid, "", indice)
                else:
                    arbol.insert(
                        "", indice, iid=iid, values=valores, tags=tags
                    )
            except tk.TclError:
                continue

        self._iid_usuario = {
            iid: usuario for _indice, iid, usuario, _fila in deseados
        }
        self._hover_iid = ""
        actual = self._detalle_usuario
        iid_actual = iid_por_usuario.get(actual)
        try:
            seleccion = arbol.selection()
            if iid_actual:
                if not seleccion or seleccion[0] != iid_actual:
                    arbol.selection_set(iid_actual)
            elif seleccion:
                arbol.selection_remove(*seleccion)
        except tk.TclError:
            pass
        if y_actual > 0.0:
            try:
                arbol.yview_moveto(y_actual)
            except tk.TclError:
                pass
        elif iid_actual:
            try:
                arbol.see(iid_actual)
            except tk.TclError:
                pass
        self._actualizar_pasos()

    def _valores_fila(self, fila: dict) -> tuple:
        usuario = fila["usuario"]
        entrada = self.plan.get(usuario) or {}
        nombre = _texto(entrada.get("nombre"))
        handle = _texto(entrada.get("handle"))
        foto = "✓" if self.fotos.get(usuario) else "—"
        estado_clave = self._estado_cuenta(fila)
        estado_texto = ESTADOS.get(estado_clave, "")
        simbolo = SIMBOLO_ESTADO.get(estado_clave, "")
        estado = (
            f"{simbolo} {estado_texto}".strip() if estado_texto else ""
        )
        registro = _registro_identidad(entrada.get("registro"))
        identidad = IDENTIDADES_REGISTRO.get(registro, "") or "—"
        return (
            "☑" if usuario in self.seleccionados else "☐",
            usuario,
            _seccion_de(fila) or "—",
            identidad,
            nombre or "—",
            f"@{handle}" if handle else "—",
            foto,
            estado,
        )

    def _tags_fila(self, usuario: str, iid: str = "") -> tuple:
        tags = []
        if usuario and usuario == self._detalle_usuario:
            tags.append("editando")
        if iid and iid == self._hover_iid:
            tags.append("hover")
        if usuario and usuario in self.seleccionados:
            tags.append("marcada")
        return tuple(tags)

    def _actualizar_tags_tabla(self) -> None:
        if self._arbol is None:
            return
        for iid, usuario in list(self._iid_usuario.items()):
            try:
                if self._arbol.exists(iid):
                    self._arbol.item(
                        iid, tags=self._tags_fila(usuario, iid)
                    )
            except tk.TclError:
                continue

    def _al_mover_tabla(self, evento) -> None:
        if self._arbol is None:
            return
        try:
            iid = self._arbol.identify_row(evento.y) or ""
        except tk.TclError:
            return
        if iid == self._hover_iid:
            return
        anterior = self._hover_iid
        self._hover_iid = iid
        for objetivo in (anterior, iid):
            if not objetivo:
                continue
            try:
                if self._arbol.exists(objetivo):
                    usuario = self._iid_usuario.get(objetivo, "")
                    self._arbol.item(
                        objetivo, tags=self._tags_fila(usuario, objetivo)
                    )
            except tk.TclError:
                pass

    def _al_salir_tabla(self, _evento=None) -> None:
        anterior = self._hover_iid
        self._hover_iid = ""
        if anterior and self._arbol is not None:
            try:
                if self._arbol.exists(anterior):
                    usuario = self._iid_usuario.get(anterior, "")
                    self._arbol.item(
                        anterior, tags=self._tags_fila(usuario, anterior)
                    )
            except tk.TclError:
                pass

    def _al_redimensionar_tabla(self, evento=None) -> None:
        if self._arbol is None:
            return
        ancho = int(getattr(evento, "width", 0) or 0) if evento is not None else 0
        if ancho <= 1:
            try:
                ancho = int(self._arbol.winfo_width())
            except tk.TclError:
                return
        if ancho <= 1 or ancho == self._ancho_tabla:
            return
        self._ancho_tabla = ancho
        reducido = ancho < 720
        if reducido == self._display_reducido:
            return
        self._display_reducido = reducido
        try:
            if reducido:
                self._arbol.configure(
                    displaycolumns=("sel", "usuario", "seccion", "estado", "foto")
                )
            else:
                self._arbol.configure(displaycolumns="#all")
        except tk.TclError:
            pass

    def _al_doble_clic_tabla(self, evento):
        if self._arbol is None:
            return None
        try:
            iid = self._arbol.identify_row(evento.y)
            columna = self._arbol.identify_column(evento.x)
        except tk.TclError:
            return None
        if not iid:
            return None
        if columna == "#1":
            return None
        usuario = self._iid_usuario.get(iid, "")
        if usuario:
            self._cambiar_detalle(usuario)
            entrada = getattr(self, "_entrada_nombre", None)
            if entrada is not None:
                try:
                    entrada.focus_set()
                except tk.TclError:
                    pass
        return "break"

    def _refrescar_fila(self, usuario: str) -> None:
        if self._arbol is None:
            return
        fila = self._cuenta_por_usuario(usuario)
        if not fila:
            return
        for iid, usuario_fila in self._iid_usuario.items():
            if usuario_fila != usuario:
                continue
            try:
                self._arbol.item(
                    iid,
                    values=self._valores_fila(fila),
                    tags=self._tags_fila(usuario, iid),
                )
            except tk.TclError:
                pass
            return

    def _actualizar_resumen_seleccion(self) -> None:
        etiqueta = getattr(self, "_lbl_seleccion", None)
        if etiqueta is None:
            return
        total = len(self.cuentas)
        marcados = self._usuarios_marcados()
        visibles = {fila["usuario"] for fila in self._filtrados}
        fuera = [usuario for usuario in marcados if usuario not in visibles]
        conteo: dict = {}
        for usuario in marcados:
            seccion = _seccion_de(self._cuenta_por_usuario(usuario)) or "SIN"
            conteo[seccion] = conteo.get(seccion, 0) + 1
        partes = [
            f"Seleccionadas: {len(marcados)} de {total}",
            f"visibles: {len(self._filtrados)}",
            f"fuera del filtro: {len(fuera)}",
        ]
        for codigo in ORDEN_SECCIONES:
            if conteo.get(codigo):
                partes.append(f"{codigo} {conteo[codigo]}")
        if conteo.get("SIN"):
            partes.append(f"Sin sección {conteo['SIN']}")
        try:
            etiqueta.configure(text=" · ".join(partes))
        except tk.TclError:
            pass

    def _seleccionar_solo_visibles(self) -> None:
        """Reemplaza la seleccion por las cuentas visibles (filtro actual)."""
        self.seleccionados = {fila["usuario"] for fila in self._filtrados}
        self._persistir_plan()
        self._refrescar_tabla()

    def _sumar_visibles(self) -> None:
        """Suma a la seleccion actual las cuentas visibles (filtro actual)."""
        for fila in self._filtrados:
            self.seleccionados.add(fila["usuario"])
        self._persistir_plan()
        self._refrescar_tabla()

    def _quitar_visibles(self) -> None:
        """Quita de la seleccion solo las cuentas visibles (filtro actual)."""
        for fila in self._filtrados:
            self.seleccionados.discard(fila["usuario"])
        self._persistir_plan()
        self._refrescar_tabla()

    def _seleccionar_todas(self) -> None:
        """Compatibilidad: equivale a «Sumar visibles»."""
        self._sumar_visibles()

    def _seleccionar_ninguna(self) -> None:
        """Limpia TODA la seleccion (no solo las visibles)."""
        self.seleccionados.clear()
        self._persistir_plan()
        self._refrescar_tabla()

    def _toggle_usuario(self, usuario: str) -> None:
        if usuario in self.seleccionados:
            self.seleccionados.discard(usuario)
        else:
            self.seleccionados.add(usuario)
        self._refrescar_fila(usuario)
        self._actualizar_resumen_seleccion()

    def _clic_tabla(self, evento):
        if self._arbol is None:
            return None
        iid = self._arbol.identify_row(evento.y)
        columna = self._arbol.identify_column(evento.x)
        if not iid:
            return None
        usuario = self._iid_usuario.get(iid, "")
        if not usuario:
            return None
        try:
            self._arbol.selection_set(iid)
        except tk.TclError:
            pass
        self._cambiar_detalle(usuario)
        if columna == "#1":
            self._toggle_usuario(usuario)
            return "break"
        return None

    def _toggle_fila_actual(self, _evento=None) -> str:
        if self._arbol is None:
            return "break"
        seleccion = self._arbol.selection()
        if not seleccion:
            return "break"
        usuario = self._iid_usuario.get(seleccion[0], "")
        if usuario:
            self._toggle_usuario(usuario)
        return "break"

    def _al_seleccionar_fila(self, _evento=None) -> None:
        if self._arbol is None:
            return
        seleccion = self._arbol.selection()
        if not seleccion:
            return
        usuario = self._iid_usuario.get(seleccion[0], "")
        if usuario and usuario != self._detalle_usuario:
            self._cambiar_detalle(usuario)

    # ------------------------------------------------------------------
    # Panel de detalle
    # ------------------------------------------------------------------
    def _construir_detalle(self, padre: tk.Frame) -> None:
        tarjeta = theme.tarjeta(padre, padx=0, pady=0)
        tarjeta.pack(fill="both", expand=True)

        encabezado = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        encabezado.pack(fill="x", padx=14, pady=(10, 4))
        fila_titulo = tk.Frame(encabezado, bg=theme.SUPERFICIE)
        fila_titulo.pack(fill="x")
        self._lbl_detalle = tk.Label(
            fila_titulo,
            text="Detalle de la cuenta",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 12, "bold"),
            anchor="w",
        )
        self._lbl_detalle.pack(side="left")
        self._lbl_borrador = tk.Label(
            fila_titulo,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 8, "bold"),
            anchor="e",
        )
        self._lbl_borrador.pack(side="right")

        lienzo = tk.Canvas(tarjeta, bg=theme.SUPERFICIE, highlightthickness=0)
        barra = ttk.Scrollbar(tarjeta, orient="vertical", command=lienzo.yview)
        lienzo.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        lienzo.pack(
            side="left", fill="both", expand=True, padx=(14, 6), pady=(0, 10)
        )
        self._limpiar_rueda_detalle()
        self._lienzo_detalle = lienzo

        marco = tk.Frame(lienzo, bg=theme.SUPERFICIE)
        ventana = lienzo.create_window((0, 0), window=marco, anchor="nw")
        marco.bind(
            "<Configure>",
            lambda _e: lienzo.configure(scrollregion=lienzo.bbox("all")),
        )
        lienzo.bind(
            "<Configure>",
            lambda evento: lienzo.itemconfigure(ventana, width=evento.width),
        )

        interior = tk.Frame(marco, bg=theme.SUPERFICIE)
        interior.pack(fill="both", expand=True, padx=4, pady=4)
        marco = interior

        def _fila_etiqueta(texto: str):
            contenedor = tk.Frame(marco, bg=theme.SUPERFICIE)
            contenedor.pack(fill="x", pady=(0, 2))
            tk.Label(
                contenedor,
                text=texto,
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
                anchor="w",
            ).pack(side="left")
            return contenedor

        def _entrada(var: tk.StringVar) -> tk.Entry:
            entrada = theme.entrada(
                marco, var, familia=self.familia, tamano=10, ancho=10
            )
            entrada.pack(fill="x", ipady=3, pady=(0, 6))
            entrada.bind("<KeyRelease>", self._marcar_detalle_sucio)
            entrada.bind("<FocusOut>", lambda _e: self._guardar_detalle_actual())
            return entrada

        theme.etiqueta_seccion(marco, "Identidad").pack(fill="x", pady=(0, 2))
        self._lbl_detalle_seccion = tk.Label(
            marco,
            text="Sección: —",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9, "bold"),
            anchor="w",
        )
        self._lbl_detalle_seccion.pack(fill="x", pady=(0, 8))

        fila_nombre = _fila_etiqueta("Nombre (máx. 50)")
        self._lbl_nombre_count = tk.Label(
            fila_nombre,
            text="0/50",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        )
        self._lbl_nombre_count.pack(side="right")
        self._var_nombre = tk.StringVar()
        self._entrada_nombre = _entrada(self._var_nombre)
        _crear_tooltip(self._entrada_nombre, "Nombre visible propuesto (máx. 50)")

        _fila_etiqueta("@ (handle, 4-15 letras/números/_)")
        self._var_handle = tk.StringVar()
        self._entrada_handle = _entrada(self._var_handle)
        self._lbl_handle_validacion = tk.Label(
            marco,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 8),
            anchor="w",
        )
        self._lbl_handle_validacion.pack(fill="x", pady=(0, 6))

        contador = _fila_etiqueta("Bio (máx. 160)")
        self._lbl_bio_count = tk.Label(
            contador,
            text="0/160",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        )
        self._lbl_bio_count.pack(side="right")
        self._txt_bio = tk.Text(
            marco,
            height=4,
            wrap="word",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            insertbackground=theme.ACENTO,
            relief="flat",
            font=(self.familia, 10),
            highlightthickness=2,
            highlightbackground=theme.BORDE,
            highlightcolor=theme.FOCO,
        )
        self._txt_bio.pack(fill="x", pady=(0, 6))
        self._txt_bio.bind("<<Modified>>", self._bio_modificada)
        self._txt_bio.bind("<FocusOut>", lambda _e: self._guardar_detalle_actual())

        _fila_etiqueta("Ubicación (máx. 30)")
        self._var_ubicacion = tk.StringVar(value="México")
        _entrada(self._var_ubicacion)

        self._lbl_validaciones = tk.Label(
            marco,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 8),
            anchor="w",
            justify="left",
            wraplength=340,
        )
        self._lbl_validaciones.pack(fill="x", pady=(0, 4))

        theme.separador(marco).pack(fill="x", pady=(8, 10))
        theme.etiqueta_seccion(marco, "Fotos").pack(fill="x", pady=(0, 6))

        foto_fila = tk.Frame(marco, bg=theme.SUPERFICIE)
        foto_fila.pack(fill="x", pady=(4, 2))
        tk.Label(
            foto_fila,
            text="Foto de perfil",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left")
        self._crear_boton_secundario(
            foto_fila, "Elegir foto", self._elegir_foto_detalle
        ).pack(side="right")
        self._crear_boton_secundario(
            foto_fila, "Quitar", self._quitar_foto_detalle
        ).pack(side="right", padx=(0, 4))

        self._var_foto = tk.StringVar()
        self._entrada_foto = theme.entrada(
            marco, self._var_foto, familia=self.familia, tamano=8, ancho=10
        )
        self._entrada_foto.pack(fill="x", ipady=2, pady=(0, 4))
        self._entrada_foto.bind("<FocusOut>", self._foto_editada)
        self._lbl_preview_foto = tk.Label(
            marco,
            text="Sin imagen",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            height=6,
        )
        self._lbl_preview_foto.pack(fill="x", pady=(0, 10))

        portada_fila = tk.Frame(marco, bg=theme.SUPERFICIE)
        portada_fila.pack(fill="x", pady=(0, 2))
        tk.Label(
            portada_fila,
            text="Portada (opcional)",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left")
        self._crear_boton_secundario(
            portada_fila, "Elegir portada", self._elegir_portada_detalle
        ).pack(side="right")
        self._crear_boton_secundario(
            portada_fila, "Quitar", self._quitar_portada_detalle
        ).pack(side="right", padx=(0, 4))

        self._var_portada = tk.StringVar()
        self._entrada_portada = theme.entrada(
            marco, self._var_portada, familia=self.familia, tamano=8, ancho=10
        )
        self._entrada_portada.pack(fill="x", ipady=2, pady=(0, 4))
        self._entrada_portada.bind("<FocusOut>", self._portada_editada)
        self._lbl_preview_portada = tk.Label(
            marco,
            text="Sin imagen",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            height=3,
        )
        self._lbl_preview_portada.pack(fill="x", pady=(0, 8))

        theme.separador(marco).pack(fill="x", pady=(8, 10))
        theme.etiqueta_seccion(marco, "Estado").pack(fill="x", pady=(0, 4))
        self._lbl_detalle_estado = tk.Label(
            marco,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
            wraplength=340,
        )
        self._lbl_detalle_estado.pack(fill="x")
        self._enlazar_rueda_detalle(lienzo, marco)

    def _enlazar_rueda_detalle(self, lienzo: tk.Canvas, marco: tk.Frame) -> None:
        """Rueda del raton solo sobre el panel de detalle (sin bind_all)."""

        def _rueda(evento):
            try:
                delta = int(getattr(evento, "delta", 0) or 0)
            except (TypeError, ValueError):
                delta = 0
            if sys.platform == "darwin":
                pasos = -delta
            elif delta == 0:
                pasos = 0
            else:
                pasos = (
                    -int(delta / 120)
                    if abs(delta) >= 120
                    else (-1 if delta > 0 else 1)
                )
            if pasos:
                try:
                    primero, ultimo = lienzo.yview()
                    if not (primero <= 0.0 and ultimo >= 1.0):
                        lienzo.yview_scroll(pasos, "units")
                except tk.TclError:
                    pass
            return "break"

        vistos: set = set()

        def _enlazar(widget):
            if widget in vistos:
                return
            vistos.add(widget)
            if isinstance(widget, (tk.Text, tk.Listbox)):
                return
            try:
                ident = widget.bind("<MouseWheel>", _rueda, add="+")
            except tk.TclError:
                ident = None
            if ident:
                self._rueda_bindings.append((widget, "<MouseWheel>", ident))
            try:
                hijos = widget.winfo_children()
            except tk.TclError:
                hijos = []
            for hijo in hijos:
                _enlazar(hijo)

        _enlazar(lienzo)
        _enlazar(marco)

    def _cambiar_detalle(self, usuario: str) -> None:
        if usuario == self._detalle_usuario:
            return
        self._guardar_detalle_actual(avisar=False)
        self._cargar_detalle(usuario)

    def _cargar_detalle(self, usuario: str) -> None:
        self._detalle_usuario = usuario
        cuenta = self._cuenta_por_usuario(usuario)
        entrada = self.plan.get(usuario) or {}
        self._cargando_detalle = True
        try:
            self._lbl_detalle_seccion.configure(
                text=f"Sección: {_etiqueta_seccion(cuenta.get('seccion') if cuenta else '')}"
            )
            self._var_nombre.set(
                _texto(entrada.get("nombre"))
                or (_texto(cuenta.get("nombre_mostrado")) if cuenta else "")
            )
            self._var_handle.set(
                _texto(entrada.get("handle")).lstrip("@")
                or (_texto(cuenta.get("handle_actual")).lstrip("@") if cuenta else "")
            )
            self._var_ubicacion.set(
                _texto(entrada.get("ubicacion")) or "México"
            )
            self._txt_bio.delete("1.0", "end")
            self._txt_bio.insert("1.0", _texto(entrada.get("bio")))
            self._txt_bio.edit_modified(False)
            self._var_foto.set(self.fotos.get(usuario, ""))
            self._var_portada.set(self.portadas.get(usuario, ""))
            self._lbl_detalle.configure(
                text=(
                    f"@{usuario}  ·  {_seccion_de(cuenta) or 'sin sección'}"
                    if cuenta
                    else f"@{usuario}"
                )
            )
            self._actualizar_contador_bio()
            self._mostrar_preview(
                self._lbl_preview_foto, self._var_foto.get(), (220, 160)
            )
            self._mostrar_preview(
                self._lbl_preview_portada, self._var_portada.get(), (320, 96)
            )
            if cuenta:
                estado_clave = self._estado_cuenta(cuenta)
                estado = ESTADOS.get(estado_clave, "—")
                simbolo = SIMBOLO_ESTADO.get(estado_clave, "")
                sesion = (
                    "con sesión"
                    if self._tiene_sesion(cuenta)
                    else "sin sesión"
                )
                foto = "con foto" if self.fotos.get(usuario) else "sin foto"
                texto_estado = (
                    f"Estado: {simbolo} {estado} · {sesion} · {foto}"
                )
            else:
                texto_estado = "Cuenta no encontrada."
            lbl_estado = getattr(self, "_lbl_detalle_estado", None)
            if lbl_estado is not None:
                lbl_estado.configure(text=texto_estado)
        finally:
            self._cargando_detalle = False
        self._detalle_sucio = False
        self._actualizar_borrador()
        self._actualizar_validaciones_detalle()
        self._actualizar_tags_tabla()
        self._actualizar_pasos()

    def _actualizar_borrador(self) -> None:
        etiqueta = getattr(self, "_lbl_borrador", None)
        if etiqueta is None:
            return
        try:
            if self._detalle_sucio:
                etiqueta.configure(text="● Borrador sin guardar", fg=theme.AVISO)
            elif self._detalle_usuario:
                etiqueta.configure(text="Guardado", fg=theme.TEXTO_SEC)
            else:
                etiqueta.configure(text="", fg=theme.TEXTO_SEC)
        except tk.TclError:
            pass

    def _actualizar_validaciones_detalle(self) -> None:
        nombre_lbl = getattr(self, "_lbl_nombre_count", None)
        handle_lbl = getattr(self, "_lbl_handle_validacion", None)
        valid_lbl = getattr(self, "_lbl_validaciones", None)
        if self._var_nombre is None or self._txt_bio is None:
            return
        try:
            nombre = self._var_nombre.get().strip()
            handle = self._var_handle.get().strip().lstrip("@")
            bio = self._txt_bio.get("1.0", "end-1c").strip()
            ubicacion = self._var_ubicacion.get().strip()
        except (AttributeError, tk.TclError):
            return
        if nombre_lbl is not None:
            try:
                nombre_lbl.configure(
                    text=f"{len(nombre)}/50",
                    fg=theme.PELIGRO if len(nombre) > 50 else theme.TEXTO_SEC,
                )
            except tk.TclError:
                pass
        handle_ok = bool(re.match(r"^[A-Za-z0-9_]{4,15}$", handle))
        if handle_lbl is not None:
            if handle_ok:
                texto_h, color_h = "✓ @ válido", theme.EXITO
            elif not handle:
                texto_h, color_h = "Sin @ propuesto", theme.TEXTO_SEC
            else:
                texto_h = "✕ @ inválido: 4-15 letras, números o _"
                color_h = theme.PELIGRO
            try:
                handle_lbl.configure(text=texto_h, fg=color_h)
            except tk.TclError:
                pass
        if valid_lbl is None:
            return
        problemas = []
        if not nombre:
            problemas.append("falta nombre")
        elif len(nombre) > 50:
            problemas.append("nombre > 50")
        if not handle_ok:
            problemas.append("@ inválido")
        if not bio:
            problemas.append("falta bio")
        elif len(bio) > 160:
            problemas.append("bio > 160")
        if len(ubicacion) > 30:
            problemas.append("ubicación > 30")
        if not self._detalle_usuario:
            texto_v, color_v = "", theme.TEXTO_SEC
        elif problemas:
            texto_v = "Revisa antes de ejecutar: " + ", ".join(problemas) + "."
            color_v = theme.AVISO
        else:
            texto_v = "✓ Listo para ejecutar · nombre, @ y bio válidos."
            color_v = theme.EXITO
        try:
            valid_lbl.configure(text=texto_v, fg=color_v)
        except tk.TclError:
            pass

    def _marcar_detalle_sucio(self, _evento=None) -> None:
        if self._cargando_detalle:
            return
        self._detalle_sucio = True
        self._actualizar_contador_bio()
        self._actualizar_borrador()

    def _bio_modificada(self, _evento=None) -> None:
        if self._txt_bio is None:
            return
        if self._cargando_detalle or self._bio_ajustando:
            try:
                self._txt_bio.edit_modified(False)
            except tk.TclError:
                pass
            return
        self._bio_ajustando = True
        try:
            texto = self._txt_bio.get("1.0", "end-1c")
            if len(texto) > 160:
                self._txt_bio.delete("1.0", "end")
                self._txt_bio.insert("1.0", texto[:160])
                texto = texto[:160]
            self._detalle_sucio = True
            self._lbl_bio_count.configure(text=f"{len(texto)}/160")
            self._txt_bio.edit_modified(False)
        except tk.TclError:
            pass
        finally:
            self._bio_ajustando = False
        self._actualizar_borrador()
        self._actualizar_validaciones_detalle()

    def _actualizar_contador_bio(self) -> None:
        if self._txt_bio is None:
            return
        try:
            texto = self._txt_bio.get("1.0", "end-1c")
            self._lbl_bio_count.configure(text=f"{len(texto)}/160")
        except tk.TclError:
            pass
        self._actualizar_validaciones_detalle()

    def _guardar_detalle_actual(self, avisar: bool = True) -> None:
        usuario = self._detalle_usuario
        if not usuario or self._cargando_detalle or not self._detalle_sucio:
            return
        cuenta = self._cuenta_por_usuario(usuario)
        if not cuenta:
            return
        try:
            nombre = self._var_nombre.get().strip()[:50]
            handle = self._var_handle.get().strip().lstrip("@")[:15]
            bio = self._txt_bio.get("1.0", "end-1c").strip()[:160]
            ubicacion = self._var_ubicacion.get().strip()[:30] or "México"
            entrada = dict(self.plan.get(usuario) or {})
            entrada.update(
                {
                    "nombre": nombre,
                    "handle": handle,
                    "bio": bio,
                    "ubicacion": ubicacion,
                }
            )
            entrada.setdefault("origen_ia", False)
            self.plan[usuario] = entrada

            foto = self._var_foto.get().strip()
            if foto:
                self.fotos[usuario] = foto
            else:
                self.fotos.pop(usuario, None)
            portada = self._var_portada.get().strip()
            if portada:
                self.portadas[usuario] = portada
            else:
                self.portadas.pop(usuario, None)
        except Exception as error:
            if avisar:
                self._mensaje(f"No se guardaron los cambios: {error}", error=True)
            return
        self._detalle_sucio = False
        self._persistir_plan()
        self._refrescar_fila(usuario)
        self._actualizar_borrador()
        self._actualizar_validaciones_detalle()
        self._actualizar_pasos()

    def _foto_editada(self, _evento=None) -> None:
        if self._cargando_detalle:
            return
        self._detalle_sucio = True
        self._mostrar_preview(
            self._lbl_preview_foto, self._var_foto.get().strip(), (220, 160)
        )
        self._guardar_detalle_actual()

    def _portada_editada(self, _evento=None) -> None:
        if self._cargando_detalle:
            return
        self._detalle_sucio = True
        self._mostrar_preview(
            self._lbl_preview_portada, self._var_portada.get().strip(), (320, 96)
        )
        self._guardar_detalle_actual()

    def _elegir_foto_detalle(self) -> None:
        if not self._detalle_usuario:
            return
        ruta = filedialog.askopenfilename(
            title="Elegir foto de perfil",
            filetypes=FILTRO_ARCHIVOS_IMAGEN,
            parent=self.root,
        )
        if not ruta:
            return
        self._var_foto.set(ruta)
        self._detalle_sucio = True
        self._mostrar_preview(self._lbl_preview_foto, ruta, (220, 160))
        self._guardar_detalle_actual()

    def _quitar_foto_detalle(self) -> None:
        if not self._detalle_usuario:
            return
        self._var_foto.set("")
        self._detalle_sucio = True
        self._mostrar_preview(self._lbl_preview_foto, "", (220, 160))
        self._guardar_detalle_actual()

    def _elegir_portada_detalle(self) -> None:
        if not self._detalle_usuario:
            return
        ruta = filedialog.askopenfilename(
            title="Elegir portada",
            filetypes=FILTRO_ARCHIVOS_IMAGEN,
            parent=self.root,
        )
        if not ruta:
            return
        self._var_portada.set(ruta)
        self._detalle_sucio = True
        self._mostrar_preview(self._lbl_preview_portada, ruta, (320, 96))
        self._guardar_detalle_actual()

    def _quitar_portada_detalle(self) -> None:
        if not self._detalle_usuario:
            return
        self._var_portada.set("")
        self._detalle_sucio = True
        self._mostrar_preview(self._lbl_preview_portada, "", (320, 96))
        self._guardar_detalle_actual()

    def _mostrar_preview(self, etiqueta, ruta: str, tamano: tuple) -> None:
        if etiqueta is None:
            return
        ruta = _texto(ruta)
        try:
            etiqueta.configure(image="", text="Sin imagen")
        except tk.TclError:
            return
        if not ruta or not os.path.isfile(ruta):
            return
        try:
            from PIL import Image, ImageTk

            imagen = Image.open(ruta)
            imagen.thumbnail(tamano)
            foto = ImageTk.PhotoImage(imagen)
            etiqueta.configure(image=foto, text="")
            self._preview_refs[str(etiqueta)] = foto
        except Exception:
            try:
                etiqueta.configure(text="No se pudo abrir la imagen")
            except tk.TclError:
                pass

    # ------------------------------------------------------------------
    # Seleccion / opciones
    # ------------------------------------------------------------------
    def _usuarios_marcados(self) -> list:
        marcados = self.seleccionados
        return [
            fila["usuario"]
            for fila in self.cuentas
            if fila["usuario"] in marcados
        ]

    def _usuarios_objetivo(self) -> list:
        """Solo las cuentas marcadas (nunca cae a "todos los visibles")."""
        return self._usuarios_marcados()

    def _construir_opciones(self, padre: tk.Frame) -> None:
        opciones = theme.tarjeta(padre, padx=16, pady=12)
        opciones.pack(fill="x")
        theme.etiqueta_seccion(opciones, "Opciones avanzadas").pack(anchor="w")
        tk.Label(
            opciones,
            text="Solo cambia estos valores si te lo indicó tu administrador.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(anchor="w", pady=(2, 8))

        fila1 = tk.Frame(opciones, bg=theme.SUPERFICIE)
        fila1.pack(fill="x", pady=(0, 4))
        self._var_usar_ia = tk.BooleanVar(value=True)
        self._check(fila1, "Usar IA", self._var_usar_ia).pack(side="left")
        tk.Label(
            fila1,
            text="Contexto:",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left", padx=(10, 4))
        self._var_contexto = tk.StringVar()
        theme.entrada(
            fila1, self._var_contexto, familia=self.familia, tamano=9, ancho=34
        ).pack(side="left", ipady=1)

        fila2 = tk.Frame(opciones, bg=theme.SUPERFICIE)
        fila2.pack(fill="x", pady=(0, 4))
        self._var_pausa = tk.StringVar(value="8")
        self._var_captcha = tk.StringVar(value="60")
        self._var_cambiar_handle = tk.BooleanVar(value=False)
        self._var_cambiar_portada = tk.BooleanVar(value=False)
        self._var_solo_sesion = tk.BooleanVar(value=True)
        self._spin(
            fila2, "Pausa (s):", self._var_pausa, 0, 120
        ).pack(side="left", padx=(0, 6))
        self._spin(
            fila2, "Esperar captcha (s):", self._var_captcha, 0, 300
        ).pack(side="left", padx=(0, 10))
        self._check(
            fila2, "Cambiar @ (opcional)", self._var_cambiar_handle
        ).pack(side="left")
        self._check(
            fila2, "Cambiar portada (opcional)", self._var_cambiar_portada
        ).pack(side="left", padx=(10, 0))
        self._check(
            fila2, "Solo cuentas con sesión", self._var_solo_sesion
        ).pack(side="left", padx=(10, 0))

        fila3 = tk.Frame(opciones, bg=theme.SUPERFICIE)
        fila3.pack(fill="x", pady=(0, 4))
        tk.Label(
            fila3,
            text="Identidad:",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left")
        self._var_identidad = tk.StringVar(value=IDENTIDAD_AUTO)
        self._combo_identidad = ttk.Combobox(
            fila3,
            textvariable=self._var_identidad,
            state="readonly",
            width=36,
            values=list(IDENTIDADES_BRANDING),
        )
        self._combo_identidad.pack(side="left", padx=(6, 0))
        self._var_navegadores = tk.StringVar(value="4")
        self._spin(
            fila3, "Navegadores:", self._var_navegadores, 1, 4
        ).pack(side="left", padx=(12, 0))

        fila4 = tk.Frame(opciones, bg=theme.SUPERFICIE)
        fila4.pack(fill="x", pady=(0, 4))
        self._var_solo_visibles_ejecutar = tk.BooleanVar(value=True)
        self._check(
            fila4,
            "Ejecutar solo las cuentas visibles (sección/estado actual)",
            self._var_solo_visibles_ejecutar,
        ).pack(side="left")

    def _check(self, padre, texto, variable, comando=None) -> tk.Checkbutton:
        return tk.Checkbutton(
            padre,
            text=texto,
            variable=variable,
            command=comando,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            activebackground=theme.SUPERFICIE,
            activeforeground=theme.TEXTO,
            selectcolor=theme.SUPERFICIE_ALT,
            highlightthickness=1,
            highlightbackground=theme.SUPERFICIE,
            highlightcolor=theme.FOCO,
            font=(self.familia, 9),
        )

    def _spin(self, padre, texto, variable, desde, hasta) -> tk.Frame:
        marco = tk.Frame(padre, bg=theme.SUPERFICIE)
        tk.Label(
            marco,
            text=texto,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left")
        tk.Spinbox(
            marco,
            from_=desde,
            to=hasta,
            textvariable=variable,
            width=5,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            buttonbackground=theme.SUPERFICIE_ALT,
            insertbackground=theme.ACENTO,
            relief="flat",
            font=(self.familia, 9),
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            highlightcolor=theme.FOCO,
        ).pack(side="left", padx=(4, 0))
        return marco

    def _hay_proxies_locales(self) -> bool:
        try:
            from core.config import resolver_ruta

            carpeta = Path(resolver_ruta("data/proxies"))
        except Exception:
            carpeta = config.dir_datos() / "data" / "proxies"
        try:
            return carpeta.is_dir() and any(carpeta.glob("*.txt"))
        except Exception:
            return False

    def _construir_progreso(self, padre: tk.Frame) -> None:
        marco = theme.tarjeta(padre, padx=16, pady=12)
        marco.pack(fill="x")

        encabezado = tk.Frame(marco, bg=theme.SUPERFICIE)
        encabezado.pack(fill="x")
        theme.etiqueta_seccion(encabezado, "Progreso").pack(side="left")
        self._lbl_contador = tk.Label(
            encabezado,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 9, "bold"),
        )
        self._lbl_contador.pack(side="right")

        self._lbl_progreso = tk.Label(
            marco,
            text="Listo.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
        )
        self._lbl_progreso.pack(fill="x", pady=(2, 2))

        fila_ultimo = tk.Frame(marco, bg=theme.SUPERFICIE)
        fila_ultimo.pack(fill="x", pady=(0, 6))
        self._lbl_ultimo_evento = tk.Label(
            fila_ultimo,
            text="Último evento: sin actividad todavía.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._lbl_ultimo_evento.pack(side="left", fill="x", expand=True)
        self._btn_log = tk.Button(
            fila_ultimo,
            text="Ver registro",
            command=self._alternar_log,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            activebackground=theme.SUPERFICIE_ALT,
            activeforeground=theme.TEXTO,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            highlightcolor=theme.FOCO,
            takefocus=True,
            cursor="hand2",
            font=(self.familia, 8, "bold"),
            padx=8,
            pady=3,
        )
        self._btn_log.pack(side="right", padx=(8, 0))

        self._barra = ttk.Progressbar(
            marco, orient="horizontal", mode="determinate", maximum=100
        )
        self._barra.pack(fill="x", pady=(0, 8))

        self._txt_log = tk.Text(
            marco,
            height=4,
            wrap="none",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO_SEC,
            insertbackground=theme.ACENTO,
            relief="flat",
            font=("Consolas", 9),
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            state="disabled",
        )
        # El registro se muestra al iniciar un brandeo; en reposo el panel
        # queda compacto y la tabla conserva el espacio.
        self._txt_log_visible = False

    def _alternar_log(self) -> None:
        self._mostrar_log(not bool(self._txt_log_visible))

    def _mostrar_log(self, visible: bool = True) -> None:
        registro = getattr(self, "_txt_log", None)
        if registro is None:
            return
        try:
            if visible and not registro.winfo_manager():
                registro.pack(fill="x")
            elif not visible and registro.winfo_manager():
                registro.pack_forget()
            self._txt_log_visible = bool(visible)
            boton = getattr(self, "_btn_log", None)
            if boton is not None:
                boton.configure(
                    text="Ocultar registro" if visible else "Ver registro"
                )
        except tk.TclError:
            pass

    def _actualizar_ultimo_evento(self, texto: str, tipo: str = "info") -> None:
        etiqueta = getattr(self, "_lbl_ultimo_evento", None)
        if etiqueta is None:
            return
        color = {
            "ok": theme.EXITO,
            "error": theme.PELIGRO,
            "aviso": theme.AVISO,
            "info": theme.TEXTO_SEC,
        }.get(tipo, theme.TEXTO_SEC)
        try:
            etiqueta.configure(text=str(texto or "")[:200], fg=color)
        except tk.TclError:
            pass

    def _limpiar_banner(self, token: int) -> None:
        if token != self._banner_token:
            return
        self._after_banner = None
        etiqueta = self._lbl_estado
        if etiqueta is None:
            return
        try:
            etiqueta.configure(text="")
        except tk.TclError:
            pass

    def _mensaje(self, texto: str, error: bool = False) -> None:
        etiqueta = self._lbl_estado
        if etiqueta is None:
            return
        if self._after_banner is not None:
            try:
                self.root.after_cancel(self._after_banner)
            except tk.TclError:
                pass
            self._after_banner = None
        self._banner_token = int(getattr(self, "_banner_token", 0)) + 1
        token = self._banner_token
        try:
            etiqueta.configure(
                text=str(texto or "")[:220],
                fg=theme.PELIGRO if error else theme.TEXTO,
            )
        except tk.TclError:
            pass
        # Los éxitos se desvanecen a los ~4.5 s; los errores permanecen.
        if (
            not error
            and str(texto or "").strip()
            and not (
                getattr(self, "_branding_activo", False)
                or getattr(self, "_generando", False)
                or getattr(self, "_recargando", False)
            )
        ):
            try:
                self._after_banner = self.root.after(
                    4500, lambda t=token: self._limpiar_banner(t)
                )
            except tk.TclError:
                self._after_banner = None

    def _log(self, texto: str) -> None:
        if self._txt_log is None:
            return
        try:
            self._txt_log.configure(state="normal")
            self._txt_log.insert(
                "end", f"[{time.strftime('%H:%M:%S')}] {texto}\n"
            )
            lineas = int(self._txt_log.index("end-1c").split(".")[0])
            if lineas > 600:
                self._txt_log.delete("1.0", f"{lineas - 600}.0")
            self._txt_log.see("end")
            self._txt_log.configure(state="disabled")
        except tk.TclError:
            pass

    def _limpiar_progreso(self) -> None:
        if self._txt_log is not None:
            try:
                self._txt_log.configure(state="normal")
                self._txt_log.delete("1.0", "end")
                self._txt_log.configure(state="disabled")
            except tk.TclError:
                pass
        if self._barra is not None:
            try:
                self._barra.configure(value=0, maximum=100)
            except tk.TclError:
                pass
        if self._lbl_contador is not None:
            try:
                self._lbl_contador.configure(text="")
            except tk.TclError:
                pass
        if self._lbl_progreso is not None:
            try:
                self._lbl_progreso.configure(text="Listo.")
            except tk.TclError:
                pass
        if self._lbl_ultimo_evento is not None:
            try:
                self._lbl_ultimo_evento.configure(
                    text="Último evento: sin actividad todavía.",
                    fg=theme.TEXTO_SEC,
                )
            except tk.TclError:
                pass

    def _habilitar_acciones(self) -> None:
        activo = self._branding_activo
        bloqueado = activo or self._generando
        theme.alternar_boton(
            self._btn_generar,
            not bloqueado,
            color=theme.SUPERFICIE_ALT,
            color_hover=theme.BORDE,
            color_texto=theme.TEXTO,
        )
        theme.alternar_boton(
            self._btn_ejecutar,
            not bloqueado,
            color=theme.ACENTO,
            color_hover=theme.ACENTO_HOVER,
            color_texto=theme.TINTA_ACENTO,
        )
        boton_fotos = getattr(self, "_btn_fotos", None)
        if boton_fotos is not None:
            try:
                boton_fotos.configure(
                    state="disabled" if bloqueado else "normal"
                )
            except tk.TclError:
                pass
        for boton in (self._btn_recargar, self._btn_manual):
            if boton is None:
                continue
            try:
                boton.configure(state="disabled" if activo else "normal")
            except tk.TclError:
                pass

    # ------------------------------------------------------------------
    # Generacion de propuestas
    # ------------------------------------------------------------------
    def _generar_propuestas(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE,
                "Hay un brandeo en curso. Espera o detenlo.",
                parent=self.root,
            )
            return
        if self._generando:
            return
        self._guardar_detalle_actual(avisar=False)
        usuarios = self._usuarios_objetivo()
        if not usuarios:
            messagebox.showinfo(
                APP_NOMBRE,
                "Marca al menos una cuenta en la columna de selección.\n\n"
                "Usa «Seleccionar visibles» para marcar el filtro actual o "
                "marca una por una.",
                parent=self.root,
            )
            return

        conjunto = set(usuarios)
        cuentas = [dict(fila) for fila in self.cuentas if fila["usuario"] in conjunto]
        contexto = self._var_contexto.get().strip()
        usar_ia = bool(self._var_usar_ia.get())
        registro_por_usuario = self._registros_para_generacion(usuarios)
        detalle_identidad = self._texto_identidad(registro_por_usuario)

        self._generando = True
        self._habilitar_acciones()
        mensaje = f"Generando propuestas para {len(cuentas)} cuenta(s)..."
        if detalle_identidad:
            mensaje = f"{mensaje} {detalle_identidad}"
        self._mensaje(mensaje)
        self._log(
            f"Generando propuestas para {len(cuentas)} cuenta(s) "
            f"(IA: {'sí' if usar_ia else 'no'})."
        )
        if detalle_identidad:
            self._log(detalle_identidad)
        self._hilo(
            self._worker_generar,
            cuentas,
            contexto,
            usar_ia,
            registro_por_usuario,
        )

    def _registros_para_generacion(self, usuarios) -> Optional[dict]:
        """Mapa usuario -> registro segun el combo Identidad.

        Automático usa el ``tipo_cuenta`` de cada cuenta (politica/activista/
        ciudadana) si lo tiene; si ninguna lo tiene, deja el estilo por
        sección (None). Mezcla reparte los tres; los demás son fijos.
        """
        modo = IDENTIDADES_BRANDING.get(self._var_identidad.get(), "")
        if not modo:
            elegidos = {str(usuario) for usuario in usuarios or ()}
            mapa = {}
            for fila in self.cuentas:
                usuario = str(fila.get("usuario") or "")
                if usuario not in elegidos:
                    continue
                registro = _registro_identidad(fila.get("tipo_cuenta"))
                if registro:
                    mapa[usuario] = registro
            return mapa or None
        if modo == "mezcla":
            return _repartir_mezcla_identidad(usuarios)
        return {
            str(usuario): modo
            for usuario in usuarios or ()
            if _texto(usuario)
        }

    def _texto_identidad(self, registro_por_usuario) -> str:
        """Mensaje legible de la identidad elegida (mezcla o registro unico)."""
        if not registro_por_usuario:
            return ""
        modo = IDENTIDADES_BRANDING.get(self._var_identidad.get(), "")
        if not modo:
            conteo = _conteo_registros(registro_por_usuario)
            detalle = " · ".join(
                f"{IDENTIDADES_REGISTRO[registro]} {conteo[registro]}"
                for registro in REGISTROS_IDENTIDAD
                if conteo.get(registro)
            )
            return (
                f"Identidad: automática (según tipo) ({detalle})."
                if detalle else ""
            )
        if modo == "mezcla":
            conteo = _conteo_registros(registro_por_usuario)
            detalle = " · ".join(
                f"{IDENTIDADES_REGISTRO[registro]} {conteo[registro]}"
                for registro in REGISTROS_IDENTIDAD
                if conteo.get(registro)
            )
            return f"Identidad: mezcla ({detalle})."
        etiqueta = IDENTIDADES_REGISTRO.get(modo, "")
        if not etiqueta:
            return ""
        return f"Identidad: {etiqueta} ({len(registro_por_usuario)} cuenta(s))."

    def _worker_generar(
        self,
        cuentas: list,
        contexto: str,
        usar_ia: bool,
        registro_por_usuario=None,
    ) -> None:
        try:
            from cuentas.branding import generar_branding_por_cuenta

            kwargs = {"contexto": contexto, "usar_ia": usar_ia}
            if registro_por_usuario is not None:
                kwargs["registro_por_usuario"] = registro_por_usuario
            resultado = generar_branding_por_cuenta(cuentas, **kwargs)
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(
                (
                    "generacion_error",
                    f"No se pudieron generar las propuestas: {_redactar_error(error)}",
                )
            )
            return
        self._cola.put(("generacion_ok", resultado))

    def _aplicar_generacion(self, resultado: dict) -> None:
        plan = resultado.get("plan") if isinstance(resultado, dict) else {}
        plan = plan if isinstance(plan, dict) else {}
        if not plan:
            self._mensaje("La generación no devolvió propuestas.", error=True)
            messagebox.showerror(
                APP_NOMBRE,
                "No se generaron propuestas. Inténtalo de nuevo.",
                parent=self.root,
            )
            return
        for usuario, entrada in plan.items():
            if not isinstance(entrada, dict):
                continue
            actual = dict(self.plan.get(usuario) or {})
            actual.pop("tipo", None)
            registro = _registro_identidad(entrada.get("registro"))
            if registro:
                actual["registro"] = registro
            else:
                actual.pop("registro", None)
            actual.update(
                {
                    "nombre": _texto(entrada.get("nombre"))[:50],
                    "handle": _texto(entrada.get("handle")).lstrip("@")[:15],
                    "bio": _texto(entrada.get("bio"))[:160],
                    "ubicacion": _texto(entrada.get("ubicacion"))[:30]
                    or "México",
                    "origen_ia": bool(entrada.get("origen_ia")),
                }
            )
            self.plan[usuario] = actual
        self._persistir_plan()
        self._refrescar_tabla()
        if self._detalle_usuario:
            self._cargar_detalle(self._detalle_usuario)
        origen = str(resultado.get("origen") or "local")
        self._mensaje(
            f"Propuestas listas para {len(plan)} cuenta(s) · origen: {origen}."
        )
        self._log(f"Propuestas listas: {len(plan)} cuenta(s) · origen: {origen}.")
        error = _texto(resultado.get("error"))
        if error:
            self._log(f"Aviso de generación: {error}")

    # ------------------------------------------------------------------
    # Fotos
    # ------------------------------------------------------------------
    def _asignar_foto(self, usuario: str, ruta: str) -> None:
        self.fotos[usuario] = str(ruta)

    def _cargar_fotos_carpeta(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Hay un brandeo en curso.", parent=self.root
            )
            return
        self._guardar_detalle_actual(avisar=False)
        usuarios = self._usuarios_objetivo()
        if not usuarios:
            messagebox.showinfo(
                APP_NOMBRE,
                "Marca al menos una cuenta en la columna de selección.",
                parent=self.root,
            )
            return
        carpeta = filedialog.askdirectory(
            title="Carpeta con fotos de perfil", parent=self.root
        )
        if not carpeta:
            return
        imagenes = plan_mod.listar_imagenes(carpeta)
        if not imagenes:
            messagebox.showwarning(
                APP_NOMBRE,
                "La carpeta no tiene imágenes (png/jpg/jpeg/webp).",
                parent=self.root,
            )
            return

        asignadas = 0
        for usuario, ruta in zip(usuarios, imagenes):
            self._asignar_foto(usuario, ruta)
            asignadas += 1
        self._persistir_plan()
        self._refrescar_tabla()
        if self._detalle_usuario:
            self._cargar_detalle(self._detalle_usuario)
        faltan = max(0, len(usuarios) - asignadas)
        texto = f"Fotos asignadas: {asignadas}."
        if faltan:
            texto += f" {faltan} cuenta(s) quedaron sin foto (faltaron imágenes)."
        self._mensaje(texto)
        self._log(texto)

    def _cargar_fotos_por_seccion(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Hay un brandeo en curso.", parent=self.root
            )
            return
        self._guardar_detalle_actual(avisar=False)
        usuarios = self._usuarios_objetivo()
        if not usuarios:
            messagebox.showinfo(
                APP_NOMBRE,
                "Marca al menos una cuenta en la columna de selección.",
                parent=self.root,
            )
            return
        raiz = filedialog.askdirectory(
            title="Carpeta raíz con subcarpetas por sección (CI/IP/LIB/JUS)",
            parent=self.root,
        )
        if not raiz:
            return
        carpetas = {}
        try:
            for hijo in Path(raiz).iterdir():
                if not hijo.is_dir():
                    continue
                codigo = _codigo_carpeta_seccion(hijo.name)
                if codigo:
                    carpetas[codigo] = hijo
        except OSError:
            carpetas = {}

        imagenes_por_seccion = {
            codigo: plan_mod.listar_imagenes(carpeta)
            for codigo, carpeta in carpetas.items()
        }
        if not any(imagenes_por_seccion.values()):
            messagebox.showwarning(
                APP_NOMBRE,
                "No se encontraron subcarpetas por sección (CI, IP, LIB, JUS; "
                "también ciudadania, institucional, libertad o justicia) "
                "con imágenes.",
                parent=self.root,
            )
            return

        indices = {codigo: 0 for codigo in imagenes_por_seccion}
        asignadas = 0
        sin_foto = []
        for usuario in usuarios:
            cuenta = self._cuenta_por_usuario(usuario)
            seccion = _seccion_de(cuenta)
            lista = imagenes_por_seccion.get(seccion) or []
            if not seccion or not lista:
                sin_foto.append(usuario)
                continue
            indice = indices[seccion] % len(lista)
            indices[seccion] += 1
            self._asignar_foto(usuario, lista[indice])
            asignadas += 1
        self._persistir_plan()
        self._refrescar_tabla()
        if self._detalle_usuario:
            self._cargar_detalle(self._detalle_usuario)
        texto = f"Fotos asignadas por sección: {asignadas}."
        if sin_foto:
            texto += (
                f" Sin sección o sin carpeta con imágenes: {len(sin_foto)}."
            )
        self._mensaje(texto)
        self._log(texto)
        if sin_foto:
            self._log("Cuentas sin foto por sección: " + ", ".join(sin_foto[:40]))

    def _elegir_fotos_una_por_una(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Hay un brandeo en curso.", parent=self.root
            )
            return
        self._guardar_detalle_actual(avisar=False)
        usuarios = self._usuarios_objetivo()
        if not usuarios:
            messagebox.showinfo(
                APP_NOMBRE,
                "Marca al menos una cuenta en la columna de selección.",
                parent=self.root,
            )
            return

        ventana = tk.Toplevel(self.root)
        ventana.title("Elegir fotos una por una")
        ventana.configure(bg=theme.FONDO)
        ventana.transient(self.root)
        ventana.minsize(520, 520)
        try:
            ventana.geometry("560x600")
        except tk.TclError:
            pass

        indice_actual = {"valor": 0}
        elegida = {"ruta": ""}

        titulo = tk.Label(
            ventana,
            text="",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 13, "bold"),
        )
        titulo.pack(fill="x", padx=18, pady=(16, 2))
        subtitulo = tk.Label(
            ventana,
            text="",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
        )
        subtitulo.pack(fill="x", padx=18, pady=(0, 10))
        preview = tk.Label(
            ventana,
            text="Sin imagen",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            height=14,
        )
        preview.pack(fill="both", expand=True, padx=18, pady=(0, 10))

        botones = tk.Frame(ventana, bg=theme.FONDO)
        botones.pack(fill="x", padx=18, pady=(0, 16))
        referencias = {}

        def _mostrar_actual() -> None:
            indice = indice_actual["valor"]
            if indice >= len(usuarios):
                self._persistir_plan()
                self._refrescar_tabla()
                if self._detalle_usuario:
                    self._cargar_detalle(self._detalle_usuario)
                try:
                    ventana.destroy()
                except tk.TclError:
                    pass
                self._mensaje("Fotos guardadas una por una.")
                return
            usuario = usuarios[indice]
            cuenta = self._cuenta_por_usuario(usuario)
            elegida["ruta"] = self.fotos.get(usuario, "")
            titulo.configure(text=f"{indice + 1} de {len(usuarios)} · @{usuario}")
            subtitulo.configure(
                text=(
                    f"{_texto(self.plan.get(usuario, {}).get('nombre')) or _texto(cuenta.get('nombre_mostrado')) or 'Sin nombre'}  ·  "
                    f"{_etiqueta_seccion(cuenta.get('seccion') if cuenta else '')}"
                )
            )
            self._mostrar_preview(preview, elegida["ruta"], (440, 340))

        def _elegir() -> None:
            ruta = filedialog.askopenfilename(
                title=f"Foto para @{usuarios[indice_actual['valor']]}",
                filetypes=FILTRO_ARCHIVOS_IMAGEN,
                parent=ventana,
            )
            if not ruta:
                return
            elegida["ruta"] = ruta
            self._mostrar_preview(preview, ruta, (440, 340))

        def _quitar() -> None:
            elegida["ruta"] = ""
            self._mostrar_preview(preview, "", (440, 340))

        def _avanzar() -> None:
            indice_actual["valor"] += 1
            _mostrar_actual()

        def _listo() -> None:
            usuario = usuarios[indice_actual["valor"]]
            ruta = _texto(elegida["ruta"])
            if ruta:
                self.fotos[usuario] = ruta
            else:
                self.fotos.pop(usuario, None)
            _avanzar()

        def _omitir() -> None:
            _avanzar()

        self._crear_boton_secundario(botones, "Elegir foto", _elegir).pack(
            side="left", padx=(0, 6)
        )
        self._crear_boton_secundario(botones, "Quitar", _quitar).pack(
            side="left", padx=(0, 6)
        )
        self._crear_boton_secundario(botones, "Omitir", _omitir).pack(
            side="right", padx=(6, 0)
        )
        theme.boton(
            botones,
            "Listo",
            _listo,
            color=theme.EXITO,
            color_hover=theme.EXITO_HOVER,
            familia=self.familia,
            tamano=10,
            padx=18,
            pady=6,
        ).pack(side="right")

        ventana.protocol("WM_DELETE_WINDOW", lambda: ventana.destroy())
        _mostrar_actual()
        try:
            ventana.grab_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Ejecucion del brandeo
    # ------------------------------------------------------------------
    def _ejecutar_branding(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Ya hay un brandeo en curso.", parent=self.root
            )
            return
        self._guardar_detalle_actual(avisar=False)
        marcados = self._usuarios_marcados()
        visibles = {
            fila.get("usuario")
            for fila in (getattr(self, "_filtrados", None) or [])
            if fila.get("usuario")
        }
        var_solo_visibles = getattr(
            self, "_var_solo_visibles_ejecutar", None
        )
        solo_visibles = False
        if var_solo_visibles is not None:
            try:
                solo_visibles = bool(var_solo_visibles.get())
            except Exception:
                solo_visibles = False
        usuarios = (
            [usuario for usuario in marcados if usuario in visibles]
            if solo_visibles
            else list(marcados)
        )
        if not usuarios:
            if solo_visibles and marcados:
                messagebox.showinfo(
                    APP_NOMBRE,
                    "No hay cuentas marcadas en el filtro actual "
                    "(sección/estado/búsqueda). Cambia el filtro, usa "
                    "«Más > Sumar visibles» o desactiva «Ejecutar solo las "
                    "cuentas visibles».",
                    parent=self.root,
                )
            else:
                messagebox.showinfo(
                    APP_NOMBRE,
                    "Marca al menos una cuenta en la columna de selección.",
                    parent=self.root,
                )
            return
        self._log(
            f"Ejecutando {len(usuarios)} de {len(marcados)} cuenta(s) "
            f"marcada(s) · solo visibles: {'sí' if solo_visibles else 'no'}."
        )
        plan = {}
        for usuario in usuarios:
            if usuario not in self.plan:
                continue
            entrada = dict(self.plan[usuario])
            entrada.pop("tipo", None)
            plan[usuario] = entrada
        if not plan:
            messagebox.showinfo(
                APP_NOMBRE,
                "No hay plan de branding para las cuentas marcadas.\n\n"
                "Genera propuestas o edita nombre/@/bio antes de ejecutar.",
                parent=self.root,
            )
            return

        # X ya no permite operar con cuentas suspendidas/inactivas: se quitan
        # del plan ANTES de reparar handles y de construir la lista final. La
        # seleccion y el checkbox «Incluir inactivas» no cambian (sirven para
        # revisarlas en la tabla).
        omitidas_bloqueadas = []
        for usuario in list(plan):
            cuenta = self._cuenta_por_usuario(usuario) or {}
            status = _texto(cuenta.get("status")).lower()
            if bool(cuenta.get("activa", True)) and "suspend" not in status:
                continue
            omitidas_bloqueadas.append(usuario)
            plan.pop(usuario, None)
        if omitidas_bloqueadas:
            aviso = (
                "Cuentas suspendidas/inactivas omitidas: "
                f"{len(omitidas_bloqueadas)} (no se intentan). "
                "Usa «Más > Eliminar suspendidas» para limpiarlas."
            )
            self._log(aviso)
            self._mensaje(aviso)
        if not plan:
            messagebox.showinfo(
                APP_NOMBRE,
                "Todas las cuentas marcadas están suspendidas o inactivas.\n\n"
                "No se intentará ninguna. Revísalas en el panel (o activa "
                "«Incluir inactivas» para verlas) y marca otras cuentas.",
                parent=self.root,
            )
            return

        if bool(self._var_solo_sesion.get()):
            plan = {
                usuario: entrada
                for usuario, entrada in plan.items()
                if self._tiene_sesion(self._cuenta_por_usuario(usuario))
            }
            if not plan:
                messagebox.showwarning(
                    APP_NOMBRE,
                    "Ninguna cuenta marcada tiene sesión (auth_token/cookies/"
                    ".pkl). Renueva sus sesiones o desactiva «Solo cuentas con sesión».",
                    parent=self.root,
                )
                return

        # Planes viejos pueden traer handles genericos/colgantes ("unidos_por",
        # "unidad", ...). Se regeneran ANTES de ejecutar para no gastar un
        # intento en X con un handle que va a ser rechazado.
        try:
            from cuentas.branding import reparar_handles

            extra = []
            for fila in self.cuentas:
                extra.append(fila.get("usuario"))
                extra.append(fila.get("handle_actual"))
            reparacion = reparar_handles(plan, cuentas_extra=extra)
            reparados = int(reparacion.get("reparados") or 0)
            if reparados:
                plan = reparacion.get("plan") or plan
                for usuario in reparacion.get("usuarios") or []:
                    if usuario in self.plan and usuario in plan:
                        self.plan[usuario]["handle"] = (
                            plan[usuario].get("handle", "")
                        )
                self._persistir_plan()
                self._refrescar_tabla()
                muestra = ", ".join(
                    f"@{usuario}"
                    for usuario in (reparacion.get("usuarios") or [])[:5]
                )
                self._log(
                    f"Handles genéricos reparados: {reparados}"
                    + (f" ({muestra}...)" if muestra else "")
                )
        except Exception as error:
            self._log(
                "Aviso: no se pudieron reparar handles: "
                f"{_redactar_error(error)}"
            )

        usuarios_orden = [usuario for usuario in usuarios if usuario in plan]
        if bool(self._var_cambiar_handle.get()):
            for entrada in plan.values():
                if _texto(entrada.get("handle")):
                    entrada["aplicar_handle"] = True
        else:
            for entrada in plan.values():
                entrada.pop("aplicar_handle", None)

        fotos = {
            usuario: ruta
            for usuario, ruta in self.fotos.items()
            if usuario in plan and ruta and os.path.isfile(ruta)
        }
        portadas = {}
        if bool(self._var_cambiar_portada.get()):
            portadas = {
                usuario: ruta
                for usuario, ruta in self.portadas.items()
                if usuario in plan and ruta and os.path.isfile(ruta)
            }

        try:
            pausa = max(0, min(120, int(self._var_pausa.get() or 0)))
        except (TypeError, ValueError):
            pausa = 8
        try:
            captcha = max(0, min(300, int(self._var_captcha.get() or 0)))
        except (TypeError, ValueError):
            captcha = 60
        try:
            navegadores = max(1, min(4, int(self._var_navegadores.get() or 4)))
        except (TypeError, ValueError):
            navegadores = 4
        sin_proxy_var = getattr(self, "_var_sin_proxy", None)
        if sin_proxy_var is not None:
            try:
                usar_proxy = not bool(sin_proxy_var.get())
            except Exception:
                usar_proxy = False
        else:
            # Compatibilidad con versiones/fakes que solo tienen _var_usar_proxy.
            var_proxy = getattr(self, "_var_usar_proxy", None)
            try:
                usar_proxy = (
                    bool(var_proxy.get()) if var_proxy is not None else False
                )
            except Exception:
                usar_proxy = False

        actualizar_conexion = getattr(self, "_actualizar_conexion_nota", None)
        if callable(actualizar_conexion):
            actualizar_conexion(not usar_proxy)
        actualizar_proxy = getattr(self, "_actualizar_proxy_nota", None)
        if callable(actualizar_proxy):
            actualizar_proxy(usar_proxy)
        self._plan_ejecutado = {
            usuario: {
                clave: entrada.get(clave)
                for clave in _CLAVES_PUBLICAS_PLAN
                if clave in entrada
            }
            for usuario, entrada in plan.items()
        }
        self._usuarios_ejecutados = list(usuarios_orden)
        self.cancelar = threading.Event()
        self._branding_activo = True
        self._branding_total = len(usuarios_orden)
        self._branding_hechas = 0
        self._limpiar_progreso()
        mostrar_log = getattr(self, "_mostrar_log", None)
        if callable(mostrar_log):
            mostrar_log(True)
        self._habilitar_acciones()
        theme.alternar_boton(
            self._btn_detener,
            True,
            color=theme.PELIGRO,
            color_hover=theme.PELIGRO_HOVER,
            color_texto=theme.TINTA_PELIGRO,
        )
        self._mensaje(f"Brandeando {len(usuarios_orden)} cuenta(s)...")
        self._log(
            f"Inicio: {len(usuarios_orden)} cuenta(s) · proxy: "
            f"{'sí' if usar_proxy else 'no'} · pausa: {pausa}s · "
            f"captcha asistido: {captcha}s · navegadores: {navegadores}."
        )
        self._log(
            f"Navegadores: {navegadores} (más rápido; usa más RAM/Chrome)."
        )
        self._hilo(
            self._worker_branding,
            plan,
            usuarios_orden,
            fotos,
            portadas,
            usar_proxy,
            captcha,
            pausa,
            navegadores,
        )

    def _marcar_suspendida_api(self, usuario: str, motivo: str = "") -> bool:
        """ELIMINA la cuenta suspendida en el panel remoto (best-effort).

        Lo llama el runner desde su hilo: NUNCA toca Tk ni lanza. Sin cliente
        o token (o con backend viejo) devuelve False; el runner igual ya borró
        la cuenta de la BD local, así que el fallo remoto no interrumpe.
        """
        cliente = self.cliente
        token = self.token
        if cliente is None or not token:
            return False
        try:
            resultado = cliente.marcar_suspendidas(token, [usuario], motivo)
        except Exception as error:
            logger.warning(
                "No se pudo eliminar @%s del panel (suspendida): %s",
                _texto(usuario),
                _redactar_error(error),
            )
            return False
        return bool((resultado or {}).get("ok"))

    def _worker_branding(
        self,
        plan: dict,
        usuarios: list,
        fotos: dict,
        portadas: dict,
        usar_proxy: bool,
        captcha: int,
        pausa: int,
        navegadores: int = 1,
    ) -> None:
        try:
            from core.config import settings

            settings.headless = False
        except Exception:
            pass
        self._inyectar_token_ia()
        try:
            from plataformas.twitter.branding import ejecutar_branding

            opciones = dict(
                usuarios=usuarios,
                fotos=fotos,
                portadas=portadas,
                usar_proxy=usar_proxy,
                proxies_pais="mexico",
                esperar_captcha_seg=captcha,
                pausa_seg=pausa,
                cancelar=self.cancelar,
                callback=lambda evento: self._cola.put(
                    ("branding_evento", evento)
                ),
            )
            # Backend viejo sin el kwarg `navegadores`: sigue funcionando en 1.
            if _acepta_kwarg(ejecutar_branding, "navegadores"):
                opciones["navegadores"] = navegadores
            # Backend viejo sin `marcar_suspendida_callback`: el brandeo local
            # marca la cuenta igual y el panel se puede corregir a mano.
            callback_suspender = getattr(
                self, "_marcar_suspendida_api", None
            )
            if callable(callback_suspender) and _acepta_kwarg(
                ejecutar_branding, "marcar_suspendida_callback"
            ):
                opciones["marcar_suspendida_callback"] = callback_suspender
            resumen = ejecutar_branding(plan, **opciones)
        except Exception as error:
            self._registrar_error(error)
            resumen = {
                "ok": False,
                "total": len(usuarios),
                "exitosas": 0,
                "fallidas": len(usuarios),
                "omitidas_sin_sesion": 0,
                "omitidas_verificacion": 0,
                "omitidas_suspendidas": 0,
                "usuarios_suspendidos": [],
                "resultados": {},
                "cancelada": False,
                "duracion_seg": 0,
                "navegadores": navegadores,
                "navegadores_usados": 0,
                "error": _redactar_error(error),
            }
        self._cola.put(("branding_fin", resumen))

    def _procesar_evento_branding(self, evento: dict) -> None:
        tipo = _texto(evento.get("tipo"))
        usuario = _texto(evento.get("usuario"))

        def _ultimo(texto: str, nivel: str = "info") -> None:
            actualizar = getattr(self, "_actualizar_ultimo_evento", None)
            if callable(actualizar):
                actualizar(texto, nivel)

        if tipo == "inicio":
            total = int(evento.get("total") or 0)
            self._branding_total = total
            if self._barra is not None:
                try:
                    self._barra.configure(maximum=max(1, total), value=0)
                except tk.TclError:
                    pass
            self._log(f"Inicio del brandeo: {total} cuenta(s).")
            _ultimo(f"Inicio del brandeo: {total} cuenta(s).")
        elif tipo == "cuenta_inicio":
            indice = int(evento.get("indice") or 0)
            total = int(evento.get("total") or self._branding_total)
            self._log(f"> @{usuario} ({indice}/{total})")
            _ultimo(f"Procesando @{usuario} ({indice}/{total})")
            if self._lbl_progreso is not None:
                try:
                    self._lbl_progreso.configure(
                        text=f"Procesando @{usuario} ({indice}/{total})"
                    )
                except tk.TclError:
                    pass
        elif tipo == "paso":
            ok = "OK" if evento.get("ok") else "FALLO"
            detalle = _texto(evento.get("detalle"))
            paso = _texto(evento.get("paso"))
            self._log(f"   {ok} @{usuario} · {paso}: {detalle}")
            _ultimo(
                f"{'✓' if evento.get('ok') else '✕'} @{usuario} · {paso}: {detalle}",
                "ok" if evento.get("ok") else "error",
            )
        elif tipo == "espera_captcha":
            segundos = int(float(evento.get("segundos") or 0))
            self._log(
                f"Aviso: resuelve el reto anti-bot en Chrome para @{usuario} "
                f"(hasta {segundos}s)."
            )
            _ultimo(
                f"⚠ Resuelve el reto anti-bot en Chrome para @{usuario} "
                f"(hasta {segundos}s).",
                "aviso",
            )
            self._mensaje(f"Esperando captcha de @{usuario} en Chrome...", error=True)
            try:
                self.root.bell()
            except tk.TclError:
                pass
        elif tipo == "verificacion":
            motivo = _texto(evento.get("motivo"))
            self._log(f"Aviso: @{usuario} requiere verificación humana: {motivo}")
            _ultimo(
                f"⚠ @{usuario} requiere verificación humana: {motivo}",
                "aviso",
            )
        elif tipo == "suspendida":
            motivo = _texto(evento.get("motivo"))
            self._log(
                f"@{usuario} suspendida: eliminada de la lista"
                + (f" ({motivo})" if motivo else "")
            )
            _ultimo(
                f"✕ @{usuario} suspendida: eliminada de la lista",
                "error",
            )
            self._quitar_cuenta_suspendida(usuario)
        elif tipo == "cuenta_fin":
            self._branding_hechas += 1
            ok = bool(evento.get("ok"))
            detalle = _texto(evento.get("detalle"))
            self._log(f"{'OK' if ok else 'FALLO'} @{usuario} — {detalle}")
            _ultimo(
                f"{'✓' if ok else '✕'} @{usuario} — {detalle}",
                "ok" if ok else "error",
            )
            if self._barra is not None:
                try:
                    self._barra.configure(value=self._branding_hechas)
                except tk.TclError:
                    pass
            if self._lbl_contador is not None:
                try:
                    self._lbl_contador.configure(
                        text=f"{self._branding_hechas}/{self._branding_total}"
                    )
                except tk.TclError:
                    pass
        elif tipo == "fin":
            # El resumen llega por separado en ("branding_fin", resumen).
            pass

    def _tamanio_reporte(self, ruta: str) -> str:
        try:
            return f"{os.path.getsize(ruta)} bytes"
        except OSError:
            return ""

    def _finalizar_branding(self, resumen: dict) -> None:
        self._branding_activo = False
        self._habilitar_acciones()
        theme.alternar_boton(
            self._btn_detener,
            False,
            color=theme.PELIGRO,
            color_hover=theme.PELIGRO_HOVER,
            color_texto=theme.TINTA_PELIGRO,
        )
        if self._barra is not None:
            try:
                self._barra.configure(value=self._barra["maximum"])
            except tk.TclError:
                pass

        exitosas = int(resumen.get("exitosas") or 0)
        fallidas = int(resumen.get("fallidas") or 0)
        sin_sesion = int(resumen.get("omitidas_sin_sesion") or 0)
        verificacion = int(resumen.get("omitidas_verificacion") or 0)
        suspendidas = int(resumen.get("omitidas_suspendidas") or 0)
        cancelada = bool(resumen.get("cancelada"))
        duracion = resumen.get("duracion_seg") or 0
        navegadores = int(resumen.get("navegadores") or 0)
        navegadores_usados = int(resumen.get("navegadores_usados") or 0)
        error = _texto(resumen.get("error"))

        # Limpia de la tabla las cuentas que X suspendió durante la campaña
        # (el runner las borró de la BD local y el callback del panel remoto).
        usuarios_suspendidos = (
            resumen.get("usuarios_eliminados")
            or resumen.get("usuarios_suspendidos")
            or []
        )
        for usuario in usuarios_suspendidos:
            self._quitar_cuenta_suspendida(_texto(usuario))

        ruta_reporte = self._guardar_reporte(resumen)
        resumen_texto = (
            f"Exitosas: {exitosas} · Fallidas: {fallidas} · "
            f"Sin sesión: {sin_sesion} · Verificación: {verificacion} · "
            f"Eliminadas por suspensión: {suspendidas}"
        )
        if navegadores_usados:
            resumen_texto += f" · Navegadores usados: {navegadores_usados}"
        if cancelada:
            resumen_texto += " · CANCELADO por el usuario"
        self._log(f"Fin del brandeo · {resumen_texto}")
        if navegadores:
            self._log(
                f"Navegadores: {navegadores} solicitado(s) · "
                f"{navegadores_usados} usado(s)."
            )
        if ruta_reporte:
            self._log(f"Reporte guardado: {ruta_reporte}")
        if error:
            self._log(f"Aviso: {error}")
        if self._lbl_progreso is not None:
            try:
                self._lbl_progreso.configure(text="Brandeo terminado.")
            except tk.TclError:
                pass
        actualizar_ultimo = getattr(self, "_actualizar_ultimo_evento", None)
        if callable(actualizar_ultimo):
            actualizar_ultimo(
                f"Brandeo terminado · {resumen_texto}",
                "error" if fallidas else ("ok" if exitosas else "info"),
            )
        actualizar_pasos = getattr(self, "_actualizar_pasos", None)
        if callable(actualizar_pasos):
            actualizar_pasos()

        if self._cerrar_al_terminar:
            self._destruir()
            return

        mensaje = (
            f"Brandeo terminado en {float(duracion):.0f} s.\n\n"
            f"{resumen_texto}\n"
        )
        if ruta_reporte:
            mensaje += f"\nReporte: {ruta_reporte}"
        if error:
            mensaje += f"\n\nAviso: {error}"
        if cancelada:
            messagebox.showwarning(APP_NOMBRE, mensaje, parent=self.root)
        else:
            messagebox.showinfo(APP_NOMBRE, mensaje, parent=self.root)
        self._mensaje("Brandeo terminado.")

    def _guardar_reporte(self, resumen: dict) -> str:
        try:
            datos = {
                "app": APP_NOMBRE,
                "version": __version__,
                "usuario": self.usuario,
                "api_url": self._url_actual(),
                "cuentas": len(self._usuarios_ejecutados),
                "navegadores": int(resumen.get("navegadores") or 0),
                "navegadores_usados": int(
                    resumen.get("navegadores_usados") or 0
                ),
                "usuarios": list(self._usuarios_ejecutados),
                "plan": {
                    usuario: {
                        clave: valor
                        for clave, valor in entrada.items()
                        if clave in _CLAVES_PUBLICAS_PLAN
                    }
                    for usuario, entrada in self._plan_ejecutado.items()
                },
                "fotos": {
                    usuario: os.path.basename(ruta)
                    for usuario, ruta in self.fotos.items()
                    if usuario in self._plan_ejecutado and ruta
                },
                "portadas": {
                    usuario: os.path.basename(ruta)
                    for usuario, ruta in self.portadas.items()
                    if usuario in self._plan_ejecutado and ruta
                },
                "resumen": resumen,
            }
            return plan_mod.guardar_reporte(datos)
        except Exception as error:
            self._registrar_error(error)
            return ""

    def _detener_branding(self) -> None:
        if not self._branding_activo or self.cancelar is None:
            messagebox.showinfo(
                APP_NOMBRE, "No hay un brandeo en curso.", parent=self.root
            )
            return
        self.cancelar.set()
        self._log("Detención solicitada: se cerrará al terminar la cuenta actual.")
        self._mensaje("Deteniendo el brandeo...", error=True)
        theme.alternar_boton(
            self._btn_detener,
            False,
            color=theme.PELIGRO,
            color_hover=theme.PELIGRO_HOVER,
            color_texto=theme.TINTA_PELIGRO,
        )

    # ------------------------------------------------------------------
    # Brandeo manual / recarga de perfil
    # ------------------------------------------------------------------
    def _abrir_brandeo_manual(self) -> None:
        if self._branding_activo or self._manual_activo:
            messagebox.showwarning(
                APP_NOMBRE,
                "Ya hay un proceso en curso. Espera o detenlo.",
                parent=self.root,
            )
            return
        usuario = self._detalle_usuario
        if not usuario:
            marcados = self._usuarios_marcados()
            usuario = marcados[0] if marcados else ""
        if not usuario:
            messagebox.showinfo(
                APP_NOMBRE,
                "Selecciona una cuenta en la tabla.",
                parent=self.root,
            )
            return
        self._manual_activo = True
        self._habilitar_acciones()
        self._mensaje(f"Abriendo Chrome para @{usuario} (5 minutos)...")
        self._log(
            f"Brandeo manual de @{usuario}: se abrirá X en Chrome por 5 minutos."
        )
        self._hilo(self._worker_manual, usuario)

    def _worker_manual(self, usuario: str) -> None:
        ok = False
        detalle = ""
        try:
            from plataformas.twitter.selenium_bot import TwitterBot

            try:
                bot = TwitterBot(usuario, modo_local=True)
            except TypeError:
                bot = TwitterBot(usuario)
            try:
                metodo = getattr(bot, "abrir_para_brandeo_manual", None)
                if callable(metodo):
                    ok = bool(metodo(5))
                else:
                    from plataformas.twitter.selenium_bot import (
                        abrir_para_brandeo_manual as funcion_manual,
                    )

                    ok = bool(funcion_manual(usuario, 5))
                detalle = _texto(getattr(bot, "ultimo_error", ""))
            finally:
                try:
                    bot.cerrar()
                except Exception:
                    pass
        except Exception as error:
            detalle = _redactar_error(error)
        self._cola.put(
            (
                "manual_fin",
                {
                    "usuario": usuario,
                    "ok": ok,
                    "detalle": detalle,
                },
            )
        )

    def _finalizar_manual(self, datos: dict) -> None:
        self._manual_activo = False
        self._habilitar_acciones()
        usuario = _texto(datos.get("usuario"))
        ok = bool(datos.get("ok"))
        detalle = _texto(datos.get("detalle"))
        self._log(
            f"{'OK' if ok else 'FALLO'} Brandeo manual de @{usuario}"
            + (f" — {detalle}" if detalle else "")
        )
        self._mensaje(
            f"Brandeo manual de @{usuario} "
            + ("terminado." if ok else "terminó con avisos."),
            error=not ok,
        )
        try:
            self.root.deiconify()
            self.root.lift()
        except tk.TclError:
            pass

    def _recargar_perfil(self) -> None:
        if self._branding_activo:
            messagebox.showwarning(
                APP_NOMBRE, "Hay un brandeo en curso.", parent=self.root
            )
            return
        if self._recargando or self.cliente is None or not self.token:
            return
        self._recargando = True
        self._habilitar_acciones()
        self._mensaje("Recargando cuentas desde el servidor...")
        self._hilo(self._worker_recargar_perfil)

    def _worker_recargar_perfil(self) -> None:
        try:
            perfil = self.cliente.perfil(self.token, incluir_inactivas=True)
            store.sincronizar_perfil(perfil)
        except (SesionExpiradaError, CuentaDesactivadaError) as error:
            self._cola.put(("sesion_expirada", error.mensaje))
            return
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(
                (
                    "perfil_error",
                    f"No se pudieron recargar las cuentas: {_redactar_error(error)}",
                )
            )
            return
        self._cola.put(("perfil_actualizado", perfil))

    def _aplicar_perfil_recargado(self, perfil: dict) -> None:
        self.perfil = perfil if isinstance(perfil, dict) else {}
        self._cargar_cuentas(self.perfil, cargar_plan=False)
        self._refrescar_tabla()
        self._mensaje(f"Cuentas actualizadas: {len(self.cuentas)}.")
        self._log(f"Perfil recargado: {len(self.cuentas)} cuenta(s).")

    def _al_cambiar_conexion(self) -> None:
        """Actualiza el aviso de conexión al marcar/desmarcar el proxy."""
        try:
            sin_proxy = bool(self._var_sin_proxy.get())
        except Exception:
            sin_proxy = True
        self._actualizar_conexion_nota(sin_proxy)

    def _actualizar_conexion_nota(self, sin_proxy: bool = True) -> None:
        etiqueta = getattr(self, "_lbl_conexion", None)
        if etiqueta is None:
            return
        if sin_proxy:
            texto = (
                "Conexión directa: las imágenes cargan y las fotos se suben "
                "sin bloqueo de proxy."
            )
            color = theme.EXITO
        elif self._hay_proxies_locales():
            texto = (
                "Proxies (MX): si las fotos no suben, activa «Usar mi internet»."
            )
            color = theme.AVISO
        else:
            texto = "No hay proxies locales: se usará tu internet."
            color = theme.TEXTO_SEC
        try:
            etiqueta.configure(text=texto, fg=color)
        except tk.TclError:
            pass

    def _actualizar_proxy_nota(self, usar_proxy: bool) -> None:
        self._log(
            "Proxies: " + ("sí (sticky MX)" if usar_proxy else "no (conexión directa)")
        )

    # ------------------------------------------------------------------
    # Errores / cierre
    # ------------------------------------------------------------------
    def _registrar_error(self, error: BaseException) -> None:
        try:
            from mwx_branding import config as branding_config

            ruta = branding_config.ruta_datos("logs/mwx_branding.log")
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with open(ruta, "a", encoding="utf-8") as archivo:
                archivo.write(
                    f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                    f"{_redactar_error(error)}\n"
                    f"{''.join(traceback.format_exception(type(error), error, error.__traceback__))[-4000:]}\n"
                )
        except Exception:
            pass

    def _reportar_error_tk(self, tipo, valor, tb) -> None:
        self._registrar_error(valor if isinstance(valor, BaseException) else RuntimeError(str(valor)))

    def _al_cerrar(self) -> None:
        if self._branding_activo:
            detener = messagebox.askyesno(
                APP_NOMBRE,
                "Hay un brandeo en curso.\n\n"
                "¿Quieres detenerlo? La aplicación se cerrará cuando termine "
                "la cuenta actual (Chrome se cerrará solo).",
                parent=self.root,
            )
            if detener:
                self._cerrar_al_terminar = True
                if self.cancelar is not None:
                    self.cancelar.set()
                self._log("Detención solicitada; se cerrará al terminar.")
                self._mensaje("Deteniendo el brandeo antes de cerrar...", error=True)
            return
        if self._manual_activo:
            if not messagebox.askyesno(
                APP_NOMBRE,
                "Se está usando Chrome para el brandeo manual "
                "(puede tardar hasta 5 minutos).\n\n¿Cerrar la aplicación de todos modos?",
                parent=self.root,
            ):
                return
        self._guardar_detalle_actual(avisar=False)
        self._persistir_plan()
        self._destruir()

    def _destruir(self) -> None:
        if self._cerrando:
            return
        self._cerrando = True
        self._cancelar_timers()
        self._quitar_atajos()
        self._limpiar_rueda_detalle()
        self._lienzo_detalle = None
        if self._after_cola is not None:
            try:
                self.root.after_cancel(self._after_cola)
            except tk.TclError:
                pass
            self._after_cola = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass
