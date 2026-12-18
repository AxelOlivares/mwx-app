"""Tests de la pagina de inicio (`web/operaciones/inicio.py`).

Verifica sin Chrome y sin red que:
  - La operacion "Inicio" esta registrada en OPCIONES/CATEGORIAS, es la
    operacion por defecto y tiene su rama de despacho en `web/app.py`.
  - La pagina renderiza con `AppTest` sin excepciones, muestra el saludo, los
    KPIs de la flota y los accesos rapidos a Local/Activacion/Reportes.
  - Los helpers de datos toleran una base vacia y el JSON de campana ausente.
"""
from __future__ import annotations

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _app_inicio():
    """Script de AppTest: render completo de Inicio (solo lectura)."""
    from web.operaciones.inicio import render

    render({"rol": "admin", "nombre": "Webigma"})


def _constantes_app() -> dict:
    fuente = (RAIZ / "web" / "app.py").read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    constantes = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign):
            for objetivo in nodo.targets:
                if isinstance(objetivo, ast.Name):
                    try:
                        constantes[objetivo.id] = ast.literal_eval(nodo.value)
                    except Exception:
                        pass
    return constantes


def run(check):
    fuente_app = (RAIZ / "web" / "app.py").read_text(encoding="utf-8")
    constantes = _constantes_app()
    opciones = constantes.get("OPCIONES") or []
    categorias = constantes.get("CATEGORIAS") or []
    en_categorias = [op for _, ops in categorias for op in ops]

    check(
        "inicio: la operacion esta en OPCIONES y en una categoria",
        "🏠 Inicio" in opciones and "🏠 Inicio" in en_categorias,
    )
    check(
        "inicio: es la operacion por defecto",
        constantes.get("OPERACION_POR_DEFECTO") == "🏠 Inicio",
    )
    check(
        "inicio: app.py tiene la rama de despacho hacia inicio",
        'seleccion.startswith("🏠")' in fuente_app
        and "from web.operaciones.inicio import render" in fuente_app,
    )

    from web.operaciones.inicio import _foto_general, _leer_campana

    foto = _foto_general()
    check(
        "inicio: la foto general trae los contadores esperados",
        isinstance(foto, dict)
        and all(
            clave in foto
            for clave in (
                "activas",
                "listas",
                "pausadas",
                "verificacion",
                "acciones_24h",
                "secciones",
                "tiers",
                "actividad",
            )
        ),
    )
    check(
        "inicio: la lectura de campana nunca lanza",
        isinstance(_leer_campana(), dict),
    )

    fuente_inicio = (RAIZ / "web" / "operaciones" / "inicio.py").read_text(
        encoding="utf-8"
    )
    check(
        "inicio: cookies_json se castea a texto (compatible PostgreSQL)",
        "Cuenta.cookies_json !=" not in fuente_inicio
        and "cast(Cuenta.cookies_json, Text)" in fuente_inicio,
    )

    from streamlit.testing.v1 import AppTest

    try:
        at = AppTest.from_function(_app_inicio, default_timeout=90)
        at.run()
    except Exception as e:
        check("inicio: renderiza con AppTest", False, f"{type(e).__name__}: {e}")
        return
    check(
        "inicio: renderiza con AppTest sin excepciones",
        not at.exception,
        str(at.exception[0].value)[:200] if at.exception else "",
    )
    texto = " ".join(
        str(elemento.value or "")
        for elemento in list(at.markdown) + list(at.caption)
    )
    check(
        "inicio: muestra el saludo y la promesa de la cabina",
        "Buenos" in texto or "Buenas" in texto,
    )
    check(
        "inicio: muestra los KPIs de flota",
        all(palabra in texto for palabra in ("Activas", "Listas", "Verificación")),
    )
    etiquetas = " ".join(str(boton.label or "") for boton in at.button)
    check(
        "inicio: accesos rapidos a publicar, campana local, alertas y reportes",
        all(
            palabra in etiquetas
            for palabra in (
                "Publicar",
                "Campaña local",
                "Alertas",
                "Ver reportes",
            )
        ),
    )
    check(
        "inicio: boton de mantenimiento en la fuente y gestionar cuentas en vivo",
        "Programar mantenimiento" in fuente_inicio
        and "Gestionar cuentas" in etiquetas,
    )
