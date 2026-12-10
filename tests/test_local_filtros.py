# -*- coding: utf-8 -*-
"""Tests rapidos de los filtros de cuentas de la operacion LOCAL.

Cubre los helpers puros que alimentan el selector "Cuentas elegibles":
secciones legibles, estado legible, filtro por seccion/busqueda/estado,
conteo por seccion y acciones de seleccion (sumar/reemplazar/quitar/limpiar).
No abre Chrome ni toca la base de datos.
"""
from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _fila(
    usuario="cuenta",
    nombre="",
    seccion="",
    tier="tier1",
    sesion=True,
    pausada=False,
    verificacion=False,
    apta=True,
):
    return {
        "usuario": usuario,
        "nombre": nombre,
        "etiqueta": f"@{usuario}" + (f" — {nombre}" if nombre else ""),
        "seccion": seccion,
        "tier": tier,
        "tiene_sesion": sesion,
        "pausada": pausada,
        "verificacion": verificacion,
        "apta": apta,
    }


def run(check):
    from web.operaciones import local

    # ------------------------------------------------------------------
    # Nombres y estados
    # ------------------------------------------------------------------
    check(
        "local filtros: nombre legible de cada seccion",
        local._nombre_seccion_cuenta("JUS") == "Justicia"
        and local._nombre_seccion_cuenta("LIB") == "Libertad"
        and local._nombre_seccion_cuenta("CI") == "Ciudadanía"
        and local._nombre_seccion_cuenta("IP") == "Institución Privada"
        and local._nombre_seccion_cuenta("") == "Sin sección"
        and local._nombre_seccion_cuenta("XX") == "Sin sección",
    )
    check(
        "local filtros: etiqueta de tier",
        local._tier_etiqueta_cuenta("tier1") == "Tier 1"
        and local._tier_etiqueta_cuenta("tier2") == "Tier 2"
        and local._tier_etiqueta_cuenta("tier3") == "Tier 3"
        and local._tier_etiqueta_cuenta("") == "Sin tier"
        and local._tier_etiqueta_cuenta("basura") == "Sin tier",
    )
    check(
        "local filtros: estado legible por prioridad",
        local._estado_cuenta_fila(_fila(verificacion=True)) == "En verificación"
        and local._estado_cuenta_fila(_fila(pausada=True)) == "Pausada"
        and local._estado_cuenta_fila(_fila(sesion=False)) == "Sin sesión"
        and local._estado_cuenta_fila(_fila(apta=True)) == "Lista"
        and local._estado_cuenta_fila(_fila(apta=False)) == "No elegible"
        and local._estado_cuenta_fila(None) == "Sin datos",
    )

    # ------------------------------------------------------------------
    # Filtro por seccion / busqueda / estado
    # ------------------------------------------------------------------
    filas = [
        _fila("jus_uno", "Justicia Uno", "JUS"),
        _fila("jus_dos", "Otra", "JUS", pausada=True, apta=False),
        _fila("lib_uno", "Libertad Uno", "LIB"),
        _fila("ci_uno", "Ciudadanía Uno", "CI"),
        _fila("ip_uno", "Institución Uno", "IP"),
        _fila("sin_uno", "Sin Sección", ""),
    ]
    check(
        "local filtros: por seccion JUS solo devuelve Justicia",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, seccion="JUS")]
        == ["jus_uno"],
    )
    check(
        "local filtros: por seccion LIB solo devuelve Libertad",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, seccion="lib")]
        == ["lib_uno"],
    )
    check(
        "local filtros: 'listas' excluye pausadas/sin sesion",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, estado="listas")]
        == ["jus_uno", "lib_uno", "ci_uno", "ip_uno", "sin_uno"],
    )
    check(
        "local filtros: 'todas' incluye pausadas",
        len(local._filtrar_cuentas_local(filas, estado="todas")) == 6,
    )
    check(
        "local filtros: 'pausadas' devuelve solo la pausada",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, estado="pausadas")]
        == ["jus_dos"],
    )
    check(
        "local filtros: 'verificacion' devuelve la cuenta en revision",
        [
            f["usuario"]
            for f in local._filtrar_cuentas_local(
                filas + [_fila("verif", "Verif", "JUS", verificacion=True, apta=False)],
                estado="verificacion",
            )
        ]
        == ["verif"],
    )
    check(
        "local filtros: busqueda por usuario case-insensitive",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, texto="LIB_UNO")]
        == ["lib_uno"],
    )
    check(
        "local filtros: busqueda por nombre/etiqueta con acentos",
        [f["usuario"] for f in local._filtrar_cuentas_local(filas, texto="ciudadanía")]
        == ["ci_uno"],
    )
    check(
        "local filtros: seccion + busqueda se combinan",
        local._filtrar_cuentas_local(filas, seccion="JUS", texto="dos") == [],
    )
    check(
        "local filtros: tolera None/basura",
        local._filtrar_cuentas_local(None) == []
        and local._filtrar_cuentas_local([None, 3, "x"]) == [],
    )
    check(
        "local filtros: seccion inexistente devuelve vacio",
        local._filtrar_cuentas_local(filas, seccion="XXX") == [],
    )

    # ------------------------------------------------------------------
    # Conteo por seccion
    # ------------------------------------------------------------------
    conteo = local._conteo_por_seccion(filas)
    check(
        "local filtros: conteo por seccion",
        conteo.get("JUS") == 2
        and conteo.get("LIB") == 1
        and conteo.get("CI") == 1
        and conteo.get("IP") == 1
        and conteo.get("") == 1,
        str(conteo),
    )
    check(
        "local filtros: conteo tolera filas raras",
        local._conteo_por_seccion([None, {}, {"seccion": "xx"}]).get("") == 2,
    )

    # ------------------------------------------------------------------
    # Acciones de seleccion
    # ------------------------------------------------------------------
    actual = ["@a", "@b", "@c"]
    check(
        "local filtros: sumar conserva orden y evita duplicados",
        local._aplicar_accion_seleccion(actual, ["@c", "@d"], "sumar")
        == ["@a", "@b", "@c", "@d"],
    )
    check(
        "local filtros: reemplazar deja solo las visibles",
        local._aplicar_accion_seleccion(actual, ["@b", "@d"], "reemplazar")
        == ["@b", "@d"],
    )
    check(
        "local filtros: quitar elimina las visibles",
        local._aplicar_accion_seleccion(actual, ["@b"], "quitar") == ["@a", "@c"],
    )
    check(
        "local filtros: limpiar deja la seleccion vacia",
        local._aplicar_accion_seleccion(actual, ["@b"], "limpiar") == [],
    )
    check(
        "local filtros: accion desconocida/None no cambia la seleccion",
        local._aplicar_accion_seleccion(actual, ["@b"], "otra") == actual
        and local._aplicar_accion_seleccion(actual, None, None) == actual,
    )
    check(
        "local filtros: acciones toleran None y cadenas vacias",
        local._aplicar_accion_seleccion(None, None, "sumar") == []
        and local._aplicar_accion_seleccion(["", None, "@a"], ["", "@b"], "sumar")
        == ["@a", "@b"],
    )

    # ------------------------------------------------------------------
    # Fuente de la UI
    # ------------------------------------------------------------------
    fuente = (RAIZ / "web" / "operaciones" / "local.py").read_text(
        encoding="utf-8"
    )
    check(
        "local filtros: la UI ofrece seccion, estado y busqueda",
        '"Sección",' in fuente
        and '"Estado",' in fuente
        and '"Buscar cuenta"' in fuente
        and '"Listas para publicar"' in fuente,
    )
    check(
        "local filtros: la UI ofrece acciones de seleccion",
        all(
            texto in fuente
            for texto in (
                '"Sumar visibles"',
                '"Reemplazar"',
                '"Quitar visibles"',
                '"Limpiar"',
            )
        ),
    )
    check(
        "local filtros: el multiselect conserva su clave y muestra la seccion",
        '"Cuentas elegibles (sin límite)"' in fuente
        and 'format_func=lambda etiqueta:' in fuente
        and 'seccion_por_etiqueta' in fuente,
    )
    check(
        "local filtros: cuentas traen la seccion normalizada",
        '"seccion": seccion,' in fuente
        and "normalizar_seccion" in fuente,
    )
