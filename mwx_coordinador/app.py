# -*- coding: utf-8 -*-
"""Interfaz Tkinter de MWX COORDINADOR.

Replica SOLO las funciones de coordinador del panel web:
  1. Usuarios (crear, activar/desactivar, contrasena, revocar, coordinador, eliminar)
  2. Asignar cuentas (filtros, guardar, asignar por seccion)
  3. Campana (configuracion + imagenes)
  4. Actividad / Seguridad (eventos, revocar todas las sesiones)
  5. Ejecutable / Actualizaciones (descargar y publicar releases)
"""
from __future__ import annotations

import base64
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.parse import unquote

from mwx_app import theme
from mwx_app.api_client import (
    CuentaDesactivadaError,
    CredencialesError,
    DemasiadosIntentosError,
    MWXAPIError,
    SesionExpiradaError,
    SinConexionError,
)
from mwx_coordinador import __version__, config
from mwx_coordinador.api_client import (
    CoordinadorClient,
    CoordinadorError,
    mensaje_error,
)

APP_NOMBRE = "MWX COORDINADOR"
EXT_IMAGENES = (".png", ".jpg", ".jpeg", ".webp")
MAX_BYTES_IMAGEN = 20 * 1024 * 1024
MAX_BYTES_ZIP = 150 * 1024 * 1024

SECCIONES = {
    "CI": "Ciudadanía",
    "IP": "Institución Privada",
    "LIB": "Libertad",
    "JUS": "Justicia",
}
SECCIONES_ETIQUETA = {
    "Todas": "",
    "CI — Ciudadanía": "CI",
    "IP — Institución Privada": "IP",
    "LIB — Libertad": "LIB",
    "JUS — Justicia": "JUS",
}
TIER_OPCIONES = {
    "Todos": "",
    "Tier 1": "tier1",
    "Tier 2": "tier2",
    "Tier 3": "tier3",
    "Sin tier": "sin",
}
TIER_CORTO = {"tier1": "Tier 1", "tier2": "Tier 2", "tier3": "Tier 3", "": "Sin tier"}
APLICACIONES = {
    "MWX APP": "mwx_app",
    "MWX BRANDING": "branding",
    "MWX COORDINADOR": "coordinador",
}
PLATAFORMAS = {
    "Windows (.exe)": "windows",
    "macOS Apple Silicon (arm64)": "mac-arm64",
    "macOS Intel (x86_64)": "mac-intel",
}
VERSIONES_DEFECTO = {"mwx_app": "1.1.10", "branding": "1.0.11", "coordinador": __version__}


# ---------------------------------------------------------------------------
# Helpers de UI
# ---------------------------------------------------------------------------
def _texto_widget(widget: tk.Text) -> str:
    try:
        return widget.get("1.0", "end-1c").strip()
    except tk.TclError:
        return ""


def _set_texto(widget: tk.Text, valor: str) -> None:
    try:
        widget.delete("1.0", "end")
        widget.insert("1.0", str(valor or ""))
    except tk.TclError:
        pass


def _entrada_texto(padre, alto: int = 3) -> tk.Text:
    return tk.Text(
        padre,
        height=alto,
        bg=theme.SUPERFICIE_ALT,
        fg=theme.TEXTO,
        insertbackground=theme.ACENTO,
        relief="flat",
        highlightthickness=2,
        highlightbackground=theme.BORDE,
        highlightcolor=theme.FOCO,
        wrap="word",
        font=(theme.FAMILIA_PREFERIDA, 10),
        padx=8,
        pady=6,
    )


