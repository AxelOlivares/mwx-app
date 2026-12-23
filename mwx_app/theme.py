# -*- coding: utf-8 -*-
"""Sistema visual MWX para Tkinter (dark editorial, sin neon).

Tokens y helpers compartidos por los ejecutables (`mwx_app`, `mwx_branding`
y `mwx_coordinador`) para que se vean coherentes con el dashboard web y con
`docs/specs/executables-redesign.md` / `docs/specs/ui-redesign.md`: una sola
accion primaria por bloque, botones de alto comodo, foco visible 2 px y
estados legibles que no dependen solo del color.

Todo el estilo ttk se centraliza en `aplicar_tema()`. Los helpers existentes
(`tarjeta`, `separador`, `etiqueta_campo`, `etiqueta_seccion`, `entrada`,
`chip`, `boton`, `boton_primario`, `boton_secundario`, `boton_peligro`,
`boton_exito`, `alternar_boton`) conservan su firma para no romper a las
otras aplicaciones; los nuevos se agregan al final.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# --- Paleta ---------------------------------------------------------------
FONDO = "#0B0F14"
SUPERFICIE = "#111821"
SUPERFICIE_ALT = "#16202B"
BORDE = "#243241"
TEXTO = "#E9EFF6"
TEXTO_SEC = "#9BA9B8"
ACENTO = "#2DD4BF"
ACENTO_HOVER = "#5EEAD4"
TINTA_ACENTO = "#04211D"
SECUNDARIO = "#8B7CF6"
SECUNDARIO_HOVER = "#A99BFA"
EXITO = "#34D399"
EXITO_HOVER = "#6EE7B7"
PELIGRO = "#F87171"
PELIGRO_HOVER = "#FCA5A5"
AVISO = "#FBBF24"
ERROR = PELIGRO
FOCO = "#5EEAD4"

TINTA_EXITO = "#06251B"
TINTA_PELIGRO = "#2A0A0A"
TEXTO_DESHABILITADO = "#7E8C9A"
SELECCION = "#173F39"

# Fondos tenues para banners/chips (contraste AA con su texto).
FONDO_EXITO = "#0E2A20"
FONDO_ERROR = "#2A1516"
FONDO_AVISO = "#2B2410"
FONDO_INFO = "#132230"

# --- Espaciado y dimensiones ---------------------------------------------
ESP_4 = 4
ESP_8 = 8
ESP_12 = 12
ESP_16 = 16
ESP_24 = 24
ESP_32 = 32
ALTO_ACCION = 42
ALTO_CAMPO = 40
FILA_TABLA = 36

# --- Tipografia -----------------------------------------------------------
FAMILIA_PREFERIDA = "Segoe UI"
TAMANO_CUERPO = 10
TAMANO_CAPTION = 9
TAMANO_SECCION = 12
TAMANO_TITULO = 24
TAMANO_METRICA = 26

_FAMILIA_ACTIVA = FAMILIA_PREFERIDA


def elegir_familia(root: tk.Misc) -> str:
    """Elige una sans del sistema legible en Windows, macOS y Linux."""
    try:
        disponibles = set(tkfont.families(root))
    except tk.TclError:
        disponibles = set()
    candidatas: list[str] = []
    if sys.platform == "darwin":
        try:
            sistema = tkfont.nametofont("TkDefaultFont").actual("family")
        except Exception:
            sistema = ""
        for nombre in (sistema, "SF Pro Text", "Helvetica Neue", "Helvetica", "Arial"):
            if nombre and nombre not in candidatas:
                candidatas.append(nombre)
    for nombre in (FAMILIA_PREFERIDA, "Segoe UI", "DejaVu Sans", "Arial", "Helvetica"):
        if nombre not in candidatas:
            candidatas.append(nombre)
    for candidata in candidatas:
        if candidata in disponibles:
            return candidata
    if not disponibles:
        return "TkDefaultFont"
    # Si ninguna coincide exactamente, usar la familia base de Tk.
    try:
        return tkfont.nametofont("TkDefaultFont").actual("family") or "TkDefaultFont"
    except Exception:
        return "TkDefaultFont"


def _familia(valor: str | None) -> str:
    """Resuelve la familia activa si el llamador dejo el default historico."""
    if not valor or valor == FAMILIA_PREFERIDA:
        return _FAMILIA_ACTIVA or FAMILIA_PREFERIDA
    return valor


def aplicar_tema(root: tk.Misc) -> str:
    """Configura ttk de forma centralizada y devuelve la familia elegida."""
    global _FAMILIA_ACTIVA
    familia = elegir_familia(root)
    _FAMILIA_ACTIVA = familia
    try:
        root.configure(bg=FONDO)
    except tk.TclError:
        pass

    # Colores de listas desplegables (Combobox/OptionMenu usan la base Tk).
    try:
        root.option_add("*TCombobox*Listbox.background", SUPERFICIE_ALT)
        root.option_add("*TCombobox*Listbox.foreground", TEXTO)
        root.option_add("*TCombobox*Listbox.selectBackground", BORDE)
        root.option_add("*TCombobox*Listbox.selectForeground", TEXTO)
        root.option_add("*Menu.background", SUPERFICIE_ALT)
        root.option_add("*Menu.foreground", TEXTO)
        root.option_add("*Menu.activeBackground", BORDE)
        root.option_add("*Menu.activeForeground", TEXTO)
    except tk.TclError:
        pass

    estilo = ttk.Style(root)
    try:
        estilo.theme_use("clam")
    except tk.TclError:
        pass

    estilo.configure(
        ".", background=FONDO, foreground=TEXTO, font=(familia, TAMANO_CUERPO)
    )
    estilo.configure("TFrame", background=FONDO)
    estilo.configure("Card.TFrame", background=SUPERFICIE)
    estilo.configure("Alta.TFrame", background=SUPERFICIE_ALT)

    # --- Etiquetas --------------------------------------------------------
    estilo.configure(
        "TLabel",
        background=FONDO,
        foreground=TEXTO,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "Card.TLabel",
        background=SUPERFICIE,
        foreground=TEXTO,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "Muted.TLabel",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "MutedCard.TLabel",
        background=SUPERFICIE,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "Caption.TLabel",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CAPTION),
    )
    estilo.configure(
        "CaptionCard.TLabel",
        background=SUPERFICIE,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CAPTION),
    )
    estilo.configure(
        "Titulo.TLabel",
        background=FONDO,
        foreground=TEXTO,
        font=(familia, TAMANO_TITULO, "bold"),
    )
    estilo.configure(
        "Seccion.TLabel",
        background=FONDO,
        foreground=TEXTO,
        font=(familia, TAMANO_SECCION, "bold"),
    )
    estilo.configure(
        "SeccionCard.TLabel",
        background=SUPERFICIE,
        foreground=TEXTO,
        font=(familia, TAMANO_SECCION, "bold"),
    )
    estilo.configure(
        "Metrica.TLabel",
        background=SUPERFICIE,
        foreground=TEXTO,
        font=(familia, TAMANO_METRICA, "bold"),
    )

    # --- Campos -----------------------------------------------------------
    estilo.configure(
        "TEntry",
        fieldbackground=SUPERFICIE_ALT,
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        insertcolor=ACENTO,
        bordercolor=BORDE,
        lightcolor=BORDE,
        darkcolor=BORDE,
        padding=8,
        selectbackground=SELECCION,
        selectforeground=TEXTO,
    )
    estilo.map(
        "TEntry",
        fieldbackground=[("disabled", SUPERFICIE)],
        foreground=[("disabled", TEXTO_SEC)],
        bordercolor=[("focus", FOCO)],
        lightcolor=[("focus", FOCO)],
        darkcolor=[("focus", FOCO)],
    )
    estilo.configure(
        "TCombobox",
        fieldbackground=SUPERFICIE_ALT,
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        arrowcolor=TEXTO_SEC,
        bordercolor=BORDE,
        lightcolor=SUPERFICIE_ALT,
        darkcolor=SUPERFICIE_ALT,
        selectbackground=SELECCION,
        selectforeground=TEXTO,
        padding=6,
    )
    estilo.map(
        "TCombobox",
        fieldbackground=[("readonly", SUPERFICIE_ALT), ("disabled", SUPERFICIE)],
        foreground=[("readonly", TEXTO), ("disabled", TEXTO_SEC)],
        selectbackground=[("readonly", SUPERFICIE_ALT)],
        selectforeground=[("readonly", TEXTO)],
        background=[("active", SUPERFICIE_ALT)],
        bordercolor=[("focus", FOCO)],
        lightcolor=[("focus", FOCO)],
        darkcolor=[("focus", FOCO)],
    )
    estilo.configure(
        "TSpinbox",
        fieldbackground=SUPERFICIE_ALT,
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        arrowcolor=TEXTO_SEC,
        bordercolor=BORDE,
        lightcolor=BORDE,
        darkcolor=BORDE,
        insertcolor=ACENTO,
        padding=6,
    )
    estilo.map(
        "TSpinbox",
        fieldbackground=[("disabled", SUPERFICIE)],
        foreground=[("disabled", TEXTO_SEC)],
        bordercolor=[("focus", FOCO)],
        arrowcolor=[("active", TEXTO)],
    )
    estilo.configure(
        "TCheckbutton",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
        focuscolor=FOCO,
    )
    estilo.map(
        "TCheckbutton",
        background=[("active", FONDO)],
        foreground=[("active", TEXTO), ("disabled", TEXTO_DESHABILITADO)],
    )
    estilo.configure(
        "Card.TCheckbutton",
        background=SUPERFICIE,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
        focuscolor=FOCO,
    )
    estilo.map(
        "Card.TCheckbutton",
        background=[("active", SUPERFICIE)],
        foreground=[("active", TEXTO)],
    )
    estilo.configure(
        "TRadiobutton",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
        focuscolor=FOCO,
    )
    estilo.map(
        "TRadiobutton",
        background=[("active", FONDO)],
        foreground=[("active", TEXTO)],
    )
    estilo.configure(
        "Card.TRadiobutton",
        background=SUPERFICIE,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
        focuscolor=FOCO,
    )
    estilo.map(
        "Card.TRadiobutton",
        background=[("active", SUPERFICIE)],
        foreground=[("active", TEXTO)],
    )

    # --- Pestañas ---------------------------------------------------------
    try:
        estilo.configure("TNotebook", background=FONDO, borderwidth=0, tabmargins=(0, 4, 0, 0))
        estilo.configure(
            "TNotebook.Tab",
            background=SUPERFICIE,
            foreground=TEXTO_SEC,
            padding=(14, 8),
            borderwidth=0,
            font=(familia, TAMANO_CUERPO),
        )
        estilo.map(
            "TNotebook.Tab",
            background=[("selected", SUPERFICIE_ALT), ("active", SUPERFICIE_ALT)],
            foreground=[("selected", TEXTO), ("active", TEXTO)],
            expand=[("selected", (0, 0, 0, 0))],
        )
    except tk.TclError:
        pass

    # --- Tablas -----------------------------------------------------------
    estilo.configure(
        "Treeview",
        background=SUPERFICIE,
        fieldbackground=SUPERFICIE,
        foreground=TEXTO,
        rowheight=FILA_TABLA,
        borderwidth=0,
        bordercolor=SUPERFICIE,
        lightcolor=SUPERFICIE,
        darkcolor=SUPERFICIE,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "Treeview.Heading",
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        relief="flat",
        borderwidth=0,
        padding=(8, 8),
        font=(familia, TAMANO_CAPTION, "bold"),
    )
    estilo.map(
        "Treeview.Heading",
        background=[("active", BORDE)],
        foreground=[("active", TEXTO)],
    )
    estilo.map(
        "Treeview",
        background=[("selected", SELECCION)],
        foreground=[("selected", TEXTO)],
    )

    # --- Barras de desplazamiento ----------------------------------------
    try:
        estilo.configure(
            "TScrollbar",
            background=BORDE,
            troughcolor=FONDO,
            arrowcolor=TEXTO_SEC,
            bordercolor=FONDO,
            lightcolor=BORDE,
            darkcolor=BORDE,
            gripcount=0,
        )
        estilo.configure(
            "Vertical.TScrollbar",
            background=BORDE,
            troughcolor=FONDO,
            arrowcolor=TEXTO_SEC,
            bordercolor=FONDO,
            lightcolor=BORDE,
            darkcolor=BORDE,
            gripcount=0,
        )
        estilo.configure(
            "Horizontal.TScrollbar",
            background=BORDE,
            troughcolor=FONDO,
            arrowcolor=TEXTO_SEC,
            bordercolor=FONDO,
            lightcolor=BORDE,
            darkcolor=BORDE,
            gripcount=0,
        )
        estilo.map(
            "TScrollbar",
            background=[("active", TEXTO_SEC), ("pressed", TEXTO)],
            arrowcolor=[("active", TEXTO)],
        )
    except tk.TclError:
        pass

    # --- Progreso ---------------------------------------------------------
    estilo.configure(
        "Horizontal.TProgressbar",
        troughcolor=SUPERFICIE_ALT,
        background=ACENTO,
        bordercolor=SUPERFICIE_ALT,
        lightcolor=ACENTO,
        darkcolor=ACENTO,
        thickness=14,
    )
    return familia


# --- Helpers reutilizables ------------------------------------------------
def tarjeta(
    padre: tk.Misc,
    *,
    fondo: str = SUPERFICIE,
    borde: str = BORDE,
    padx: int = 18,
    pady: int = 16,
    **opciones,
) -> tk.Frame:
    """Tarjeta: superficie + borde de 1 px, sin glow ni elevacion."""
    return tk.Frame(
        padre,
        bg=fondo,
        highlightbackground=borde,
        highlightthickness=1,
        padx=padx,
        pady=pady,
        **opciones,
    )


def separador(padre: tk.Misc, *, color: str = BORDE) -> tk.Frame:
    """Linea de 1 px; el llamador decide como empacarla."""
    linea = tk.Frame(padre, bg=color, height=1, bd=0)
    linea.pack_propagate(False)
    return linea


def espaciador(padre: tk.Misc, alto: int = 8, *, fondo: str = FONDO) -> tk.Frame:
    """Espacio vertical tipografico (4/8/12/16/24)."""
    hueco = tk.Frame(padre, bg=fondo, height=max(1, int(alto)), bd=0)
    hueco.pack_propagate(False)
    return hueco


def fila(padre: tk.Misc, *, fondo: str = FONDO, **opciones) -> tk.Frame:
    """Contenedor horizontal con el fondo del bloque."""
    return tk.Frame(padre, bg=fondo, **opciones)


def columna(padre: tk.Misc, *, fondo: str = FONDO, **opciones) -> tk.Frame:
    """Contenedor vertical con el fondo del bloque."""
    return tk.Frame(padre, bg=fondo, **opciones)


def etiqueta_campo(
    padre: tk.Misc,
    texto: str,
    *,
    fondo: str = SUPERFICIE,
    color: str = TEXTO_SEC,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = TAMANO_CAPTION,
    **opciones,
) -> tk.Label:
    """Etiqueta de campo: arriba del control, sentence case."""
    return tk.Label(
        padre,
        text=texto,
        bg=fondo,
        fg=color,
        font=(_familia(familia), tamano),
        anchor="w",
        **opciones,
    )


def etiqueta_seccion(
    padre: tk.Misc,
    texto: str,
    *,
    fondo: str = SUPERFICIE,
    color: str = TEXTO,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = TAMANO_SECCION,
    **opciones,
) -> tk.Label:
    return tk.Label(
        padre,
        text=texto,
        bg=fondo,
        fg=color,
        font=(_familia(familia), tamano, "bold"),
        anchor="w",
        **opciones,
    )


def entrada(
    padre: tk.Misc,
    textvariable: tk.Variable | None = None,
    *,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = 11,
    ancho: int = 34,
    oculto: bool = False,
    **opciones,
) -> tk.Entry:
    """Campo de texto: superficie alta, foco visible de 2 px."""
    opciones.setdefault("disabledbackground", SUPERFICIE)
    opciones.setdefault("disabledforeground", TEXTO_SEC)
    opciones.setdefault("selectbackground", SELECCION)
    opciones.setdefault("selectforeground", TEXTO)
    opciones.setdefault("relief", "flat")
    return tk.Entry(
        padre,
        textvariable=textvariable,
        width=ancho,
        show="\u2022" if oculto else "",
        bg=SUPERFICIE_ALT,
        fg=TEXTO,
        insertbackground=ACENTO,
        font=(_familia(familia), tamano),
        highlightthickness=2,
        highlightbackground=BORDE,
        highlightcolor=FOCO,
        takefocus=True,
        **opciones,
    )


def chip(
    padre: tk.Misc,
    texto: str,
    *,
    fondo: str = SUPERFICIE_ALT,
    color: str = TEXTO,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = TAMANO_CAPTION,
    **opciones,
) -> tk.Label:
    """Chip de estado: texto corto; nunca comunica solo por color."""
    return tk.Label(
        padre,
        text=texto,
        bg=fondo,
        fg=color,
        font=(_familia(familia), tamano),
        padx=10,
        pady=4,
        **opciones,
    )


_SIMBOLOS_ESTADO = {
    "exito": "\u2713",
    "ok": "\u2713",
    "error": "\u2715",
    "peligro": "\u2715",
    "aviso": "\u26a0",
    "warning": "\u26a0",
    "info": "\u2022",
    "neutro": "\u2022",
}

_ESTILOS_CHIP = {
    "exito": (FONDO_EXITO, EXITO, "#1C4A38"),
    "ok": (FONDO_EXITO, EXITO, "#1C4A38"),
    "error": (FONDO_ERROR, PELIGRO, "#4A2426"),
    "peligro": (FONDO_ERROR, PELIGRO, "#4A2426"),
    "aviso": (FONDO_AVISO, AVISO, "#4A3D1A"),
    "warning": (FONDO_AVISO, AVISO, "#4A3D1A"),
    "info": (FONDO_INFO, TEXTO_SEC, BORDE),
    "neutro": (SUPERFICIE_ALT, TEXTO_SEC, BORDE),
}


def chip_estado(
    padre: tk.Misc,
    texto: str,
    *,
    tipo: str = "info",
    simbolo: str | None = None,
    fondo: str | None = None,
    color: str | None = None,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = TAMANO_CAPTION,
    **opciones,
) -> tk.Label:
    """Chip de estado con simbolo + texto (no depende solo del color)."""
    clave = str(tipo or "info").lower()
    fondo_def, color_def, borde = _ESTILOS_CHIP.get(
        clave, _ESTILOS_CHIP["info"]
    )
    marca = simbolo if simbolo is not None else _SIMBOLOS_ESTADO.get(clave, "\u2022")
    limpio = str(texto or "")
    if marca and not limpio.lstrip().startswith(marca):
        limpio = f"{marca}  {limpio}" if limpio else marca
    opciones.setdefault("highlightthickness", 1)
    opciones.setdefault("highlightbackground", borde)
    return tk.Label(
        padre,
        text=limpio,
        bg=fondo if fondo is not None else fondo_def,
        fg=color if color is not None else color_def,
        font=(_familia(familia), tamano),
        padx=10,
        pady=4,
        **opciones,
    )


def boton(
    padre: tk.Misc,
    texto: str,
    comando,
    color: str = ACENTO,
    color_hover: str = ACENTO_HOVER,
    color_texto: str = TINTA_ACENTO,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = 10,
    padx: int = 18,
    pady: int = 10,
    **opciones,
) -> tk.Button:
    """Boton plano con colores explicitos (fiable en Windows) y estados."""
    opciones.setdefault("highlightthickness", 2)
    opciones.setdefault("highlightbackground", color)
    opciones.setdefault("highlightcolor", FOCO)
    opciones.setdefault("takefocus", True)
    opciones.setdefault("cursor", "hand2")
    opciones.setdefault("relief", "flat")
    opciones.setdefault("bd", 0)
    widget = tk.Button(
        padre,
        text=texto,
        command=comando,
        bg=color,
        fg=color_texto,
        activebackground=color_hover,
        activeforeground=color_texto,
        disabledforeground=TEXTO_DESHABILITADO,
        font=(_familia(familia), tamano, "bold"),
        padx=padx,
        pady=pady,
        **opciones,
    )
    widget._mwx_color = color  # type: ignore[attr-defined]
    widget._mwx_hover = color_hover  # type: ignore[attr-defined]
    widget._mwx_texto = color_texto  # type: ignore[attr-defined]

    def _entrar(_evento=None):
        try:
            if str(widget["state"]) != "disabled":
                widget.configure(bg=getattr(widget, "_mwx_hover", color_hover))
        except tk.TclError:
            pass

    def _salir(_evento=None):
        try:
            if str(widget["state"]) != "disabled":
                widget.configure(bg=getattr(widget, "_mwx_color", color))
        except tk.TclError:
            pass

    widget.bind("<Enter>", _entrar, add="+")
    widget.bind("<Leave>", _salir, add="+")
    return widget


def boton_primario(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(
        padre,
        texto,
        comando,
        color=ACENTO,
        color_hover=ACENTO_HOVER,
        color_texto=TINTA_ACENTO,
        **opciones,
    )


def boton_secundario(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    """Superficie + borde; opciones avanzadas, acciones de apoyo."""
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    opciones.setdefault("tamano", 10)
    opciones.setdefault("padx", 14)
    opciones.setdefault("pady", 8)
    boton_widget = boton(
        padre,
        texto,
        comando,
        color=SUPERFICIE_ALT,
        color_hover=BORDE,
        color_texto=TEXTO,
        **opciones,
    )
    boton_widget.configure(highlightbackground=BORDE)
    return boton_widget


def boton_ghost(
    padre: tk.Misc,
    texto: str,
    comando,
    *,
    fondo: str = FONDO,
    familia: str = FAMILIA_PREFERIDA,
    **opciones,
) -> tk.Button:
    """Boton discreto sobre el fondo del bloque (volver, detalles, salir)."""
    opciones.setdefault("tamano", 10)
    opciones.setdefault("padx", 10)
    opciones.setdefault("pady", 8)
    widget = boton(
        padre,
        texto,
        comando,
        color=fondo,
        color_hover=SUPERFICIE_ALT,
        color_texto=TEXTO_SEC,
        familia=familia,
        **opciones,
    )
    widget.configure(highlightbackground=fondo)
    widget._mwx_fondo_ghost = fondo  # type: ignore[attr-defined]
    return widget


def boton_peligro(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(
        padre,
        texto,
        comando,
        color=PELIGRO,
        color_hover=PELIGRO_HOVER,
        color_texto=TINTA_PELIGRO,
        **opciones,
    )


def boton_exito(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(
        padre,
        texto,
        comando,
        color=EXITO,
        color_hover=EXITO_HOVER,
        color_texto=TINTA_EXITO,
        **opciones,
    )


def alternar_boton(
    widget: tk.Button | None,
    habilitado: bool,
    *,
    color: str = ACENTO,
    color_hover: str = ACENTO_HOVER,
    color_texto: str = TINTA_ACENTO,
) -> None:
    """Habilita/deshabilita un boton muteando el color cuando esta apagado."""
    if widget is None:
        return
    try:
        if habilitado:
            widget._mwx_color = color  # type: ignore[attr-defined]
            widget._mwx_hover = color_hover  # type: ignore[attr-defined]
            widget._mwx_texto = color_texto  # type: ignore[attr-defined]
            widget.configure(
                state="normal",
                bg=color,
                fg=color_texto,
                activebackground=color_hover,
                activeforeground=color_texto,
                highlightbackground=color,
                cursor="hand2",
            )
        else:
            widget.configure(
                state="disabled",
                bg=SUPERFICIE_ALT,
                activebackground=SUPERFICIE_ALT,
                highlightbackground=BORDE,
                cursor="arrow",
            )
    except tk.TclError:
        pass


def configurar_texto_boton(
    widget: tk.Button | None, texto: str, *, ocupado: bool = False
) -> None:
    """Cambia el texto y bloquea/libera un boton (anti doble clic)."""
    if widget is None:
        return
    try:
        widget.configure(text=texto)
        if ocupado:
            widget.configure(state="disabled", cursor="arrow")
        else:
            widget.configure(state="normal", cursor="hand2")
    except tk.TclError:
        pass


# --- Campos compuestos ----------------------------------------------------
def campo_etiquetado(
    padre: tk.Misc,
    etiqueta: str,
    *,
    variable: tk.Variable | None = None,
    ayuda: str = "",
    error: str = "",
    oculto: bool = False,
    ancho: int = 34,
    familia: str = FAMILIA_PREFERIDA,
    tamano: int = 11,
    fondo: str = SUPERFICIE,
    **opciones,
) -> tk.Frame:
    """Campo con etiqueta arriba, entrada, ayuda y error cercano.

    El frame devuelto expone ``entrada``, ``etiqueta``, ``ayuda``,
    ``error`` y ``definir_error(texto)``.
    """
    marco = tk.Frame(padre, bg=fondo)
    etiqueta_widget = etiqueta_campo(
        marco,
        etiqueta,
        fondo=fondo,
        color=TEXTO,
        familia=familia,
        tamano=max(8, tamano - 2),
    )
    etiqueta_widget.pack(fill="x", pady=(0, 3))
    entrada_widget = entrada(
        marco,
        variable,
        familia=familia,
        tamano=tamano,
        ancho=ancho,
        oculto=oculto,
        **opciones,
    )
    entrada_widget.pack(fill="x", ipady=5)
    ayuda_widget = None
    if ayuda:
        ayuda_widget = tk.Label(
            marco,
            text=ayuda,
            bg=fondo,
            fg=TEXTO_SEC,
            font=(_familia(familia), TAMANO_CAPTION),
            anchor="w",
            justify="left",
            wraplength=320,
        )
        ayuda_widget.pack(fill="x", pady=(3, 0))
    error_widget = tk.Label(
        marco,
        text="",
        bg=fondo,
        fg=ERROR,
        font=(_familia(familia), TAMANO_CAPTION),
        anchor="w",
        justify="left",
        wraplength=320,
    )
    estado = {"visible": False}

    def definir_error(texto: str) -> None:
        limpio = str(texto or "")
        try:
            error_widget.configure(text=limpio)
            if limpio and not estado["visible"]:
                error_widget.pack(fill="x", pady=(3, 0))
                estado["visible"] = True
            elif not limpio and estado["visible"]:
                error_widget.pack_forget()
                estado["visible"] = False
        except tk.TclError:
            pass

    if error:
        definir_error(error)

    marco.entrada = entrada_widget  # type: ignore[attr-defined]
    marco.etiqueta = etiqueta_widget  # type: ignore[attr-defined]
    marco.ayuda = ayuda_widget  # type: ignore[attr-defined]
    marco.error = error_widget  # type: ignore[attr-defined]
    marco.definir_error = definir_error  # type: ignore[attr-defined]
    return marco


# Alias corto usado por pantallas nuevas.
campo = campo_etiquetado


# --- Banner ---------------------------------------------------------------
class Banner(tk.Frame):
    """Resultado en una linea con simbolo, color tenue y accion opcional."""

    def __init__(
        self,
        padre: tk.Misc,
        texto: str = "",
        *,
        tipo: str = "info",
        familia: str = FAMILIA_PREFERIDA,
        wraplength: int = 640,
        **opciones,
    ):
        super().__init__(padre, bg=FONDO_INFO, highlightthickness=1, **opciones)
        self._familia = familia
        self._wraplength = wraplength
        self._barra = tk.Frame(self, width=3, bg=TEXTO_SEC)
        self._barra.pack(side="left", fill="y")
        self._barra.pack_propagate(False)
        self.label = tk.Label(
            self,
            text="",
            bg=FONDO_INFO,
            fg=TEXTO,
            font=(_familia(familia), TAMANO_CUERPO),
            anchor="w",
            justify="left",
            wraplength=wraplength,
            padx=12,
            pady=8,
        )
        self.label.pack(side="left", fill="x", expand=True)
        self.accion = tk.Frame(self, bg=FONDO_INFO)
        self.configurar(texto, tipo=tipo)

    def configurar(self, texto: str, *, tipo: str = "info") -> None:
        clave = str(tipo or "info").lower()
        fondos = {
            "exito": (FONDO_EXITO, EXITO),
            "ok": (FONDO_EXITO, EXITO),
            "error": (FONDO_ERROR, PELIGRO),
            "peligro": (FONDO_ERROR, PELIGRO),
            "aviso": (FONDO_AVISO, AVISO),
            "warning": (FONDO_AVISO, AVISO),
            "info": (FONDO_INFO, TEXTO_SEC),
        }
        fondo, color = fondos.get(clave, fondos["info"])
        simbolo = _SIMBOLOS_ESTADO.get(clave, "\u2022")
        limpio = str(texto or "")
        try:
            self.configure(bg=fondo)
            self._barra.configure(bg=color)
            self.label.configure(
                bg=fondo,
                fg=color if clave in ("error", "peligro") else TEXTO,
                text=(f"{simbolo}  {limpio}" if limpio else ""),
            )
            self.accion.configure(bg=fondo)
        except tk.TclError:
            pass


def banner(
    padre: tk.Misc,
    texto: str = "",
    *,
    tipo: str = "info",
    familia: str = FAMILIA_PREFERIDA,
    wraplength: int = 640,
    **opciones,
) -> Banner:
    """Crea un banner reutilizable (``configurar(texto, tipo=...)``)."""
    return Banner(
        padre,
        texto,
        tipo=tipo,
        familia=familia,
        wraplength=wraplength,
        **opciones,
    )


# --- Tooltip ligero -------------------------------------------------------
class _Tooltip:
    """Ayuda contextual tras 500 ms; tambien por foco; cancelable."""

    def __init__(self, widget: tk.Misc, texto: str, demora: int = 500):
        self.widget = widget
        self.texto = str(texto or "")
        self.demora = max(100, int(demora))
        self._after = None
        self._ventana: tk.Toplevel | None = None
        if self.texto:
            try:
                widget.bind("<Enter>", self._programar, add="+")
                widget.bind("<Leave>", self._ocultar, add="+")
                widget.bind("<FocusIn>", self._programar, add="+")
                widget.bind("<FocusOut>", self._ocultar, add="+")
                widget.bind("<ButtonPress>", self._ocultar, add="+")
                widget.bind("<Destroy>", self._al_destruir, add="+")
            except tk.TclError:
                pass

    def _programar(self, _evento=None) -> None:
        self._cancelar()
        try:
            self._after = self.widget.after(self.demora, self._mostrar)
        except tk.TclError:
            self._after = None

    def _cancelar(self) -> None:
        if self._after is None:
            return
        try:
            self.widget.after_cancel(self._after)
        except tk.TclError:
            pass
        self._after = None

    def _mostrar(self) -> None:
        self._after = None
        if self._ventana is not None or not self.texto:
            return
        try:
            if not self.widget.winfo_exists():
                return
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
            ventana = tk.Toplevel(self.widget)
            ventana.wm_overrideredirect(True)
            ventana.configure(bg=BORDE)
            etiqueta = tk.Label(
                ventana,
                text=self.texto,
                bg=SUPERFICIE_ALT,
                fg=TEXTO,
                font=(_FAMILIA_ACTIVA or FAMILIA_PREFERIDA, TAMANO_CAPTION),
                padx=8,
                pady=4,
                justify="left",
                wraplength=300,
            )
            etiqueta.pack(padx=1, pady=1)
            ventana.wm_geometry(f"+{x}+{y}")
            self._ventana = ventana
        except tk.TclError:
            self._ventana = None

    def _ocultar(self, _evento=None) -> None:
        self._cancelar()
        self.ocultar()

    def ocultar(self) -> None:
        ventana = self._ventana
        self._ventana = None
        if ventana is not None:
            try:
                ventana.destroy()
            except tk.TclError:
                pass

    def _al_destruir(self, evento=None) -> None:
        if evento is not None and getattr(evento, "widget", None) is not self.widget:
            return
        self._cancelar()
        self.ocultar()


def tooltip(widget: tk.Misc, texto: str, *, demora: int = 500) -> _Tooltip:
    """Adjunta una ayuda contextual ligera al widget (500 ms)."""
    existente = getattr(widget, "_mwx_tooltip", None)
    if existente is not None:
        try:
            existente._cancelar()
            existente.ocultar()
        except Exception:
            pass
    ayuda = _Tooltip(widget, texto, demora=demora)
    try:
        widget._mwx_tooltip = ayuda  # type: ignore[attr-defined]
    except Exception:
        pass
    return ayuda


# --- Indicador de carga discreto -----------------------------------------
class IndicadorCarga(tk.Canvas):
    """Spinner discreto para esperas reales (solo hilo principal)."""

    def __init__(
        self,
        padre: tk.Misc,
        *,
        tamano: int = 16,
        fondo: str = SUPERFICIE,
        color: str = ACENTO,
        grosor: int = 2,
    ):
        super().__init__(
            padre,
            width=tamano,
            height=tamano,
            bg=fondo,
            highlightthickness=0,
            bd=0,
        )
        self._tamano = tamano
        self._color = color
        self._grosor = grosor
        self._angulo = 0
        self._after = None
        self._activo = False
        self._arco = self.create_arc(
            2,
            2,
            tamano - 2,
            tamano - 2,
            start=0,
            extent=100,
            style="arc",
            outline=color,
            width=grosor,
        )
        self.bind("<Destroy>", self._al_destruir, add="+")

    def iniciar(self) -> None:
        if self._activo:
            return
        self._activo = True
        self._pintar()

    def detener(self) -> None:
        self._activo = False
        if self._after is not None:
            try:
                self.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None

    def _pintar(self) -> None:
        if not self._activo:
            return
        try:
            self.itemconfigure(self._arco, start=self._angulo)
            self._angulo = (self._angulo - 30) % 360
            self._after = self.after(70, self._pintar)
        except tk.TclError:
            self._activo = False
            self._after = None

    def _al_destruir(self, evento=None) -> None:
        if evento is not None and getattr(evento, "widget", None) is not self:
            return
        self.detener()


def indicador_carga(
    padre: tk.Misc,
    *,
    tamano: int = 16,
    fondo: str = SUPERFICIE,
    color: str = ACENTO,
) -> IndicadorCarga:
    """Crea un indicador discreto; ``.iniciar()``/``.detener()``."""
    return IndicadorCarga(padre, tamano=tamano, fondo=fondo, color=color)


# --- Tablas ---------------------------------------------------------------
def estilizar_tabla(
    tabla: ttk.Treeview,
    *,
    hover: bool = True,
    zebra: bool = True,
) -> None:
    """Zebra sutil y hover en la fila actual (actualiza solo la anterior)."""
    try:
        if zebra:
            tabla.tag_configure("par", background=SUPERFICIE)
            tabla.tag_configure("impar", background=SUPERFICIE_ALT)
        if hover:
            tabla.tag_configure("hover", background=SELECCION)
    except tk.TclError:
        return
    if not hover:
        return
    estado = {"anterior": ""}

    def _mover(evento) -> None:
        try:
            fila = tabla.identify_row(evento.y)
        except tk.TclError:
            return
        anterior = estado["anterior"]
        if fila == anterior:
            return
        if anterior:
            try:
                if tabla.exists(anterior):
                    tags = [t for t in tabla.item(anterior, "tags") if t != "hover"]
                    tabla.item(anterior, tags=tags)
            except tk.TclError:
                pass
        if fila:
            try:
                tags = [t for t in tabla.item(fila, "tags") if t != "hover"]
                tags.append("hover")
                tabla.item(fila, tags=tags)
            except tk.TclError:
                pass
        estado["anterior"] = fila

    def _salir(_evento=None) -> None:
        anterior = estado["anterior"]
        estado["anterior"] = ""
        if anterior:
            try:
                if tabla.exists(anterior):
                    tags = [t for t in tabla.item(anterior, "tags") if t != "hover"]
                    tabla.item(anterior, tags=tags)
            except tk.TclError:
                pass

    try:
        tabla.bind("<Motion>", _mover, add="+")
        tabla.bind("<Leave>", _salir, add="+")
    except tk.TclError:
        pass
