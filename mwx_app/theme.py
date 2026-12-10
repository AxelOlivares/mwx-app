# -*- coding: utf-8 -*-
"""Sistema visual MWX para Tkinter (dark editorial, sin neon).

Tokens y helpers compartidos por los dos ejecutables (`mwx_app` y
`mwx_branding`) para que se vean coherentes con el dashboard web y con
`docs/specs/ui-redesign.md`: una sola accion primaria por bloque, botones
de alto comodo, foco visible y estados legibles.
"""
from __future__ import annotations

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

# --- Tipografia -----------------------------------------------------------
FAMILIA_PREFERIDA = "Segoe UI"
TAMANO_CUERPO = 10
TAMANO_CAPTION = 9
TAMANO_SECCION = 12
TAMANO_TITULO = 24


def elegir_familia(root: tk.Misc) -> str:
    """Devuelve Segoe UI si existe; si no, una alternativa legible."""
    try:
        disponibles = set(tkfont.families(root))
    except tk.TclError:
        disponibles = set()
    for candidata in (FAMILIA_PREFERIDA, "DejaVu Sans", "Arial", "Helvetica"):
        if candidata in disponibles:
            return candidata
    return "TkDefaultFont"


def aplicar_tema(root: tk.Misc) -> str:
    """Configura ttk y devuelve la familia de fuente elegida."""
    familia = elegir_familia(root)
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
        "TEntry",
        fieldbackground=SUPERFICIE_ALT,
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        insertcolor=ACENTO,
        bordercolor=BORDE,
        lightcolor=BORDE,
        darkcolor=BORDE,
        padding=8,
    )
    estilo.map(
        "TEntry",
        fieldbackground=[("disabled", SUPERFICIE)],
        foreground=[("disabled", TEXTO_SEC)],
        bordercolor=[("focus", FOCO)],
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
        padding=6,
    )
    estilo.map(
        "TCombobox",
        fieldbackground=[("readonly", SUPERFICIE_ALT)],
        foreground=[("readonly", TEXTO)],
        selectbackground=[("readonly", SUPERFICIE_ALT)],
        selectforeground=[("readonly", TEXTO)],
        background=[("active", SUPERFICIE_ALT)],
        bordercolor=[("focus", FOCO)],
    )
    estilo.configure(
        "TCheckbutton",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.map(
        "TCheckbutton",
        background=[("active", FONDO)],
        foreground=[("active", TEXTO)],
    )
    estilo.configure(
        "TRadiobutton",
        background=FONDO,
        foreground=TEXTO_SEC,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.map(
        "TRadiobutton",
        background=[("active", FONDO)],
        foreground=[("active", TEXTO)],
    )
    estilo.configure(
        "Treeview",
        background=SUPERFICIE,
        fieldbackground=SUPERFICIE,
        foreground=TEXTO,
        rowheight=33,
        borderwidth=0,
        font=(familia, TAMANO_CUERPO),
    )
    estilo.configure(
        "Treeview.Heading",
        background=SUPERFICIE_ALT,
        foreground=TEXTO,
        relief="flat",
        borderwidth=0,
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
    estilo.configure(
        "Horizontal.TProgressbar",
        troughcolor=SUPERFICIE_ALT,
        background=ACENTO,
        bordercolor=SUPERFICIE_ALT,
        lightcolor=ACENTO,
        darkcolor=ACENTO,
        thickness=12,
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
        font=(familia, tamano),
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
        font=(familia, tamano, "bold"),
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
    return tk.Entry(
        padre,
        textvariable=textvariable,
        width=ancho,
        show="\u2022" if oculto else "",
        bg=SUPERFICIE_ALT,
        fg=TEXTO,
        disabledbackground=SUPERFICIE,
        disabledforeground=TEXTO_SEC,
        insertbackground=ACENTO,
        relief="flat",
        font=(familia, tamano),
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
        font=(familia, tamano),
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
    """Boton plano con colores explicitos (fiable en Windows)."""
    opciones.setdefault("highlightthickness", 1)
    opciones.setdefault("highlightbackground", color)
    opciones.setdefault("highlightcolor", FOCO)
    opciones.setdefault("takefocus", True)
    widget = tk.Button(
        padre,
        text=texto,
        command=comando,
        bg=color,
        fg=color_texto,
        activebackground=color_hover,
        activeforeground=color_texto,
        disabledforeground=TEXTO_DESHABILITADO,
        relief="flat",
        bd=0,
        cursor="hand2",
        font=(familia, tamano, "bold"),
        padx=padx,
        pady=pady,
        **opciones,
    )

    def _entrar(_evento=None):
        if str(widget["state"]) != "disabled":
            widget.configure(bg=color_hover)

    def _salir(_evento=None):
        if str(widget["state"]) != "disabled":
            widget.configure(bg=color)

    widget.bind("<Enter>", _entrar, add="+")
    widget.bind("<Leave>", _salir, add="+")
    return widget


def boton_primario(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(padre, texto, comando, color=ACENTO, color_hover=ACENTO_HOVER,
                 color_texto=TINTA_ACENTO, **opciones)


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


def boton_peligro(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(padre, texto, comando, color=PELIGRO, color_hover=PELIGRO_HOVER,
                 color_texto=TINTA_PELIGRO, **opciones)


def boton_exito(padre: tk.Misc, texto: str, comando, **opciones) -> tk.Button:
    opciones.setdefault("familia", FAMILIA_PREFERIDA)
    return boton(padre, texto, comando, color=EXITO, color_hover=EXITO_HOVER,
                 color_texto=TINTA_EXITO, **opciones)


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
            widget.configure(
                state="normal",
                bg=color,
                fg=color_texto,
                activebackground=color_hover,
                highlightbackground=color,
            )
        else:
            widget.configure(
                state="disabled",
                bg=SUPERFICIE_ALT,
                activebackground=SUPERFICIE_ALT,
                highlightbackground=BORDE,
            )
    except tk.TclError:
        pass
