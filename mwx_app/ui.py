# -*- coding: utf-8 -*-
"""Interfaz de escritorio de MWX APP (Tkinter + ttk).

Pantallas: login, "Tu campaña", campaña en curso y resumen final. Toda la
configuracion tecnica llega del servidor; esta capa solo muestra botones
grandes, confirmaciones claras y mensajes sin jerga.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Optional

from mwx_app import __version__, config, runner, store, theme, updater
from mwx_app.api_client import (
    CuentaDesactivadaError,
    MWXClient,
    SesionExpiradaError,
    mensaje_amigable,
)

ANCHO = 920
ALTO = 800
MIN_ANCHO = 760
MIN_ALTO = 600

# Cada cuánto se vuelve a pedir `/v1/perfil` mientras se ve "Tu campaña".
# El botón "Actualizar" fuerza el mismo refresco al instante.
SYNC_CAMPANA_MS = 10_000

# Cada cuánto se consulta /v1/app/version con la app abierta. Si hay una
# actualización obligatoria, la ventana aparece sin reiniciar la aplicación.
UPDATE_CHECK_MS = 20_000


def _firma_perfil(perfil) -> str:
    """Firma estable de campaña + cuentas asignadas (sin secretos).

    Sirve para detectar si el panel cambió algo y decidir si hay que
    repintar la pantalla. Solo incluye datos visibles; nunca cookies,
    tokens ni contraseñas. Nunca lanza.
    """
    try:
        datos = perfil if isinstance(perfil, dict) else {}
        campana = datos.get("campana") or {}
        cuentas = sorted(
            (
                str(cuenta.get("usuario") or ""),
                str(cuenta.get("seccion") or ""),
            )
            for cuenta in (datos.get("cuentas") or [])
            if isinstance(cuenta, dict)
        )
        return json.dumps(
            {"campana": campana, "cuentas": cuentas},
            sort_keys=True,
            ensure_ascii=False,
        )
    except Exception:
        return ""



def _formato_tiempo(segundos: float) -> str:
    try:
        total = max(0, int(segundos))
    except (TypeError, ValueError):
        total = 0
    horas, resto = divmod(total, 3600)
    minutos, segundos = divmod(resto, 60)
    if horas:
        return f"{horas}:{minutos:02d}:{segundos:02d}"
    return f"{minutos:02d}:{segundos:02d}"


def _corto(texto: Any, limite: int = 70) -> str:
    limpio = " ".join(str(texto or "").split())
    if len(limpio) <= limite:
        return limpio
    return limpio[: limite - 1].rstrip() + "…"


def _etiqueta_seccion(codigo: str) -> str:
    try:
        from core.secciones import SECCIONES

        return SECCIONES.get(codigo, codigo or "Sin sección")
    except Exception:
        return {
            "CI": "Ciudadanía",
            "IP": "Institución Privada",
            "LIB": "Libertad",
            "JUS": "Justicia",
        }.get(codigo, "Sin sección")


def _normalizar_seccion(valor: Any) -> str:
    try:
        from core.secciones import normalizar_seccion

        return normalizar_seccion(valor) or ""
    except Exception:
        return str(valor or "").strip()


def _etiqueta_rol(rol: str) -> str:
    return {
        "hashtags": "Publicación",
        "post": "Publicación",
        "cita": "Cita",
        "rt": "Retweet",
        "comentario": "Comentario",
        "like": "Me gusta",
    }.get(str(rol or "").lower(), "Publicación")


def _nombre_pais_proxy(valor: Any) -> str:
    clave = str(valor or "").strip().lower()
    return {
        "mexico": "México",
        "méxico": "México",
        "usa": "Estados Unidos",
        "us": "Estados Unidos",
        "canada": "Canadá",
        "espana": "España",
        "españa": "España",
        "brasil": "Brasil",
        "brazil": "Brasil",
        "colombia": "Colombia",
        "argentina": "Argentina",
        "uk": "Reino Unido",
        "gb": "Reino Unido",
    }.get(clave, clave.capitalize() or "México")


def _diagnostico_cuentas(perfil: dict, campana: dict) -> dict:
    """Diagnostico de cuentas respetando ``permitir_pausadas`` de la campana.

    Usa fallback tolerante si ``runner.diagnostico_cuentas`` es de una firma
    anterior que no acepta ``permitir_pausadas``.
    """
    permitir = bool((campana or {}).get("permitir_pausadas"))
    try:
        return runner.diagnostico_cuentas(
            perfil, permitir_pausadas=permitir
        )
    except TypeError:
        return runner.diagnostico_cuentas(perfil)


def _detalle_amigable(evento: dict) -> str:
    detalle = str(evento.get("detalle") or "").strip()
    if evento.get("ok"):
        if not detalle or detalle.lower() == "ok":
            return "Publicado"
        if "con imagen" in detalle.lower():
            return "Publicado con imagen"
        if "cita" in str(evento.get("rol") or "").lower():
            return "Cita publicada"
        return "Publicado"
    texto = detalle.lower()
    if any(clave in texto for clave in ("sesión", "sesion", "login", "onboarding", "anti-bot")):
        return "La sesión de esta cuenta no está disponible"
    if any(clave in texto for clave in ("compositor", "editor", "botón", "boton", "post")):
        return "No se pudo publicar en esta cuenta"
    if "confirmó" in texto or "confirmo" in texto:
        return "No se pudo confirmar la publicación"
    if "cuota" in texto or "límite" in texto or "limite" in texto:
        return "Límite diario alcanzado"
    if "tier" in texto or "pausa" in texto:
        return "La cuenta no está disponible para esta acción"
    return "No se pudo publicar"


def _clasificar_evento(evento: dict) -> tuple[str, str, str, str]:
    """Tipo, símbolo, etiqueta y color legibles de un evento de campaña.

    El significado nunca depende solo del color ni del emoji: se acompaña de
    una etiqueta textual (Éxito, Error, Omitido, Aviso, Info).
    """
    if not isinstance(evento, dict):
        return ("info", "•", "Info", theme.TEXTO_SEC)
    tipo = str(evento.get("tipo") or "").lower()
    if tipo == "espera_captcha":
        return ("info", "•", "Aviso", theme.AVISO)
    if tipo == "verificacion_requerida":
        return ("aviso", "!", "Revisar", theme.AVISO)
    if "ok" in evento and evento.get("ok") is None:
        return ("omitido", "–", "Omitido", theme.TEXTO_SEC)
    if evento.get("ok") is True:
        return ("exito", "✓", "Éxito", theme.EXITO)
    if evento.get("ok") is False:
        return ("error", "✕", "Error", theme.PELIGRO)
    return ("info", "•", "Info", theme.TEXTO_SEC)


def _mensaje_error_campana(resumen: dict) -> str:
    error = str(resumen.get("error") or "").lower()
    if "tier 1" in error or "sin cuentas" in error:
        return (
            "Tus cuentas no están listas para publicar en este momento. "
            "Contacta a tu administrador."
        )
    if "sin acciones" in error or "cuota" in error:
        return "No hay publicaciones pendientes por ahora. Inténtalo más tarde."
    if "sin url" in error or "sin material" in error:
        return "La campaña no tiene contenido configurado. Contacta a tu administrador."
    if "base de datos" in error or "b d" in error:
        return "No se pudieron leer tus cuentas. Inténtalo de nuevo."
    return "No se pudo completar la campaña. Inténtalo de nuevo."


class MWXApp:
    """Controlador y vistas de la aplicacion."""

    def __init__(self, root: tk.Tk, auto_reconectar: bool = True):
        self.root = root
        self.auto_reconectar = bool(auto_reconectar)
        self.familia = theme.aplicar_tema(root)

        self._configurar_ventana()
        self._cargar_icono()
        self.root.report_callback_exception = self._reportar_error_tk

        self.api_url = config.api_url()
        self.cliente: Optional[MWXClient] = (
            MWXClient(self.api_url) if self.api_url else None
        )
        self.token = ""
        self.perfil: dict = {}
        self.usuario = ""
        self.nombre = ""
        self.ajustes: dict = {}
        self.imagenes_extra: list = []

        self.cancelar: Optional[threading.Event] = None
        self._campana_activa = False
        self._cerrando = False
        self._login_en_curso = False
        self._eventos: list = []
        self._resumen: Optional[dict] = None
        self._inicio_ts = 0.0
        self._after_cola = None
        self._after_tiempo = None
        self._after_actualizacion = None
        self._after_sync = None
        self._after_refresh = None
        self._after_version = None
        self._sincronizando = False
        self._chequeo_version_en_curso = False
        self._version_pendiente = None
        self._sync_firma = ""
        self._sync_hora = ""
        self._inicio_pendiente = False
        self._lbl_sync = None
        self._ventana_actualizacion = None
        self._terminado = False
        self._ventana_ajustes = None
        self._links: list = []
        self._icono = None
        self._password_visible = False
        self._refrescando_servidor = False
        self._boton_ver_password = None
        self._boton_refrescar = None
        self._after_banner = None
        self._spinner_login = None
        self._tooltips: list = []
        self._resumen_valores: dict = {}
        self._detalle_cuentas_abierto = False
        self._detalle_config_abierto = False
        self._filas_eventos: list = []
        self._lbl_eventos: list = []
        self._lbl_contador = None

        self._cola: queue.Queue = queue.Queue()
        self.contenedor = tk.Frame(root, bg=theme.FONDO)
        self.contenedor.pack(fill="both", expand=True)

        self.root.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        self._programar_cola()

        if not self._gate_actualizacion():
            return

        sesion = config.cargar_sesion() if self.auto_reconectar else {}
        if sesion and self.api_url:
            self._reconectar(sesion)
        else:
            self.mostrar_login()
        self._programar_chequeo_version()

    def _configurar_ventana(self) -> None:
        self.root.title("MWX APP")
        try:
            self.root.configure(bg=theme.FONDO)
        except tk.TclError:
            pass
        self.root.minsize(MIN_ANCHO, MIN_ALTO)
        self.root.update_idletasks()
        ancho_pantalla = self.root.winfo_screenwidth()
        alto_pantalla = self.root.winfo_screenheight()
        # Margen para barra de tareas / menu / dock segun plataforma.
        margen_alto = 110 if sys.platform == "darwin" else 90
        disponible_alto = max(480, alto_pantalla - margen_alto)
        disponible_ancho = max(640, ancho_pantalla - 40)
        ancho = min(ANCHO, disponible_ancho)
        ancho = max(min(MIN_ANCHO, disponible_ancho), ancho)
        alto = min(ALTO, disponible_alto)
        alto = max(min(MIN_ALTO, disponible_alto), alto)
        x = max(0, (ancho_pantalla - ancho) // 2)
        y = max(0, (alto_pantalla - alto) // 2)
        self.root.geometry(f"{int(ancho)}x{int(alto)}+{int(x)}+{int(y)}")
        try:
            self.root.minsize(min(MIN_ANCHO, disponible_ancho), min(MIN_ALTO, disponible_alto))
        except tk.TclError:
            pass
        self._barra_titulo_oscura()

    def _barra_titulo_oscura(self) -> None:
        """Barra de titulo oscura en Windows 10/11 (best-effort)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()
            valor = ctypes.c_int(1)
            for atributo in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE
                resultado = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    atributo,
                    ctypes.byref(valor),
                    ctypes.sizeof(valor),
                )
                if resultado == 0:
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

    def _limpiar(self) -> None:
        self._cerrar_ajustes()
        for atributo in (
            "_after_tiempo",
            "_after_sync",
            "_after_banner",
            "_after_refresh",
        ):
            identificador = getattr(self, atributo, None)
            if identificador is not None:
                try:
                    self.root.after_cancel(identificador)
                except tk.TclError:
                    pass
                setattr(self, atributo, None)
        self._detener_spinner_login()
        self._spinner_login = None
        self._lbl_sync = None
        self._resumen_valores = {}
        self._filas_eventos = []
        self._lbl_eventos = []
        self._lbl_contador = None
        self._tooltips = []
        for hijo in list(self.contenedor.winfo_children()):
            try:
                hijo.destroy()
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
            for _ in range(40):
                tipo, carga = self._cola.get_nowait()
                self._despachar(tipo, carga)
        except queue.Empty:
            pass
        except Exception as error:
            self._registrar_error(error)
        finally:
            self._programar_cola()

    def _despachar(self, tipo: str, carga: Any) -> None:
        if tipo == "login_ok":
            self._login_en_curso = False
            self._aplicar_sesion(carga, reconexion=False)
        elif tipo == "reconectar_ok":
            self._login_en_curso = False
            self._aplicar_sesion(carga, reconexion=True)
        elif tipo == "login_error":
            self._login_en_curso = False
            if self.pantalla_actual == "login":
                self._habilitar_login()
                self._mensaje_login(str(carga or mensaje_amigable(None)))
        elif tipo == "reconectar_error":
            self._login_en_curso = False
            if self.pantalla_actual == "login":
                self._habilitar_login()
                self._mensaje_login(str(carga or mensaje_amigable(None)))
        elif tipo == "servidor_refrescado":
            self._refrescando_servidor = False
            self._detener_spinner_login()
            boton = getattr(self, "_boton_refrescar", None)
            if boton is not None:
                try:
                    boton.configure(state="normal", text="Actualizar servidor")
                except tk.TclError:
                    pass
            if self.pantalla_actual != "login":
                return
            datos_carga = carga if isinstance(carga, dict) else {}
            if not datos_carga.get("ok"):
                self._mensaje_login(
                    str(
                        datos_carga.get("error")
                        or "No se pudo conectar con el servidor."
                    )
                )
                return
            api = str(datos_carga.get("api") or "").strip()
            if api:
                self.api_url = api
                self.cliente = MWXClient(api)
            datos_version = datos_carga.get("datos")
            if (
                isinstance(datos_version, dict)
                and datos_version.get("ok")
                and datos_version.get("requerida")
            ):
                seguir = self._dialogo_actualizacion(datos_version)
                if not seguir:
                    return
            version = ""
            if isinstance(datos_version, dict):
                version = str(datos_version.get("version") or "").strip()
            version = version or updater.version_actual()
            self._mensaje_login(
                f"Servidor actualizado · versión {version}", error=False
            )
        elif tipo == "campana_evento":
            if self.pantalla_actual == "en_curso":
                self._aplicar_evento(carga)
        elif tipo == "campana_fin":
            self._campana_activa = False
            if self._after_tiempo is not None:
                try:
                    self.root.after_cancel(self._after_tiempo)
                except tk.TclError:
                    pass
                self._after_tiempo = None
            self.mostrar_fin(carga if isinstance(carga, dict) else {})
            datos_version = self._version_pendiente
            self._version_pendiente = None
            if datos_version:
                if self._after_refresh is not None:
                    try:
                        self.root.after_cancel(self._after_refresh)
                    except tk.TclError:
                        pass
                    self._after_refresh = None
                try:
                    self._after_refresh = self.root.after(
                        1200,
                        lambda: self._mostrar_version_pendiente(datos_version),
                    )
                except tk.TclError:
                    self._after_refresh = None
                    self._mostrar_version_pendiente(datos_version)
        elif tipo == "version_consulta":
            self._chequeo_version_en_curso = False
            datos = carga if isinstance(carga, dict) else {}
            if (
                datos.get("ok")
                and datos.get("requerida")
                and datos.get("obligatoria")
            ):
                if self._campana_activa:
                    self._version_pendiente = datos
                elif (
                    self._ventana_ajustes is None
                    and self._ventana_actualizacion is None
                ):
                    self._version_pendiente = None
                    self._dialogo_actualizacion(datos)
                else:
                    self._version_pendiente = datos
            self._programar_chequeo_version()
        elif tipo == "perfil_sincronizado":
            self._sincronizando = False
            datos = carga if isinstance(carga, dict) else {}
            perfil = datos.get("perfil")
            if isinstance(perfil, dict) and perfil:
                self._aplicar_perfil_actualizado(
                    perfil,
                    iniciar=bool(datos.get("iniciar")),
                    manual=bool(datos.get("manual")),
                )
            else:
                self._inicio_pendiente = False
                self._poner_boton_iniciar_ocupado(False)
                self._programar_sincronizacion()
        elif tipo == "sync_error":
            self._sincronizando = False
            datos = carga if isinstance(carga, dict) else {}
            self._inicio_pendiente = False
            self._poner_boton_iniciar_ocupado(False)
            mensaje = str(
                datos.get("error")
                or "No se pudo actualizar la configuración desde el panel."
            )
            if datos.get("manual") or datos.get("iniciar"):
                self._mensaje_sync(mensaje, error=True)
            if datos.get("iniciar"):
                messagebox.showerror("MWX APP", mensaje, parent=self.root)
            self._programar_sincronizacion()

    def _hilo(self, funcion, *args) -> None:
        threading.Thread(target=funcion, args=args, daemon=True).start()

    def _aplicar_sesion(self, carga: dict, reconexion: bool) -> None:
        respuesta = (carga or {}).get("respuesta") or {}
        usuario = respuesta.get("usuario") or {}
        self.token = str(respuesta.get("token") or "").strip()
        self.usuario = str(usuario.get("username") or "").strip()
        self.nombre = str(usuario.get("nombre") or self.usuario).strip()
        self.perfil = respuesta
        self.ajustes = {}
        self.imagenes_extra = []
        self._sync_firma = _firma_perfil(respuesta)
        self._sync_hora = time.strftime("%H:%M:%S")
        self._sincronizando = False
        self._inicio_pendiente = False
        try:
            self._var_password.set("")
        except Exception:
            pass
        config.guardar_sesion(self.token, self.usuario, self.nombre)
        runner.sincronizar_historial_local(self.cliente, self.token)
        runner.flush_reportes_pendientes(self.cliente, self.token)
        if reconexion:
            self._mensaje_login("")
        self.mostrar_campana()

    def _iniciar_spinner_login(self) -> None:
        spinner = getattr(self, "_spinner_login", None)
        if spinner is None:
            return
        try:
            if not spinner.winfo_manager():
                spinner.pack(side="left", padx=(0, 6), pady=(4, 0))
            spinner.iniciar()
        except tk.TclError:
            pass

    def _detener_spinner_login(self) -> None:
        spinner = getattr(self, "_spinner_login", None)
        if spinner is None:
            return
        try:
            spinner.detener()
        except tk.TclError:
            pass
        try:
            spinner.pack_forget()
        except tk.TclError:
            pass

    def _mensaje_login(self, texto: str, error: bool = True) -> None:
        etiqueta = getattr(self, "_lbl_error", None)
        if etiqueta is None:
            return
        limpio = str(texto or "")
        try:
            if not limpio:
                color = theme.TEXTO_SEC
            elif error:
                color = theme.ERROR
            elif "actualizado" in limpio.lower() or "correct" in limpio.lower():
                color = theme.EXITO
            else:
                color = theme.TEXTO_SEC
            etiqueta.configure(text=limpio, fg=color)
        except tk.TclError:
            pass
        if limpio and not error and (
            "actualizado" in limpio.lower() or "correct" in limpio.lower()
        ):
            # Exito temporal (3-4 s); los errores permanecen visibles.
            if self._after_banner is not None:
                try:
                    self.root.after_cancel(self._after_banner)
                except tk.TclError:
                    pass
            try:
                self._after_banner = self.root.after(
                    4000, self._limpiar_mensaje_login
                )
            except tk.TclError:
                self._after_banner = None

    def _limpiar_mensaje_login(self) -> None:
        self._after_banner = None
        if getattr(self, "pantalla_actual", "") != "login":
            return
        etiqueta = getattr(self, "_lbl_error", None)
        if etiqueta is None:
            return
        try:
            if etiqueta.cget("text"):
                etiqueta.configure(text="", fg=theme.TEXTO_SEC)
        except tk.TclError:
            pass

    def _habilitar_login(self) -> None:
        self._detener_spinner_login()
        boton = getattr(self, "_boton_login", None)
        if boton is None:
            return
        try:
            boton.configure(state="normal", text="Entrar")
        except tk.TclError:
            pass

    def mostrar_login(self, mensaje: str = "") -> None:
        self._limpiar()
        self.pantalla_actual = "login"
        self._login_en_curso = False
        self._password_visible = False
        self._refrescando_servidor = False
        self._boton_ver_password = None
        self._boton_refrescar = None
        self._spinner_login = None

        centro = tk.Frame(self.contenedor, bg=theme.FONDO)
        centro.place(relx=0.5, rely=0.5, anchor="center")

        tarjeta = theme.tarjeta(centro, padx=28, pady=24)
        tarjeta.pack()

        # Ancho fijo de contenido (~372 px) sin forzar altura.
        tk.Frame(tarjeta, bg=theme.SUPERFICIE, width=372, height=1).pack()

        marca = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        marca.pack(fill="x")
        self._crear_logo(marca, tamano=54).pack(side="left", padx=(0, 12))
        bloque_marca = tk.Frame(marca, bg=theme.SUPERFICIE)
        bloque_marca.pack(side="left", fill="x", expand=True)
        tk.Label(
            bloque_marca,
            text="MWX APP",
            bg=theme.SUPERFICIE,
            fg=theme.ACENTO,
            font=(self.familia, 15, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            bloque_marca,
            text="Campaña local de X",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            tarjeta,
            text="Inicia sesión",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 22, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(16, 0))
        tk.Label(
            tarjeta,
            text="Entra con tu usuario para recibir tu campaña y tus cuentas.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(3, 14))

        formulario = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        formulario.pack(fill="x")

        theme.etiqueta_campo(
            formulario,
            "Usuario",
            fondo=theme.SUPERFICIE,
            color=theme.TEXTO,
            familia=self.familia,
            tamano=10,
        ).pack(fill="x", pady=(0, 4))
        self._var_usuario = tk.StringVar(value=config.cargar_usuario_recordado())
        self._entrada_usuario = theme.entrada(
            formulario, self._var_usuario, familia=self.familia, ancho=34
        )
        self._entrada_usuario.pack(fill="x", ipady=6, pady=(0, 10))

        theme.etiqueta_campo(
            formulario,
            "Contraseña",
            fondo=theme.SUPERFICIE,
            color=theme.TEXTO,
            familia=self.familia,
            tamano=10,
        ).pack(fill="x", pady=(0, 4))
        self._var_password = tk.StringVar()
        fila_password = tk.Frame(formulario, bg=theme.SUPERFICIE)
        fila_password.pack(fill="x", pady=(0, 10))
        self._entrada_password = theme.entrada(
            fila_password,
            self._var_password,
            familia=self.familia,
            ancho=24,
            oculto=True,
        )
        self._entrada_password.pack(
            side="left", fill="x", expand=True, ipady=6
        )
        self._boton_ver_password = theme.boton_secundario(
            fila_password,
            "Ver",
            self._alternar_password,
            familia=self.familia,
            tamano=9,
            padx=10,
            pady=7,
        )
        self._boton_ver_password.pack(side="right", padx=(8, 0))
        self._tooltips.append(
            theme.tooltip(
                self._boton_ver_password, "Muestra u oculta la contraseña."
            )
        )

        self._entrada_usuario.bind("<Return>", lambda _e: self._hacer_login())
        self._entrada_password.bind("<Return>", lambda _e: self._hacer_login())
        self._entrada_usuario.bind("<KP_Enter>", lambda _e: self._hacer_login())
        self._entrada_password.bind("<KP_Enter>", lambda _e: self._hacer_login())

        self._var_recordar = tk.BooleanVar(value=True)
        fila_opciones = tk.Frame(formulario, bg=theme.SUPERFICIE)
        fila_opciones.pack(fill="x", pady=(0, 4))
        tk.Checkbutton(
            fila_opciones,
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
            cursor="hand2",
        ).pack(side="left")
        botones_opciones = tk.Frame(fila_opciones, bg=theme.SUPERFICIE)
        botones_opciones.pack(side="right")
        self._boton_refrescar = theme.boton_secundario(
            botones_opciones,
            "Actualizar servidor",
            self._refrescar_servidor,
            familia=self.familia,
            tamano=9,
            padx=9,
            pady=5,
        )
        self._boton_refrescar.pack(side="right")
        self._tooltips.append(
            theme.tooltip(
                self._boton_refrescar,
                "Relee la dirección del servidor y consulta si hay una versión nueva.",
            )
        )

        # Estado y error comparten fila dentro de la tarjeta: los campos no se mueven.
        fila_estado = tk.Frame(formulario, bg=theme.SUPERFICIE)
        fila_estado.pack(fill="x", pady=(4, 10))
        self._spinner_login = theme.indicador_carga(
            fila_estado, tamano=16, fondo=theme.SUPERFICIE, color=theme.ACENTO
        )
        self._lbl_error = tk.Label(
            fila_estado,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.ERROR,
            font=(self.familia, 9),
            wraplength=330,
            justify="left",
            anchor="w",
            height=2,
        )
        self._lbl_error.pack(side="left", fill="x", expand=True)
        if mensaje:
            self._mensaje_login(mensaje)

        self._boton_login = theme.boton_primario(
            formulario,
            "Entrar",
            self._hacer_login,
            familia=self.familia,
            tamano=11,
            padx=18,
            pady=10,
        )
        self._boton_login.pack(fill="x")

        if not self.api_url:
            theme.banner(
                formulario,
                "Falta configurar la dirección del servidor.",
                tipo="aviso",
                familia=self.familia,
                wraplength=330,
            ).pack(fill="x", pady=(10, 0))

        theme.separador(tarjeta).pack(fill="x", pady=(18, 10))
        pie = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        pie.pack(fill="x")
        servidor = str(self.api_url or "").replace("https://", "").replace(
            "http://", ""
        )
        texto_pie = f"Versión {__version__}"
        if servidor:
            texto_pie += f" · {_corto(servidor, 30)}"
        tk.Label(
            pie,
            text=texto_pie,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
        ).pack(side="left")
        boton_servidor = theme.boton_ghost(
            pie,
            "Configurar servidor",
            self._abrir_config_servidor,
            fondo=theme.SUPERFICIE,
            familia=self.familia,
            tamano=9,
            padx=6,
            pady=2,
        )
        boton_servidor.pack(side="right")

        if not self._var_usuario.get().strip():
            self._entrada_usuario.focus_set()
        else:
            self._entrada_password.focus_set()

    def _alternar_password(self) -> None:
        """Muestra u oculta la contraseña sin salir del login."""
        self._password_visible = not bool(self._password_visible)
        try:
            self._entrada_password.configure(
                show="" if self._password_visible else "\u2022"
            )
        except tk.TclError:
            return
        boton = getattr(self, "_boton_ver_password", None)
        if boton is not None:
            try:
                boton.configure(
                    text="Ocultar" if self._password_visible else "Ver"
                )
            except tk.TclError:
                pass

    def _refrescar_servidor(self) -> None:
        """Relee la URL del servidor y consulta salud/versión en segundo plano."""
        if self._refrescando_servidor or self._login_en_curso:
            return
        self._refrescando_servidor = True
        boton = getattr(self, "_boton_refrescar", None)
        if boton is not None:
            try:
                boton.configure(state="disabled", text="Actualizando...")
            except tk.TclError:
                pass
        self._mensaje_login("Revisando el servidor…", error=False)
        self._iniciar_spinner_login()
        self._hilo(self._worker_refrescar_servidor)

    def _worker_refrescar_servidor(self) -> None:
        """Ping al servidor y consulta de versión; nunca lanza."""
        try:
            api = config.api_url()
            if not api:
                self._cola.put(
                    (
                        "servidor_refrescado",
                        {
                            "ok": False,
                            "error": (
                                "Falta configurar el servidor. Pídele la "
                                "dirección a tu administrador."
                            ),
                        },
                    )
                )
                return
            datos = updater.consultar(
                api, updater.version_actual(), timeout=8
            )
            self._cola.put(
                (
                    "servidor_refrescado",
                    {"ok": True, "api": api, "datos": datos},
                )
            )
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(
                (
                    "servidor_refrescado",
                    {
                        "ok": False,
                        "error": (
                            "No se pudo conectar con el servidor. Revisa tu "
                            "internet e inténtalo de nuevo."
                        ),
                    },
                )
            )

    def _crear_logo(self, padre: tk.Misc, tamano: int = 84) -> tk.Canvas:
        tamano = max(32, int(tamano))
        factor = tamano / 84.0

        def s(valor: float) -> float:
            return valor * factor

        canvas = tk.Canvas(
            padre,
            width=tamano,
            height=tamano,
            bg=theme.SUPERFICIE,
            highlightthickness=0,
        )
        canvas.create_polygon(
            s(12),
            s(0),
            s(72),
            s(0),
            s(84),
            s(12),
            s(84),
            s(72),
            s(72),
            s(84),
            s(12),
            s(84),
            s(0),
            s(72),
            s(0),
            s(12),
            smooth=True,
            fill=theme.SUPERFICIE_ALT,
            outline=theme.BORDE,
            width=1,
        )
        canvas.create_rectangle(
            s(12), s(64), s(52), s(71), fill=theme.ACENTO, width=0
        )
        canvas.create_rectangle(
            s(44), s(64), s(72), s(71), fill=theme.SECUNDARIO, width=0
        )
        canvas.create_text(
            s(42),
            s(36),
            text="MWX",
            fill=theme.TEXTO,
            font=(self.familia, max(9, int(round(19 * factor))), "bold"),
        )
        return canvas

    def _gate_actualizacion(self) -> bool:
        """Consulta la actualización antes del login; False = cerrar la app."""
        try:
            if not updater.puede_actualizarse():
                return True
            api = str(self.api_url or "").strip()
            if not api:
                return True
            datos = updater.consultar(api, updater.version_actual(), timeout=6)
            if not datos.get("ok") or not datos.get("requerida"):
                return True
            return self._dialogo_actualizacion(datos)
        except Exception as error:
            self._registrar_error(error)
            return True

    def _verificar_actualizacion_obligatoria(self) -> bool:
        """Gate rápido antes de una campaña; False = no continuar."""
        try:
            if not updater.puede_actualizarse():
                return True
            api = str(self.api_url or "").strip()
            if not api:
                return True
            datos = updater.consultar(api, updater.version_actual(), timeout=4)
            if (
                datos.get("ok")
                and datos.get("requerida")
                and datos.get("obligatoria")
            ):
                return self._dialogo_actualizacion(datos)
        except Exception as error:
            self._registrar_error(error)
        return True

    def _programar_chequeo_version(self) -> None:
        """Programa el sondeo periódico de `/v1/app/version` (app abierta)."""
        if self._after_version is not None:
            try:
                self.root.after_cancel(self._after_version)
            except tk.TclError:
                pass
            self._after_version = None
        if self._cerrando or self._terminado:
            return
        if not updater.puede_actualizarse():
            return
        try:
            self._after_version = self.root.after(
                UPDATE_CHECK_MS, self._chequeo_version_periodico
            )
        except tk.TclError:
            self._after_version = None

    def _chequeo_version_periodico(self) -> None:
        """Consulta la versión sin bloquear el hilo de Tk."""
        self._after_version = None
        if self._cerrando or self._terminado:
            return
        if not updater.puede_actualizarse():
            return
        if (
            self._chequeo_version_en_curso
            or self._ventana_actualizacion is not None
            or self._ventana_ajustes is not None
        ):
            self._programar_chequeo_version()
            return
        if not str(self.api_url or "").strip():
            self._programar_chequeo_version()
            return
        self._chequeo_version_en_curso = True
        self._hilo(self._worker_consultar_version)

    def _worker_consultar_version(self) -> None:
        """Consulta en segundo plano; el resultado se procesa en la cola."""
        try:
            datos = updater.consultar(
                self.api_url, updater.version_actual(), timeout=5
            )
        except Exception:
            datos = {"ok": False}
        self._cola.put(("version_consulta", datos))

    def _mostrar_version_pendiente(self, datos) -> None:
        """Muestra la actualización obligatoria que se pospuso por campaña."""
        self._after_refresh = None
        if self._terminado or self._ventana_actualizacion is not None:
            return
        if (
            isinstance(datos, dict)
            and datos.get("ok")
            and datos.get("requerida")
        ):
            self._dialogo_actualizacion(datos)
        self._programar_chequeo_version()

    def _mensaje_actualizacion(self, resultado) -> str:
        error = ""
        if isinstance(resultado, dict):
            error = str(resultado.get("error") or "").strip()
        if error:
            return f"No se pudo completar la actualización. {error}"
        return "No se pudo completar la actualización. Inténtalo de nuevo."

    def _worker_actualizacion(self, datos: dict, cola: queue.Queue) -> None:
        """Descarga+prepara fuera del hilo de Tk (solo escribe en la cola)."""
        try:
            def progreso(frac, texto):
                cola.put(("progreso", frac, texto))

            resultado = updater.actualizar(
                self.api_url,
                version=str(datos.get("version") or ""),
                progreso=progreso,
            )
        except Exception as error:
            self._registrar_error(error)
            resultado = {"ok": False, "error": mensaje_amigable(error)}
        cola.put(("listo", resultado))

    def _cerrar_ventana_actualizacion(self, ventana: tk.Toplevel) -> None:
        if self._after_actualizacion is not None:
            try:
                self.root.after_cancel(self._after_actualizacion)
            except tk.TclError:
                pass
            self._after_actualizacion = None
        try:
            ventana.grab_release()
        except tk.TclError:
            pass
        try:
            ventana.destroy()
        except tk.TclError:
            pass

    def _salir_aplicacion(self) -> None:
        self._terminado = True
        if self._after_actualizacion is not None:
            try:
                self.root.after_cancel(self._after_actualizacion)
            except tk.TclError:
                pass
            self._after_actualizacion = None
        if self._after_version is not None:
            try:
                self.root.after_cancel(self._after_version)
            except tk.TclError:
                pass
            self._after_version = None
        if self._after_refresh is not None:
            try:
                self.root.after_cancel(self._after_refresh)
            except tk.TclError:
                pass
            self._after_refresh = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        if updater.puede_actualizarse():
            try:
                os._exit(0)
            except Exception:
                pass

    def _dialogo_actualizacion(self, datos: dict) -> bool:
        """Diálogo de actualización; True = seguir, False = cerrar la app."""
        obligatoria = bool(datos.get("obligatoria"))
        version = str(datos.get("version") or "").strip() or "nueva"
        notas = str(datos.get("notas") or "").strip()
        if not notas:
            notas = "Hay una versión nueva de MWX APP lista para instalarse."

        ventana = tk.Toplevel(self.root)
        ventana.title("Actualización de MWX APP")
        ventana.configure(bg=theme.FONDO)
        ventana.transient(self.root)
        ventana.resizable(False, False)
        ventana.grab_set()
        self._ventana_actualizacion = ventana

        resultado = {"continuar": True}
        cola: queue.Queue = queue.Queue()
        estado = {"descargando": False}

        marco = tk.Frame(ventana, bg=theme.FONDO, padx=26, pady=24)
        marco.pack(fill="both", expand=True)

        tk.Label(
            marco,
            text="Actualización disponible",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 20, "bold"),
        ).pack(anchor="w")
        theme.chip(
            marco,
            f"Versión {version}",
            fondo=theme.SUPERFICIE_ALT,
            color=theme.ACENTO,
            tamano=10,
        ).pack(anchor="w", pady=(8, 0))
        tk.Label(
            marco,
            text=(
                "Esta actualización es obligatoria. Necesitas instalarla "
                "para seguir usando la aplicación."
                if obligatoria
                else "Puedes actualizar ahora o continuar con la versión actual."
            ),
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            wraplength=540,
            justify="left",
        ).pack(anchor="w", pady=(10, 10))
        tema_notas = theme.tarjeta(
            marco, fondo=theme.SUPERFICIE_ALT, padx=14, pady=12
        )
        tema_notas.pack(fill="x")
        tk.Label(
            tema_notas,
            text=notas[:1500],
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            font=(self.familia, 10),
            wraplength=520,
            justify="left",
        ).pack(fill="x")

        barra = ttk.Progressbar(
            marco, orient="horizontal", mode="determinate", maximum=100, value=0
        )
        barra.pack(fill="x", pady=(16, 8))
        lbl_estado = tk.Label(
            marco,
            text="",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            wraplength=540,
            justify="left",
        )
        lbl_estado.pack(anchor="w")

        botones = tk.Frame(marco, bg=theme.FONDO)
        botones.pack(fill="x", pady=(16, 0))

        def procesar_listo(res) -> None:
            if not isinstance(res, dict) or not res.get("ok"):
                estado["descargando"] = False
                barra.configure(value=0)
                lbl_estado.configure(
                    text=self._mensaje_actualizacion(res), fg=theme.ERROR
                )
                btn_actualizar.configure(state="normal", text="Reintentar")
                if btn_ahora_no is not None:
                    btn_ahora_no.configure(state="normal")
                return
            lbl_estado.configure(
                text="La aplicación se reiniciará para aplicar la actualización...",
                fg=theme.EXITO,
            )
            barra.configure(value=100)
            lanzado = updater.lanzar(res)
            if not lanzado.get("ok"):
                estado["descargando"] = False
                lbl_estado.configure(
                    text=self._mensaje_actualizacion(lanzado), fg=theme.ERROR
                )
                btn_actualizar.configure(state="normal", text="Reintentar")
                if btn_ahora_no is not None:
                    btn_ahora_no.configure(state="normal")
                return
            btn_actualizar.configure(state="disabled", text="Reiniciando...")
            if btn_ahora_no is not None:
                btn_ahora_no.configure(state="disabled")
            # Cierra la app YA: el .bat oculto espera a que termine este PID.
            self._salir_aplicacion()

        def revisar() -> None:
            if not ventana.winfo_exists():
                return
            listo = False
            try:
                while True:
                    evento = cola.get_nowait()
                    tipo = evento[0] if evento else ""
                    if tipo == "progreso":
                        try:
                            frac = float(evento[1])
                        except (TypeError, ValueError, IndexError):
                            frac = 0.0
                        barra.configure(
                            value=max(0.0, min(1.0, frac)) * 100
                        )
                        lbl_estado.configure(
                            text=str(evento[2] or "Descargando la actualización...")
                        )
                    elif tipo == "listo":
                        listo = True
                        procesar_listo(evento[1] if len(evento) > 1 else {})
            except queue.Empty:
                pass
            if listo:
                return
            try:
                self._after_actualizacion = self.root.after(120, revisar)
            except tk.TclError:
                self._after_actualizacion = None

        def iniciar() -> None:
            if estado["descargando"]:
                return
            estado["descargando"] = True
            btn_actualizar.configure(state="disabled", text="Actualizando...")
            if btn_ahora_no is not None:
                btn_ahora_no.configure(state="disabled")
            barra.configure(value=0)
            lbl_estado.configure(
                text="Descargando la actualización...", fg=theme.TEXTO_SEC
            )
            self._hilo(self._worker_actualizacion, datos, cola)
            revisar()

        def cerrar() -> None:
            if obligatoria:
                resultado["continuar"] = False
                self._salir_aplicacion()
                return
            resultado["continuar"] = True
            self._cerrar_ventana_actualizacion(ventana)

        btn_actualizar = theme.boton_primario(
            botones,
            "Actualizar ahora",
            iniciar,
            familia=self.familia,
            tamano=10,
            padx=18,
            pady=10,
        )
        btn_actualizar.pack(side="right")

        btn_ahora_no = None
        if not obligatoria:
            btn_ahora_no = theme.boton_secundario(
                botones,
                "Ahora no",
                cerrar,
                familia=self.familia,
                tamano=10,
                padx=16,
                pady=10,
            )
            btn_ahora_no.pack(side="right", padx=(0, 8))

        ventana.protocol("WM_DELETE_WINDOW", cerrar)
        try:
            self.root.wait_window(ventana)
        except tk.TclError:
            pass
        finally:
            self._cerrar_ventana_actualizacion(ventana)
            self._ventana_actualizacion = None
        return bool(resultado["continuar"])

    def _abrir_config_servidor(self) -> None:
        ventana = tk.Toplevel(self.root)
        ventana.title("Configurar servidor")
        ventana.configure(bg=theme.FONDO)
        ventana.transient(self.root)
        ventana.grab_set()
        ventana.resizable(False, False)

        marco = tk.Frame(ventana, bg=theme.FONDO, padx=26, pady=22)
        marco.pack(fill="both", expand=True)
        tk.Label(
            marco,
            text="Dirección del servidor",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            marco,
            text="Escríbela tal como te la dio tu administrador.",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
        ).pack(anchor="w", pady=(4, 12))

        variable = tk.StringVar(value=self.api_url)
        entrada = theme.entrada(
            marco, variable, familia=self.familia, ancho=46
        )
        entrada.pack(ipady=6, pady=(0, 14))
        entrada.focus_set()

        def guardar():
            guardada = config.guardar_api_url(variable.get())
            if not guardada:
                messagebox.showerror(
                    "MWX APP",
                    "No se pudo guardar la dirección. Revisa el texto e inténtalo de nuevo.",
                    parent=ventana,
                )
                return
            self.api_url = guardada
            self.cliente = MWXClient(guardada)
            ventana.destroy()
            self.mostrar_login()

        botones = tk.Frame(marco, bg=theme.FONDO)
        botones.pack(fill="x")
        theme.boton_primario(
            botones,
            "Guardar",
            guardar,
            familia=self.familia,
            tamano=10,
            padx=18,
            pady=10,
        ).pack(side="right")
        theme.boton_secundario(
            botones,
            "Cancelar",
            ventana.destroy,
            familia=self.familia,
            tamano=10,
            padx=16,
            pady=10,
        ).pack(side="right", padx=(0, 8))
        ventana.bind("<Return>", lambda _e: guardar())
        ventana.bind("<Escape>", lambda _e: ventana.destroy())

    def _hacer_login(self) -> None:
        if self._login_en_curso:
            return
        usuario = self._var_usuario.get().strip()
        password = self._var_password.get()
        if not usuario or not password:
            self._mensaje_login("Escribe tu usuario y tu contraseña.")
            return

        self.api_url = config.api_url()
        if not self.api_url:
            self._mensaje_login("Primero configura la dirección del servidor.")
            self._abrir_config_servidor()
            return

        if self._var_recordar.get():
            config.guardar_usuario_recordado(usuario)
        else:
            config.guardar_usuario_recordado("")

        self._login_en_curso = True
        try:
            self._boton_login.configure(state="disabled", text="Conectando…")
        except tk.TclError:
            pass
        self._mensaje_login("Conectando…", error=False)
        self._iniciar_spinner_login()
        self.cliente = MWXClient(self.api_url)
        self._hilo(self._worker_login, usuario, password)

    def _worker_login(self, usuario: str, password: str) -> None:
        try:
            respuesta = self.cliente.login(
                usuario, password, config.machine_id()
            )
        except Exception as error:
            self._cola.put(("login_error", mensaje_amigable(error)))
            return

        try:
            usuarios = store.sincronizar_perfil(respuesta)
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

        self._cola.put(
            (
                "login_ok",
                {"respuesta": respuesta, "usuarios": usuarios},
            )
        )

    def _reconectar(self, sesion: dict) -> None:
        self.token = sesion.get("token", "")
        self.usuario = sesion.get("usuario", "")
        self.nombre = sesion.get("nombre", self.usuario)
        self.mostrar_login()
        self._login_en_curso = True
        self._var_usuario.set(self.usuario)
        try:
            self._boton_login.configure(state="disabled", text="Conectando…")
        except tk.TclError:
            pass
        self._mensaje_login("Reconectando tu sesión…", error=False)
        self._iniciar_spinner_login()
        self._hilo(self._worker_reconectar, self.token)

    def _worker_reconectar(self, token: str) -> None:
        try:
            self.cliente.estado(token)
            perfil = self.cliente.perfil(token)
            usuarios = store.sincronizar_perfil(perfil)
        except (SesionExpiradaError, CuentaDesactivadaError) as error:
            config.borrar_sesion()
            self._cola.put(("reconectar_error", error.mensaje))
            return
        except Exception as error:
            self._registrar_error(error)
            self._cola.put(("reconectar_error", mensaje_amigable(error)))
            return

        datos = dict(perfil)
        datos["token"] = token
        self._cola.put(
            (
                "reconectar_ok",
                {"respuesta": datos, "usuarios": usuarios},
            )
        )

    def mostrar_campana(self, aviso: str = "") -> None:
        if not self.perfil:
            self.mostrar_login()
            return
        self._limpiar()
        self.pantalla_actual = "campana"
        self._campana_activa = False
        self._resumen_valores = {}
        self._detalle_cuentas_abierto = False
        self._detalle_config_abierto = False

        campana = runner.config_efectiva(self.perfil, self.ajustes)
        cuentas = self.perfil.get("cuentas") or []
        diagnostico = _diagnostico_cuentas(self.perfil, campana)
        self._diag_cuentas = diagnostico

        usadas = int(diagnostico.get("usadas") or 0)
        total = int(diagnostico.get("total") or 0)
        configurada = bool(
            campana["hashtags"]
            or campana["contexto"]
            or campana["narrativa"]
            or campana["urls"]
        )
        self._puede_iniciar = (
            bool(cuentas) and configurada and usadas > 0
        )

        # --- Encabezado: marca, acciones y estado ---
        cabecera = tk.Frame(self.contenedor, bg=theme.FONDO)
        cabecera.pack(fill="x", padx=24, pady=(14, 0))
        marca = tk.Frame(cabecera, bg=theme.FONDO)
        marca.pack(side="left")
        tk.Label(
            marca,
            text="MWX APP",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            marca,
            text="Centro de campaña",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(anchor="w")

        acciones_cabecera = tk.Frame(cabecera, bg=theme.FONDO)
        acciones_cabecera.pack(side="right")
        boton_actualizar = theme.boton_secundario(
            acciones_cabecera,
            "Actualizar",
            self._sincronizar_manual,
            familia=self.familia,
            tamano=10,
            padx=12,
            pady=8,
        )
        boton_actualizar.pack(side="left", padx=(0, 8))
        self._tooltips.append(
            theme.tooltip(
                boton_actualizar,
                "Pide la configuración más reciente al panel.",
            )
        )
        if campana["permitir_ajustes"]:
            boton_ajustes = theme.boton_secundario(
                acciones_cabecera,
                "Ajustes",
                self._abrir_ajustes,
                familia=self.familia,
                tamano=10,
                padx=12,
                pady=8,
            )
            boton_ajustes.pack(side="left", padx=(0, 8))
            self._tooltips.append(
                theme.tooltip(
                    boton_ajustes,
                    "Cambia el ritmo, los navegadores o las imágenes solo en este equipo.",
                )
            )
        boton_salir = theme.boton_ghost(
            acciones_cabecera,
            "Salir",
            self._cerrar_sesion,
            fondo=theme.FONDO,
            familia=self.familia,
            tamano=10,
            padx=12,
            pady=8,
        )
        boton_salir.pack(side="left")
        self._tooltips.append(
            theme.tooltip(boton_salir, "Cierra tu sesión en este equipo.")
        )

        # --- Título + @usuario ---
        fila_titulo = tk.Frame(self.contenedor, bg=theme.FONDO)
        fila_titulo.pack(fill="x", padx=24, pady=(10, 0))
        bloque_titulo = tk.Frame(fila_titulo, bg=theme.FONDO)
        bloque_titulo.pack(side="left", fill="x", expand=True)
        tk.Label(
            bloque_titulo,
            text="Tu campaña",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 24, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            bloque_titulo,
            text="Revisa tu flota y lo que se publicará antes de iniciar.",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        esquina_usuario = tk.Frame(fila_titulo, bg=theme.FONDO)
        esquina_usuario.pack(side="right", anchor="n")
        tk.Label(
            esquina_usuario,
            text=f"@{self.usuario or 'usuario'}",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 11, "bold"),
        ).pack(anchor="e")
        if self.nombre and self.nombre != self.usuario:
            tk.Label(
                esquina_usuario,
                text=self.nombre,
                bg=theme.FONDO,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
            ).pack(anchor="e")

        # --- Estado de sincronización ---
        texto_sync = str(aviso or "").strip()
        if texto_sync:
            if self._sync_hora:
                texto_sync += f" · {self._sync_hora}"
        else:
            texto_sync = (
                f"Configuración sincronizada con el panel · "
                f"{self._sync_hora or 'ahora'}"
            )
        if self.ajustes and campana.get("permitir_ajustes"):
            texto_sync += " · Ajustes locales activos"
        fila_sync = tk.Frame(self.contenedor, bg=theme.FONDO)
        fila_sync.pack(fill="x", padx=24, pady=(8, 0))
        self._lbl_sync = tk.Label(
            fila_sync,
            text=texto_sync,
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
        )
        self._lbl_sync.pack(side="left")

        # --- Acción principal (siempre visible abajo) ---
        barra_acciones = tk.Frame(self.contenedor, bg=theme.FONDO)
        barra_acciones.pack(side="bottom", fill="x", padx=24, pady=(8, 12))
        nota_accion = (
            "Revisa la revisión previa y pulsa Iniciar campaña."
            if self._puede_iniciar
            else "Completa lo que falta para poder iniciar."
        )
        tk.Label(
            barra_acciones,
            text=nota_accion,
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
        ).pack(side="left")
        self._boton_iniciar = theme.boton_primario(
            barra_acciones,
            "Iniciar campaña",
            self._iniciar_campana,
            familia=self.familia,
            tamano=12,
            padx=28,
            pady=11,
        )
        self._boton_iniciar.pack(side="right")
        if not self._puede_iniciar:
            theme.alternar_boton(self._boton_iniciar, False)

        # --- Cuerpo: dos tarjetas + revisión previa ---
        cuerpo = tk.Frame(self.contenedor, bg=theme.FONDO)
        cuerpo.pack(fill="both", expand=True, padx=24, pady=(10, 0))
        cuerpo.columnconfigure(0, weight=1, uniform="mwx_cards")
        cuerpo.columnconfigure(1, weight=1, uniform="mwx_cards")

        # Tarjeta 1: Cuentas disponibles
        tarjeta_cuentas = theme.tarjeta(cuerpo, padx=16, pady=14)
        tarjeta_cuentas.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        fila_titulo_cuentas = tk.Frame(tarjeta_cuentas, bg=theme.SUPERFICIE)
        fila_titulo_cuentas.pack(fill="x")
        theme.etiqueta_seccion(
            fila_titulo_cuentas,
            "Cuentas disponibles",
            familia=self.familia,
            tamano=11,
        ).pack(side="left")
        tk.Label(
            fila_titulo_cuentas,
            text=f"{len(cuentas)} asignada(s)",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="right")

        fila_metrica = tk.Frame(tarjeta_cuentas, bg=theme.SUPERFICIE)
        fila_metrica.pack(fill="x", pady=(8, 2))
        tk.Label(
            fila_metrica,
            text=str(usadas),
            bg=theme.SUPERFICIE,
            fg=theme.ACENTO if usadas > 0 else theme.AVISO,
            font=(self.familia, 28, "bold"),
        ).pack(side="left")
        bloque_metrica = tk.Frame(fila_metrica, bg=theme.SUPERFICIE)
        bloque_metrica.pack(side="left", padx=(10, 0), anchor="s", pady=(0, 4))
        tk.Label(
            bloque_metrica,
            text="listas para publicar",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 10),
        ).pack(anchor="w")
        tk.Label(
            bloque_metrica,
            text=f"de {total} cuenta(s)",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(anchor="w")

        secciones_elegidas = diagnostico.get("secciones") or campana.get(
            "secciones"
        ) or []
        if secciones_elegidas:
            nombres = " · ".join(
                _etiqueta_seccion(str(codigo)) for codigo in secciones_elegidas
            )
            en_seccion = 0
            try:
                en_seccion = sum(
                    1
                    for cuenta in cuentas
                    if isinstance(cuenta, dict)
                    and _normalizar_seccion(cuenta.get("seccion"))
                    in [str(c).upper() for c in secciones_elegidas]
                )
            except Exception:
                en_seccion = total
            tk.Label(
                tarjeta_cuentas,
                text=(
                    f"Sección: {nombres} · usadas {usadas} de "
                    f"{en_seccion}"
                ),
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO,
                font=(self.familia, 9),
                anchor="w",
                justify="left",
                wraplength=300,
            ).pack(fill="x", pady=(4, 0))

        grupos = self._agrupar_secciones(cuentas)
        if grupos:
            resumen_secciones = " · ".join(
                f"{_etiqueta_seccion(codigo)} {cantidad}"
                for codigo, cantidad in grupos
            )
            tk.Label(
                tarjeta_cuentas,
                text=f"Por sección: {resumen_secciones}",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
                anchor="w",
                justify="left",
                wraplength=300,
            ).pack(fill="x", pady=(2, 0))

        self._lbl_estado = tk.Label(
            tarjeta_cuentas,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            anchor="w",
            wraplength=300,
            justify="left",
        )
        self._lbl_estado.pack(fill="x", pady=(8, 0))
        if not cuentas:
            self._lbl_estado.configure(
                text="No tienes cuentas asignadas. Contacta a tu administrador."
            )
        elif not configurada:
            self._lbl_estado.configure(
                text="La campaña aún no está configurada. Contacta a tu administrador."
            )
        elif usadas <= 0:
            self._lbl_estado.configure(
                text=(
                    "Tus cuentas no están listas para publicar ahora mismo "
                    "(sin sesión, pausadas, en verificación o sin rol para "
                    "esta campaña). Contacta a tu administrador."
                )
            )
        else:
            self._lbl_estado.configure(
                text="Todo listo para comenzar.", fg=theme.EXITO
            )

        self._boton_detalle_cuentas = theme.boton_ghost(
            tarjeta_cuentas,
            "Ver detalle",
            self._alternar_detalle_cuentas,
            fondo=theme.SUPERFICIE,
            familia=self.familia,
            tamano=9,
            padx=0,
            pady=4,
        )
        self._boton_detalle_cuentas.pack(anchor="w", pady=(6, 0))
        self._detalle_cuentas = tk.Frame(tarjeta_cuentas, bg=theme.SUPERFICIE)
        self._construir_detalle_cuentas(self._detalle_cuentas, diagnostico)

        # Tarjeta 2: Configuración recibida
        tarjeta_campana = theme.tarjeta(cuerpo, padx=16, pady=14)
        tarjeta_campana.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        fila_titulo_campana = tk.Frame(tarjeta_campana, bg=theme.SUPERFICIE)
        fila_titulo_campana.pack(fill="x")
        theme.etiqueta_seccion(
            fila_titulo_campana,
            "Configuración recibida",
            familia=self.familia,
            tamano=11,
        ).pack(side="left")
        tk.Label(
            fila_titulo_campana,
            text="Desde el panel",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="right")
        tk.Label(
            tarjeta_campana,
            text=campana["hashtags"] or "Sin hashtags configurados.",
            bg=theme.SUPERFICIE,
            fg=theme.ACENTO if campana["hashtags"] else theme.AVISO,
            font=(self.familia, 12, "bold"),
            wraplength=300,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(8, 4))

        self._resumen_valores = {}
        for clave, etiqueta_fila, valor in self._construir_filas_config(campana):
            fila_cfg = tk.Frame(tarjeta_campana, bg=theme.SUPERFICIE)
            fila_cfg.pack(fill="x", pady=0)
            tk.Label(
                fila_cfg,
                text=etiqueta_fila,
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
                width=12,
                anchor="nw",
            ).pack(side="left", anchor="n")
            valor_lbl = tk.Label(
                fila_cfg,
                text=valor,
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO,
                font=(self.familia, 9),
                anchor="w",
                justify="left",
                wraplength=230,
            )
            valor_lbl.pack(side="left", fill="x", expand=True)
            self._resumen_valores[clave] = valor_lbl

        self._boton_detalle_config = theme.boton_ghost(
            tarjeta_campana,
            "Revisar configuración",
            self._alternar_detalle_config,
            fondo=theme.SUPERFICIE,
            familia=self.familia,
            tamano=9,
            padx=0,
            pady=4,
        )
        self._boton_detalle_config.pack(anchor="w", pady=(6, 0))
        self._detalle_config = tk.Frame(tarjeta_campana, bg=theme.SUPERFICIE)
        tk.Label(
            self._detalle_config,
            text="Resumen que se aplicará al iniciar. Los ajustes locales solo afectan a este equipo.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
            wraplength=300,
        ).pack(fill="x", pady=(0, 4))
        self._lbl_resumen = tk.Label(
            self._detalle_config,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            justify="left",
            wraplength=300,
        )
        self._lbl_resumen.pack(fill="x")
        self._actualizar_resumen_campana()

        # Revisión previa (conexión, pasos y advertencias)
        revision = theme.tarjeta(cuerpo, padx=16, pady=12)
        revision.grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )
        fila_rev = tk.Frame(revision, bg=theme.SUPERFICIE)
        fila_rev.pack(fill="x")
        theme.etiqueta_seccion(
            fila_rev, "Revisión previa", familia=self.familia, tamano=11
        ).pack(side="left")
        if campana.get("usar_proxy"):
            texto_conexion = (
                "Conexión: proxy en "
                f"{_nombre_pais_proxy(campana.get('proxies_pais'))}."
            )
            color_conexion = theme.TEXTO_SEC
        else:
            texto_conexion = (
                "Conexión: tu internet (sin proxy). Las imágenes cargan y "
                "los archivos se suben sin bloqueo."
            )
            color_conexion = theme.EXITO
        tk.Label(
            fila_rev,
            text=texto_conexion,
            bg=theme.SUPERFICIE,
            fg=color_conexion,
            font=(self.familia, 9),
            anchor="e",
            justify="right",
            wraplength=360,
        ).pack(side="right")

        if not configurada or not cuentas:
            theme.banner(
                revision,
                "Todavía no tienes una configuración asignada. Contacta a tu coordinador.",
                tipo="aviso",
                familia=self.familia,
                wraplength=700,
            ).pack(fill="x", pady=(8, 0))
        else:
            fila_pasos = tk.Frame(revision, bg=theme.SUPERFICIE)
            fila_pasos.pack(fill="x", pady=(8, 0))
            pasos = [
                ("1", "Conecta tu cuenta", "listo"),
                (
                    "2",
                    "Revisa la configuración",
                    "listo" if configurada else "pendiente",
                ),
                (
                    "3",
                    "Inicia la campaña",
                    "actual" if self._puede_iniciar else "pendiente",
                ),
            ]
            for indice, (numero, texto_paso, estado_paso) in enumerate(pasos):
                if indice:
                    tk.Label(
                        fila_pasos,
                        text="→",
                        bg=theme.SUPERFICIE,
                        fg=theme.TEXTO_SEC,
                        font=(self.familia, 10),
                    ).pack(side="left", padx=6)
                if estado_paso == "listo":
                    color_badge, tinta, color_texto = theme.EXITO, theme.TINTA_EXITO, theme.TEXTO
                    marca = "✓"
                elif estado_paso == "actual":
                    color_badge, tinta, color_texto = theme.ACENTO, theme.TINTA_ACENTO, theme.TEXTO
                    marca = numero
                else:
                    color_badge, tinta, color_texto = theme.SUPERFICIE_ALT, theme.TEXTO_SEC, theme.TEXTO_SEC
                    marca = numero
                paso = tk.Frame(fila_pasos, bg=theme.SUPERFICIE)
                paso.pack(side="left")
                tk.Label(
                    paso,
                    text=marca,
                    bg=color_badge,
                    fg=tinta,
                    font=(self.familia, 8, "bold"),
                    width=2,
                    height=1,
                ).pack(side="left", padx=(0, 5))
                tk.Label(
                    paso,
                    text=texto_paso,
                    bg=theme.SUPERFICIE,
                    fg=color_texto,
                    font=(self.familia, 9),
                ).pack(side="left")

        avisos_revision: list[tuple[str, str]] = []
        if self.ajustes and campana.get("permitir_ajustes"):
            avisos_revision.append(
                (
                    "Ajustes locales activos: se usarán tus valores de este equipo.",
                    theme.AVISO,
                )
            )
        if configurada and cuentas and usadas <= 0:
            avisos_revision.append(
                (
                    "Ninguna cuenta está lista; revisa «Ver detalle» para saber por qué.",
                    theme.AVISO,
                )
            )
        for texto_aviso, color_aviso in avisos_revision:
            tk.Label(
                revision,
                text=f"⚠  {texto_aviso}",
                bg=theme.SUPERFICIE,
                fg=color_aviso,
                font=(self.familia, 9, "bold"),
                anchor="w",
                justify="left",
                wraplength=700,
            ).pack(fill="x", pady=(6, 0))

        self._programar_sincronizacion()

    def _construir_detalle_cuentas(self, padre: tk.Misc, diagnostico: dict) -> None:
        """Explicación consultable de cuentas omitidas, roles y tiers."""
        descripciones = (
            ("sin_sesion", "sin sesión", "no tienen cookies válidas; renueva su sesión."),
            ("pausadas", "pausadas", "están en pausa para activación (solo mantenimiento)."),
            ("verificacion", "en verificación", "X pidió verificación humana."),
            ("inactivas", "inactivas", "están desactivadas en el panel."),
            ("tier", "por tier/material", "su tier no tiene un rol disponible para esta campaña."),
            ("seccion", "fuera de la sección", "su sección no está elegida en la campaña."),
        )
        lineas: list[tuple[str, str]] = []
        omitidas_total = 0
        for clave, etiqueta, explicacion in descripciones:
            usuarios = list(diagnostico.get(clave) or [])
            if not usuarios:
                continue
            omitidas_total += len(usuarios)
            muestra = ", ".join(f"@{u}" for u in usuarios[:4])
            if len(usuarios) > 4:
                muestra += f" y {len(usuarios) - 4} más"
            lineas.append(
                (
                    f"• {etiqueta}: {len(usuarios)} — {explicacion} ({muestra})",
                    theme.TEXTO_SEC,
                )
            )
        por_tier = diagnostico.get("por_tier") or {}
        if por_tier:
            lineas.append(
                (
                    "Tiers asignados: "
                    f"T1 {int(por_tier.get('t1') or 0)} · "
                    f"T2 {int(por_tier.get('t2') or 0)} · "
                    f"T3 {int(por_tier.get('t3') or 0)} · "
                    f"sin tier {int(por_tier.get('sin') or 0)}",
                    theme.TEXTO_SEC,
                )
            )
        roles = list(diagnostico.get("roles") or [])
        if roles:
            lineas.append(
                (
                    "Roles de esta campaña: "
                    + ", ".join(_etiqueta_rol(rol) for rol in roles),
                    theme.TEXTO_SEC,
                )
            )
        if not omitidas_total:
            lineas.insert(
                0,
                (
                    "No hay cuentas omitidas: todas las asignadas están listas.",
                    theme.EXITO,
                ),
            )
        if not lineas:
            lineas.append(
                ("Asigna cuentas desde el panel de coordinación.", theme.TEXTO_SEC)
            )
        for texto, color in lineas:
            tk.Label(
                padre,
                text=texto,
                bg=theme.SUPERFICIE,
                fg=color,
                font=(self.familia, 9),
                anchor="w",
                justify="left",
                wraplength=300,
            ).pack(fill="x", pady=(0, 2))

    def _alternar_detalle_cuentas(self) -> None:
        marco = getattr(self, "_detalle_cuentas", None)
        boton = getattr(self, "_boton_detalle_cuentas", None)
        if marco is None:
            return
        self._detalle_cuentas_abierto = not bool(
            getattr(self, "_detalle_cuentas_abierto", False)
        )
        try:
            if self._detalle_cuentas_abierto:
                marco.pack(fill="x", pady=(6, 0))
                if boton is not None:
                    boton.configure(text="Ocultar detalle")
            else:
                marco.pack_forget()
                if boton is not None:
                    boton.configure(text="Ver detalle")
        except tk.TclError:
            pass

    def _alternar_detalle_config(self) -> None:
        marco = getattr(self, "_detalle_config", None)
        boton = getattr(self, "_boton_detalle_config", None)
        if marco is None:
            return
        self._detalle_config_abierto = not bool(
            getattr(self, "_detalle_config_abierto", False)
        )
        try:
            if self._detalle_config_abierto:
                marco.pack(fill="x", pady=(4, 0))
                if boton is not None:
                    boton.configure(text="Ocultar resumen")
            else:
                marco.pack_forget()
                if boton is not None:
                    boton.configure(text="Revisar configuración")
        except tk.TclError:
            pass

    def _construir_filas_config(self, campana: dict) -> list:
        """Pares etiqueta/valor legibles de la configuración recibida."""
        filas: list[tuple[str, str, str]] = []
        secciones = list(campana.get("secciones") or [])
        if secciones:
            filas.append(
                (
                    "secciones",
                    "Sección",
                    " · ".join(_etiqueta_seccion(str(c)) for c in secciones),
                )
            )
        filas.append(
            (
                "ritmo",
                "Ritmo",
                f"{campana['acciones_por_cuenta']} por cuenta · "
                f"ventana {campana['duracion_min']} min",
            )
        )
        conteo = campana.get("conteo_por_rol") or {}
        if conteo:
            etiquetas = {
                "hashtags": "posts",
                "cita": "citas",
                "rt": "RT",
                "comentario": "comentarios",
                "like": "likes",
            }
            texto_reparto = " · ".join(
                f"{cantidad} {etiquetas.get(rol, rol)}"
                for rol, cantidad in conteo.items()
                if cantidad
            )
            if texto_reparto:
                filas.append(("reparto", "Reparto", texto_reparto))

        imagenes = len(campana.get("imagenes") or []) + len(
            getattr(self, "imagenes_extra", []) or []
        )
        partes_imagenes = [f"{imagenes} imagen(es)" if imagenes else "Sin imágenes"]
        if int(campana.get("imagenes_por_cuenta", -1)) >= 0:
            partes_imagenes.append(
                f"{campana['imagenes_por_cuenta']} post(s) con imagen"
            )
        elif conteo and int(campana.get("probabilidad_imagen", 100)) != 100:
            partes_imagenes.append(
                f"{campana['probabilidad_imagen']}% de posts con imagen"
            )
        filas.append(("imagenes", "Imágenes", " · ".join(partes_imagenes)))

        texto_nav = f"{campana.get('navegadores', 1)} navegador(es) simultáneo(s)"
        if campana.get("navegadores_origen") == "ajustes":
            texto_nav += " · ajustes"
        filas.append(("navegadores", "Navegadores", texto_nav))
        filas.append(
            (
                "carga",
                "Carga",
                "Imágenes de página desactivadas"
                if campana.get("sin_imagenes", True)
                else "Imágenes de página activadas",
            )
        )
        if campana.get("usar_proxy"):
            filas.append(
                (
                    "conexion",
                    "Conexión",
                    "Proxy · "
                    + _nombre_pais_proxy(campana.get("proxies_pais")),
                )
            )
        else:
            filas.append(("conexion", "Conexión", "Tu internet (sin proxy)"))
        filas.append(
            (
                "enlaces",
                "Enlaces",
                "Se capturan al publicar"
                if campana.get("capturar_url", True)
                else "No se capturan",
            )
        )
        extras = []
        if campana.get("dar_like"):
            extras.append("Like al citar")
        if campana.get("permitir_pausadas"):
            extras.append("Incluye pausadas")
        try:
            espera = int(campana.get("esperar_captcha_seg") or 0)
        except (TypeError, ValueError):
            espera = 0
        if espera > 0:
            extras.append(f"Espera captcha {espera} s")
        if extras:
            filas.append(("extras", "Extras", " · ".join(extras)))
        return filas

    def _tarjeta(self, padre: tk.Misc) -> tk.Frame:
        return theme.tarjeta(padre, padx=20, pady=16)

    def _agrupar_secciones(self, cuentas: list) -> list:
        conteo: dict = {}
        for cuenta in cuentas or []:
            if not isinstance(cuenta, dict):
                continue
            codigo = _normalizar_seccion(cuenta.get("seccion"))
            conteo[codigo] = conteo.get(codigo, 0) + 1
        orden = ["CI", "IP", "LIB", "JUS", ""]
        salida = []
        for codigo in orden:
            if conteo.get(codigo):
                salida.append((codigo, conteo[codigo]))
        for codigo, cantidad in conteo.items():
            if codigo not in orden and cantidad:
                salida.append((codigo, cantidad))
        return salida

    def _texto_resumen_campana(self, campana: dict) -> str:
        """Frase contractual del resumen (se conserva para compatibilidad)."""
        imagenes = len(campana.get("imagenes") or []) + len(
            getattr(self, "imagenes_extra", []) or []
        )
        texto = (
            f"{campana['acciones_por_cuenta']} publicaciones por cuenta · "
            f"ventana {campana['duracion_min']} min"
        )
        if imagenes:
            texto += f" · {imagenes} imagen(es)"
        conteo = campana.get("conteo_por_rol") or {}
        if conteo:
            etiquetas = {
                "hashtags": "posts",
                "cita": "citas",
                "rt": "RT",
                "comentario": "comentarios",
                "like": "likes",
            }
            texto += " · reparto: " + " · ".join(
                f"{cantidad} {etiquetas.get(rol, rol)}"
                for rol, cantidad in conteo.items()
                if cantidad
            )
        if int(campana.get("imagenes_por_cuenta", -1)) >= 0:
            texto += f" · {campana['imagenes_por_cuenta']} post(s) con imagen"
        elif conteo and int(campana.get("probabilidad_imagen", 100)) != 100:
            texto += f" · {campana['probabilidad_imagen']}% posts con imagen"
        if campana.get("navegadores", 1) > 1:
            texto += f" · {campana['navegadores']} navegadores"
        texto += (
            " · imágenes de página desactivadas"
            if campana.get("sin_imagenes", True)
            else " · imágenes de página activadas"
        )
        return texto

    def _actualizar_resumen_campana(self) -> None:
        etiqueta = getattr(self, "_lbl_resumen", None)
        if etiqueta is None:
            return
        campana = runner.config_efectiva(self.perfil, self.ajustes)
        texto = self._texto_resumen_campana(campana)
        try:
            etiqueta.configure(text=texto)
        except tk.TclError:
            pass
        valores = getattr(self, "_resumen_valores", None) or {}
        if valores:
            nuevas = {
                clave: valor
                for clave, _etiqueta_fila, valor in self._construir_filas_config(
                    campana
                )
            }
            for clave, widget in valores.items():
                if clave in nuevas:
                    try:
                        widget.configure(text=nuevas[clave])
                    except tk.TclError:
                        pass

    def _mensaje_sync(self, texto: str, error: bool = False) -> None:
        etiqueta = getattr(self, "_lbl_sync", None)
        if etiqueta is None:
            return
        try:
            etiqueta.configure(
                text=str(texto or ""),
                fg=theme.ERROR if error else theme.TEXTO_SEC,
            )
        except tk.TclError:
            pass

    def _programar_sincronizacion(self) -> None:
        if self._after_sync is not None:
            try:
                self.root.after_cancel(self._after_sync)
            except tk.TclError:
                pass
            self._after_sync = None
        if self._cerrando or self.pantalla_actual != "campana" or self._campana_activa:
            return
        try:
            self._after_sync = self.root.after(
                SYNC_CAMPANA_MS, self._sincronizacion_automatica
            )
        except tk.TclError:
            self._after_sync = None

    def _sincronizacion_automatica(self) -> None:
        self._after_sync = None
        if self._cerrando or self.pantalla_actual != "campana" or self._campana_activa:
            return
        if self._sincronizando or self._inicio_pendiente:
            self._programar_sincronizacion()
            return
        if self._ventana_ajustes is not None:
            self._programar_sincronizacion()
            return
        self._sincronizar_perfil(manual=False, iniciar=False)

    def _sincronizar_manual(self) -> None:
        if self._sincronizando:
            self._mensaje_sync("Actualizando configuración...")
            return
        self._sincronizar_perfil(manual=True, iniciar=False)

    def _sincronizar_perfil(
        self, manual: bool = False, iniciar: bool = False
    ) -> bool:
        if self._sincronizando:
            return False
        if self.cliente is None or not self.token:
            mensaje = (
                "Falta configurar el servidor. Pídele la dirección a tu "
                "administrador."
            )
            self._mensaje_sync(mensaje, error=True)
            self._inicio_pendiente = False
            self._programar_sincronizacion()
            return False
        self._sincronizando = True
        if manual or iniciar:
            self._mensaje_sync("Actualizando configuración desde el panel...")
        self._hilo(self._worker_sincronizar_perfil, bool(manual), bool(iniciar))
        return True

    def _worker_sincronizar_perfil(self, manual: bool, iniciar: bool) -> None:
        """Pide `/v1/perfil` fuera del hilo de Tk y encola el resultado."""
        token = str(self.token or "")
        try:
            perfil = self.cliente.perfil(token) if self.cliente else None
        except Exception as error:
            if token and self.token == token:
                self._cola.put(
                    (
                        "sync_error",
                        {
                            "manual": bool(manual),
                            "iniciar": bool(iniciar),
                            "error": mensaje_amigable(error),
                        },
                    )
                )
            return
        if not token or self.token != token:
            return
        if not isinstance(perfil, dict) or not perfil:
            self._cola.put(
                (
                    "sync_error",
                    {
                        "manual": bool(manual),
                        "iniciar": bool(iniciar),
                        "error": (
                            "El servidor no devolvió la configuración de tu "
                            "campaña."
                        ),
                    },
                )
            )
            return
        try:
            store.sincronizar_perfil(perfil)
        except Exception as error:
            if self.token == token:
                self._cola.put(
                    (
                        "sync_error",
                        {
                            "manual": bool(manual),
                            "iniciar": bool(iniciar),
                            "error": (
                                "No se pudieron actualizar las cuentas locales. "
                                + mensaje_amigable(error)
                            ),
                        },
                    )
                )
            return
        if self.token != token:
            return
        self._cola.put(
            (
                "perfil_sincronizado",
                {
                    "perfil": perfil,
                    "manual": bool(manual),
                    "iniciar": bool(iniciar),
                },
            )
        )

    def _aplicar_perfil_actualizado(
        self, perfil: dict, iniciar: bool = False, manual: bool = False
    ) -> None:
        """Reemplaza el perfil local por el del panel y repinta si cambió."""
        campana = (perfil or {}).get("campana") or {}
        if not campana.get("permitir_ajustes"):
            self.ajustes = {}
        firma_anterior = self._sync_firma
        self.perfil = perfil
        self._sync_firma = _firma_perfil(perfil)
        self._sync_hora = time.strftime("%H:%M:%S")
        cambio = bool(firma_anterior) and self._sync_firma != firma_anterior
        if iniciar:
            self._inicio_pendiente = False
            self._poner_boton_iniciar_ocupado(False)
            if self.pantalla_actual == "campana":
                self._iniciar_campana_ahora()
            return
        if self.pantalla_actual == "campana":
            if cambio:
                self.mostrar_campana(
                    aviso="Configuración actualizada desde el panel."
                )
            else:
                self._mensaje_sync(
                    f"Sin cambios · {self._sync_hora}"
                    + (
                        " · Ajustes locales activos"
                        if self.ajustes and campana.get("permitir_ajustes")
                        else ""
                    )
                )
        self._programar_sincronizacion()

    def _abrir_ajustes(self) -> None:
        if self._ventana_ajustes is not None:
            try:
                self._ventana_ajustes.lift()
                return
            except tk.TclError:
                self._ventana_ajustes = None

        ventana = tk.Toplevel(self.root)
        self._ventana_ajustes = ventana
        ventana.title("Ajustes de la campaña")
        ventana.configure(bg=theme.FONDO)
        ventana.transient(self.root)
        ventana.grab_set()
        ventana.resizable(False, False)

        campana = runner.config_efectiva(self.perfil, self.ajustes)
        marco = tk.Frame(ventana, bg=theme.FONDO, padx=26, pady=22)
        marco.pack(fill="both", expand=True)
        tk.Label(
            marco,
            text="Ajustes de la campaña",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            marco,
            text="Solo cambia estos valores si tu administrador te lo indicó.",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(anchor="w", pady=(4, 12))

        theme.etiqueta_seccion(marco, "Ritmo", fondo=theme.FONDO).pack(
            anchor="w", pady=(4, 4)
        )

        variables = {}

        def campo(texto: str, clave: str, desde: int, hasta: int) -> None:
            fila = tk.Frame(marco, bg=theme.FONDO)
            fila.pack(fill="x", pady=4)
            tk.Label(
                fila,
                text=texto,
                bg=theme.FONDO,
                fg=theme.TEXTO,
                font=(self.familia, 10),
                width=32,
                anchor="w",
            ).pack(side="left")
            variable = tk.StringVar(value=str(campana.get(clave, desde)))
            variables[clave] = variable
            tk.Spinbox(
                fila,
                from_=desde,
                to=hasta,
                textvariable=variable,
                width=8,
                bg=theme.SUPERFICIE_ALT,
                fg=theme.TEXTO,
                buttonbackground=theme.SUPERFICIE_ALT,
                insertbackground=theme.ACENTO,
                relief="flat",
                font=(self.familia, 10),
                highlightthickness=2,
                highlightbackground=theme.BORDE,
                highlightcolor=theme.FOCO,
            ).pack(side="right")

        campo("Publicaciones por cuenta", "acciones_por_cuenta", 1, 49)
        campo("Pausa entre publicaciones (seg)", "pausa_seg", 1, 120)
        campo("Duración máxima (minutos)", "duracion_min", 1, 180)
        campo("Tope diario por cuenta", "limite_dia", 1, 49)
        campo("Navegadores simultáneos", "navegadores", 1, 3)

        theme.etiqueta_seccion(marco, "Imágenes", fondo=theme.FONDO).pack(
            anchor="w", pady=(12, 4)
        )
        variable_sin_imagenes = tk.BooleanVar(
            value=bool(campana.get("sin_imagenes", True))
        )
        fila_imagenes = tk.Frame(marco, bg=theme.FONDO)
        fila_imagenes.pack(fill="x", pady=4)
        tk.Checkbutton(
            fila_imagenes,
            text="No cargar imágenes de la página (ahorra datos)",
            variable=variable_sin_imagenes,
            bg=theme.FONDO,
            fg=theme.TEXTO,
            activebackground=theme.FONDO,
            activeforeground=theme.TEXTO,
            selectcolor=theme.SUPERFICIE_ALT,
            highlightthickness=1,
            highlightbackground=theme.SUPERFICIE,
            highlightcolor=theme.FOCO,
            font=(self.familia, 9),
            anchor="w",
        ).pack(side="left")

        imagenes = list(self.imagenes_extra)
        lbl_imagenes = tk.Label(
            marco,
            text=self._texto_imagenes(imagenes),
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        )
        lbl_imagenes.pack(anchor="w", pady=(10, 4))

        def agregar_imagenes() -> None:
            rutas = filedialog.askopenfilenames(
                parent=ventana,
                title="Agregar imágenes",
                filetypes=[
                    ("Imágenes", "*.png *.jpg *.jpeg *.gif *.webp"),
                    ("Todos los archivos", "*.*"),
                ],
            )
            for ruta in rutas or []:
                if ruta not in imagenes:
                    imagenes.append(ruta)
            lbl_imagenes.configure(text=self._texto_imagenes(imagenes))

        theme.boton_secundario(
            marco,
            "Agregar imágenes",
            agregar_imagenes,
            familia=self.familia,
            tamano=10,
            padx=14,
            pady=8,
        ).pack(anchor="w")

        def guardar() -> None:
            valores = {}
            for clave, variable in variables.items():
                try:
                    valores[clave] = int(float(variable.get().strip()))
                except (TypeError, ValueError):
                    messagebox.showerror(
                        "MWX APP",
                        "Revisa los números: deben ser valores válidos.",
                        parent=ventana,
                    )
                    return
            self.ajustes = valores
            self.ajustes["sin_imagenes"] = bool(variable_sin_imagenes.get())
            self.imagenes_extra = list(imagenes)
            self._cerrar_ajustes()
            self._actualizar_resumen_campana()

        botones = tk.Frame(marco, bg=theme.FONDO)
        botones.pack(fill="x", pady=(18, 0))

        def usar_config_panel() -> None:
            self.ajustes = {}
            self.imagenes_extra = []
            self._cerrar_ajustes()
            self.mostrar_campana(
                aviso="Se aplicó la configuración del panel."
            )

        theme.boton_secundario(
            botones,
            "Usar configuración del panel",
            usar_config_panel,
            familia=self.familia,
            tamano=10,
            padx=12,
            pady=8,
        ).pack(side="left")
        theme.boton_primario(
            botones,
            "Guardar",
            guardar,
            familia=self.familia,
            tamano=10,
            padx=18,
            pady=10,
        ).pack(side="right")
        theme.boton_secundario(
            botones,
            "Cancelar",
            self._cerrar_ajustes,
            familia=self.familia,
            tamano=10,
            padx=16,
            pady=10,
        ).pack(side="right", padx=(0, 8))
        ventana.protocol("WM_DELETE_WINDOW", self._cerrar_ajustes)
        ventana.bind("<Escape>", lambda _e: self._cerrar_ajustes())

    def _texto_imagenes(self, imagenes: list) -> str:
        if not imagenes:
            return "Sin imágenes adicionales."
        return f"{len(imagenes)} imagen(es) adicionales."

    def _cerrar_ajustes(self) -> None:
        ventana = self._ventana_ajustes
        self._ventana_ajustes = None
        if ventana is not None:
            try:
                ventana.grab_release()
            except tk.TclError:
                pass
            try:
                ventana.destroy()
            except tk.TclError:
                pass

    def _iniciar_campana(self) -> None:
        if self._campana_activa or not self.perfil:
            return
        if self._inicio_pendiente or self._sincronizando:
            messagebox.showinfo(
                "MWX APP",
                "Espera un momento: se está actualizando la configuración.",
            )
            return
        if not getattr(self, "_puede_iniciar", True):
            messagebox.showinfo(
                "MWX APP",
                "La campaña todavía no está lista. Contacta a tu administrador.",
            )
            return
        self._inicio_pendiente = True
        self._poner_boton_iniciar_ocupado(True)
        if not self._sincronizar_perfil(manual=True, iniciar=True):
            self._inicio_pendiente = False
            self._poner_boton_iniciar_ocupado(False)
            messagebox.showinfo(
                "MWX APP",
                "No se pudo actualizar la configuración. Revisa tu conexión "
                "e inténtalo de nuevo.",
            )

    def _poner_boton_iniciar_ocupado(
        self, ocupado: bool, texto: str = ""
    ) -> None:
        boton = getattr(self, "_boton_iniciar", None)
        if boton is None:
            return
        try:
            if not boton.winfo_exists():
                return
            if ocupado:
                boton.configure(state="disabled", text=texto or "Comprobando…")
            else:
                boton.configure(text="Iniciar campaña")
                theme.alternar_boton(
                    boton, bool(getattr(self, "_puede_iniciar", False))
                )
        except tk.TclError:
            pass

    def _iniciar_campana_ahora(self) -> None:
        if self._campana_activa or not self.perfil:
            self._inicio_pendiente = False
            return
        campana = runner.config_efectiva(self.perfil, self.ajustes)
        cuentas = self.perfil.get("cuentas") or []
        diagnostico = _diagnostico_cuentas(self.perfil, campana)
        puede = (
            bool(cuentas)
            and bool(
                campana["hashtags"]
                or campana["contexto"]
                or campana["narrativa"]
                or campana["urls"]
            )
            and int(diagnostico.get("usadas") or 0) > 0
        )
        if not puede:
            self._inicio_pendiente = False
            messagebox.showinfo(
                "MWX APP",
                "La campaña todavía no está lista. Contacta a tu administrador.",
            )
            return
        if not self._verificar_actualizacion_obligatoria():
            self._inicio_pendiente = False
            return

        self._inicio_pendiente = False
        self.cancelar = threading.Event()
        self._eventos = []
        self._resumen = None
        self._inicio_ts = time.monotonic()
        self._campana_activa = True
        self.mostrar_en_curso()
        self._hilo(self._worker_campana)

    def mostrar_en_curso(self) -> None:
        self._limpiar()
        self.pantalla_actual = "en_curso"

        centro = tk.Frame(self.contenedor, bg=theme.FONDO)
        centro.pack(fill="both", expand=True, padx=24, pady=(18, 16))

        cabecera = tk.Frame(centro, bg=theme.FONDO)
        cabecera.pack(fill="x")
        tk.Label(
            cabecera,
            text="MWX APP",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 15, "bold"),
        ).pack(side="left")
        tk.Label(
            cabecera,
            text="Campaña en curso",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 22, "bold"),
        ).pack(side="left", padx=(14, 0))
        theme.chip_estado(
            cabecera, "En ejecución", tipo="info", familia=self.familia
        ).pack(side="right")
        tk.Label(
            centro,
            text="No cierres esta ventana. Puedes seguir el avance aquí.",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
        ).pack(anchor="w", pady=(4, 0))

        # Barra inferior con "Detener" siempre visible.
        pie = tk.Frame(centro, bg=theme.FONDO)
        pie.pack(side="bottom", fill="x", pady=(12, 0))
        tk.Label(
            pie,
            text="La campaña se puede detener en cualquier momento sin perder lo publicado.",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
        ).pack(side="left")
        self._boton_detener = theme.boton_peligro(
            pie,
            "Detener",
            self._detener_campana,
            familia=self.familia,
            tamano=11,
            padx=24,
            pady=10,
        )
        self._boton_detener.pack(side="right")
        self._tooltips.append(
            theme.tooltip(
                self._boton_detener,
                "Pide confirmación y detiene la campaña conservando lo publicado.",
            )
        )

        # Tarjeta de progreso grande.
        tarjeta_progreso = theme.tarjeta(centro, padx=18, pady=16)
        tarjeta_progreso.pack(fill="x", pady=(12, 0))

        fila_superior = tk.Frame(tarjeta_progreso, bg=theme.SUPERFICIE)
        fila_superior.pack(fill="x")
        self._lbl_progreso = tk.Label(
            fila_superior,
            text="Preparando la campaña…",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 12, "bold"),
            anchor="w",
        )
        self._lbl_progreso.pack(side="left")
        bloque_tiempo = tk.Frame(fila_superior, bg=theme.SUPERFICIE)
        bloque_tiempo.pack(side="right")
        tk.Label(
            bloque_tiempo,
            text="Tiempo",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left", padx=(0, 6))
        self._lbl_tiempo = tk.Label(
            bloque_tiempo,
            text="00:00",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 13, "bold"),
        )
        self._lbl_tiempo.pack(side="left")

        fila_contador = tk.Frame(tarjeta_progreso, bg=theme.SUPERFICIE)
        fila_contador.pack(fill="x", pady=(8, 0))
        self._lbl_contador = tk.Label(
            fila_contador,
            text="—",
            bg=theme.SUPERFICIE,
            fg=theme.ACENTO,
            font=(self.familia, 30, "bold"),
        )
        self._lbl_contador.pack(side="left")
        bloque_contador = tk.Frame(fila_contador, bg=theme.SUPERFICIE)
        bloque_contador.pack(side="left", padx=(10, 0), anchor="s", pady=(0, 6))
        tk.Label(
            bloque_contador,
            text="publicaciones",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 10),
        ).pack(anchor="w")
        self._lbl_contador_nota = tk.Label(
            bloque_contador,
            text="El total aparece cuando el motor lo reporta.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        )
        self._lbl_contador_nota.pack(anchor="w")

        # Progreso indeterminado hasta que exista un total real.
        self._barra_total = 0
        self._barra_modo = "indeterminate"
        self._barra = ttk.Progressbar(
            tarjeta_progreso, orient="horizontal", mode="indeterminate"
        )
        self._barra.pack(fill="x", pady=(10, 0))
        try:
            self._barra.start(15)
        except tk.TclError:
            pass

        self._lbl_estado_corrida = tk.Label(
            tarjeta_progreso,
            text="La campaña se está ejecutando.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._lbl_estado_corrida.pack(fill="x", pady=(8, 0))

        # Feed compacto de los 5 movimientos más recientes.
        tarjeta = theme.tarjeta(centro, padx=18, pady=14)
        tarjeta.pack(fill="both", expand=True, pady=(12, 0))
        fila_titulo = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        fila_titulo.pack(fill="x", pady=(0, 6))
        theme.etiqueta_seccion(
            fila_titulo,
            "Últimos movimientos",
            familia=self.familia,
            tamano=11,
        ).pack(side="left")
        tk.Label(
            fila_titulo,
            text="5 más recientes",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="right")

        rejilla = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        rejilla.pack(fill="both", expand=True)
        rejilla.columnconfigure(0, minsize=24)
        rejilla.columnconfigure(1, minsize=130)
        rejilla.columnconfigure(2, weight=1)
        rejilla.columnconfigure(3, minsize=74)
        self._filas_eventos = []
        self._lbl_eventos = []
        for indice in range(5):
            lbl_simbolo = tk.Label(
                rejilla,
                text="",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 11, "bold"),
                anchor="w",
            )
            lbl_usuario = tk.Label(
                rejilla,
                text="",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO,
                font=(self.familia, 10, "bold"),
                anchor="w",
            )
            lbl_detalle = tk.Label(
                rejilla,
                text="",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 10),
                anchor="w",
                justify="left",
            )
            lbl_resultado = tk.Label(
                rejilla,
                text="",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9, "bold"),
                anchor="e",
            )
            lbl_simbolo.grid(row=indice, column=0, sticky="w", pady=3)
            lbl_usuario.grid(row=indice, column=1, sticky="w", pady=3)
            lbl_detalle.grid(row=indice, column=2, sticky="ew", pady=3, padx=(0, 8))
            lbl_resultado.grid(row=indice, column=3, sticky="e", pady=3)
            self._filas_eventos.append(
                {
                    "simbolo": lbl_simbolo,
                    "usuario": lbl_usuario,
                    "detalle": lbl_detalle,
                    "resultado": lbl_resultado,
                }
            )
            self._lbl_eventos.append(lbl_detalle)
        self._actualizar_eventos()
        self._tick_tiempo()

    def _tick_tiempo(self) -> None:
        if not self._campana_activa:
            return
        etiqueta = getattr(self, "_lbl_tiempo", None)
        if etiqueta is not None:
            try:
                etiqueta.configure(
                    text=f"{_formato_tiempo(time.monotonic() - self._inicio_ts)}"
                )
            except tk.TclError:
                return
        try:
            self._after_tiempo = self.root.after(1000, self._tick_tiempo)
        except tk.TclError:
            self._after_tiempo = None

    def _aplicar_evento(self, evento: dict) -> None:
        if not isinstance(evento, dict):
            return
        self._eventos.append(dict(evento))
        if len(self._eventos) > 20:
            self._eventos = self._eventos[-20:]

        try:
            hechas = int(evento.get("hechas") or 0)
            total = int(evento.get("total") or 0)
        except (TypeError, ValueError):
            hechas, total = 0, 0

        try:
            if total > 0:
                if self._barra_modo != "determinate":
                    self._barra.stop()
                    self._barra.configure(mode="determinate")
                    self._barra_modo = "determinate"
                self._barra.configure(maximum=total, value=min(hechas, total))
                self._barra_total = total
                self._lbl_progreso.configure(
                    text=f"Publicando: {hechas} de {total}"
                )
                if self._lbl_contador is not None:
                    self._lbl_contador.configure(text=f"{hechas} / {total}")
                nota = getattr(self, "_lbl_contador_nota", None)
                if nota is not None:
                    nota.configure(text="publicaciones completadas")
            elif self._barra_modo == "determinate":
                self._barra.configure(value=hechas)
                if self._lbl_contador is not None and hechas:
                    self._lbl_contador.configure(text=str(hechas))
            else:
                if self._lbl_contador is not None and hechas:
                    self._lbl_contador.configure(text=str(hechas))
                if hechas:
                    self._lbl_progreso.configure(
                        text=f"Publicando… {hechas} realizada(s)"
                    )
        except tk.TclError:
            pass

        self._actualizar_eventos()

    def _actualizar_eventos(self) -> None:
        recientes = list(reversed(self._eventos[-5:]))
        filas = getattr(self, "_filas_eventos", []) or []
        for indice, fila in enumerate(filas):
            if indice >= len(recientes):
                for clave in ("simbolo", "usuario", "detalle", "resultado"):
                    try:
                        if indice == 0 and not recientes and clave == "simbolo":
                            fila[clave].configure(text="•", fg=theme.TEXTO_SEC)
                        elif indice == 0 and not recientes and clave == "detalle":
                            fila[clave].configure(
                                text="Esperando el primer movimiento…",
                                fg=theme.TEXTO_SEC,
                            )
                        else:
                            fila[clave].configure(text="", fg=theme.TEXTO_SEC)
                    except tk.TclError:
                        pass
                continue
            evento = recientes[indice]
            _tipo, simbolo, etiqueta_resultado, color = _clasificar_evento(evento)
            tipo_evento = str(evento.get("tipo") or "").lower()
            usuario = str(evento.get("usuario") or "Cuenta")
            if tipo_evento == "espera_captcha":
                try:
                    segundos = int(evento.get("segundos") or 0)
                except (TypeError, ValueError):
                    segundos = 0
                detalle = (
                    f"Esperando resolución del captcha ({segundos} s)"
                    if segundos
                    else "Esperando resolución del captcha"
                )
            elif tipo_evento == "verificacion_requerida":
                detalle = "X pidió verificación humana"
            else:
                detalle = _detalle_amigable(evento)
            try:
                fila["simbolo"].configure(text=simbolo, fg=color)
                fila["usuario"].configure(
                    text=f"@{usuario}" if usuario else "", fg=theme.TEXTO
                )
                fila["detalle"].configure(
                    text=_corto(detalle, 64), fg=theme.TEXTO_SEC
                )
                fila["resultado"].configure(
                    text=etiqueta_resultado, fg=color
                )
            except tk.TclError:
                pass

    def _detener_campana(self) -> None:
        if not self._campana_activa or self.cancelar is None:
            return
        confirmar = messagebox.askyesno(
            "Detener campaña",
            "¿Quieres detener la campaña?\n\n"
            "Se conservarán las publicaciones que ya se hicieron.",
            parent=self.root,
        )
        if not confirmar:
            return
        self.cancelar.set()
        try:
            self._boton_detener.configure(state="disabled", text="Deteniendo…")
            self._lbl_estado_corrida.configure(
                text="Deteniendo la campaña. Espera unos segundos."
            )
        except tk.TclError:
            pass

    def _worker_campana(self) -> None:
        try:
            resumen = runner.ejecutar_campana(
                self.perfil,
                self.token,
                self.api_url,
                ajustes=dict(self.ajustes),
                imagenes_extra=list(self.imagenes_extra),
                cancelar=self.cancelar,
                callback=self._callback_campana,
                cliente=self.cliente,
            )
        except Exception as error:
            self._registrar_error(error)
            resumen = {
                "ok": False,
                "error": mensaje_amigable(error),
                "exitosas": 0,
                "fallidas": 0,
                "omitidas": 0,
                "planificadas": 0,
                "hechas": 0,
                "cancelada": False,
                "eventos": [],
            }
        self._cola.put(("campana_fin", resumen))

    def _callback_campana(self, evento: dict) -> None:
        try:
            self._cola.put(("campana_evento", dict(evento or {})))
        except Exception:
            pass

    def mostrar_fin(self, resumen: dict) -> None:
        self._limpiar()
        self.pantalla_actual = "fin"
        self._resumen = resumen
        self._links = []

        exitosas = int(resumen.get("exitosas") or 0)
        fallidas = int(resumen.get("fallidas") or 0)
        omitidas = int(
            resumen.get("omitidas")
            or max(
                0,
                int(resumen.get("planificadas") or 0)
                - int(resumen.get("hechas") or 0),
            )
        )
        cancelada = bool(resumen.get("cancelada"))
        error = (
            resumen.get("ok") is False
            and int(resumen.get("hechas") or 0) == 0
        )

        if error:
            titulo = "No se pudo completar la campaña"
            subtitulo = _mensaje_error_campana(resumen)
            chip_tipo, chip_texto = "error", "Campaña con error"
        elif cancelada:
            titulo = "Campaña detenida"
            subtitulo = "Se conservaron las publicaciones que ya se hicieron."
            chip_tipo, chip_texto = "aviso", "Detenida por el usuario"
        else:
            titulo = "Campaña terminada"
            subtitulo = "Todo salió bien. Aquí está el resumen."
            chip_tipo, chip_texto = "exito", "Completada"

        centro = tk.Frame(self.contenedor, bg=theme.FONDO)
        centro.pack(fill="both", expand=True, padx=24, pady=(18, 16))

        cabecera = tk.Frame(centro, bg=theme.FONDO)
        cabecera.pack(fill="x")
        tk.Label(
            cabecera,
            text="MWX APP",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 15, "bold"),
        ).pack(side="left")
        theme.chip_estado(
            cabecera, chip_texto, tipo=chip_tipo, familia=self.familia
        ).pack(side="right")

        tk.Label(
            centro,
            text=titulo,
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 24, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(6, 0))
        tk.Label(
            centro,
            text=subtitulo,
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
            wraplength=800,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(4, 10))

        # Acciones fijas abajo (siempre visibles).
        botones = tk.Frame(centro, bg=theme.FONDO)
        botones.pack(side="bottom", fill="x", pady=(10, 0))
        theme.boton_primario(
            botones,
            "Volver a iniciar",
            self.mostrar_campana,
            familia=self.familia,
            tamano=10,
            padx=18,
            pady=10,
        ).pack(side="left")
        theme.boton_secundario(
            botones,
            "Cerrar sesión",
            self._cerrar_sesion,
            familia=self.familia,
            tamano=10,
            padx=14,
            pady=10,
        ).pack(side="right")
        self._lbl_copiado = tk.Label(
            botones,
            text="",
            bg=theme.FONDO,
            fg=theme.EXITO,
            font=(self.familia, 9),
            anchor="w",
        )
        self._lbl_copiado.pack(side="left", padx=(12, 0))

        # Métricas principales.
        metricas = tk.Frame(centro, bg=theme.FONDO)
        metricas.pack(fill="x", pady=(0, 10))
        self._tarjeta_metrica(metricas, "Exitosas", exitosas, theme.EXITO)
        self._tarjeta_metrica(metricas, "Fallidas", fallidas, theme.PELIGRO)
        self._tarjeta_metrica(metricas, "Omitidas", omitidas, theme.SECUNDARIO)

        # Incidencias y avisos.
        solicitados_nav = resumen.get("navegadores_solicitados")
        usados_nav = resumen.get("navegadores_usados")
        if solicitados_nav is not None and usados_nav is not None:
            try:
                texto_nav = (
                    f"Navegadores: {int(solicitados_nav)} configurado(s) · "
                    f"{int(usados_nav)} usado(s)"
                )
            except (TypeError, ValueError):
                texto_nav = ""
            if texto_nav:
                tk.Label(
                    centro,
                    text=texto_nav,
                    bg=theme.FONDO,
                    fg=theme.TEXTO_SEC,
                    font=(self.familia, 10),
                    anchor="w",
                ).pack(fill="x", pady=(0, 6))

        aviso_navegadores = str(resumen.get("navegadores_aviso") or "").strip()
        if aviso_navegadores:
            tk.Label(
                centro,
                text=f"⚠️ {aviso_navegadores}",
                bg=theme.FONDO_AVISO,
                fg=theme.AVISO,
                font=(self.familia, 10, "bold"),
                wraplength=780,
                justify="left",
                anchor="w",
                padx=14,
                pady=10,
                highlightthickness=1,
                highlightbackground="#4A3D1A",
            ).pack(fill="x", pady=(0, 8))

        omisiones = []
        for clave, etiqueta in (
            ("omitidas_sin_sesion", "sin sesión"),
            ("omitidas_pausadas", "pausadas"),
            ("omitidas_verificacion", "en verificación"),
            ("omitidas_tier", "por tier/material"),
        ):
            try:
                cantidad = int(resumen.get(clave) or 0)
            except (TypeError, ValueError):
                cantidad = 0
            if cantidad:
                omisiones.append(f"{cantidad} {etiqueta}")
        texto_omitidas = ""
        if omisiones:
            texto_omitidas = "Omitidas: " + " · ".join(omisiones)
            tk.Label(
                centro,
                text=texto_omitidas,
                bg=theme.FONDO,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 9),
                wraplength=780,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(0, 8))

        enlaces = []
        for evento in resumen.get("eventos") or []:
            if not isinstance(evento, dict) or not evento.get("ok"):
                continue
            url = str(evento.get("url") or "").strip()
            if not url:
                continue
            enlaces.append(
                {
                    "usuario": str(evento.get("usuario") or ""),
                    "tipo": _etiqueta_rol(evento.get("rol")),
                    "link": url,
                }
            )
        self._links = [fila["link"] for fila in enlaces]

        tarjeta = theme.tarjeta(centro, padx=16, pady=12)
        tarjeta.pack(fill="both", expand=True, pady=(0, 0))
        fila_titulo = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        fila_titulo.pack(fill="x", pady=(0, 8))
        theme.etiqueta_seccion(
            fila_titulo,
            "Publicaciones con enlace",
            familia=self.familia,
            tamano=11,
        ).pack(side="left")
        self._boton_copiar = theme.boton_secundario(
            fila_titulo,
            "Copiar enlaces",
            self._copiar_enlaces,
            familia=self.familia,
            tamano=9,
            padx=12,
            pady=6,
        )
        self._boton_copiar.pack(side="right")
        tk.Label(
            fila_titulo,
            text=f"{len(enlaces)}",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="right", padx=(0, 10))
        if not self._links:
            theme.alternar_boton(
                self._boton_copiar,
                False,
                color=theme.SUPERFICIE_ALT,
                color_hover=theme.BORDE,
                color_texto=theme.TEXTO,
            )
        else:
            self._tooltips.append(
                theme.tooltip(
                    self._boton_copiar,
                    "Copia todos los enlaces, uno por línea.",
                )
            )

        if enlaces:
            contenedor_tabla = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
            contenedor_tabla.pack(fill="both", expand=True)
            tabla = ttk.Treeview(
                contenedor_tabla,
                columns=("usuario", "tipo", "link"),
                show="headings",
                height=5,
                selectmode="browse",
            )
            tabla.heading("usuario", text="Cuenta", anchor="w")
            tabla.heading("tipo", text="Tipo", anchor="w")
            tabla.heading("link", text="Enlace", anchor="w")
            tabla.column("usuario", width=140, minwidth=90, anchor="w", stretch=False)
            tabla.column("tipo", width=110, minwidth=80, anchor="w", stretch=False)
            tabla.column("link", width=430, minwidth=200, anchor="w", stretch=True)
            desplazamiento = ttk.Scrollbar(
                contenedor_tabla, orient="vertical", command=tabla.yview
            )
            tabla.configure(yscrollcommand=desplazamiento.set)
            tabla.pack(side="left", fill="both", expand=True)
            desplazamiento.pack(side="right", fill="y")
            theme.estilizar_tabla(tabla)
            for indice, fila in enumerate(enlaces):
                tabla.insert(
                    "",
                    "end",
                    values=(fila["usuario"], fila["tipo"], fila["link"]),
                    tags=("par" if indice % 2 else "impar",),
                )

            def _copiar_seleccion(_evento=None) -> None:
                seleccion = tabla.selection()
                if not seleccion:
                    return
                valores = tabla.item(seleccion[0], "values") or ()
                if len(valores) >= 3:
                    self._copiar_texto(str(valores[2]), "Enlace copiado.")

            tabla.bind("<Double-1>", _copiar_seleccion)
        else:
            tk.Label(
                tarjeta,
                text="No se capturaron enlaces en esta campaña.",
                bg=theme.SUPERFICIE,
                fg=theme.TEXTO_SEC,
                font=(self.familia, 10),
                anchor="w",
            ).pack(anchor="w", pady=(6, 0))

        if error:
            messagebox.showerror(
                "MWX APP",
                f"{subtitulo}\n\nSugerencia: revisa tu conexión a internet "
                "y vuelve a intentarlo. Si el problema continúa, contacta a tu administrador.",
                parent=self.root,
            )

    def _tarjeta_metrica(
        self, padre: tk.Misc, titulo: str, valor: int, color: str
    ) -> None:
        marco = theme.tarjeta(padre, padx=18, pady=10)
        marco.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(
            marco,
            text=str(int(valor)),
            bg=theme.SUPERFICIE,
            fg=color,
            font=(self.familia, 24, "bold"),
        ).pack(anchor="w")
        tk.Label(
            marco,
            text=titulo,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 10),
        ).pack(anchor="w")

    def _limpiar_banner(self) -> None:
        self._after_banner = None
        etiqueta = getattr(self, "_lbl_copiado", None)
        if etiqueta is None:
            return
        try:
            etiqueta.configure(text="")
        except tk.TclError:
            pass

    def _copiar_texto(self, texto: str, mensaje: str = "Copiado.") -> bool:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(texto)
            self.root.update_idletasks()
        except tk.TclError:
            messagebox.showerror(
                "MWX APP",
                "No se pudieron copiar los enlaces. Inténtalo de nuevo.",
                parent=self.root,
            )
            return False
        etiqueta = getattr(self, "_lbl_copiado", None)
        if etiqueta is not None:
            try:
                etiqueta.configure(text=mensaje)
            except tk.TclError:
                pass
            if self._after_banner is not None:
                try:
                    self.root.after_cancel(self._after_banner)
                except tk.TclError:
                    pass
            try:
                self._after_banner = self.root.after(3500, self._limpiar_banner)
            except tk.TclError:
                self._after_banner = None
        return True

    def _copiar_enlaces(self) -> None:
        if not self._links:
            messagebox.showinfo(
                "MWX APP",
                "No se capturaron enlaces en esta campaña.",
                parent=self.root,
            )
            return
        self._copiar_texto("\n".join(self._links), "Enlaces copiados.")

    def _cerrar_sesion(self) -> None:
        if self._campana_activa:
            messagebox.showinfo(
                "MWX APP", "Primero detén la campaña en curso.", parent=self.root
            )
            return
        self.token = ""
        self.perfil = {}
        self.usuario = ""
        self.nombre = ""
        self.ajustes = {}
        self.imagenes_extra = []
        self.cancelar = None
        self._sincronizando = False
        self._inicio_pendiente = False
        self._sync_firma = ""
        self._sync_hora = ""
        config.borrar_sesion()
        runner.limpiar_token()
        self.mostrar_login()

    def _al_cerrar(self) -> None:
        if self._campana_activa:
            confirmar = messagebox.askyesno(
                "Cerrar MWX APP",
                "Hay una campaña en curso. ¿Quieres cerrar de todos modos?",
                parent=self.root,
            )
            if not confirmar:
                return
            if self.cancelar is not None:
                self.cancelar.set()
        self.detener()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def detener(self) -> None:
        """Detiene los temporizadores internos (util en tests y al cerrar)."""
        self._cerrando = True
        for identificador in (
            self._after_cola,
            self._after_tiempo,
            self._after_sync,
            self._after_refresh,
            self._after_version,
            self._after_banner,
            self._after_actualizacion,
        ):
            if identificador is None:
                continue
            try:
                self.root.after_cancel(identificador)
            except tk.TclError:
                pass
        self._after_cola = None
        self._after_tiempo = None
        self._after_sync = None
        self._after_refresh = None
        self._after_version = None
        self._after_banner = None
        self._after_actualizacion = None
        self._detener_spinner_login()
        for ayuda in list(getattr(self, "_tooltips", []) or []):
            try:
                ayuda._cancelar()
                ayuda.ocultar()
            except Exception:
                pass
        self._tooltips = []

    def _registrar_error(self, error: Any = None) -> None:
        try:
            if error is not None and getattr(error, "__traceback__", None) is not None:
                texto = "".join(
                    traceback.format_exception(
                        type(error), error, error.__traceback__
                    )
                )
            else:
                texto = traceback.format_exc()
            if self.token:
                texto = texto.replace(self.token, "***")
            ruta = config.ruta_datos("logs/mwx_app.log")
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with ruta.open("a", encoding="utf-8") as archivo:
                archivo.write(
                    f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {texto}\n"
                )
        except Exception:
            pass

    def _reportar_error_tk(self, tipo, valor, rastro) -> None:
        self._registrar_error(valor)
        try:
            messagebox.showerror(
                "MWX APP",
                "Ocurrió un problema inesperado.\n\n"
                "Inténtalo de nuevo. Si sigue pasando, contacta a tu administrador.",
                parent=self.root,
            )
        except tk.TclError:
            pass


def ejecutar_app() -> None:
    """Arranca la ventana principal (bloqueante)."""
    root = tk.Tk()
    app = MWXApp(root)
    if getattr(app, "_terminado", False):
        return
    try:
        root.mainloop()
    finally:
        try:
            app.detener()
        except Exception:
            pass
