"""Tests de elegibilidad de la pestana «Por seccion (local)» del dashboard.

Cubre, sin Chrome y sin BD real (fakes + monkeypatch de
`_cargar_cuentas_seccion_local` y `_lanzar_local_seccion`):

  - Todas las cuentas seleccionadas en verificacion/pausadas/sin sesion:
    aparece el `st.error` accionable y NO se llama al lanzador (no se abre
    ningun Chrome).
  - Mezcla de elegibles con omitidas: aparece el `st.warning` con los conteos
    y hasta 5 nombres, y SI se puede lanzar (el backend recibe la seleccion).
  - Todas elegibles: no aparece el error de elegibilidad y se llama al
    lanzador normalmente.

Los scripts de `AppTest.from_function` son SOLO ASCII: Streamlit escribe el
script temporal con la codificacion local de Windows y los acentos/emojis lo
rompen en silencio (misma regla que `test_dashboard_navegacion.py`).
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _cuenta(
    usuario: str,
    *,
    seccion: str = "JUS",
    tiene_sesion: bool = True,
    pausada: bool = False,
    verificacion: bool = False,
    tier: str = "",
) -> dict:
    """Fila con el mismo contrato que `_cargar_cuentas_seccion_local`."""
    return {
        "usuario": usuario,
        "seccion": seccion,
        "tier": tier,
        "tiene_sesion": tiene_sesion,
        "pausada": pausada,
        "verificacion": verificacion,
    }


def _app_seccion():
    """Script de AppTest: renderiza la pestana Por seccion (fakes ya aplicados).

    Solo ASCII (ver nota del modulo)."""
    from web.operaciones import activacion_masiva as am

    am._por_seccion_local()


def _correr_seccion(filas, seleccion=None, lanzar=False) -> tuple:
    """Corre la pestana con AppTest, fija la seleccion y opcionalmente lanza.

    `seleccion`:
      * None: deja la seleccion por defecto (solo elegibles).
      * "todas": marca TODAS las etiquetas de la seccion (incluidas omitidas).
      * lista de usuarios: suma esas cuentas a la seleccion por defecto.
    """
    from streamlit.testing.v1 import AppTest

    from web.operaciones import activacion_masiva as am
    from web.operaciones import local as local_ui

    datos = {
        "excepcion": "",
        "errores": [],
        "advertencias": [],
        "lanzamientos": [],
        "usuarios": [],
        "seleccion": [],
    }

    def _fake_lanzar(**kwargs):
        datos["lanzamientos"].append(dict(kwargs))

    original_cuentas = am._cargar_cuentas_seccion_local
    original_lanzar = am._lanzar_local_seccion
    am._cargar_cuentas_seccion_local = lambda: [dict(fila) for fila in filas]
    am._lanzar_local_seccion = _fake_lanzar
    local_ui._limpiar_registro()
    try:
        at = AppTest.from_function(_app_seccion, default_timeout=90)
        at.run()
        if at.exception:
            datos["excepcion"] = str(at.exception[0].value)[:300]
            return False, datos["excepcion"], datos

        widget = at.multiselect(key="act_seccion_cuentas_JUS")
        opciones = list(widget.options)
        if seleccion == "todas":
            at = widget.set_value(opciones).run()
        elif seleccion:
            etiquetas = list(widget.value)
            for usuario in seleccion:
                for opcion in opciones:
                    if opcion.startswith(f"@{usuario}") and opcion not in etiquetas:
                        etiquetas.append(opcion)
            at = at.multiselect(key="act_seccion_cuentas_JUS").set_value(
                etiquetas
            ).run()
        if at.exception:
            datos["excepcion"] = str(at.exception[0].value)[:300]
            return False, datos["excepcion"], datos

        datos["errores"] = [str(error.value) for error in at.error]
        datos["advertencias"] = [str(aviso.value) for aviso in at.warning]
        datos["seleccion"] = list(at.multiselect(key="act_seccion_cuentas_JUS").value)

        if lanzar:
            at.button(key="act_seccion_lanzar").click().run()
            if at.exception:
                datos["excepcion"] = str(at.exception[0].value)[:300]
                return False, datos["excepcion"], datos
            datos["errores"] = [str(error.value) for error in at.error]
            datos["advertencias"] = [str(aviso.value) for aviso in at.warning]
            if datos["lanzamientos"]:
                datos["usuarios"] = list(
                    datos["lanzamientos"][-1].get("usuarios") or []
                )
        return True, "", datos
    finally:
        am._cargar_cuentas_seccion_local = original_cuentas
        am._lanzar_local_seccion = original_lanzar
        local_ui._limpiar_registro()


def _texto(elementos) -> str:
    """Une el texto de una coleccion del AppTest."""
    return " | ".join(str(elemento) for elemento in elementos)


def _ascii(texto, limite: int = 200) -> str:
    """Recorta un texto para imprimirlo sin romper consolas cp1252."""
    return str(texto or "")[:limite].encode("ascii", "backslashreplace").decode(
        "ascii"
    )


def run(check):
    from web.operaciones.activacion_masiva import _resumen_elegibles_seccion

    # ---------------- 1) Helper puro de elegibilidad ----------------
    filas = [
        _cuenta("ok_uno"),
        _cuenta("verif_uno", verificacion=True),
        _cuenta("pausada_uno", pausada=True),
        _cuenta("sin_sesion_uno", tiene_sesion=False),
        _cuenta("ok_dos"),
    ]
    resumen = _resumen_elegibles_seccion(
        filas,
        ["ok_uno", "verif_uno", "pausada_uno", "sin_sesion_uno", "ok_dos"],
    )
    check(
        "elegibles: el helper cuenta 2 elegibles, 1 verificacion, 1 pausada "
        "y 1 sin sesion",
        resumen["total"] == 5
        and resumen["elegibles"] == 2
        and resumen["verificacion"] == 1
        and resumen["pausadas"] == 1
        and resumen["sin_sesion"] == 1
        and resumen["omitidas"] == 3,
        str({k: resumen[k] for k in ("total", "elegibles", "omitidas")}),
    )
    resumen_pausadas = _resumen_elegibles_seccion(
        filas, ["pausada_uno"], permitir_pausadas=True
    )
    check(
        "elegibles: con permitir_pausadas la pausada pasa a elegible",
        resumen_pausadas["elegibles"] == 1
        and resumen_pausadas["pausadas"] == 0
        and resumen_pausadas["omitidas"] == 0,
    )
    resumen_sin_sesion = _resumen_elegibles_seccion(
        filas, ["pausada_uno"], permitir_pausadas=False
    )
    check(
        "elegibles: sin permitir_pausadas la cuenta pausada se reporta omitida",
        resumen_sin_sesion["elegibles"] == 0
        and resumen_sin_sesion["pausadas"] == 1,
    )

    # ---------------- 2) TODAS omitidas: error y NO se lanza ----------------
    filas_todas_omitidas = [
        _cuenta("verif_uno", verificacion=True),
        _cuenta("verif_dos", verificacion=True),
        _cuenta("pausada_uno", pausada=True),
        _cuenta("sin_sesion_uno", tiene_sesion=False),
    ]
    ok, detalle, datos = _correr_seccion(
        filas_todas_omitidas, seleccion="todas", lanzar=True
    )
    check(
        "seccion elegibles: todas omitidas -> render sin excepciones (AppTest)",
        ok,
        _ascii(detalle),
    )
    texto_errores = _texto(datos["errores"])
    check(
        "seccion elegibles: todas omitidas -> st.error accionable con conteos",
        "Ninguna de las 4 cuentas seleccionadas puede ejecutarse" in texto_errores
        and "2 en verificación" in texto_errores
        and "1 pausadas" in texto_errores
        and "1 sin sesión" in texto_errores
        and "No se abrirá Chrome" in texto_errores,
        _ascii(texto_errores, 220),
    )
    check(
        "seccion elegibles: todas omitidas -> NO se llama al lanzador",
        not datos["lanzamientos"],
        f"lanzamientos={len(datos['lanzamientos'])}",
    )

    # ---------------- 3) Mezcla: aviso con conteos/nombres y SI se lanza ----
    filas_mezcla = [
        _cuenta("ok_uno"),
        _cuenta("ok_dos"),
        _cuenta("verif_uno", verificacion=True),
        _cuenta("pausada_uno", pausada=True),
        _cuenta("sin_sesion_uno", tiene_sesion=False),
    ]
    ok, detalle, datos = _correr_seccion(
        filas_mezcla,
        seleccion=["verif_uno", "pausada_uno", "sin_sesion_uno"],
        lanzar=True,
    )
    check(
        "seccion elegibles: mezcla -> render sin excepciones (AppTest)",
        ok,
        _ascii(detalle),
    )
    texto_avisos = _texto(datos["advertencias"])
    check(
        "seccion elegibles: mezcla -> st.warning con conteos (2 de 5, 1/1/1)",
        "Solo 2 de 5 cuentas seleccionadas se ejecutarán" in texto_avisos
        and "Se omitirán 3" in texto_avisos
        and "1 en verificación" in texto_avisos
        and "1 pausadas" in texto_avisos
        and "1 sin sesión" in texto_avisos,
        _ascii(texto_avisos, 240),
    )
    check(
        "seccion elegibles: mezcla -> el aviso nombra las omitidas (hasta 5)",
        "@verif_uno" in texto_avisos
        and "@pausada_uno" in texto_avisos
        and "@sin_sesion_uno" in texto_avisos,
    )
    check(
        "seccion elegibles: mezcla -> NO aparece el error de 'ninguna'",
        "Ninguna de las" not in _texto(datos["errores"]),
        _ascii(_texto(datos["errores"]), 160),
    )
    check(
        "seccion elegibles: mezcla -> SI se llama al lanzador con las 5 cuentas",
        len(datos["lanzamientos"]) == 1
        and len(datos["usuarios"]) == 5
        and "verif_uno" in datos["usuarios"]
        and "pausada_uno" in datos["usuarios"]
        and "sin_sesion_uno" in datos["usuarios"],
        f"usuarios={datos['usuarios']}",
    )

    # ---------------- 4) Todas elegibles: sin aviso y se lanza --------------
    filas_elegibles = [
        _cuenta("ok_uno"),
        _cuenta("ok_dos"),
        _cuenta("ok_tres"),
    ]
    ok, detalle, datos = _correr_seccion(filas_elegibles, lanzar=True)
    check(
        "seccion elegibles: todas elegibles -> render sin excepciones (AppTest)",
        ok,
        _ascii(detalle),
    )
    check(
        "seccion elegibles: todas elegibles -> sin error de elegibilidad",
        "Ninguna de las" not in _texto(datos["errores"]),
        _ascii(_texto(datos["errores"]), 160),
    )
    check(
        "seccion elegibles: todas elegibles -> sin aviso de omitidas",
        "Se omitirán" not in _texto(datos["advertencias"])
        and "seleccionadas se ejecutarán" not in _texto(datos["advertencias"]),
        _ascii(_texto(datos["advertencias"]), 160),
    )
    check(
        "seccion elegibles: todas elegibles -> el lanzador recibe las 3 cuentas",
        len(datos["lanzamientos"]) == 1
        and len(datos["usuarios"]) == 3
        and set(datos["usuarios"]) == {"ok_uno", "ok_dos", "ok_tres"},
        f"usuarios={datos['usuarios']}",
    )

    # ---------------- 5) Sin seleccion: sigue el error historico ------------
    ok, detalle, datos = _correr_seccion(
        filas_elegibles, seleccion=None, lanzar=False
    )
    check(
        "seccion elegibles: con la seleccion por defecto no hay excepciones",
        ok,
        _ascii(detalle),
    )