def _check(padre, texto: str, variable: tk.Variable, fondo: str = theme.SUPERFICIE,
           comando=None) -> tk.Checkbutton:
    return tk.Checkbutton(
        padre,
        text=texto,
        variable=variable,
        command=comando,
        bg=fondo,
        activebackground=fondo,
        selectcolor=theme.SUPERFICIE_ALT,
        fg=theme.TEXTO_SEC,
        activeforeground=theme.TEXTO,
        highlightthickness=1,
        highlightbackground=fondo,
        highlightcolor=theme.FOCO,
        bd=0,
        anchor="w",
        takefocus=True,
        font=(theme.FAMILIA_PREFERIDA, 9),
        cursor="hand2",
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


def _spin(padre, variable: tk.Variable, desde: int, hasta: int, ancho: int = 8) -> tk.Spinbox:
    return tk.Spinbox(
        padre,
        from_=desde,
        to=hasta,
        textvariable=variable,
        width=ancho,
        bg=theme.SUPERFICIE_ALT,
        fg=theme.TEXTO,
        insertbackground=theme.ACENTO,
        buttonbackground=theme.SUPERFICIE_ALT,
        relief="flat",
        highlightthickness=2,
        highlightbackground=theme.BORDE,
        highlightcolor=theme.FOCO,
        font=(theme.FAMILIA_PREFERIDA, 10),
        justify="center",
    )


def _panel_desplazable(padre, fondo: str = theme.SUPERFICIE):
    """Crea un panel con Canvas + scrollbar vertical (sin bind_all global).

    Devuelve ``(contenedor, lienzo, interior)``. El ``interior`` es el frame
    donde se deben empaquetar los controles; la rueda del raton se enlaza
    SOLO a los widgets de este panel.
    """
    contenedor = tk.Frame(padre, bg=fondo)
    lienzo = tk.Canvas(
        contenedor,
        bg=fondo,
        highlightthickness=0,
        bd=0,
        relief="flat",
    )
    barra = ttk.Scrollbar(contenedor, orient="vertical", command=lienzo.yview)
    lienzo.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y")
    lienzo.pack(side="left", fill="both", expand=True)
    interior = tk.Frame(lienzo, bg=fondo)
    ventana = lienzo.create_window((0, 0), window=interior, anchor="nw")

    def _actualizar_region(_evento=None):
        try:
            lienzo.configure(scrollregion=lienzo.bbox("all"))
        except tk.TclError:
            pass

    def _ajustar_ancho(evento):
        try:
            lienzo.itemconfigure(ventana, width=max(1, int(evento.width)))
        except tk.TclError:
            pass

    interior.bind("<Configure>", _actualizar_region, add="+")
    lienzo.bind("<Configure>", _ajustar_ancho, add="+")
    return contenedor, lienzo, interior


def _vincular_rueda_panel(interior, lienzo) -> None:
    """Rueda del raton limitada a los widgets del panel desplazable."""

    def _rueda(evento):
        try:
            delta = int(getattr(evento, "delta", 0) or 0)
        except (TypeError, ValueError):
            delta = 0
        if sys.platform == "darwin":
            pasos = -max(1, abs(delta)) if delta else 0
            if delta < 0:
                pasos = max(1, abs(delta))
        else:
            if delta == 0:
                pasos = 0
            else:
                pasos = -int(delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
        if pasos:
            try:
                primero, ultimo = lienzo.yview()
                if not (primero <= 0.0 and ultimo >= 1.0):
                    lienzo.yview_scroll(pasos, "units")
            except tk.TclError:
                pass
        return "break"

    def _enlazar(widget):
        if isinstance(widget, (tk.Listbox, tk.Text)):
            return
        try:
            widget.bind("<MouseWheel>", _rueda, add="+")
        except tk.TclError:
            pass
        for hijo in widget.winfo_children():
            _enlazar(hijo)

    try:
        lienzo.bind("<MouseWheel>", _rueda, add="+")
    except tk.TclError:
        pass
    _enlazar(interior)


def _vincular_hover(tree: ttk.Treeview) -> None:
    """Hover solo en la fila actual (conserva la zebra base)."""
    estado = {"iid": ""}

    def _aplicar(iid: str, hover: bool) -> None:
        if not iid:
            return
        try:
            if not tree.exists(iid):
                return
            if hover:
                tree.item(iid, tags=("hover",))
            else:
                filas = tree.get_children()
                try:
                    indice = filas.index(iid)
                except ValueError:
                    indice = 0
                tree.item(
                    iid, tags=("par",) if indice % 2 == 0 else ("impar",)
                )
        except tk.TclError:
            pass

    def _cambiar(iid: str) -> None:
        previo = estado["iid"]
        iid = iid or ""
        if previo == iid:
            return
        _aplicar(previo, False)
        _aplicar(iid, True)
        estado["iid"] = iid

    def _mover(evento):
        try:
            _cambiar(tree.identify_row(evento.y))
        except tk.TclError:
            pass

    def _salir(_evento=None):
        _cambiar("")

    try:
        tree.bind("<Motion>", _mover, add="+")
        tree.bind("<Leave>", _salir, add="+")
    except tk.TclError:
        pass


def _tag_fila(indice: int) -> tuple:
    return ("par",) if int(indice) % 2 == 0 else ("impar",)


def _actualizar_vacio(tree: ttk.Treeview, mensaje: str) -> None:
    """Muestra un estado vacío explicativo solo si no hay filas."""
    etiqueta = getattr(tree, "_lbl_vacio", None)
    if etiqueta is None:
        return
    try:
        if len(tree.get_children()) == 0:
            etiqueta.configure(text=mensaje)
            etiqueta.place(relx=0.5, rely=0.58, anchor="center")
        else:
            etiqueta.place_forget()
    except tk.TclError:
        pass


def _tabla(padre, columnas, alto: int = 10, selectmode: str = "browse"):
    """Crea una tabla con scrollbars. `columnas`: [(clave, titulo, ancho)]."""
    contenedor = tk.Frame(padre, bg=theme.SUPERFICIE)
    tree = ttk.Treeview(
        contenedor,
        columns=[c[0] for c in columnas],
        show="headings",
        height=alto,
        selectmode=selectmode,
    )
    for clave, titulo, ancho in columnas:
        tree.heading(clave, text=titulo, anchor="w")
        tree.column(clave, width=ancho, minwidth=50, anchor="w", stretch=True)
    try:
        tree.tag_configure("par", background=theme.SUPERFICIE)
        tree.tag_configure("impar", background="#0E151E")
        tree.tag_configure("hover", background=theme.SUPERFICIE_ALT)
    except tk.TclError:
        pass
    vs = ttk.Scrollbar(contenedor, orient="vertical", command=tree.yview)
    hs = ttk.Scrollbar(contenedor, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    contenedor.rowconfigure(0, weight=1)
    contenedor.columnconfigure(0, weight=1)
    contenedor.pack(fill="both", expand=True)
    etiqueta_vacia = tk.Label(
        contenedor,
        text="",
        bg=theme.SUPERFICIE,
        fg=theme.TEXTO_SEC,
        font=(theme.FAMILIA_PREFERIDA, 10),
        justify="center",
    )
    tree._lbl_vacio = etiqueta_vacia  # type: ignore[attr-defined]
    tree._contenedor = contenedor  # type: ignore[attr-defined]
    _vincular_hover(tree)
    return tree


def _limpiar_tree(tree: ttk.Treeview) -> None:
    for item in tree.get_children():
        tree.delete(item)
    etiqueta = getattr(tree, "_lbl_vacio", None)
    if etiqueta is not None:
        try:
            etiqueta.place_forget()
        except tk.TclError:
            pass


def _fmt_fecha(valor) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return "—"
    return texto.replace("T", " ")[:16]


def _fecha_legible(valor) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return "—"
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", texto)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return texto[:16]


def _mb(tamano) -> str:
    try:
        return f"{int(tamano) / (1024 * 1024):.1f} MB"
    except Exception:
        return "—"


def _etiqueta_usuario(usuario: dict) -> str:
    username = str(usuario.get("username") or "").strip()
    nombre = str(usuario.get("nombre") or "").strip()
    etiqueta = f"@{username}"
    if nombre:
        etiqueta += f" · {nombre}"
    if not usuario.get("activo", True):
        etiqueta += " · inactivo"
    return etiqueta


def _normalizar_hashtags(valor) -> list:
    crudos = (
        [str(x or "") for x in valor]
        if isinstance(valor, (list, tuple))
        else [str(valor or "")]
    )
    piezas = []
    url_re = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
    tag_re = re.compile(r"#[0-9A-Za-z_ÁÉÍÓÚÜÑáéíóúüñ]+", re.UNICODE)
    palabra_re = re.compile(r"^[0-9A-Za-z_ÁÉÍÓÚÜÑáéíóúüñ]+$", re.UNICODE)
    for crudo in crudos:
        for url in url_re.findall(crudo):
            try:
                piezas.extend(tag_re.findall(unquote(url)))
            except Exception:
                pass
        resto = url_re.sub(" ", crudo)
        for token in re.split(r"[\s,;]+", resto.strip()):
            token = token.strip().strip(".,;:!?()[]{}\"'`")
            if not token:
                continue
            if "#" in token:
                piezas.extend(tag_re.findall(token))
            elif palabra_re.match(token):
                piezas.append("#" + token)
    resultado = []
    vistos = set()
    for pieza in piezas:
        etiqueta = str(pieza or "").strip()
        if not etiqueta.startswith("#") or len(etiqueta) <= 1:
            continue
        if etiqueta.lower() in vistos:
            continue
        vistos.add(etiqueta.lower())
        resultado.append(etiqueta)
        if len(resultado) >= 6:
            break
    return resultado


def _entero(valor, defecto: int = 0) -> int:
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return defecto


def _plataforma_de_texto(texto: str) -> str:
    valor = str(texto or "").lower()
    if "mac-arm64" in valor:
        return "mac-arm64"
    if "mac-intel" in valor:
        return "mac-intel"
    if "windows" in valor or "win64" in valor or "win32" in valor:
        return "windows"
    if "mac" in valor:
        return "mac"
    return ""


def _validar_nombre_plataforma(nombre: str, plataforma: str) -> str:
    nombre_txt = str(nombre or "").strip()
    if not nombre_txt:
        return ""
    detectada = _plataforma_de_texto(nombre_txt)
    if plataforma in ("mac-arm64", "mac-intel"):
        if detectada == plataforma:
            return ""
        return (
            f"El archivo «{nombre_txt}» no parece de {plataforma}. El nombre "
            f"debe incluir «{plataforma}» (p. ej. MWX-APP-{plataforma}.zip)."
        )
    if detectada in ("mac-arm64", "mac-intel", "mac"):
        return (
            f"El archivo «{nombre_txt}» parece de macOS, pero elegiste Windows. "
            "Cambia la plataforma o sube el ZIP de Windows."
        )
    return ""


def _validar_version_plataforma(version: str, plataforma: str) -> str:
    version_txt = str(version or "").strip()
    if not version_txt:
        return ""
    detectada = _plataforma_de_texto(version_txt)
    if plataforma in ("mac-arm64", "mac-intel"):
        if detectada == plataforma:
            return ""
        return (
            f"La versión «{version_txt}» no corresponde a {plataforma}: debe "
            f"incluir «-{plataforma}» (p. ej. 1.1.4-{plataforma})."
        )
    if detectada in ("mac-arm64", "mac-intel", "mac"):
        return (
            f"La versión «{version_txt}» parece de macOS, pero elegiste Windows."
        )
    return ""


def _pedir_password(app: "CoordinadorApp", titulo: str) -> str:
    """Dialogo modal para pedir una contrasena nueva (con confirmacion)."""
    resultado = {"valor": ""}
    ventana = tk.Toplevel(app.root)
    ventana.title(titulo)
    ventana.configure(bg=theme.FONDO)
    ventana.transient(app.root)
    ventana.grab_set()
    ventana.resizable(False, False)
    marco = theme.tarjeta(ventana)
    marco.pack(padx=18, pady=18, fill="both", expand=True)
    theme.etiqueta_campo(
        marco, titulo, fondo=theme.SUPERFICIE, color=theme.TEXTO
    ).pack(anchor="w")
    var1 = tk.StringVar()
    var2 = tk.StringVar()
    theme.etiqueta_campo(
        marco, "Nueva contraseña (mínimo 8)", fondo=theme.SUPERFICIE
    ).pack(anchor="w", pady=(10, 2))
    e1 = theme.entrada(marco, var1, oculto=True, ancho=32)
    e1.pack(fill="x")
    theme.etiqueta_campo(
        marco, "Confirmar contraseña", fondo=theme.SUPERFICIE
    ).pack(anchor="w", pady=(8, 2))
    e2 = theme.entrada(marco, var2, oculto=True, ancho=32)
    e2.pack(fill="x")
    error = theme.etiqueta_campo(
        marco, "", fondo=theme.SUPERFICIE, color=theme.PELIGRO
    )
    error.pack(anchor="w", pady=(6, 0))

    def _ok():
        if var1.get() != var2.get():
            error.configure(text="Las contraseñas no coinciden.")
            return
        if not var1.get():
            error.configure(text="Escribe la nueva contraseña.")
            return
        resultado["valor"] = var1.get()
        ventana.destroy()

    botones = tk.Frame(marco, bg=theme.SUPERFICIE)
    botones.pack(fill="x", pady=(12, 0))
    theme.boton_primario(botones, "Guardar", _ok).pack(side="right")
    theme.boton_secundario(botones, "Cancelar", ventana.destroy).pack(
        side="right", padx=(0, 8)
    )
    e1.focus_set()
    ventana.bind("<Return>", lambda _e: _ok())
    ventana.bind("<Escape>", lambda _e: ventana.destroy())
    app.root.wait_window(ventana)
    return resultado["valor"]


def _activar_dpi_awareness() -> None:
    """Evita que Windows agrande/borre la interfaz en pantallas HiDPI."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass


def _area_trabajo(root: tk.Misc) -> tuple:
    """(x, y, ancho, alto) del area util del monitor (sin barra de tareas)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            rect = wintypes.RECT()
            ok = ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(rect), 0
            )
            if ok:
                ancho = int(rect.right - rect.left)
                alto = int(rect.bottom - rect.top)
                if ancho > 200 and alto > 200:
                    return int(rect.left), int(rect.top), ancho, alto
        except Exception:
            pass
    try:
        return 0, 0, int(root.winfo_screenwidth()), int(root.winfo_screenheight())
    except Exception:
        return 0, 0, 1280, 720


# ---------------------------------------------------------------------------
# Aplicacion principal
# ---------------------------------------------------------------------------
class CoordinadorApp:
    def __init__(self, root: tk.Tk, auto_reconectar: bool = True):
        self.root = root
        self._ajustar_escala()
        self.familia = theme.aplicar_tema(root)
        self.client: CoordinadorClient | None = None
        self.token = ""
        self.usuario = {}
        self._cola: "queue.Queue" = queue.Queue()
        self._after_cola = None
        self._after_banner = None
        self._banner_token = 0
        self._banner = None
        self._banner_texto = None
        self._lbl_ocupado = None
        self._ocupado_activo = False
        self._login_en_curso = False
        self._configurar_ventana()
        self._contenedor = tk.Frame(root, bg=theme.FONDO)
        self._contenedor.pack(fill="both", expand=True)
        self._var_estado = tk.StringVar(value="")
        barra = tk.Frame(root, bg=theme.SUPERFICIE)
        barra.pack(fill="x", side="bottom")
        self._lbl_estado = tk.Label(
            barra,
            textvariable=self._var_estado,
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
            anchor="w",
            padx=14,
            pady=5,
        )
        self._lbl_estado.pack(fill="x")
        self._programar_cola()
        self.root.protocol("WM_DELETE_WINDOW", self._cerrar)
        self._mostrar_login(reconectar=auto_reconectar)

    def _ajustar_escala(self) -> None:
        """Escala Tk controlada: en pantallas chicas/HiDPI no agranda la UI."""
        _, _, disp_ancho, disp_alto = _area_trabajo(self.root)
        try:
            real = float(self.root.tk.call("tk", "scaling") or 1.3333)
        except Exception:
            real = 1.3333
        if disp_ancho < 1500 or disp_alto < 850:
            try:
                self.root.tk.call("tk", "scaling", min(real, 1.3333))
            except tk.TclError:
                pass

    # ---------------- ventana / estado ----------------
    def _configurar_ventana(self) -> None:
        self.root.title(APP_NOMBRE)
        izq, arriba, disp_ancho, disp_alto = _area_trabajo(self.root)
        ancho = min(1320, disp_ancho - 36)
        alto = min(860, disp_alto - 56)
        if ancho < 760:
            ancho = max(640, disp_ancho - 12)
        if alto < 500:
            alto = max(440, disp_alto - 24)
        x = izq + max(0, (disp_ancho - ancho) // 2)
        y = arriba + max(0, (disp_alto - alto) // 2)
        try:
            self.root.geometry(f"{ancho}x{alto}+{x}+{y}")
        except tk.TclError:
            pass
        self.root.minsize(min(860, ancho), min(540, alto))
        self._cargar_icono()

    def _cargar_icono(self) -> None:
        try:
            carpetas = []
            base = getattr(sys, "_MEIPASS", None)
            if base:
                carpetas.append(os.path.join(base, "assets"))
            carpetas.append(
                os.path.join(
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "assets",
                )
            )
            try:
                ejecutable = os.path.abspath(sys.executable)
                carpeta_exe = os.path.dirname(ejecutable)
                carpetas.append(os.path.join(carpeta_exe, "assets"))
                if sys.platform == "darwin":
                    app_dir = os.path.dirname(carpeta_exe)
                    carpetas.append(
                        os.path.join(app_dir, "Resources", "assets")
                    )
                    carpetas.append(
                        os.path.join(os.path.dirname(app_dir), "assets")
                    )
                else:
                    carpetas.append(
                        os.path.join(carpeta_exe, "_internal", "assets")
                    )
            except Exception:
                pass
            vistas = set()
            for carpeta in carpetas:
                if carpeta in vistas:
                    continue
                vistas.add(carpeta)
                ico = os.path.join(carpeta, "mwx_app.ico")
                if os.path.isfile(ico):
                    try:
                        self.root.iconbitmap(ico)
                        return
                    except Exception:
                        pass
                png = os.path.join(carpeta, "mwx_logo.png")
                if os.path.isfile(png):
                    try:
                        imagen = tk.PhotoImage(file=png)
                        self.root.iconphoto(True, imagen)
                        self._icono = imagen
                        return
                    except Exception:
                        pass
        except Exception:
            pass

    def estado(self, texto: str, error: bool = False) -> None:
        try:
            self._var_estado.set(str(texto or ""))
            self._lbl_estado.configure(
                fg=theme.PELIGRO if error else theme.TEXTO_SEC
            )
        except tk.TclError:
            pass

    def ocupado(self, activo: bool, texto: str = "Cargando…") -> None:
        """Indicador discreto de espera (cursor + etiqueta en cabecera)."""
        self._ocupado_activo = bool(activo)
        try:
            self.root.configure(cursor="watch" if activo else "")
        except tk.TclError:
            pass
        etiqueta = getattr(self, "_lbl_ocupado", None)
        if etiqueta is not None:
            try:
                etiqueta.configure(text=f"⏳ {texto}" if activo else "")
            except tk.TclError:
                pass
        try:
            self.root.update_idletasks()
        except tk.TclError:
            pass

    def _ocultar_banner(self, token: int = -1) -> None:
        if token != -1 and token != self._banner_token:
            return
        self._after_banner = None
        marco = getattr(self, "_banner", None)
        if marco is not None:
            try:
                marco.pack_forget()
            except tk.TclError:
                pass

    def mostrar_banner(
        self, texto: str, tipo: str = "ok", persistente: bool = False
    ) -> None:
        """Banner de resultado: éxitos ~4 s; avisos/errores permanecen."""
        marco = getattr(self, "_banner", None)
        etiqueta = getattr(self, "_banner_texto", None)
        if marco is None or etiqueta is None:
            self.estado(texto, error=(tipo in ("error", "aviso")))
            return
        if self._after_banner is not None:
            try:
                self.root.after_cancel(self._after_banner)
            except tk.TclError:
                pass
            self._after_banner = None
        self._banner_token += 1
        token = self._banner_token
        colores = {
            "ok": (theme.EXITO, "✓"),
            "aviso": (theme.AVISO, "⚠"),
            "error": (theme.PELIGRO, "✕"),
            "info": (theme.ACENTO, "ℹ"),
        }
        color, simbolo = colores.get(tipo, colores["info"])
        try:
            etiqueta.configure(text=f"{simbolo}  {texto}", fg=theme.TEXTO)
            marco.configure(highlightbackground=color)
            marco.pack(
                fill="x",
                padx=16,
                pady=(0, 6),
                before=getattr(self, "notebook", None),
            )
        except tk.TclError:
            return
        if not persistente and tipo == "ok":
            try:
                self._after_banner = self.root.after(
                    4200, lambda t=token: self._ocultar_banner(t)
                )
            except tk.TclError:
                self._after_banner = None

    def _limpiar_contenedor(self) -> None:
        if self._after_banner is not None:
            try:
                self.root.after_cancel(self._after_banner)
            except tk.TclError:
                pass
            self._after_banner = None
        self._banner = None
        self._banner_texto = None
        self._lbl_ocupado = None
        self._ocupado_activo = False
        try:
            self.root.configure(cursor="")
        except tk.TclError:
            pass
        for hijo in self._contenedor.winfo_children():
            hijo.destroy()

    # ---------------- cola de eventos / hilos ----------------
    def _programar_cola(self) -> None:
        try:
            self._after_cola = self.root.after(80, self._procesar_cola)
        except tk.TclError:
            self._after_cola = None

    def _procesar_cola(self) -> None:
        try:
            while True:
                tipo, carga = self._cola.get_nowait()
                self._despachar(tipo, carga)
        except queue.Empty:
            pass
        except Exception:
            pass
        self._programar_cola()

    def _despachar(self, tipo: str, carga) -> None:
        if tipo == "login_ok":
            self._aplicar_sesion(carga)
        elif tipo == "login_error":
            mensaje, borrar = carga
            if borrar:
                config.borrar_sesion()
            self._login_en_curso = False
            self._mostrar_login(mensaje=mensaje)
        elif tipo == "callback":
            funcion, resultado, error = carga
            try:
                funcion(resultado, error)
            except Exception:
                pass

    def tarea(self, funcion, al_terminar) -> None:
        def _runner():
            try:
                resultado = funcion()
            except Exception as error:
                self._cola.put(("callback", (al_terminar, None, error)))
            else:
                self._cola.put(("callback", (al_terminar, resultado, None)))

        threading.Thread(target=_runner, daemon=True).start()

    # ---------------- login ----------------
    def _mostrar_login(self, mensaje: str = "", reconectar: bool = False) -> None:
        self._limpiar_contenedor()
        self.token = ""
        self.usuario = {}
        self.client = None

        sesion = config.cargar_sesion() if reconectar else {}
        if sesion and config.api_url():
            self._login_en_curso = True
            marco = tk.Frame(self._contenedor, bg=theme.FONDO)
            marco.place(relx=0.5, rely=0.5, anchor="center")
            theme.etiqueta_seccion(marco, "Reconectando…", fondo=theme.FONDO).pack()
            theme.etiqueta_campo(
                marco,
                f"@{sesion.get('usuario')}",
                fondo=theme.FONDO,
                color=theme.TEXTO_SEC,
            ).pack(pady=(6, 0))
            threading.Thread(
                target=self._worker_reconectar,
                args=(config.api_url(), sesion),
                daemon=True,
            ).start()
            return

        self._construir_login(mensaje)

    def _construir_login(self, mensaje: str = "") -> None:
        self._limpiar_contenedor()
        self._login_en_curso = False
        self._var_login_user = tk.StringVar(
            value=config.cargar_usuario_recordado()
        )
        self._var_login_pass = tk.StringVar()
        self._var_recordar = tk.BooleanVar(value=bool(self._var_login_user.get()))
        self._var_servidor = tk.StringVar(value=config.api_url())
        self._mostrar_servidor = False

        centro = tk.Frame(self._contenedor, bg=theme.FONDO)
        centro.place(relx=0.5, rely=0.5, anchor="center")
        tarjeta = theme.tarjeta(centro, padx=34, pady=30)
        tarjeta.pack()

        marca = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        marca.pack(anchor="w")
        tk.Label(
            marca,
            text="MWX",
            bg=theme.SUPERFICIE,
            fg=theme.ACENTO,
            font=(self.familia, 22, "bold"),
        ).pack(side="left")
        tk.Label(
            marca,
            text="  COORDINADOR",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(self.familia, 13, "bold"),
        ).pack(side="left", pady=(8, 0))
        theme.etiqueta_campo(
            tarjeta,
            "Administra usuarios, cuentas y campañas de los ejecutables.",
            fondo=theme.SUPERFICIE,
            color=theme.TEXTO_SEC,
        ).pack(anchor="w", pady=(4, 16))

        theme.etiqueta_campo(
            tarjeta, "Usuario", fondo=theme.SUPERFICIE, color=theme.TEXTO
        ).pack(anchor="w")
        self._entry_user = theme.entrada(
            tarjeta, self._var_login_user, ancho=38
        )
        self._entry_user.pack(fill="x", pady=(4, 10))

        theme.etiqueta_campo(
            tarjeta, "Contraseña", fondo=theme.SUPERFICIE, color=theme.TEXTO
        ).pack(anchor="w")
        fila_pass = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        fila_pass.pack(fill="x", pady=(4, 8))
        self._entry_pass = theme.entrada(
            fila_pass, self._var_login_pass, oculto=True, ancho=30
        )
        self._entry_pass.pack(side="left", fill="x", expand=True)
        self._btn_ver = theme.boton_secundario(
            fila_pass, "Ver", self._alternar_pass, padx=10, pady=6
        )
        self._btn_ver.pack(side="left", padx=(8, 0))

        fila_opciones = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        fila_opciones.pack(fill="x", pady=(2, 10))
        _check(
            fila_opciones,
            "Recordar mi usuario",
            self._var_recordar,
        ).pack(side="left")
        theme.boton_secundario(
            fila_opciones,
            "Configurar servidor",
            self._alternar_servidor,
            padx=10,
            pady=6,
        ).pack(side="right")

        self._frame_servidor = tk.Frame(tarjeta, bg=theme.SUPERFICIE)
        theme.etiqueta_campo(
            self._frame_servidor,
            "Dirección del API",
            fondo=theme.SUPERFICIE,
        ).pack(anchor="w")
        self._entry_servidor = theme.entrada(
            self._frame_servidor, self._var_servidor, ancho=38
        )
        self._entry_servidor.pack(fill="x", pady=(4, 6))
        theme.boton_secundario(
            self._frame_servidor,
            "Guardar servidor",
            self._guardar_servidor,
            padx=10,
            pady=6,
        ).pack(anchor="e")

        self._var_login_msg = tk.StringVar(value=mensaje or "")
        self._lbl_login_msg = tk.Label(
            tarjeta,
            textvariable=self._var_login_msg,
            bg=theme.SUPERFICIE,
            fg=theme.PELIGRO if mensaje else theme.TEXTO_SEC,
            font=(self.familia, 9),
            wraplength=340,
            justify="left",
            anchor="w",
        )
        self._lbl_login_msg.pack(fill="x", pady=(2, 10))

        self._btn_entrar = theme.boton_primario(
            tarjeta, "Entrar", self._hacer_login, padx=18, pady=11
        )
        self._btn_entrar.pack(fill="x")
        theme.etiqueta_campo(
            tarjeta,
            f"v{__version__} · Acceso solo para coordinadores.",
            fondo=theme.SUPERFICIE,
            color=theme.TEXTO_SEC,
        ).pack(anchor="w", pady=(12, 0))

        self._entry_user.bind("<Return>", lambda _e: self._entry_pass.focus_set())
        self._entry_pass.bind("<Return>", lambda _e: self._hacer_login())
        if self._var_login_user.get():
            self._entry_pass.focus_set()
        else:
            self._entry_user.focus_set()

    def _alternar_pass(self) -> None:
        try:
            oculto = bool(self._entry_pass.cget("show"))
            self._entry_pass.configure(show="" if oculto else "\u2022")
            self._btn_ver.configure(text="Ocultar" if oculto else "Ver")
        except tk.TclError:
            pass

    def _alternar_servidor(self) -> None:
        self._mostrar_servidor = not self._mostrar_servidor
        try:
            if self._mostrar_servidor:
                self._frame_servidor.pack(fill="x", before=self._lbl_login_msg)
            else:
                self._frame_servidor.pack_forget()
        except tk.TclError:
            pass

    def _guardar_servidor(self) -> None:
        valor = config.guardar_api_url(self._var_servidor.get())
        if valor:
            self._var_servidor.set(valor)
            self._mensaje_login("Servidor guardado.", error=False)
        else:
            self._mensaje_login("Escribe una dirección válida (https://…).")

    def _mensaje_login(self, texto: str, error: bool = True) -> None:
        try:
            self._var_login_msg.set(str(texto or ""))
            self._lbl_login_msg.configure(
                fg=theme.PELIGRO if error else theme.EXITO
            )
        except tk.TclError:
            pass

    def _hacer_login(self) -> None:
        if self._login_en_curso:
            return
        url = config.api_url()
        if not url:
            self._mensaje_login(
                "Falta configurar el servidor. Abre «Configurar servidor» "
                "y escribe la dirección del API."
            )
            return
        usuario = self._var_login_user.get().strip()
        password = self._var_login_pass.get()
        if not usuario or not password:
            self._mensaje_login("Escribe tu usuario y contraseña.")
            return
        self._login_en_curso = True
        self._mensaje_login("Conectando…", error=False)
        try:
            self._btn_entrar.configure(state="disabled")
        except tk.TclError:
            pass
        if self._var_recordar.get():
            config.guardar_usuario_recordado(usuario)
        else:
            config.guardar_usuario_recordado("")
        threading.Thread(
            target=self._worker_login,
            args=(url, usuario, password),
            daemon=True,
        ).start()

    def _worker_login(self, url: str, usuario: str, password: str) -> None:
        try:
            cliente = CoordinadorClient(url)
            datos = cliente.login(usuario, password, config.machine_id())
            token = str(datos.get("token") or "")
            cliente.verificar(token)
            self._cola.put(
                (
                    "login_ok",
                    {
                        "cliente": cliente,
                        "token": token,
                        "usuario": datos.get("usuario") or {},
                        "reconectado": False,
                    },
                )
            )
        except Exception as error:
            self._cola.put(("login_error", (mensaje_error(error), False)))

    def _worker_reconectar(self, url: str, sesion: dict) -> None:
        try:
            cliente = CoordinadorClient(url)
            datos = cliente.verificar(sesion.get("token") or "")
            self._cola.put(
                (
                    "login_ok",
                    {
                        "cliente": cliente,
                        "token": sesion.get("token") or "",
                        "usuario": {
                            "username": sesion.get("usuario") or "",
                            "nombre": datos.get("usuario", {}).get("nombre", "")
                            or sesion.get("nombre", ""),
                        },
                        "reconectado": True,
                    },
                )
            )
        except (SesionExpiradaError, CoordinadorError, CuentaDesactivadaError) as error:
            self._cola.put(("login_error", (mensaje_error(error), True)))
        except Exception as error:
            self._cola.put(("login_error", (mensaje_error(error), False)))

    def _aplicar_sesion(self, carga: dict) -> None:
        self._login_en_curso = False
        self.client = carga.get("cliente")
        self.token = str(carga.get("token") or "")
        self.usuario = carga.get("usuario") or {}
        username = str(self.usuario.get("username") or "").strip()
        nombre = str(self.usuario.get("nombre") or "").strip()
        if self.token and username:
            config.guardar_sesion(self.token, username, nombre)
        try:
            if getattr(self, "_var_login_pass", None) is not None:
                self._var_login_pass.set("")
        except tk.TclError:
            pass
        self._mostrar_principal()
        self.estado(
            f"Conectado como @{username}."
            if username
            else "Conectado."
        )

    def sesion_expirada(self) -> None:
        config.borrar_sesion()
        self._mostrar_login(mensaje="Tu sesión expiró, vuelve a entrar.")

    def _cerrar_sesion(self) -> None:
        config.borrar_sesion()
        self._mostrar_login()

    # ---------------- pantalla principal ----------------
    def _mostrar_principal(self) -> None:
        self._limpiar_contenedor()
        cabecera = tk.Frame(self._contenedor, bg=theme.FONDO)
        cabecera.pack(fill="x", padx=16, pady=(12, 4))
        izquierda = tk.Frame(cabecera, bg=theme.FONDO)
        izquierda.pack(side="left")
        tk.Label(
            izquierda,
            text="MWX",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 18, "bold"),
        ).pack(side="left")
        tk.Label(
            izquierda,
            text="  COORDINADOR",
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 11, "bold"),
        ).pack(side="left", pady=(6, 0))
        tk.Label(
            izquierda,
            text="  ·  Usuarios, cuentas, campañas y actualizaciones",
            bg=theme.FONDO,
            fg=theme.TEXTO_SEC,
            font=(self.familia, 9),
        ).pack(side="left", pady=(8, 0))

        derecha = tk.Frame(cabecera, bg=theme.FONDO)
        derecha.pack(side="right")
        self._lbl_ocupado = tk.Label(
            derecha,
            text="",
            bg=theme.FONDO,
            fg=theme.ACENTO,
            font=(self.familia, 9),
        )
        self._lbl_ocupado.pack(side="left", padx=(0, 10))
        username = str(self.usuario.get("username") or "")
        nombre = str(self.usuario.get("nombre") or "")
        tk.Label(
            derecha,
            text=f"@{username}" + (f" · {nombre}" if nombre else ""),
            bg=theme.FONDO,
            fg=theme.TEXTO,
            font=(self.familia, 9, "bold"),
        ).pack(side="left", padx=(0, 10))
        btn_actualizar = theme.boton_secundario(
            derecha, "Actualizar", self._recargar_actual, padx=12, pady=6
        )
        btn_actualizar.pack(side="left", padx=(0, 6))
        _crear_tooltip(btn_actualizar, "Recarga la pestaña actual (F5)")
        theme.boton_secundario(
            derecha, "Cerrar sesión", self._cerrar_sesion, padx=12, pady=6
        ).pack(side="left")

        estilo = ttk.Style(self.root)
        try:
            estilo.configure(
                "TNotebook",
                background=theme.FONDO,
                borderwidth=0,
                tabmargins=(0, 0, 0, 0),
            )
            estilo.configure(
                "TNotebook.Tab",
                background=theme.SUPERFICIE,
                foreground=theme.TEXTO_SEC,
                padding=(16, 10),
                font=(self.familia, 10),
                bordercolor=theme.BORDE,
                lightcolor=theme.SUPERFICIE,
            )
            estilo.map(
                "TNotebook.Tab",
                background=[("selected", theme.SUPERFICIE_ALT)],
                foreground=[("selected", theme.ACENTO)],
                lightcolor=[("selected", theme.ACENTO)],
                padding=[("selected", (16, 11))],
            )
        except tk.TclError:
            pass

        # Banner de resultado (oculto hasta que haya algo que confirmar).
        self._banner = tk.Frame(
            self._contenedor,
            bg=theme.SUPERFICIE_ALT,
            highlightbackground=theme.EXITO,
            highlightthickness=1,
            padx=12,
            pady=6,
        )
        self._banner_texto = tk.Label(
            self._banner,
            text="",
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            font=(self.familia, 9, "bold"),
            anchor="w",
        )
        self._banner_texto.pack(side="left", fill="x", expand=True)
        btn_cerrar_banner = tk.Button(
            self._banner,
            text="✕",
            command=self._ocultar_banner,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO_SEC,
            activebackground=theme.BORDE,
            activeforeground=theme.TEXTO,
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            font=(self.familia, 9),
            padx=6,
            pady=0,
        )
        btn_cerrar_banner.pack(side="right")

        self.notebook = ttk.Notebook(self._contenedor)
        self.notebook.pack(fill="both", expand=True, padx=16, pady=(6, 10))
        self.tab_usuarios = _TabUsuarios(self.notebook, self)
        self.tab_asignar = _TabAsignar(self.notebook, self)
        self.tab_campana = _TabCampana(self.notebook, self)
        self.tab_actividad = _TabActividad(self.notebook, self)
        self.tab_releases = _TabReleases(self.notebook, self)
        self.notebook.add(self.tab_usuarios, text="  Usuarios  ")
        self.notebook.add(self.tab_asignar, text="  Asignar cuentas  ")
        self.notebook.add(self.tab_campana, text="  Campaña  ")
        self.notebook.add(self.tab_actividad, text="  Actividad / Seguridad  ")
        self.notebook.add(self.tab_releases, text="  Ejecutable / Actualizaciones  ")
        self.notebook.bind("<<NotebookTabChanged>>", self._cambio_tab)
        try:
            self.root.bind("<F5>", lambda _e: self._recargar_actual())
        except tk.TclError:
            pass
        self.tab_usuarios.recargar()

    def _tab_actual(self):
        try:
            return self.notebook.nametowidget(self.notebook.select())
        except Exception:
            return None

    def _cambio_tab(self, _evento=None) -> None:
        tab = self._tab_actual()
        if tab is not None and hasattr(tab, "recargar"):
            try:
                tab.recargar()
            except Exception:
                pass

    def _recargar_actual(self) -> None:
        tab = self._tab_actual()
        if tab is not None and hasattr(tab, "recargar"):
            try:
                tab.recargar()
            except Exception:
                self.estado("No se pudo actualizar.", error=True)

    def _cerrar(self) -> None:
        if self._after_cola is not None:
            try:
                self.root.after_cancel(self._after_cola)
            except tk.TclError:
                pass
            self._after_cola = None
        if self._after_banner is not None:
            try:
                self.root.after_cancel(self._after_banner)
            except tk.TclError:
                pass
            self._after_banner = None
        try:
            self.root.unbind("<F5>")
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------
# Utilidades comunes de las pestanas
# ---------------------------------------------------------------------------
class _BaseTab(tk.Frame):
    def __init__(self, padre, app: CoordinadorApp):
        super().__init__(padre, bg=theme.FONDO)
        self.app = app
        self._usuarios = []
        self._por_etiqueta: dict = {}

    def _api(self, funcion, *args, **kwargs):
        """Llama a la API y traduce errores a la barra de estado."""
        if self.app.client is None or not self.app.token:
            return None
        try:
            return funcion(self.app.token, *args, **kwargs)
        except SesionExpiradaError:
            self.app.sesion_expirada()
            return None
        except CuentaDesactivadaError as error:
            self.app.estado(str(error), error=True)
            return None
        except DemasiadosIntentosError as error:
            self.app.estado(str(error), error=True)
            return None
        except MWXAPIError as error:
            self.app.estado(str(error), error=True)
            return None
        except Exception:
            self.app.estado("Ocurrió un problema inesperado.", error=True)
            return None

    def _manejar_error_hilo(self, error) -> str:
        """Traduce un error de un hilo (callback) a la UI."""
        if isinstance(error, SesionExpiradaError):
            self.app.sesion_expirada()
            return "Tu sesión expiró, vuelve a entrar."
        mensaje = mensaje_error(error)
        self.app.estado(mensaje, error=True)
        return mensaje

    def _cargar_usuarios(self) -> list:
        usuarios = self._api(self.app.client.listar_usuarios)
        if usuarios is None:
            return []
        self._usuarios = list(usuarios)
        self._por_etiqueta = {
            _etiqueta_usuario(u): u for u in self._usuarios
        }
        return self._usuarios

    def _poblar_combo_usuarios(self, combo: ttk.Combobox, var: tk.StringVar,
                               conservar: bool = True) -> None:
        etiquetas = list(self._por_etiqueta.keys())
        try:
            actual = var.get()
            combo.configure(values=etiquetas)
            if actual in etiquetas:
                var.set(actual)
            elif etiquetas:
                var.set(etiquetas[0])
            else:
                var.set("")
        except tk.TclError:
            pass

    def _usuario_seleccionado(self, var: tk.StringVar) -> dict | None:
        return self._por_etiqueta.get(var.get())


# ---------------------------------------------------------------------------
# Pestana 1: Usuarios
# ---------------------------------------------------------------------------
class _TabUsuarios(_BaseTab):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self.seleccionado_id = None
        self._construir()

    def _construir(self) -> None:
        contenido = tk.Frame(self, bg=theme.FONDO)
        contenido.pack(fill="both", expand=True, padx=12, pady=10)

        crear = theme.tarjeta(contenido)
        crear.pack(fill="x")
        theme.etiqueta_seccion(crear, "Crear usuario").grid(
            row=0, column=0, columnspan=6, sticky="w", pady=(0, 8)
        )
        for columna in (0, 1, 2, 3):
            crear.columnconfigure(columna, weight=1 if columna in (1, 2) else 0)

        self.var_usuario = tk.StringVar()
        self.var_nombre = tk.StringVar()
        self.var_pass = tk.StringVar()
        self.var_pass2 = tk.StringVar()
        self.var_activo = tk.BooleanVar(value=True)
        self.var_coord = tk.BooleanVar(value=False)

        campos = [
            ("Usuario (minúsculas, 3-20)", self.var_usuario, 16, False),
            ("Nombre visible", self.var_nombre, 20, False),
            ("Contraseña (mínimo 8)", self.var_pass, 16, True),
            ("Confirmar contraseña", self.var_pass2, 16, True),
        ]
        for indice, (titulo, variable, ancho, oculto) in enumerate(campos):
            cont = tk.Frame(crear, bg=theme.SUPERFICIE)
            cont.grid(row=1, column=indice, sticky="ew", padx=(0, 8))
            theme.etiqueta_campo(cont, titulo).pack(anchor="w")
            widget = theme.entrada(cont, variable, ancho=ancho, oculto=oculto)
            widget.pack(fill="x", pady=(4, 0))
            if indice == 3:
                widget.bind("<Return>", lambda _e: self._crear())

        opciones = tk.Frame(crear, bg=theme.SUPERFICIE)
        opciones.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(8, 0))
        _check(opciones, "Activo", self.var_activo).pack(side="left")
        _check(
            opciones,
            "Coordinador (puede usar MWX COORDINADOR)",
            self.var_coord,
        ).pack(side="left", padx=(16, 0))
        self.btn_crear = theme.boton_primario(
            opciones, "Crear usuario", self._crear, padx=16, pady=9
        )
        self.btn_crear.pack(side="right")

        barra_tabla = tk.Frame(contenido, bg=theme.FONDO)
        barra_tabla.pack(fill="x", pady=(10, 4))
        theme.etiqueta_seccion(
            barra_tabla, "Usuarios registrados", fondo=theme.FONDO
        ).pack(side="left")
        self.lbl_total = theme.etiqueta_campo(
            barra_tabla, "", fondo=theme.FONDO, color=theme.TEXTO_SEC
        )
        self.lbl_total.pack(side="right")

        acciones = theme.tarjeta(contenido)
        acciones.pack(side="bottom", fill="x", pady=(8, 0))
        self.lbl_sel = theme.etiqueta_campo(
            acciones,
            "Selecciona un usuario en la tabla para gestionarlo.",
            fondo=theme.SUPERFICIE,
            color=theme.TEXTO,
        )
        self.lbl_sel.pack(anchor="w", pady=(0, 8))
        fila_botones = tk.Frame(acciones, bg=theme.SUPERFICIE)
        fila_botones.pack(fill="x")
        self.btn_estado = theme.boton_secundario(
            fila_botones, "Desactivar usuario", self._accion_estado
        )
        self.btn_estado.pack(side="left", padx=(0, 8))
        self.btn_pass = theme.boton_secundario(
            fila_botones, "Restablecer contraseña", self._accion_password
        )
        self.btn_pass.pack(side="left", padx=(0, 8))
        self.btn_revocar = theme.boton_secundario(
            fila_botones, "Revocar sesiones", self._accion_revocar
        )
        self.btn_revocar.pack(side="left", padx=(0, 8))
        self.btn_coord = theme.boton_secundario(
            fila_botones, "Hacer coordinador", self._accion_coord
        )
        self.btn_coord.pack(side="left", padx=(0, 8))
        self.btn_eliminar = theme.boton_peligro(
            fila_botones, "Eliminar usuario", self._accion_eliminar,
            padx=14, pady=8,
        )
        self.btn_eliminar.pack(side="right")
        self._habilitar_acciones(False)

        self.tree = _tabla(
            contenido,
            [
                ("username", "Usuario", 130),
                ("nombre", "Nombre", 170),
                ("activo", "Activo", 70),
                ("coord", "Coordinador", 100),
                ("cuentas", "Cuentas", 70),
                ("ultimo", "Último acceso", 130),
                ("creado", "Creado", 130),
            ],
            alto=7,
        )
        self.tree.bind("<<TreeviewSelect>>", self._al_seleccionar)

    # ---------------- datos ----------------
    def recargar(self) -> None:
        self.app.ocupado(True, "Cargando usuarios…")
        try:
            usuarios = self._cargar_usuarios()
        finally:
            self.app.ocupado(False)
        _limpiar_tree(self.tree)
        for indice, usuario in enumerate(usuarios):
            uid = str(usuario.get("id"))
            self.tree.insert(
                "",
                "end",
                iid=uid,
                tags=_tag_fila(indice),
                values=(
                    f"@{usuario.get('username', '')}",
                    usuario.get("nombre") or "—",
                    "Sí" if usuario.get("activo") else "No",
                    "Sí" if usuario.get("es_coordinador") else "—",
                    int(usuario.get("cuentas") or 0),
                    _fmt_fecha(usuario.get("ultimo_acceso")),
                    _fmt_fecha(usuario.get("creado")),
                ),
            )
        _actualizar_vacio(
            self.tree,
            "No hay usuarios todavía.\nCrea el primero con el formulario de arriba.",
        )
        self.lbl_total.configure(text=f"{len(usuarios)} usuario(s)")
        if self.seleccionado_id is not None and self.tree.exists(
            str(self.seleccionado_id)
        ):
            self.tree.selection_set(str(self.seleccionado_id))
            self._actualizar_detalle()
        else:
            self.seleccionado_id = None
            self._habilitar_acciones(False)
            self.lbl_sel.configure(
                text="Selecciona un usuario en la tabla para gestionarlo."
            )
        self.app.estado(f"{len(usuarios)} usuario(s) cargado(s).")

    def _al_seleccionar(self, _evento=None) -> None:
        seleccion = self.tree.selection()
        if not seleccion:
            self.seleccionado_id = None
            self._habilitar_acciones(False)
            return
        try:
            self.seleccionado_id = int(seleccion[0])
        except (TypeError, ValueError):
            self.seleccionado_id = None
            return
        self._actualizar_detalle()

    def _usuario_actual(self) -> dict | None:
        if self.seleccionado_id is None:
            return None
        return next(
            (
                u
                for u in self._usuarios
                if int(u.get("id") or 0) == int(self.seleccionado_id)
            ),
            None,
        )

    def _actualizar_detalle(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            self._habilitar_acciones(False)
            return
        coord = bool(usuario.get("es_coordinador"))
        activo = bool(usuario.get("activo"))
        self.lbl_sel.configure(
            text=(
                f"@{usuario.get('username')} · {usuario.get('nombre') or 'sin nombre'} · "
                f"{int(usuario.get('cuentas') or 0)} cuenta(s) · "
                f"{'activo' if activo else 'inactivo'} · "
                f"{'coordinador' if coord else 'usuario normal'}"
            )
        )
        self.btn_estado.configure(
            text="Desactivar usuario" if activo else "Activar usuario"
        )
        self.btn_coord.configure(
            text="Quitar coordinador" if coord else "Hacer coordinador"
        )
        self._habilitar_acciones(True)

    def _habilitar_acciones(self, habilitado: bool) -> None:
        for boton in (
            self.btn_estado,
            self.btn_pass,
            self.btn_revocar,
            self.btn_coord,
        ):
            theme.alternar_boton(
                boton,
                habilitado,
                color=theme.SUPERFICIE_ALT,
                color_hover=theme.BORDE,
                color_texto=theme.TEXTO,
            )
        theme.alternar_boton(
            self.btn_eliminar,
            habilitado,
            color=theme.PELIGRO,
            color_hover=theme.PELIGRO_HOVER,
            color_texto=theme.TINTA_PELIGRO,
        )

    # ---------------- acciones ----------------
    def _crear(self) -> None:
        username = self.var_usuario.get().strip()
        password = self.var_pass.get()
        confirmacion = self.var_pass2.get()
        nombre = self.var_nombre.get().strip()
        if not username or not password:
            self.app.estado("Usuario y contraseña son obligatorios.", error=True)
            return
        if password != confirmacion:
            self.app.estado("Las contraseñas no coinciden.", error=True)
            return
        resultado = self._api(
            self.app.client.crear_usuario,
            username,
            password,
            nombre,
            bool(self.var_activo.get()),
            bool(self.var_coord.get()),
        )
        if resultado is None:
            return
        self.var_usuario.set("")
        self.var_nombre.set("")
        self.var_pass.set("")
        self.var_pass2.set("")
        self.var_coord.set(False)
        self.app.estado(f"Usuario @{username.strip().lower()} creado.")
        self.app.mostrar_banner(
            f"Usuario @{username.strip().lower()} creado.", "ok"
        )
        self.recargar()

    def _accion_estado(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            return
        nuevo = not bool(usuario.get("activo"))
        if not nuevo:
            if not messagebox.askyesno(
                APP_NOMBRE,
                f"¿Desactivar a @{usuario.get('username')}? Sus sesiones "
                "quedarán revocadas.",
                parent=self.app.root,
            ):
                return
        resultado = self._api(
            self.app.client.cambiar_estado, int(usuario["id"]), nuevo
        )
        if resultado is None:
            return
        self.app.estado(
            f"@{usuario.get('username')} "
            f"{'activado' if nuevo else 'desactivado'}."
        )
        self.app.mostrar_banner(
            f"@{usuario.get('username')} "
            f"{'activado' if nuevo else 'desactivado'}.",
            "ok",
        )
        self.recargar()

    def _accion_password(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            return
        nueva = _pedir_password(
            self.app, f"Nueva contraseña para @{usuario.get('username')}"
        )
        if not nueva:
            return
        resultado = self._api(
            self.app.client.resetear_password, int(usuario["id"]), nueva
        )
        if resultado is None:
            return
        self.app.estado(
            "Contraseña actualizada. Recuerda revocar las sesiones si la "
            "cuenta estaba comprometida."
        )
        self.app.mostrar_banner(
            f"Contraseña actualizada para @{usuario.get('username')}.", "ok"
        )
        self.recargar()

    def _accion_revocar(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            return
        if not messagebox.askyesno(
            APP_NOMBRE,
            f"¿Revocar todas las sesiones de @{usuario.get('username')}? "
            "Tendrá que iniciar sesión de nuevo.",
            parent=self.app.root,
        ):
            return
        resultado = self._api(
            self.app.client.revocar_sesiones, int(usuario["id"])
        )
        if resultado is None:
            return
        version = resultado.get("version")
        self.app.estado(f"Sesiones revocadas (token_version={version}).")
        self.app.mostrar_banner(
            f"Sesiones revocadas para @{usuario.get('username')}.", "ok"
        )
        self.recargar()

    def _accion_coord(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            return
        nuevo = not bool(usuario.get("es_coordinador"))
        if nuevo:
            if not messagebox.askyesno(
                APP_NOMBRE,
                f"¿Dar permisos de coordinador a @{usuario.get('username')}? "
                "Podrá administrar usuarios, cuentas, campañas y releases.",
                parent=self.app.root,
            ):
                return
        resultado = self._api(
            self.app.client.cambiar_coordinador, int(usuario["id"]), nuevo
        )
        if resultado is None:
            return
        self.app.estado(
            f"@{usuario.get('username')} "
            + (
                "ya es coordinador (puede usar MWX COORDINADOR)."
                if nuevo
                else "ya no es coordinador."
            )
        )
        self.app.mostrar_banner(
            f"Permisos de coordinador actualizados para @{usuario.get('username')}.",
            "ok",
        )
        self.recargar()

    def _accion_eliminar(self) -> None:
        usuario = self._usuario_actual()
        if usuario is None:
            return
        if not messagebox.askyesno(
            APP_NOMBRE,
            f"¿Eliminar definitivamente a @{usuario.get('username')}?\n\n"
            "Se borrarán su usuario, asignaciones, configuración e historial "
            "de eventos. Las cuentas de X NO se eliminan.",
            parent=self.app.root,
        ):
            return
        resultado = self._api(
            self.app.client.eliminar_usuario, int(usuario["id"])
        )
        if resultado is None:
            return
        self.seleccionado_id = None
        self.app.estado(
            f"@{resultado.get('username') or usuario.get('username')} eliminado "
            f"({resultado.get('asignaciones', 0)} asignación(es), "
            f"{resultado.get('config', 0)} config, "
            f"{resultado.get('eventos', 0)} evento(s))."
        )
        self.app.mostrar_banner(
            f"@{resultado.get('username') or usuario.get('username')} eliminado.",
            "ok",
        )
        self.recargar()


# ---------------------------------------------------------------------------
# Pestana 2: Asignar cuentas
# ---------------------------------------------------------------------------
class _TabAsignar(_BaseTab):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self._seleccion_ids: set = set()
        self._ids_guardados: set = set()
        self._filas: dict = {}
        self._cargando_seleccion = False
        self._usuario_actual_id = None
        self._construir()

    def _construir(self) -> None:
        contenido = tk.Frame(self, bg=theme.FONDO)
        contenido.pack(fill="both", expand=True, padx=12, pady=10)

        cabecera = theme.tarjeta(contenido)
        cabecera.pack(fill="x")
        fila = tk.Frame(cabecera, bg=theme.SUPERFICIE)
        fila.pack(fill="x")
        style = ttk.Style(self)
        try:
            style.configure(
                "Destacado.TCombobox",
                font=(theme.FAMILIA_PREFERIDA, 11, "bold"),
                padding=6,
            )
        except tk.TclError:
            pass
        theme.etiqueta_campo(
            fila, "Usuario de MWX APP", color=theme.TEXTO
        ).pack(side="left", padx=(0, 8))
        self.var_usuario = tk.StringVar()
        self.combo_usuario = ttk.Combobox(
            fila,
            textvariable=self.var_usuario,
            state="readonly",
            width=34,
            style="Destacado.TCombobox",
        )
        self.combo_usuario.pack(side="left")
        self.combo_usuario.bind(
            "<<ComboboxSelected>>", lambda _e: self._cargar_usuario()
        )
        btn_cargar = theme.boton_primario(
            fila, "Cargar cuentas", self._cargar_usuario, padx=14, pady=8
        )
        btn_cargar.pack(side="left", padx=(10, 0))
        _crear_tooltip(
            btn_cargar, "Carga las cuentas disponibles y las ya asignadas"
        )
        btn_refrescar = theme.boton_secundario(
            fila, "Refrescar", self.recargar, padx=12, pady=8
        )
        btn_refrescar.pack(side="left", padx=(8, 0))
        _crear_tooltip(btn_refrescar, "Recarga la lista de usuarios y cuentas")

        filtros = tk.Frame(cabecera, bg=theme.SUPERFICIE)
        filtros.pack(fill="x", pady=(8, 0))
        theme.etiqueta_campo(filtros, "Buscar").grid(row=0, column=0, sticky="w")
        self.var_busqueda = tk.StringVar()
        e_busca = theme.entrada(filtros, self.var_busqueda, ancho=20)
        e_busca.grid(row=1, column=0, padx=(0, 8), pady=(3, 0))
        e_busca.bind("<Return>", lambda _e: self._cargar_cuentas())

        theme.etiqueta_campo(filtros, "Sección").grid(row=0, column=1, sticky="w")
        self.var_seccion = tk.StringVar(value="Todas")
        combo_seccion = ttk.Combobox(
            filtros,
            textvariable=self.var_seccion,
            state="readonly",
            values=list(SECCIONES_ETIQUETA.keys()),
            width=22,
        )
        combo_seccion.grid(row=1, column=1, padx=(0, 8), pady=(3, 0))

        theme.etiqueta_campo(filtros, "Tier").grid(row=0, column=2, sticky="w")
        self.var_tier = tk.StringVar(value="Todos")
        combo_tier = ttk.Combobox(
            filtros,
            textvariable=self.var_tier,
            state="readonly",
            values=list(TIER_OPCIONES.keys()),
            width=10,
        )
        combo_tier.grid(row=1, column=2, padx=(0, 10), pady=(3, 0))

        self.var_solo_sesion = tk.BooleanVar(value=False)
        self.var_pausadas = tk.BooleanVar(value=False)
        _check(filtros, "Solo con sesión", self.var_solo_sesion).grid(
            row=1, column=3, sticky="w", padx=(0, 8)
        )
        _check(filtros, "Mostrar pausadas", self.var_pausadas).grid(
            row=1, column=4, sticky="w", padx=(0, 10)
        )
        theme.boton_secundario(
            filtros, "Aplicar filtros", self._cargar_cuentas, padx=12, pady=7
        ).grid(row=1, column=5, sticky="w")

        acciones = theme.tarjeta(contenido)
        acciones.pack(side="bottom", fill="x", pady=(8, 0))
        fila1 = tk.Frame(acciones, bg=theme.SUPERFICIE)
        fila1.pack(fill="x")
        self.btn_guardar = theme.boton_primario(
            fila1,
            "💾 Actualizar cuentas del usuario",
            self._guardar,
            padx=16,
            pady=9,
        )
        self.btn_guardar.pack(side="left", padx=(0, 8))
        theme.boton_secundario(
            fila1, "Seleccionar todas visibles", self._seleccionar_visibles
        ).pack(side="left", padx=(0, 8))
        theme.boton_secundario(
            fila1, "Limpiar selección", self._limpiar_seleccion
        ).pack(side="left")
        theme.etiqueta_campo(
            fila1,
            "Ctrl/Shift para seleccionar varias.",
            color=theme.TEXTO_SEC,
        ).pack(side="right")

        fila2 = tk.Frame(acciones, bg=theme.SUPERFICIE)
        fila2.pack(fill="x", pady=(8, 0))
        theme.etiqueta_campo(
            fila2,
            "Asignar TODAS las cuentas activas de la sección:",
            color=theme.TEXTO_SEC,
        ).pack(side="left", padx=(0, 8))
        self.var_seccion_atajo = tk.StringVar(value="CI")
        combo_atajo = ttk.Combobox(
            fila2,
            textvariable=self.var_seccion_atajo,
            state="readonly",
            values=list(SECCIONES.keys()),
            width=6,
        )
        combo_atajo.pack(side="left", padx=(0, 8))
        theme.boton_secundario(
            fila2, "Agregar todas de la sección", self._asignar_seccion
        ).pack(side="left")

        resumen = tk.Frame(contenido, bg=theme.FONDO)
        resumen.pack(fill="x", pady=(8, 4))
        self.lbl_resumen = theme.etiqueta_seccion(
            resumen, "Sin cuentas cargadas.", fondo=theme.FONDO
        )
        self.lbl_resumen.pack(anchor="w")
        self.lbl_avisos = theme.etiqueta_campo(
            resumen, "", fondo=theme.FONDO, color=theme.AVISO
        )
        self.lbl_avisos.pack(anchor="w")

        self.tree = _tabla(
            contenido,
            [
                ("asignada", "✓", 44),
                ("usuario", "Usuario", 140),
                ("nombre", "Nombre", 170),
                ("seccion", "Sección", 120),
                ("tier", "Tier", 80),
                ("sesion", "Sesión", 70),
                ("pausada", "Pausada", 70),
                ("activa", "Activa", 60),
            ],
            alto=8,
            selectmode="extended",
        )
        self.tree.bind("<<TreeviewSelect>>", self._al_cambiar_seleccion_tabla)

    # ---------------- datos ----------------
    def recargar(self) -> None:
        self._cargar_usuarios()
        self._poblar_combo_usuarios(self.combo_usuario, self.var_usuario)
        if self.var_usuario.get():
            self._cargar_usuario()
        else:
            self.app.estado("Crea primero un usuario en la pestaña Usuarios.")

    def _cargar_usuario(self) -> None:
        usuario = self._usuario_seleccionado(self.var_usuario)
        if usuario is None:
            self.app.estado("Selecciona un usuario.", error=True)
            return
        uid = int(usuario["id"])
        self._usuario_actual_id = uid
        asignadas = self._api(self.app.client.listar_asignaciones, uid)
        if asignadas is None:
            return
        self._ids_guardados = {int(x) for x in asignadas}
        self._seleccion_ids = set(self._ids_guardados)
        self._cargar_cuentas()

    def _cargar_cuentas(self) -> None:
        uid = self._usuario_actual_id
        if uid is None:
            usuario = self._usuario_seleccionado(self.var_usuario)
            if usuario is None:
                return
            uid = int(usuario["id"])
            self._usuario_actual_id = uid
        self.app.ocupado(True, "Cargando cuentas…")
        try:
            filas = self._api(
                self.app.client.listar_cuentas,
                busqueda=self.var_busqueda.get().strip(),
                seccion=SECCIONES_ETIQUETA.get(self.var_seccion.get(), ""),
                tier=TIER_OPCIONES.get(self.var_tier.get(), ""),
                solo_con_sesion=bool(self.var_solo_sesion.get()),
                mostrar_pausadas=bool(self.var_pausadas.get()),
                incluir_ids=tuple(sorted(self._ids_guardados)),
            )
        finally:
            self.app.ocupado(False)
        if filas is None:
            return
        self._filas = {int(f["id"]): f for f in filas}
        self._poblar_tabla()
        self.app.estado(f"{len(filas)} cuenta(s) disponibles.")

    def _poblar_tabla(self) -> None:
        self._cargando_seleccion = True
        try:
            _limpiar_tree(self.tree)
            for indice, fila in enumerate(
                sorted(
                    self._filas.values(),
                    key=lambda f: str(
                        f.get("label") or f.get("usuario") or ""
                    ).lower(),
                )
            ):
                cid = int(fila["id"])
                self.tree.insert(
                    "",
                    "end",
                    iid=str(cid),
                    tags=_tag_fila(indice),
                    values=(
                        "✓" if cid in self._seleccion_ids else "",
                        f"@{fila.get('usuario', '')}",
                        fila.get("nombre") or fila.get("handle") or "—",
                        fila.get("seccion") or "Sin sección",
                        TIER_CORTO.get(fila.get("tier") or "", "Sin tier"),
                        "Sí" if fila.get("con_sesion") else "No",
                        "Sí" if fila.get("pausada") else "No",
                        "Sí" if fila.get("activa", True) else "No",
                    ),
                )
            _actualizar_vacio(
                self.tree,
                "No hay cuentas con estos filtros.\n"
                "Ajusta la búsqueda o pulsa «Aplicar filtros».",
            )
            visibles = [
                str(fid)
                for fid in self._filas
                if int(fid) in self._seleccion_ids
            ]
            if visibles:
                self.tree.selection_set(visibles)
        finally:
            self._cargando_seleccion = False
        self._actualizar_resumen()

    def _al_cambiar_seleccion_tabla(self, _evento=None) -> None:
        if self._cargando_seleccion:
            return
        visibles = {int(iid) for iid in self._filas}
        seleccionados = set()
        try:
            for iid in self.tree.selection():
                try:
                    seleccionados.add(int(iid))
                except ValueError:
                    continue
        except tk.TclError:
            return
        self._seleccion_ids = (
            (self._seleccion_ids - visibles) | seleccionados
        )
        visibles_sel = [str(cid) for cid in seleccionados if cid in self._filas]
        self._cargando_seleccion = True
        try:
            for cid in visibles:
                if not self.tree.exists(str(cid)):
                    continue
                self.tree.set(
                    str(cid),
                    "asignada",
                    "✓" if cid in self._seleccion_ids else "",
                )
        finally:
            self._cargando_seleccion = False
        self._actualizar_resumen()

    def _actualizar_resumen(self) -> None:
        total = len(self._seleccion_ids)
        conteo: dict = {}
        sin_sesion = []
        pausadas = []
        for cid in self._seleccion_ids:
            fila = self._filas.get(cid)
            if not fila:
                continue
            codigo = fila.get("seccion") or "Sin sección"
            conteo[codigo] = conteo.get(codigo, 0) + 1
            if not fila.get("con_sesion"):
                sin_sesion.append(fila.get("usuario") or "?")
            if fila.get("pausada"):
                pausadas.append(fila.get("usuario") or "?")
        detalle = ", ".join(
            f"{codigo} {cantidad}"
            for codigo, cantidad in sorted(
                conteo.items(), key=lambda par: (-par[1], par[0])
            )
        )
        texto = f"{total} cuenta(s) seleccionada(s)"
        texto += f" · visibles: {len(self._filas)}"
        if detalle:
            texto += f" · secciones: {detalle}"
        self.lbl_resumen.configure(text=texto)
        avisos = []
        if self._seleccion_ids != self._ids_guardados:
            avisos.append("Cambios sin guardar")
        if sin_sesion:
            avisos.append(
                "Sin sesión: " + ", ".join("@" + u for u in sin_sesion[:8])
                + (" …" if len(sin_sesion) > 8 else "")
            )
        if pausadas:
            avisos.append(
                "Pausadas: " + ", ".join("@" + u for u in pausadas[:8])
                + (" …" if len(pausadas) > 8 else "")
            )
        self.lbl_avisos.configure(text=" · ".join(avisos))

    def _seleccionar_visibles(self) -> None:
        if not self._filas:
            return
        todos = [str(cid) for cid in self._filas]
        self._cargando_seleccion = True
        try:
            self.tree.selection_set(todos)
            for cid in self._filas:
                self.tree.set(str(cid), "asignada", "✓")
        finally:
            self._cargando_seleccion = False
        self._seleccion_ids = set(self._seleccion_ids) | set(self._filas)
        self._actualizar_resumen()

    def _limpiar_seleccion(self) -> None:
        self._cargando_seleccion = True
        try:
            self.tree.selection_remove(*self.tree.selection())
            for cid in self._filas:
                self.tree.set(str(cid), "asignada", "")
        finally:
            self._cargando_seleccion = False
        self._seleccion_ids = set()
        self._actualizar_resumen()

    def _guardar(self) -> None:
        uid = self._usuario_actual_id
        if uid is None:
            self.app.estado("Selecciona un usuario.", error=True)
            return
        ids = sorted(self._seleccion_ids)
        resultado = self._api(
            self.app.client.guardar_asignaciones, uid, ids
        )
        if resultado is None:
            return
        self._ids_guardados = set(ids)
        usuario = self._usuario_seleccionado(self.var_usuario)
        username = (usuario or {}).get("username") or ""
        self._cargar_cuentas()
        self.app.estado(
            f"Cuentas actualizadas para @{username}: "
            f"{resultado.get('total', len(ids))} cuenta(s)."
        )
        self.app.mostrar_banner(
            f"Cuentas actualizadas para @{username}: "
            f"{resultado.get('total', len(ids))} cuenta(s).",
            "ok",
        )

    def _asignar_seccion(self) -> None:
        uid = self._usuario_actual_id
        if uid is None:
            self.app.estado("Selecciona un usuario.", error=True)
            return
        seccion = self.var_seccion_atajo.get()
        resultado = self._api(
            self.app.client.asignar_seccion, uid, seccion
        )
        if resultado is None:
            return
        self.app.estado(
            f"Se agregaron {resultado.get('agregadas', 0)} cuenta(s) de la "
            f"sección {resultado.get('seccion')}. "
            f"Total asignado: {resultado.get('total', 0)}."
        )
        self.app.mostrar_banner(
            f"Se agregaron {resultado.get('agregadas', 0)} cuenta(s) de la "
            f"sección {resultado.get('seccion')}.",
            "ok",
        )
        self._cargar_usuario()


# ---------------------------------------------------------------------------
# Pestana 3: Campana
# ---------------------------------------------------------------------------
class _TabCampana(_BaseTab):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self._config: dict = {}
        self._imagenes: list = []
        self._foto = None
        self._usuario_actual_id = None
        self._origen_config_uid = None
        self._cuentas_asignadas = 0
        self._guardando = False
        self._construir()

    def _construir(self) -> None:
        contenido = tk.Frame(self, bg=theme.FONDO)
        contenido.pack(fill="both", expand=True, padx=12, pady=10)

        cabecera = theme.tarjeta(contenido)
        cabecera.pack(fill="x")
        fila = tk.Frame(cabecera, bg=theme.SUPERFICIE)
        fila.pack(fill="x")
        bloque_usuarios = tk.Frame(fila, bg=theme.SUPERFICIE)
        bloque_usuarios.pack(side="left", fill="x", expand=True)
        fila_titulo_usuarios = tk.Frame(bloque_usuarios, bg=theme.SUPERFICIE)
        fila_titulo_usuarios.pack(fill="x")
        tk.Label(
            fila_titulo_usuarios,
            text="Origen y destinatarios",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(theme.FAMILIA_PREFERIDA, 10, "bold"),
        ).pack(side="left")
        tk.Label(
            fila_titulo_usuarios,
            text="  ·  La config se carga del primero y se aplica a todos los seleccionados (Ctrl/Shift)",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(theme.FAMILIA_PREFERIDA, 9),
        ).pack(side="left")
        self.lst_usuarios = tk.Listbox(
            bloque_usuarios,
            selectmode="extended",
            exportselection=False,
            height=4,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            selectbackground=theme.SELECCION,
            selectforeground=theme.TEXTO,
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            relief="flat",
            font=(theme.FAMILIA_PREFERIDA, 9),
        )
        self.lst_usuarios.pack(fill="x", expand=True, pady=(3, 0))
        self.lst_usuarios.bind(
            "<<ListboxSelect>>", lambda _e: self._actualizar_info_seleccion()
        )
        botones_usuarios = tk.Frame(fila, bg=theme.SUPERFICIE)
        botones_usuarios.pack(side="left", padx=(12, 0), anchor="n")
        self.btn_cargar_cfg = theme.boton_primario(
            botones_usuarios,
            "Cargar configuración",
            self._cargar_config,
            padx=14,
            pady=8,
        )
        self.btn_cargar_cfg.pack(fill="x")
        theme.boton_secundario(
            botones_usuarios,
            "Seleccionar todos",
            self._seleccionar_todos,
            padx=10,
            pady=6,
        ).pack(fill="x", pady=(6, 0))
        theme.boton_secundario(
            botones_usuarios,
            "Limpiar selección",
            self._limpiar_seleccion_usuarios,
            padx=10,
            pady=6,
        ).pack(fill="x", pady=(6, 0))
        self.lbl_usuario_info = theme.etiqueta_campo(
            cabecera, "", color=theme.TEXTO_SEC, wraplength=980, justify="left"
        )
        self.lbl_usuario_info.pack(anchor="w", pady=(6, 0))

        cuerpo = tk.Frame(contenido, bg=theme.FONDO)
        cuerpo.pack(fill="both", expand=True, pady=(8, 0))
        cuerpo.columnconfigure(0, weight=3, uniform="campo")
        cuerpo.columnconfigure(1, weight=2, uniform="campo")
        cuerpo.rowconfigure(0, weight=1)

        izq = theme.tarjeta(cuerpo, padx=14, pady=12)
        izq.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        izq.columnconfigure(0, weight=1)

        theme.etiqueta_seccion(izq, "Configuración de origen").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )
        theme.etiqueta_campo(
            izq, "Hashtags (separados por espacios o comas)", color=theme.TEXTO
        ).grid(row=1, column=0, sticky="w")
        self.var_hashtags = tk.StringVar()
        theme.entrada(izq, self.var_hashtags, ancho=40).grid(
            row=2, column=0, sticky="ew", pady=(2, 6)
        )
        theme.etiqueta_campo(
            izq, "Contexto / tema manual", color=theme.TEXTO
        ).grid(row=3, column=0, sticky="w")
        self.txt_contexto = _entrada_texto(izq, 2)
        self.txt_contexto.grid(row=4, column=0, sticky="nsew", pady=(2, 6))
        theme.etiqueta_campo(
            izq, "Narrativa / trasfondo de noticias (invisible)", color=theme.TEXTO
        ).grid(row=5, column=0, sticky="w")
        self.txt_narrativa = _entrada_texto(izq, 2)
        self.txt_narrativa.grid(row=6, column=0, sticky="nsew", pady=(2, 6))
        theme.etiqueta_campo(
            izq, "URLs ancla (una por línea)", color=theme.TEXTO
        ).grid(row=7, column=0, sticky="w")
        self.txt_urls = _entrada_texto(izq, 3)
        self.txt_urls.grid(row=8, column=0, sticky="nsew", pady=(2, 6))
        theme.etiqueta_campo(
            izq, "Texto base de la cita", color=theme.TEXTO
        ).grid(row=9, column=0, sticky="w")
        self.txt_texto_base = _entrada_texto(izq, 2)
        self.txt_texto_base.grid(row=10, column=0, sticky="nsew", pady=(2, 0))
        for fila_texto in (4, 6, 8, 10):
            izq.rowconfigure(fila_texto, weight=1)

        der = theme.tarjeta(cuerpo, padx=14, pady=12)
        der.grid(row=0, column=1, sticky="nsew")
        der.columnconfigure(0, weight=1)

        pie = tk.Frame(der, bg=theme.SUPERFICIE)
        pie.pack(side="bottom", fill="x", pady=(8, 0))
        fila_guardar = tk.Frame(pie, bg=theme.SUPERFICIE)
        fila_guardar.pack(fill="x")
        self.btn_guardar = theme.boton_primario(
            fila_guardar, "Guardar configuración", self._guardar, padx=16, pady=9
        )
        self.btn_guardar.pack(side="left", fill="x", expand=True)
        self.btn_toggle_preview = theme.boton_secundario(
            fila_guardar,
            "Ver resumen",
            self._alternar_preview_cfg,
            padx=10,
            pady=9,
        )
        self.btn_toggle_preview.pack(side="left", padx=(6, 0))
        self._preview_cfg_visible = False
        self._marco_preview_cfg = tk.Frame(pie, bg=theme.SUPERFICIE)
        self.lbl_preview_cfg = theme.etiqueta_campo(
            self._marco_preview_cfg,
            "",
            color=theme.TEXTO_SEC,
            justify="left",
            wraplength=360,
        )
        self.lbl_preview_cfg.pack(anchor="w", fill="x")

        self.mini = ttk.Notebook(der)
        self.mini.pack(fill="both", expand=True)
        cont_top, self.lienzo_top, interior_top = _panel_desplazable(self.mini)
        cont_rep, self.lienzo_rep, interior_rep = _panel_desplazable(self.mini)
        cont_flota, self.lienzo_flota, self.marco_flota = _panel_desplazable(
            self.mini
        )
        tab_top = interior_top
        tab_rep = interior_rep
        tab_flota = self.marco_flota
        self.mini.add(cont_top, text="Topes e imágenes")
        self.mini.add(cont_rep, text="Reparto de acciones")
        self.mini.add(cont_flota, text="Flota local")

        # ---- Sub-pestana: topes e imagenes ----
        topes = tk.Frame(tab_top, bg=theme.SUPERFICIE)
        topes.pack(fill="x", pady=(8, 0))
        self.var_acciones = tk.StringVar(value="10")
        self.var_pausa = tk.StringVar(value="2")
        self.var_duracion = tk.StringVar(value="60")
        self.var_limite = tk.StringVar(value="49")
        self.var_navegadores = tk.StringVar(value="1")
        definicion = [
            ("Acciones por cuenta", self.var_acciones, 1, 49),
            ("Pausa entre acciones (s)", self.var_pausa, 1, 120),
            ("Duración (min)", self.var_duracion, 10, 240),
            ("Límite diario por cuenta", self.var_limite, 1, 49),
            ("Navegadores simultáneos", self.var_navegadores, 1, 3),
        ]
        for indice, (titulo, variable, desde, hasta) in enumerate(definicion):
            fila_t = tk.Frame(topes, bg=theme.SUPERFICIE)
            fila_t.grid(
                row=indice // 2,
                column=indice % 2,
                sticky="w",
                padx=(0, 14),
                pady=(0, 5),
            )
            theme.etiqueta_campo(fila_t, titulo).pack(anchor="w")
            _spin(fila_t, variable, desde, hasta).pack(anchor="w", pady=(2, 0))

        self.var_ajustes = tk.BooleanVar(value=False)
        self.var_sin_imagenes = tk.BooleanVar(value=True)
        _check(
            tab_top,
            "Permitir que el usuario ajuste estos valores en el ejecutable",
            self.var_ajustes,
        ).pack(anchor="w", pady=(4, 0))
        _check(
            tab_top,
            "No cargar imágenes en el navegador (ahorra datos)",
            self.var_sin_imagenes,
        ).pack(anchor="w", pady=(0, 6))

        theme.etiqueta_campo(
            tab_top, "Imágenes para los posts", color=theme.TEXTO
        ).pack(anchor="w")
        bloque_img = tk.Frame(tab_top, bg=theme.SUPERFICIE)
        bloque_img.pack(fill="x", pady=(3, 6))
        self.lst_imagenes = tk.Listbox(
            bloque_img,
            height=3,
            bg=theme.SUPERFICIE_ALT,
            fg=theme.TEXTO,
            selectbackground=theme.SELECCION,
            selectforeground=theme.TEXTO,
            highlightthickness=1,
            highlightbackground=theme.BORDE,
            relief="flat",
            font=(theme.FAMILIA_PREFERIDA, 9),
            exportselection=False,
        )
        self.lst_imagenes.pack(side="left", fill="both", expand=True)
        self.lst_imagenes.bind(
            "<<ListboxSelect>>", lambda _e: self._mostrar_preview_imagen()
        )
        botones_img = tk.Frame(bloque_img, bg=theme.SUPERFICIE)
        botones_img.pack(side="left", padx=(8, 0), fill="y")
        theme.boton_secundario(
            botones_img, "Agregar…", self._agregar_imagenes, padx=10, pady=5
        ).pack(fill="x")
        theme.boton_secundario(
            botones_img, "Eliminar", self._eliminar_imagen, padx=10, pady=5
        ).pack(fill="x", pady=(4, 0))
        self.lbl_preview = tk.Label(
            tab_top,
            text="",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO_SEC,
            font=(theme.FAMILIA_PREFERIDA, 8),
            height=2,
        )
        self.lbl_preview.pack(anchor="w")

        # ---- Sub-pestana: reparto de acciones ----
        fila_modo = tk.Frame(tab_rep, bg=theme.SUPERFICIE)
        fila_modo.pack(fill="x", pady=(8, 6))
        theme.etiqueta_campo(
            fila_modo, "Modo de reparto", color=theme.TEXTO
        ).pack(side="left", padx=(0, 8))
        self.var_modo_reparto = tk.StringVar(value="Números")
        self._botones_modo: dict = {}
        for etiqueta_modo in ("Números", "Porcentaje"):
            boton_modo = tk.Radiobutton(
                fila_modo,
                text=etiqueta_modo,
                value=etiqueta_modo,
                variable=self.var_modo_reparto,
                command=self._al_cambiar_reparto,
                indicatoron=False,
                width=11,
                bg=theme.SUPERFICIE_ALT,
                fg=theme.TEXTO,
                activebackground=theme.BORDE,
                activeforeground=theme.TEXTO,
                selectcolor=theme.SELECCION,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=theme.BORDE,
                highlightcolor=theme.FOCO,
                takefocus=True,
                cursor="hand2",
                font=(theme.FAMILIA_PREFERIDA, 9, "bold"),
                padx=8,
                pady=5,
            )
            boton_modo.pack(side="left", padx=(0, 4))
            self._botones_modo[etiqueta_modo] = boton_modo

        self.var_rep_posts = tk.StringVar(value="0")
        self.var_rep_cita = tk.StringVar(value="0")
        self.var_rep_rt = tk.StringVar(value="0")
        self.var_rep_comentario = tk.StringVar(value="0")
        self.var_rep_like = tk.StringVar(value="0")
        self.var_rep_img_num = tk.StringVar(value="")
        self.var_rep_prob_img = tk.StringVar(value="100")

        grid_rep = tk.Frame(tab_rep, bg=theme.SUPERFICIE)
        grid_rep.pack(fill="x")
        grid_rep.columnconfigure(0, weight=1, uniform="rep")
        grid_rep.columnconfigure(1, weight=1, uniform="rep")
        campos_rep = [
            ("Posts con hashtag", self.var_rep_posts, 0, 0),
            ("RT con cita", self.var_rep_cita, 0, 1),
            ("RT simple", self.var_rep_rt, 1, 0),
            ("Comentarios", self.var_rep_comentario, 1, 1),
            ("Likes", self.var_rep_like, 2, 0),
        ]
        for titulo, variable, fila_g, col_g in campos_rep:
            cont = tk.Frame(grid_rep, bg=theme.SUPERFICIE)
            cont.grid(
                row=fila_g, column=col_g, sticky="ew", padx=(0, 14), pady=(0, 4)
            )
            theme.etiqueta_campo(cont, titulo).pack(anchor="w")
            _spin(cont, variable, 0, 100, ancho=7).pack(anchor="w", pady=(2, 0))
        cont_img = tk.Frame(grid_rep, bg=theme.SUPERFICIE)
        cont_img.grid(row=2, column=1, sticky="ew", pady=(0, 4))
        theme.etiqueta_campo(cont_img, "Posts con imagen (número)").pack(anchor="w")
        theme.entrada(cont_img, self.var_rep_img_num, ancho=8).pack(
            anchor="w", pady=(2, 0)
        )
        cont_prob = tk.Frame(grid_rep, bg=theme.SUPERFICIE)
        cont_prob.grid(row=3, column=0, sticky="ew", pady=(0, 4))
        theme.etiqueta_campo(cont_prob, "% de posts con imagen").pack(anchor="w")
        _spin(cont_prob, self.var_rep_prob_img, 0, 100, ancho=7).pack(
            anchor="w", pady=(2, 0)
        )
        self.lbl_suma_rep = theme.etiqueta_campo(
            tab_rep, "", color=theme.TEXTO_SEC, wraplength=360, justify="left"
        )
        self.lbl_suma_rep.pack(anchor="w", pady=(4, 2))
        theme.etiqueta_campo(
            tab_rep,
            "Números: acciones de cada tipo por cuenta (el total es la suma). "
            "Porcentaje: % del total de «Acciones por cuenta» (se normaliza si "
            "no suma 100). «Posts con imagen» vacío = usar el %; en modo "
            "Porcentaje solo se usa el %.",
            color=theme.TEXTO_SEC,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(0, 4))

        # ---- Sub-pestana: flota local (seccion + opciones del ejecutable) ----
        theme.etiqueta_seccion(tab_flota, "Flota local por sección").pack(
            anchor="w", pady=(8, 2)
        )
        theme.etiqueta_campo(
            tab_flota,
            "Si no marcas secciones se usa el modo histórico Tier 1. "
            "Marca una o varias secciones para activar toda esa flota local.",
            color=theme.TEXTO_SEC,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))
        self.var_secciones: dict = {}
        bloque_sec = tk.Frame(tab_flota, bg=theme.SUPERFICIE)
        bloque_sec.pack(fill="x")
        for indice, (clave, nombre) in enumerate(SECCIONES.items()):
            var_sec = tk.BooleanVar(value=False)
            self.var_secciones[clave] = var_sec
            _check(
                bloque_sec,
                f"{clave} — {nombre}",
                var_sec,
                comando=self._al_cambiar_reparto,
            ).grid(
                row=indice // 2,
                column=indice % 2,
                sticky="w",
                padx=(0, 14),
                pady=(0, 2),
            )

        self.var_usar_proxy = tk.BooleanVar(value=False)
        self.var_capturar_url = tk.BooleanVar(value=True)
        self.var_dar_like = tk.BooleanVar(value=False)
        self.var_permitir_pausadas = tk.BooleanVar(value=False)
        self.var_proxies_pais = tk.StringVar(value="mexico")
        self.var_esperar_captcha = tk.StringVar(value="0")

        opciones_flota = tk.Frame(tab_flota, bg=theme.SUPERFICIE)
        opciones_flota.pack(fill="x", pady=(8, 0))
        _check(
            opciones_flota,
            "Usar proxies del país",
            self.var_usar_proxy,
            comando=self._al_cambiar_reparto,
        ).pack(anchor="w")
        fila_pais = tk.Frame(opciones_flota, bg=theme.SUPERFICIE)
        fila_pais.pack(fill="x", pady=(2, 4))
        theme.etiqueta_campo(fila_pais, "País de proxies").pack(side="left")
        entrada_pais = theme.entrada(
            fila_pais, self.var_proxies_pais, ancho=12
        )
        entrada_pais.pack(side="left", padx=(8, 0))
        _crear_tooltip(
            entrada_pais,
            "Archivo de proxies por país (p. ej. mexico, usa, espana)",
        )
        _check(
            opciones_flota,
            "Capturar enlace de cada publicación",
            self.var_capturar_url,
            comando=self._al_cambiar_reparto,
        ).pack(anchor="w")
        _check(
            opciones_flota,
            "Dar like al tweet ancla (citas, RT y comentarios)",
            self.var_dar_like,
            comando=self._al_cambiar_reparto,
        ).pack(anchor="w")
        _check(
            opciones_flota,
            "Incluir cuentas pausadas (mantenimiento leve)",
            self.var_permitir_pausadas,
            comando=self._al_cambiar_reparto,
        ).pack(anchor="w")
        fila_captcha = tk.Frame(opciones_flota, bg=theme.SUPERFICIE)
        fila_captcha.pack(fill="x", pady=(4, 0))
        theme.etiqueta_campo(
            fila_captcha, "Esperar captcha manual (s)"
        ).pack(side="left")
        self.spin_esperar_captcha = _spin(
            fila_captcha, self.var_esperar_captcha, 0, 900, ancho=6
        )
        self.spin_esperar_captcha.pack(side="left", padx=(8, 0))

        for variable in (
            self.var_modo_reparto,
            self.var_rep_posts,
            self.var_rep_cita,
            self.var_rep_rt,
            self.var_rep_comentario,
            self.var_rep_like,
            self.var_rep_img_num,
            self.var_rep_prob_img,
            self.var_usar_proxy,
            self.var_capturar_url,
            self.var_dar_like,
            self.var_permitir_pausadas,
            self.var_proxies_pais,
            self.var_esperar_captcha,
        ):
            variable.trace_add("write", lambda *_a: self._al_cambiar_reparto())
        for variable in self.var_secciones.values():
            variable.trace_add("write", lambda *_a: self._al_cambiar_reparto())
        self._actualizar_suma_reparto()
        self._actualizar_preview()
        _vincular_rueda_panel(interior_top, self.lienzo_top)
        _vincular_rueda_panel(interior_rep, self.lienzo_rep)
        _vincular_rueda_panel(self.marco_flota, self.lienzo_flota)

    def _alternar_preview_cfg(self) -> None:
        self._preview_cfg_visible = not bool(self._preview_cfg_visible)
        try:
            if self._preview_cfg_visible:
                self._marco_preview_cfg.pack(fill="x", pady=(6, 0))
                self.btn_toggle_preview.configure(text="Ocultar resumen")
            else:
                self._marco_preview_cfg.pack_forget()
                self.btn_toggle_preview.configure(text="Ver resumen")
        except tk.TclError:
            pass

    # ---------------- datos ----------------
    def _usernames_seleccionados(self) -> set:
        try:
            indices = self.lst_usuarios.curselection()
        except tk.TclError:
            return set()
        salida = set()
        for indice in indices:
            try:
                usuario = self._usuarios[int(indice)]
                salida.add(str(usuario.get("username") or ""))
            except (IndexError, ValueError):
                continue
        return {u for u in salida if u}

    def _poblar_lista_usuarios(self, seleccionar=None) -> None:
        self.lst_usuarios.delete(0, "end")
        for usuario in self._usuarios:
            self.lst_usuarios.insert("end", _etiqueta_usuario(usuario))
        deseados = {str(u) for u in (seleccionar or ()) if u}
        indices = [
            i
            for i, usuario in enumerate(self._usuarios)
            if str(usuario.get("username") or "") in deseados
        ]
        if not indices and self._usuarios:
            indices = [0]
        for indice in indices:
            self.lst_usuarios.selection_set(indice)
        if indices:
            self.lst_usuarios.see(indices[0])

    def _seleccionados(self) -> list:
        try:
            indices = self.lst_usuarios.curselection()
        except tk.TclError:
            return []
        salida = []
        for indice in indices:
            try:
                salida.append(self._usuarios[int(indice)])
            except (IndexError, ValueError):
                continue
        return salida

    def _seleccionar_todos(self) -> None:
        if self._usuarios:
            self.lst_usuarios.selection_set(0, "end")
        self._actualizar_info_seleccion()

    def _limpiar_seleccion_usuarios(self) -> None:
        self.lst_usuarios.selection_clear(0, "end")
        self._actualizar_info_seleccion()

    def recargar(self) -> None:
        previos = self._usernames_seleccionados()
        self._cargar_usuarios()
        self._poblar_lista_usuarios(previos)
        if self._seleccionados():
            self._cargar_config()
        else:
            self.app.estado("No hay usuarios todavía.")

    def _actualizar_info_seleccion(self) -> None:
        etiqueta = getattr(self, "lbl_usuario_info", None)
        if etiqueta is None:
            return
        seleccionados = self._seleccionados()
        if not seleccionados:
            texto = "Selecciona al menos un usuario."
        else:
            nombres = ", ".join(
                "@" + str(u.get("username") or "") for u in seleccionados[:6]
            )
            if len(seleccionados) > 6:
                nombres += f" … (+{len(seleccionados) - 6})"
            texto = (
                f"Destinatarios: {len(seleccionados)} usuario(s) · {nombres}"
            )
            if self._origen_config_uid is not None:
                origen = next(
                    (
                        u
                        for u in seleccionados
                        if int(u.get("id") or 0) == int(self._origen_config_uid)
                    ),
                    None,
                )
                if origen is None:
                    texto += (
                        " · la config cargada se aplicará a los seleccionados"
                    )
                elif len(seleccionados) > 1:
                    texto += (
                        f" · origen: @{origen.get('username')} "
                        f"(se copiará a los demás)"
                    )
        try:
            etiqueta.configure(text=texto)
        except tk.TclError:
            pass

    def _cargar_config(self) -> None:
        seleccionados = self._seleccionados()
        if not seleccionados:
            self.app.estado("Selecciona al menos un usuario.", error=True)
            return
        fuente = seleccionados[0]
        uid = int(fuente["id"])
        config_datos = self._api(self.app.client.obtener_config, uid)
        if config_datos is None:
            return
        asignaciones = self._api(self.app.client.listar_asignaciones, uid)
        self._usuario_actual_id = uid
        self._origen_config_uid = uid
        self._cuentas_asignadas = len(asignaciones or [])
        self._config = config_datos
        self._aplicar_config(config_datos)
        if len(seleccionados) > 1:
            self.lbl_usuario_info.configure(
                text=(
                    f"Se cargó la configuración de @{fuente.get('username')}; "
                    f"al guardar se aplicará a {len(seleccionados)} usuarios."
                )
            )
        else:
            self.lbl_usuario_info.configure(
                text=f"Datos actualizados para @{fuente.get('username')}."
            )
        self.app.estado(
            f"Configuración de @{fuente.get('username')} cargada."
        )

    def _aplicar_config(self, datos: dict) -> None:
        hashtags = datos.get("hashtags") or []
        if isinstance(hashtags, (list, tuple)):
            self.var_hashtags.set(
                " ".join(str(tag) for tag in hashtags if str(tag).strip())
            )
        else:
            self.var_hashtags.set(str(hashtags))
        _set_texto(self.txt_contexto, datos.get("contexto") or "")
        _set_texto(self.txt_narrativa, datos.get("narrativa") or "")
        urls = datos.get("urls") or []
        if isinstance(urls, (list, tuple)):
            _set_texto(self.txt_urls, "\n".join(str(u) for u in urls))
        else:
            _set_texto(self.txt_urls, str(urls))
        _set_texto(self.txt_texto_base, datos.get("texto_base") or "")
        self.var_acciones.set(str(datos.get("acciones_por_cuenta", 10)))
        self.var_pausa.set(str(datos.get("pausa_seg", 2)))
        self.var_duracion.set(str(datos.get("duracion_min", 60)))
        self.var_limite.set(str(datos.get("limite_dia", 49)))
        self.var_navegadores.set(str(datos.get("navegadores", 1)))
        self.var_ajustes.set(bool(datos.get("permitir_ajustes", False)))
        self.var_sin_imagenes.set(bool(datos.get("sin_imagenes", True)))
        modo = str(datos.get("reparto_modo") or "numero").lower()
        self.var_modo_reparto.set(
            "Porcentaje" if modo == "porcentaje" else "Números"
        )
        conteo = datos.get("conteo_por_rol") or {}
        self.var_rep_posts.set(str(conteo.get("hashtags", 0) or 0))
        self.var_rep_cita.set(str(conteo.get("cita", 0) or 0))
        self.var_rep_rt.set(str(conteo.get("rt", 0) or 0))
        self.var_rep_comentario.set(str(conteo.get("comentario", 0) or 0))
        self.var_rep_like.set(str(conteo.get("like", 0) or 0))
        img_cuenta = datos.get("imagenes_por_cuenta", -1)
        img_cuenta = -1 if img_cuenta is None else _entero(img_cuenta, -1)
        self.var_rep_img_num.set("" if img_cuenta < 0 else str(img_cuenta))
        self.var_rep_prob_img.set(
            str(datos.get("probabilidad_imagen", 100))
        )
        secciones_val = datos.get("secciones") or []
        if isinstance(secciones_val, (list, tuple, set)):
            claves_sec = {
                str(item).strip().upper() for item in secciones_val
            }
        else:
            claves_sec = set(
                re.findall(r"[A-Za-z]+", str(secciones_val).upper())
            )
        for clave, var_sec in self.var_secciones.items():
            var_sec.set(clave in claves_sec)
        self.var_usar_proxy.set(bool(datos.get("usar_proxy", False)))
        self.var_proxies_pais.set(
            str(datos.get("proxies_pais") or "mexico").strip().lower()
            or "mexico"
        )
        capturar = datos.get("capturar_url", True)
        self.var_capturar_url.set(
            True if capturar is None else bool(capturar)
        )
        self.var_dar_like.set(bool(datos.get("dar_like", False)))
        self.var_permitir_pausadas.set(
            bool(datos.get("permitir_pausadas", False))
        )
        captcha_seg = datos.get("esperar_captcha_seg", 0)
        captcha_seg = 0 if captcha_seg is None else _entero(captcha_seg, 0)
        self.var_esperar_captcha.set(str(max(0, min(900, captcha_seg))))
        self._imagenes = list(datos.get("imagenes") or [])
        self._refrescar_lista_imagenes()
        self._actualizar_suma_reparto()
        self._actualizar_preview()

    def _refrescar_lista_imagenes(self) -> None:
        try:
            self.lst_imagenes.delete(0, "end")
            for nombre in self._imagenes:
                self.lst_imagenes.insert("end", nombre)
        except tk.TclError:
            pass
        self._foto = None
        try:
            self.lbl_preview.configure(image="", text="")
        except tk.TclError:
            pass

    def _al_cambiar_reparto(self) -> None:
        self._estilizar_modo_reparto()
        self._actualizar_suma_reparto()
        self._actualizar_preview()

    def _estilizar_modo_reparto(self) -> None:
        botones = getattr(self, "_botones_modo", None) or {}
        if not botones:
            return
        try:
            actual = self.var_modo_reparto.get()
        except tk.TclError:
            return
        for etiqueta_modo, boton in botones.items():
            try:
                if etiqueta_modo == actual:
                    boton.configure(
                        bg=theme.SELECCION,
                        fg=theme.ACENTO,
                        highlightbackground=theme.ACENTO,
                    )
                else:
                    boton.configure(
                        bg=theme.SUPERFICIE_ALT,
                        fg=theme.TEXTO,
                        highlightbackground=theme.BORDE,
                    )
            except tk.TclError:
                pass

    def _vista_previa_reparto(self, modo: str, total: int) -> str:
        """Reparto proporcional legible de las acciones por cuenta."""
        try:
            acciones = max(1, min(49, _entero(self.var_acciones.get(), 10)))
        except (TypeError, ValueError):
            acciones = 10
        roles = (
            ("posts", self.var_rep_posts),
            ("citas", self.var_rep_cita),
            ("RT", self.var_rep_rt),
            ("comentarios", self.var_rep_comentario),
            ("likes", self.var_rep_like),
        )
        if total <= 0:
            return ""
        partes = []
        for nombre, variable in roles:
            valor = max(0, _entero(variable.get(), 0))
            if valor <= 0:
                continue
            if modo == "porcentaje":
                pct = valor * 100.0 / total
                aprox = acciones * valor / total
                aprox_txt = (
                    f"{aprox:.0f}" if abs(aprox - round(aprox)) < 0.05
                    else f"{aprox:.1f}"
                )
                partes.append(f"{nombre} {pct:.0f}% ≈ {aprox_txt}")
            else:
                partes.append(f"{nombre} {valor}")
        if not partes:
            return ""
        prefijo = (
            f"De {acciones} acciones por cuenta: "
            if modo == "porcentaje"
            else "Por cuenta: "
        )
        return prefijo + ", ".join(partes)

    def _actualizar_suma_reparto(self) -> None:
        etiqueta = getattr(self, "lbl_suma_rep", None)
        if etiqueta is None:
            return
        modo = (
            "porcentaje"
            if self.var_modo_reparto.get().lower().startswith("porcent")
            else "numero"
        )
        total = sum(
            max(0, _entero(variable.get(), 0))
            for variable in (
                self.var_rep_posts,
                self.var_rep_cita,
                self.var_rep_rt,
                self.var_rep_comentario,
                self.var_rep_like,
            )
        )
        if modo == "porcentaje":
            if total <= 0:
                texto = "Sin valores: se alternan los roles disponibles."
                color = theme.TEXTO_SEC
            elif total == 100:
                texto = "Suma de porcentajes: 100%."
                color = theme.EXITO
            else:
                texto = (
                    f"Suma de porcentajes: {total}% (se normalizará al 100%)."
                )
                color = theme.AVISO
        else:
            texto = (
                f"Total por cuenta: {total} acciones."
                if total > 0
                else "Sin reparto: se usan «Acciones por cuenta» alternando roles."
            )
            color = theme.TEXTO_SEC
        preview = self._vista_previa_reparto(modo, total)
        if preview:
            texto = f"{texto}\n{preview}"
        if modo == "numero" and total > 0:
            img_txt = self.var_rep_img_num.get().strip()
            if img_txt:
                texto += (
                    f"\nPosts con imagen: "
                    f"{max(0, min(49, _entero(img_txt, 0)))} por cuenta."
                )
        try:
            etiqueta.configure(text=texto, fg=color)
        except tk.TclError:
            pass

    def _actualizar_preview(self) -> None:
        etiqueta = getattr(self, "lbl_preview_cfg", None)
        if etiqueta is None:
            return
        hashtags = _normalizar_hashtags(self.var_hashtags.get())
        urls = [
            linea.strip()
            for linea in _texto_widget(self.txt_urls).splitlines()
            if linea.strip().lower().startswith(("http://", "https://"))
        ]
        modo = (
            "porcentaje"
            if self.var_modo_reparto.get().lower().startswith("porcent")
            else "numero"
        )
        variables_rep = [
            ("posts", self.var_rep_posts),
            ("citas", self.var_rep_cita),
            ("RT", self.var_rep_rt),
            ("comentarios", self.var_rep_comentario),
            ("likes", self.var_rep_like),
        ]
        reparto = " · ".join(
            f"{max(0, _entero(variable.get(), 0))} {nombre}"
            for nombre, variable in variables_rep
            if max(0, _entero(variable.get(), 0)) > 0
        )
        if reparto:
            reparto += " (% del total)" if modo == "porcentaje" else " (por cuenta)"
        else:
            reparto = f"alternado ({self.var_acciones.get()} por cuenta)"
        img_txt = self.var_rep_img_num.get().strip()
        if modo == "porcentaje" or not img_txt:
            img_rep = (
                f"{max(0, min(100, _entero(self.var_rep_prob_img.get(), 100)))}% "
                "de posts"
            )
        else:
            img_rep = (
                f"{max(0, min(49, _entero(img_txt, 0)))} post(s) por cuenta"
            )
        lineas = [
            f"Cuentas asignadas: {self._cuentas_asignadas}",
            f"Hashtags: {' '.join(hashtags) if hashtags else '(sin hashtags)'}",
            f"Publicaciones por cuenta: {self.var_acciones.get()}",
            f"Reparto: {reparto}",
            f"Posts con imagen: {img_rep}",
            f"Ventana: {self.var_duracion.get()} min · pausa {self.var_pausa.get()} s",
            f"Límite diario: {self.var_limite.get()} · navegadores: {self.var_navegadores.get()}",
            f"Imágenes de página: {'desactivadas' if self.var_sin_imagenes.get() else 'activadas'}",
            f"Imágenes para publicar: {len(self._imagenes)}",
            f"URLs ancla: {len(urls)}",
            f"Puede ajustar valores: {'sí' if self.var_ajustes.get() else 'no'}",
        ]
        secciones_sel = [
            f"{clave} — {SECCIONES[clave]}"
            for clave in ("CI", "IP", "LIB", "JUS")
            if self.var_secciones[clave].get()
        ]
        pais_proxy = self.var_proxies_pais.get().strip().lower() or "mexico"
        lineas.append(
            "Flota local: "
            + (
                ", ".join(secciones_sel)
                if secciones_sel
                else "Tier 1 (modo histórico)"
            )
        )
        lineas.append(
            "Conexión: "
            + (f"proxies {pais_proxy}" if self.var_usar_proxy.get() else "sin proxy")
            + f" · capturar enlace: {'sí' if self.var_capturar_url.get() else 'no'}"
        )
        lineas.append(
            f"Interacción: like al ancla "
            f"{'sí' if self.var_dar_like.get() else 'no'} · pausadas "
            f"{'incluidas' if self.var_permitir_pausadas.get() else 'excluidas'}"
            f" · espera captcha "
            f"{max(0, min(900, _entero(self.var_esperar_captcha.get(), 0)))} s"
        )
        avisos = []
        if not hashtags:
            avisos.append("Sin hashtags: no podrá publicar posts con hashtag.")
        if not urls:
            avisos.append(
                "Sin URLs ancla: solo podrá publicar posts (no citas ni RT)."
            )
        if self._cuentas_asignadas == 0:
            avisos.append(
                "Sin cuentas asignadas: el ejecutable no abrirá navegador."
            )
        if self.var_usar_proxy.get() and not self.var_proxies_pais.get().strip():
            avisos.append(
                "Proxies activados sin país: escribe p. ej. mexico."
            )
        texto = "\n".join(lineas + ([""] + avisos if avisos else []))
        try:
            etiqueta.configure(
                text=texto,
                fg=theme.AVISO if avisos else theme.TEXTO_SEC,
            )
        except tk.TclError:
            pass

    def _recolectar(self) -> dict:
        def _int(var, defecto, minimo, maximo):
            valor = _entero(var.get(), defecto)
            return max(minimo, min(maximo, valor))

        modo = (
            "porcentaje"
            if self.var_modo_reparto.get().lower().startswith("porcent")
            else "numero"
        )
        maximo_rep = 100 if modo == "porcentaje" else 49
        conteo = {}
        for clave, variable in (
            ("hashtags", self.var_rep_posts),
            ("cita", self.var_rep_cita),
            ("rt", self.var_rep_rt),
            ("comentario", self.var_rep_comentario),
            ("like", self.var_rep_like),
        ):
            valor = max(0, min(maximo_rep, _entero(variable.get(), 0)))
            if valor > 0:
                conteo[clave] = valor
        img_txt = self.var_rep_img_num.get().strip()
        if modo == "porcentaje" or img_txt == "":
            imagenes_por_cuenta = -1
        else:
            imagenes_por_cuenta = max(0, min(49, _entero(img_txt, -1)))
        return {
            "hashtags": self.var_hashtags.get(),
            "contexto": _texto_widget(self.txt_contexto),
            "narrativa": _texto_widget(self.txt_narrativa),
            "urls": _texto_widget(self.txt_urls),
            "texto_base": _texto_widget(self.txt_texto_base),
            "acciones_por_cuenta": _int(self.var_acciones, 10, 1, 49),
            "pausa_seg": _int(self.var_pausa, 2, 1, 120),
            "duracion_min": _int(self.var_duracion, 60, 10, 240),
            "limite_dia": _int(self.var_limite, 49, 1, 49),
            "navegadores": _int(self.var_navegadores, 1, 1, 3),
            "sin_imagenes": bool(self.var_sin_imagenes.get()),
            "imagenes": list(self._imagenes),
            "permitir_ajustes": bool(self.var_ajustes.get()),
            "reparto_modo": modo,
            "conteo_por_rol": conteo,
            "imagenes_por_cuenta": imagenes_por_cuenta,
            "probabilidad_imagen": _int(self.var_rep_prob_img, 100, 0, 100),
            "secciones": [
                clave
                for clave in ("CI", "IP", "LIB", "JUS")
                if bool(self.var_secciones[clave].get())
            ],
            "usar_proxy": bool(self.var_usar_proxy.get()),
            "proxies_pais": (
                self.var_proxies_pais.get().strip().lower() or "mexico"
            )[:20],
            "capturar_url": bool(self.var_capturar_url.get()),
            "dar_like": bool(self.var_dar_like.get()),
            "permitir_pausadas": bool(self.var_permitir_pausadas.get()),
            "esperar_captcha_seg": _int(
                self.var_esperar_captcha, 0, 0, 900
            ),
        }

    def _nombre_usuario_por_uid(self, uid) -> str:
        try:
            objetivo = int(uid)
        except (TypeError, ValueError):
            return ""
        for usuario in self._usuarios:
            try:
                if int(usuario.get("id") or 0) == objetivo:
                    return str(usuario.get("username") or "")
            except (TypeError, ValueError):
                continue
        for usuario in self._seleccionados():
            try:
                if int(usuario.get("id") or 0) == objetivo:
                    return str(usuario.get("username") or "")
            except (TypeError, ValueError):
                continue
        return ""

    def _guardar(self) -> None:
        if self._guardando:
            return
        destinos = self._seleccionados()
        if not destinos:
            self.app.estado("Selecciona al menos un usuario.", error=True)
            return
        if self._origen_config_uid is None:
            self.app.estado(
                "Carga primero la configuración del usuario.", error=True
            )
            return
        datos = self._recolectar()
        origen_uid = int(self._origen_config_uid)
        destinos_info = [
            (int(u["id"]), str(u.get("username") or "")) for u in destinos
        ]
        if len(destinos_info) == 1 and destinos_info[0][0] == origen_uid:
            resultado = self._api(
                self.app.client.guardar_config, origen_uid, datos
            )
            if resultado is None:
                return
            self._config = resultado
            self._aplicar_config(resultado)
            self._origen_config_uid = origen_uid
            self._usuario_actual_id = origen_uid
            self.app.estado(
                f"Configuración guardada para @{destinos_info[0][1]}."
            )
            self.app.mostrar_banner(
                f"Cambios guardados para @{destinos_info[0][1]}.", "ok"
            )
            self._actualizar_info_seleccion()
            return
        hay_copia = any(int(uid_destino) != origen_uid for uid_destino, _ in destinos_info)
        if hay_copia:
            origen_nombre = (
                self._nombre_usuario_por_uid(origen_uid)
                or f"usuario {origen_uid}"
            )
            nombres = ", ".join(
                f"@{username}" for _uid, username in destinos_info[:8]
            )
            if len(destinos_info) > 8:
                nombres += f" … (+{len(destinos_info) - 8})"
            if self._imagenes:
                aviso_img = (
                    f"Se reemplazarán las imágenes de los demás usuarios por "
                    f"las {len(self._imagenes)} imagen(es) de @{origen_nombre}."
                )
            else:
                aviso_img = "Los demás usuarios conservan sus imágenes actuales."
            detalle = (
                f"¿Aplicar la configuración de @{origen_nombre} a "
                f"{len(destinos_info)} usuario(s)?\n\n"
                f"Origen: @{origen_nombre}\n"
                f"Destinatarios: {nombres}\n\n{aviso_img}"
            )
            if not messagebox.askyesno(
                APP_NOMBRE, detalle, parent=self.app.root
            ):
                return
        self._guardando = True
        try:
            self.btn_guardar.configure(state="disabled")
        except tk.TclError:
            pass
        self.app.estado(
            f"Aplicando campaña a {len(destinos_info)} usuario(s)…"
        )
        self.app.mostrar_banner(
            f"Aplicando campaña a {len(destinos_info)} usuario(s)…",
            "info",
            persistente=True,
        )
        origen_uid = int(origen_uid)
        destinos_info = list(destinos_info)
        imagen_origen = list(self._imagenes)
        self.app.tarea(
            lambda: self._aplicar_config_a_usuarios(
                destinos_info, origen_uid, datos, imagen_origen
            ),
            self._guardado_terminado,
        )

    def _aplicar_config_a_usuarios(
        self, destinos_info, origen_uid, datos, imagen_origen
    ) -> dict:
        """Guarda la campana en cada destino (copia imagenes del origen)."""
        cliente = self.app.client
        token = self.app.token
        aplicados = 0
        avisos: list = []
        origen_uid = int(origen_uid)
        imagen_origen = list(imagen_origen or [])
        hay_otros = any(
            int(uid_destino) != origen_uid
            for uid_destino, _username in destinos_info
        )
        # 1) Descargar y validar TODAS las imagenes del origen antes de tocar
        #    las imagenes actuales de cualquier destino.
        contenidos_img: dict = {}
        imagenes_validas = True
        if imagen_origen and hay_otros:
            for nombre_img in imagen_origen:
                try:
                    contenido = cliente.descargar_imagen(
                        token, origen_uid, nombre_img
                    )
                except Exception:
                    contenido = b""
                if not contenido:
                    imagenes_validas = False
                    avisos.append(
                        f"La imagen de origen '{nombre_img}' está vacía o no "
                        "se pudo descargar; se conservan las imágenes "
                        "actuales de los destinos."
                    )
                    break
                if len(contenido) > MAX_BYTES_IMAGEN:
                    imagenes_validas = False
                    avisos.append(
                        f"La imagen de origen '{nombre_img}' supera el límite "
                        "de tamaño; se conservan las imágenes actuales de los "
                        "destinos."
                    )
                    break
                contenidos_img[nombre_img] = contenido
        for uid_destino, username in destinos_info:
            datos_destino = dict(datos)
            if int(uid_destino) == origen_uid:
                datos_destino["imagenes"] = list(imagen_origen)
            else:
                config_destino = cliente.obtener_config(token, uid_destino) or {}
                imagenes_viejas = list(config_destino.get("imagenes") or [])
                if imagen_origen and imagenes_validas:
                    nuevas = set(imagen_origen)
                    subidas: list = []
                    subida_ok = True
                    for nombre_img in imagen_origen:
                        contenido = contenidos_img.get(nombre_img)
                        if not contenido:
                            subida_ok = False
                            break
                        try:
                            res_img = cliente.subir_imagen(
                                token, uid_destino, nombre_img, contenido
                            )
                        except Exception as error:
                            subida_ok = False
                            avisos.append(
                                f"@{username}: no se pudo subir '{nombre_img}' "
                                f"({error}); se conservan sus imágenes actuales."
                            )
                            break
                        if res_img is None:
                            subida_ok = False
                            avisos.append(
                                f"@{username}: no se pudo subir '{nombre_img}'; "
                                "se conservan sus imágenes actuales."
                            )
                            break
                        for aviso in (res_img or {}).get("errores") or []:
                            subida_ok = False
                            avisos.append(f"@{username}: {aviso}")
                        subidas.append(nombre_img)
                    if not subida_ok:
                        for nombre_nuevo in subidas:
                            if nombre_nuevo not in imagenes_viejas:
                                try:
                                    cliente.eliminar_imagen(
                                        token, uid_destino, nombre_nuevo
                                    )
                                except Exception:
                                    pass
                        datos_destino["imagenes"] = list(imagenes_viejas)
                    else:
                        for nombre_viejo in imagenes_viejas:
                            if nombre_viejo not in nuevas:
                                try:
                                    cliente.eliminar_imagen(
                                        token, uid_destino, nombre_viejo
                                    )
                                except Exception:
                                    pass
                        datos_destino["imagenes"] = list(imagen_origen)
                else:
                    datos_destino["imagenes"] = list(imagenes_viejas)
            resultado = cliente.guardar_config(
                token, uid_destino, datos_destino
            )
            if resultado:
                aplicados += 1
        return {
            "aplicados": aplicados,
            "total": len(destinos_info),
            "avisos": avisos,
        }

    def _guardado_terminado(self, resultado, error) -> None:
        self._guardando = False
        try:
            self.btn_guardar.configure(state="normal")
        except tk.TclError:
            pass
        if error is not None:
            self._manejar_error_hilo(error)
            return
        if not resultado:
            self.app.estado("No se pudo guardar la configuración.", error=True)
            return
        avisos = resultado.get("avisos") or []
        aplicados = int(resultado.get("aplicados", 0) or 0)
        total = int(resultado.get("total", 0) or 0)
        self.app.estado(
            f"Campaña aplicada a {resultado.get('aplicados', 0)} de "
            f"{resultado.get('total', 0)} usuario(s)."
            + (f" Avisos: {len(avisos)}" if avisos else "")
        )
        if aplicados >= total and not avisos:
            self.app.mostrar_banner(
                f"Cambios guardados en {aplicados} usuario(s).", "ok"
            )
        elif aplicados >= total:
            self.app.mostrar_banner(
                f"Cambios guardados en {aplicados} usuario(s) · "
                f"avisos: {len(avisos)}. Revisa el detalle.",
                "aviso",
                persistente=True,
            )
        else:
            self.app.mostrar_banner(
                f"Se aplicaron {aplicados} de {total} cambios · "
                "revisa los avisos.",
                "aviso",
                persistente=True,
            )
        if avisos:
            messagebox.showwarning(
                APP_NOMBRE,
                "Avisos al aplicar la campaña:\n\n" + "\n".join(avisos[:10]),
                parent=self.app.root,
            )
        if self._origen_config_uid is not None:
            self._refrescar_config_silencioso()

    def _refrescar_config_silencioso(self) -> None:
        uid = self._origen_config_uid
        if uid is None:
            return
        config_datos = self._api(self.app.client.obtener_config, int(uid))
        if config_datos is None:
            return
        self._config = config_datos
        self._aplicar_config(config_datos)

    def _agregar_imagenes(self) -> None:
        uid = self._origen_config_uid
        if uid is None:
            self.app.estado("Selecciona y carga un usuario primero.", error=True)
            return
        rutas = filedialog.askopenfilenames(
            parent=self.app.root,
            title="Seleccionar imágenes",
            filetypes=[
                ("Imágenes", "*.png *.jpg *.jpeg *.webp"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not rutas:
            return
        errores = []
        subidas = 0
        self.app.estado("Subiendo imágenes…")
        try:
            self.app.root.config(cursor="watch")
            self.app.root.update_idletasks()
        except tk.TclError:
            pass
        try:
            for ruta in rutas:
                nombre = os.path.basename(ruta)
                extension = os.path.splitext(nombre)[1].lower()
                if extension not in EXT_IMAGENES:
                    errores.append(f"{nombre}: formato no permitido.")
                    continue
                try:
                    tamano = os.path.getsize(ruta)
                    if tamano > MAX_BYTES_IMAGEN:
                        errores.append(f"{nombre}: supera el límite de tamaño.")
                        continue
                    with open(ruta, "rb") as archivo:
                        contenido = archivo.read()
                except OSError:
                    errores.append(f"{nombre}: no se pudo leer.")
                    continue
                self.app.estado(f"Subiendo {nombre}…")
                resultado = self._api(
                    self.app.client.subir_imagen, uid, nombre, contenido
                )
                if resultado is None:
                    errores.append(f"{nombre}: no se pudo subir.")
                    continue
                subidas += 1
                for aviso in resultado.get("errores") or []:
                    errores.append(str(aviso))
        finally:
            try:
                self.app.root.config(cursor="")
            except tk.TclError:
                pass
        if subidas:
            config_datos = self._api(self.app.client.obtener_config, uid)
            if config_datos is not None:
                self._imagenes = list(config_datos.get("imagenes") or [])
                self._refrescar_lista_imagenes()
                self._actualizar_preview()
        self.app.estado(
            f"{subidas} imagen(es) subida(s)."
            + (f" Avisos: {len(errores)}" if errores else "")
        )
        if errores:
            messagebox.showwarning(
                APP_NOMBRE,
                "Algunas imágenes no se pudieron subir:\n\n"
                + "\n".join(errores[:10]),
                parent=self.app.root,
            )

    def _eliminar_imagen(self) -> None:
        uid = self._origen_config_uid
        if uid is None:
            return
        try:
            indices = list(self.lst_imagenes.curselection())
        except tk.TclError:
            indices = []
        if not indices:
            self.app.estado("Selecciona una imagen de la lista.", error=True)
            return
        nombre = self.lst_imagenes.get(indices[0])
        if not messagebox.askyesno(
            APP_NOMBRE,
            f"¿Eliminar la imagen '{nombre}'?",
            parent=self.app.root,
        ):
            return
        resultado = self._api(self.app.client.eliminar_imagen, uid, nombre)
        if resultado is None:
            return
        config_datos = self._api(self.app.client.obtener_config, uid)
        if config_datos is not None:
            self._config = config_datos
            self._imagenes = list(config_datos.get("imagenes") or [])
            self._refrescar_lista_imagenes()
            self._actualizar_preview()
        self.app.estado(f"Imagen '{nombre}' eliminada.")

    def _mostrar_preview_imagen(self) -> None:
        uid = self._origen_config_uid
        if uid is None:
            return
        try:
            indices = list(self.lst_imagenes.curselection())
        except tk.TclError:
            indices = []
        if not indices:
            return
        nombre = self.lst_imagenes.get(indices[0])
        datos = self._api(self.app.client.descargar_imagen, uid, nombre)
        if not datos:
            return
        try:
            import io

            from PIL import Image, ImageTk

            imagen = Image.open(io.BytesIO(datos))
            imagen.thumbnail((150, 100))
            self._foto = ImageTk.PhotoImage(imagen)
            self.lbl_preview.configure(image=self._foto, text="", height=0)
        except Exception:
            self._foto = None
            try:
                self.lbl_preview.configure(
                    image="", text=f"{nombre} ({_mb(len(datos))})", height=2
                )
            except tk.TclError:
                pass


# ---------------------------------------------------------------------------
# Pestana 4: Actividad / Seguridad
# ---------------------------------------------------------------------------
class _TabActividad(_BaseTab):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self._map_usuarios: dict = {}
        self._construir()

    def _construir(self) -> None:
        contenido = tk.Frame(self, bg=theme.FONDO)
        contenido.pack(fill="both", expand=True, padx=12, pady=10)

        filtros = theme.tarjeta(contenido)
        filtros.pack(fill="x")
        fila = tk.Frame(filtros, bg=theme.SUPERFICIE)
        fila.pack(fill="x")
        theme.etiqueta_campo(
            fila, "Usuario", color=theme.TEXTO
        ).pack(side="left", padx=(0, 6))
        self.var_usuario = tk.StringVar(value="Todos")
        self.combo_usuario = ttk.Combobox(
            fila, textvariable=self.var_usuario, state="readonly", width=28
        )
        self.combo_usuario.pack(side="left", padx=(0, 12))
        theme.etiqueta_campo(
            fila, "Tipo", color=theme.TEXTO
        ).pack(side="left", padx=(0, 6))
        self.var_tipo = tk.StringVar(value="Todos")
        self.combo_tipo = ttk.Combobox(
            fila, textvariable=self.var_tipo, state="readonly", width=22
        )
        self.combo_tipo.pack(side="left", padx=(0, 12))
        theme.boton_primario(
            fila, "Filtrar", self._cargar_eventos, padx=12, pady=7
        ).pack(side="left")
        theme.boton_secundario(
            fila, "Refrescar", self.recargar, padx=12, pady=7
        ).pack(side="left", padx=(8, 0))

        # Zona de peligro separada del resto de acciones.
        peligro = tk.Frame(
            contenido,
            bg=theme.SUPERFICIE,
            highlightbackground=theme.PELIGRO,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        peligro.pack(side="bottom", fill="x", pady=(8, 0))
        fila_titulo_p = tk.Frame(peligro, bg=theme.SUPERFICIE)
        fila_titulo_p.pack(fill="x")
        tk.Label(
            fila_titulo_p,
            text="Zona de peligro",
            bg=theme.SUPERFICIE,
            fg=theme.PELIGRO,
            font=(theme.FAMILIA_PREFERIDA, 10, "bold"),
        ).pack(side="left")
        theme.etiqueta_campo(
            fila_titulo_p,
            "Invalida los tokens de todos los usuarios (deberán entrar de nuevo).",
            color=theme.TEXTO_SEC,
        ).pack(side="left", padx=(10, 0))
        fila_acc = tk.Frame(peligro, bg=theme.SUPERFICIE)
        fila_acc.pack(fill="x", pady=(6, 0))
        theme.boton_peligro(
            fila_acc, "Revocar TODAS las sesiones", self._revocar_todas,
            padx=14, pady=8,
        ).pack(side="left")

        conexion = theme.tarjeta(contenido, padx=14, pady=10)
        conexion.pack(side="bottom", fill="x", pady=(8, 0))
        fila_url = tk.Frame(conexion, bg=theme.SUPERFICIE)
        fila_url.pack(fill="x")
        theme.etiqueta_campo(
            fila_url, "URL del API", color=theme.TEXTO
        ).pack(side="left", padx=(0, 8))
        self.var_url = tk.StringVar(value=config.api_url() or "(sin configurar)")
        entrada_url = theme.entrada(fila_url, self.var_url, ancho=54)
        entrada_url.configure(state="disabled")
        entrada_url.pack(side="left", fill="x", expand=True)

        self.tree = _tabla(
            contenido,
            [
                ("fecha", "Fecha", 130),
                ("usuario", "Usuario", 130),
                ("tipo", "Tipo", 170),
                ("detalle", "Detalle", 620),
            ],
            alto=8,
        )

    def recargar(self) -> None:
        self.app.ocupado(True, "Cargando eventos…")
        try:
            usuarios = self._cargar_usuarios()
            self._map_usuarios = {"Todos": None}
            etiquetas = ["Todos"]
            for usuario in usuarios:
                etiqueta = _etiqueta_usuario(usuario)
                etiquetas.append(etiqueta)
                self._map_usuarios[etiqueta] = int(usuario["id"])
            actual = self.var_usuario.get()
            try:
                self.combo_usuario.configure(values=etiquetas)
                self.var_usuario.set(actual if actual in etiquetas else "Todos")
            except tk.TclError:
                pass
            tipos = self._api(self.app.client.tipos_evento) or []
            opciones_tipo = ["Todos"] + [str(t) for t in tipos]
            actual_tipo = self.var_tipo.get()
            try:
                self.combo_tipo.configure(values=opciones_tipo)
                self.var_tipo.set(
                    actual_tipo if actual_tipo in opciones_tipo else "Todos"
                )
            except tk.TclError:
                pass
        finally:
            self.app.ocupado(False)
        self._cargar_eventos()

    def _cargar_eventos(self) -> None:
        usuario_id = self._map_usuarios.get(self.var_usuario.get())
        tipo = "" if self.var_tipo.get() == "Todos" else self.var_tipo.get()
        self.app.ocupado(True, "Cargando eventos…")
        try:
            eventos = self._api(
                self.app.client.listar_eventos, usuario_id, tipo, 50
            )
        finally:
            self.app.ocupado(False)
        if eventos is None:
            return
        _limpiar_tree(self.tree)
        for indice, evento in enumerate(eventos):
            self.tree.insert(
                "",
                "end",
                tags=_tag_fila(indice),
                values=(
                    evento.get("fecha") or "—",
                    evento.get("usuario") or "—",
                    evento.get("tipo") or "—",
                    evento.get("detalle") or "",
                ),
            )
        _actualizar_vacio(
            self.tree,
            "No hay eventos con estos filtros.\n"
            "Prueba con «Todos» o pulsa «Refrescar».",
        )
        self.app.estado(f"{len(eventos)} evento(s).")

    def _revocar_todas(self) -> None:
        if not messagebox.askyesno(
            APP_NOMBRE,
            "¿Revocar TODAS las sesiones de todos los usuarios del APP?\n\n"
            "Deberán iniciar sesión de nuevo. No cambia contraseñas.",
            parent=self.app.root,
        ):
            return
        resultado = self._api(self.app.client.revocar_todas)
        if resultado is None:
            return
        self.app.estado(
            f"Sesiones revocadas en {resultado.get('total', 0)} usuario(s)."
        )
        self.app.mostrar_banner(
            f"Sesiones revocadas en {resultado.get('total', 0)} usuario(s).",
            "ok",
        )
        self._cargar_eventos()


# ---------------------------------------------------------------------------
# Pestana 5: Ejecutable / Actualizaciones
# ---------------------------------------------------------------------------
class _TabReleases(_BaseTab):
    def __init__(self, padre, app):
        super().__init__(padre, app)
        self._releases = []
        self._versiones = dict(VERSIONES_DEFECTO)
        self._zip_path = ""
        self._operacion = False
        self._app_actual = "mwx_app"
        self._construir()

    def _construir(self) -> None:
        contenido = tk.Frame(self, bg=theme.FONDO)
        contenido.pack(fill="both", expand=True, padx=12, pady=10)

        filtros = theme.tarjeta(contenido)
        filtros.pack(fill="x")
        fila = tk.Frame(filtros, bg=theme.SUPERFICIE)
        fila.pack(fill="x")
        theme.etiqueta_campo(fila, "Aplicación").pack(side="left", padx=(0, 6))
        self.var_app = tk.StringVar(value="MWX APP")
        self.combo_app = ttk.Combobox(
            fila,
            textvariable=self.var_app,
            state="readonly",
            values=list(APLICACIONES.keys()),
            width=20,
        )
        self.combo_app.pack(side="left", padx=(0, 14))
        self.combo_app.bind("<<ComboboxSelected>>", lambda _e: self._cambio_app())
        theme.etiqueta_campo(fila, "Plataforma").pack(side="left", padx=(0, 6))
        self.var_plataforma = tk.StringVar(value="Windows (.exe)")
        self.combo_plataforma = ttk.Combobox(
            fila,
            textvariable=self.var_plataforma,
            state="readonly",
            values=list(PLATAFORMAS.keys()),
            width=28,
        )
        self.combo_plataforma.pack(side="left", padx=(0, 14))
        self.combo_plataforma.bind(
            "<<ComboboxSelected>>", lambda _e: self._cambio_plataforma()
        )
        theme.boton_secundario(
            fila, "Consultar", self._consultar, padx=12, pady=7
        ).pack(side="left")

        info = theme.tarjeta(contenido)
        info.pack(fill="x", pady=(8, 0))
        fila_info = tk.Frame(info, bg=theme.SUPERFICIE)
        fila_info.pack(fill="x")
        tk.Label(
            fila_info,
            text="Descargar release",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(theme.FAMILIA_PREFERIDA, 11, "bold"),
        ).pack(side="left")
        theme.etiqueta_campo(
            fila_info,
            "  ·  Último ZIP publicado para la app y plataforma elegidas",
            color=theme.TEXTO_SEC,
        ).pack(side="left")
        self.lbl_info = tk.Label(
            info,
            text="Sin releases consultados.",
            bg=theme.SUPERFICIE,
            fg=theme.TEXTO,
            font=(theme.FAMILIA_PREFERIDA, 10, "bold"),
            anchor="w",
            justify="left",
        )
        self.lbl_info.pack(anchor="w", pady=(6, 0))
        self.lbl_notas = theme.etiqueta_campo(
            info, "", color=theme.TEXTO_SEC, wraplength=980, justify="left"
        )
        self.lbl_notas.pack(anchor="w", pady=(3, 0))
        self.btn_descargar = theme.boton_secundario(
            info, "Descargar último ZIP…", self._descargar, padx=14, pady=7
        )
        self.btn_descargar.pack(anchor="w", pady=(6, 0))
        _crear_tooltip(
            self.btn_descargar,
            "Guarda en tu equipo el ZIP del último release publicado",
        )

        publicar = theme.tarjeta(contenido)
        publicar.pack(side="bottom", fill="x", pady=(8, 0))
        theme.etiqueta_seccion(publicar, "Publicar release").pack(anchor="w")
        theme.etiqueta_campo(
            publicar,
            "Windows y Mac se publican por separado (se conservan los 2 más "
            "recientes por app/plataforma).",
            color=theme.TEXTO_SEC,
        ).pack(anchor="w", pady=(2, 6))

        fila_zip = tk.Frame(publicar, bg=theme.SUPERFICIE)
        fila_zip.pack(fill="x")
        theme.boton_secundario(
            fila_zip, "Seleccionar ZIP…", self._seleccionar_zip, padx=12, pady=6
        ).pack(side="left")
        self.lbl_archivo = theme.etiqueta_campo(
            fila_zip, "Ningún archivo seleccionado.", color=theme.TEXTO_SEC
        )
        self.lbl_archivo.pack(side="left", padx=(10, 0))

        fila_version = tk.Frame(publicar, bg=theme.SUPERFICIE)
        fila_version.pack(fill="x", pady=(6, 0))
        cont_version = tk.Frame(fila_version, bg=theme.SUPERFICIE)
        cont_version.pack(side="left")
        theme.etiqueta_campo(cont_version, "Versión del release").pack(anchor="w")
        self.var_version = tk.StringVar()
        theme.entrada(cont_version, self.var_version, ancho=22).pack(
            anchor="w", pady=(2, 0)
        )
        self.var_obligatorio = tk.BooleanVar(value=True)
        _check(
            fila_version,
            "Obligatoria (bloquea la app hasta actualizar)",
            self.var_obligatorio,
        ).pack(side="left", padx=(18, 0), pady=(14, 0))
        cont_notas = tk.Frame(fila_version, bg=theme.SUPERFICIE)
        cont_notas.pack(side="left", padx=(18, 0), fill="x", expand=True)
        theme.etiqueta_campo(cont_notas, "Notas (opcional)").pack(anchor="w")
        self.txt_notas = _entrada_texto(cont_notas, 2)
        self.txt_notas.pack(fill="x", pady=(2, 0))

        fila_publicar = tk.Frame(publicar, bg=theme.SUPERFICIE)
        fila_publicar.pack(fill="x", pady=(8, 0))
        self.btn_publicar = theme.boton_primario(
            fila_publicar, "Publicar release", self._publicar, padx=16, pady=8
        )
        self.btn_publicar.pack(side="left")
        _crear_tooltip(
            self.btn_publicar,
            "Sube el ZIP seleccionado como release de la app y plataforma",
        )
        self.lbl_operacion = theme.etiqueta_campo(
            fila_publicar, "", color=theme.ACENTO
        )
        self.lbl_operacion.pack(side="left", padx=(12, 0))
        self.progress = ttk.Progressbar(
            fila_publicar, mode="indeterminate", length=120
        )

        self.tree = _tabla(
            contenido,
            [
                ("version", "Versión", 120),
                ("plataforma", "Plataforma", 150),
                ("obligatorio", "Obligatoria", 85),
                ("tamano", "Tamaño", 80),
                ("fecha", "Fecha", 100),
                ("sha256", "sha256", 110),
                ("filename", "Archivo", 220),
            ],
            alto=4,
        )

    # ---------------- datos ----------------
    def recargar(self) -> None:
        self._consultar()

    def _app_actual_clave(self) -> str:
        return APLICACIONES.get(self.var_app.get(), "mwx_app")

    def _plataforma_actual_clave(self) -> str:
        return PLATAFORMAS.get(self.var_plataforma.get(), "windows")

    def _cambio_app(self) -> None:
        self._app_actual = self._app_actual_clave()
        if self._app_actual == "mwx_app":
            try:
                self.combo_plataforma.configure(state="readonly")
            except tk.TclError:
                pass
        else:
            try:
                self.combo_plataforma.configure(state="disabled")
            except tk.TclError:
                pass
        self._prellenar_version()
        self._consultar()

    def _cambio_plataforma(self) -> None:
        self._prellenar_version()
        self._consultar()

    def _prellenar_version(self) -> None:
        app = self._app_actual_clave()
        base = self._versiones.get(app) or ""
        if app == "mwx_app":
            plataforma = self._plataforma_actual_clave()
            if plataforma == "mac-arm64" and base and "-mac-arm64" not in base:
                base = f"{base}-mac-arm64"
            elif plataforma == "mac-intel" and base and "-mac-intel" not in base:
                base = f"{base}-mac-intel"
        self.var_version.set(base)

    def _consultar(self) -> None:
        app = self._app_actual_clave()
        plataforma = self._plataforma_actual_clave() if app == "mwx_app" else ""
        self.app.ocupado(True, "Consultando releases…")
        try:
            datos = self._api(
                self.app.client.listar_releases, app, plataforma, 20
            )
        finally:
            self.app.ocupado(False)
        if datos is None:
            return
        self._releases = list(datos.get("releases") or [])
        version_actual = str(datos.get("version_actual") or "")
        if version_actual:
            self._versiones[app] = version_actual
            # El valor de la API manda: no dejar una version precargada obsoleta.
            self._prellenar_version()
        elif not self.var_version.get().strip():
            self._prellenar_version()
        self._poblar_tabla()
        if self._releases:
            ultimo = self._releases[0]
            self.lbl_info.configure(
                text=(
                    f"Último release: {ultimo.get('version')} · "
                    f"publicado {_fecha_legible(ultimo.get('fecha'))} · "
                    f"{_mb(ultimo.get('tamano'))} · "
                    f"{'obligatorio' if ultimo.get('obligatorio') else 'opcional'}"
                )
            )
            self.lbl_notas.configure(
                text=(
                    f"Notas: {ultimo.get('notas')}"
                    if ultimo.get("notas")
                    else f"Archivo: {ultimo.get('filename') or '—'}"
                )
            )
        else:
            self.lbl_info.configure(
                text="Todavía no hay releases publicados para esta selección."
            )
            self.lbl_notas.configure(text="")
        self.app.estado(f"{len(self._releases)} release(s) de {self.var_app.get()}.")

    def _poblar_tabla(self) -> None:
        _limpiar_tree(self.tree)
        for indice, release in enumerate(self._releases):
            version = str(release.get("version") or "")
            plataforma_app = "MWX APP"
            try:
                from_version = version.lower()
                if from_version.startswith("branding") or "branding" in from_version:
                    plataforma_app = "MWX BRANDING"
                elif "coordinador" in from_version:
                    plataforma_app = "MWX COORDINADOR"
                elif "mac-arm64" in from_version or "mac_arm64" in from_version:
                    plataforma_app = "macOS arm64"
                elif "mac-intel" in from_version or "mac_intel" in from_version:
                    plataforma_app = "macOS Intel"
                elif "mac" in from_version:
                    plataforma_app = "macOS"
                else:
                    plataforma_app = "Windows"
            except Exception:
                pass
            self.tree.insert(
                "",
                "end",
                tags=_tag_fila(indice),
                values=(
                    version,
                    plataforma_app,
                    "Sí" if release.get("obligatorio") else "No",
                    _mb(release.get("tamano")),
                    _fecha_legible(release.get("fecha")),
                    str(release.get("sha256") or "")[:12],
                    release.get("filename") or "—",
                ),
            )
        _actualizar_vacio(
            self.tree,
            "Sin releases publicados para esta app y plataforma.\n"
            "Elige un ZIP y publica el primero en el panel inferior.",
        )

    def _seleccionar_zip(self) -> None:
        ruta = filedialog.askopenfilename(
            parent=self.app.root,
            title="Seleccionar ZIP del ejecutable",
            filetypes=[("ZIP", "*.zip")],
        )
        if not ruta:
            return
        try:
            tamano = os.path.getsize(ruta)
        except OSError:
            self.app.estado("No se pudo leer el archivo.", error=True)
            return
        if tamano > MAX_BYTES_ZIP:
            self.app.estado("El ZIP supera el límite de 150 MB.", error=True)
            return
        self._zip_path = ruta
        self.lbl_archivo.configure(
            text=f"{os.path.basename(ruta)} · {_mb(tamano)}"
        )

    def _publicar(self) -> None:
        if self._operacion:
            return
        app = self._app_actual_clave()
        if not self._zip_path or not os.path.isfile(self._zip_path):
            self.app.estado("Selecciona un ZIP primero.", error=True)
            return
        version = self.var_version.get().strip()
        if not version:
            self.app.estado("Escribe una versión para el release.", error=True)
            return
        nombre = os.path.basename(self._zip_path)
        if app == "mwx_app":
            plataforma = self._plataforma_actual_clave()
            aviso = _validar_nombre_plataforma(nombre, plataforma)
            if not aviso:
                aviso = _validar_version_plataforma(version, plataforma)
            if aviso:
                self.app.estado(aviso, error=True)
                messagebox.showwarning(APP_NOMBRE, aviso, parent=self.app.root)
                return
        obligatorio = bool(self.var_obligatorio.get())
        notas = _texto_widget(self.txt_notas)
        etiqueta_app = self.var_app.get()
        detalle = (
            f"¿Publicar {etiqueta_app} {version}?\n\n"
            f"Archivo: {nombre}\n"
            + (
                "Marcada como OBLIGATORIA: las apps se bloquean hasta actualizar."
                if obligatorio and app == "mwx_app"
                else "Se publicará para descarga."
            )
        )
        if not messagebox.askyesno(APP_NOMBRE, detalle, parent=self.app.root):
            return
        self._iniciar_operacion("Publicando release…")
        ruta = self._zip_path

        def _trabajo():
            with open(ruta, "rb") as archivo:
                datos = archivo.read()
            return self.app.client.publicar_release(
                self.app.token,
                app,
                version,
                obligatorio,
                notas,
                nombre,
                datos,
            )

        self.app.tarea(_trabajo, self._publicar_terminado)

    def _publicar_terminado(self, resultado, error) -> None:
        self._detener_operacion()
        if error is not None:
            self._manejar_error_hilo(error)
            return
        if not resultado:
            self.app.estado("No se pudo publicar el release.", error=True)
            return
        self.app.estado(
            f"Release publicado: v{resultado.get('version')} · "
            f"{_mb(resultado.get('tamano'))} · "
            f"sha256 {str(resultado.get('sha256'))[:12]}…"
        )
        self.app.mostrar_banner(
            f"Release publicado: v{resultado.get('version')}.", "ok"
        )
        self._zip_path = ""
        self.lbl_archivo.configure(text="Ningún archivo seleccionado.")
        _set_texto(self.txt_notas, "")
        self._consultar()

    def _descargar(self) -> None:
        if self._operacion:
            return
        if not self._releases:
            self.app.estado("No hay releases para descargar.", error=True)
            return
        ultimo = self._releases[0]
        version = str(ultimo.get("version") or "")
        if not version:
            return
        nombre = str(ultimo.get("filename") or f"{version}.zip")
        ruta = filedialog.asksaveasfilename(
            parent=self.app.root,
            title="Guardar release",
            initialfile=nombre,
            defaultextension=".zip",
            filetypes=[("ZIP", "*.zip")],
        )
        if not ruta:
            return
        self._iniciar_operacion(f"Descargando {version}…")

        def _trabajo():
            contenido, nombre_real = self.app.client.descargar_release(
                self.app.token, version
            )
            with open(ruta, "wb") as archivo:
                archivo.write(contenido)
            return (ruta, len(contenido), nombre_real)

        self.app.tarea(_trabajo, self._descargar_terminado)

    def _descargar_terminado(self, resultado, error) -> None:
        self._detener_operacion()
        if error is not None:
            self._manejar_error_hilo(error)
            return
        ruta, tamano, _nombre = resultado or ("", 0, "")
        self.app.estado(f"Release guardado en {ruta} ({_mb(tamano)}).")
        self.app.mostrar_banner(
            f"Release guardado en {ruta} ({_mb(tamano)}).", "ok"
        )

    def _manejar_error_hilo(self, error) -> None:
        if isinstance(error, SesionExpiradaError):
            self.app.sesion_expirada()
            return
        self.app.estado(mensaje_error(error), error=True)

    def _iniciar_operacion(self, texto: str) -> None:
        self._operacion = True
        self.lbl_operacion.configure(text=texto)
        try:
            self.progress.pack(side="right")
            self.progress.start(12)
            self.btn_publicar.configure(state="disabled")
            self.btn_descargar.configure(state="disabled")
        except tk.TclError:
            pass

    def _detener_operacion(self) -> None:
        self._operacion = False
        try:
            self.progress.stop()
            self.progress.pack_forget()
            self.btn_publicar.configure(state="normal")
            self.btn_descargar.configure(state="normal")
            self.lbl_operacion.configure(text="")
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------
# Ejecucion
# ---------------------------------------------------------------------------
def ejecutar_app() -> None:
    _activar_dpi_awareness()
    root = tk.Tk()
    CoordinadorApp(root)
    root.mainloop()
