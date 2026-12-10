# -*- coding: utf-8 -*-
"""Tests rapidos de `cuentas/branding.py` (sin red, sin Chrome, sin BD).

Cubre el contrato congelado del branding masivo de X:

  (a) `normalizar_tipo_branding`: acentos, mayusculas, sinonimos y
      desconocidos/vacios -> "movimiento".
  (b) `tipo_branding_desde_cuenta`: JUS->justicia, LIB->libertad,
      CI->movimiento, IP->institucional; dicts, `Cuenta` fake y objetos sin
      atributos (defensivo).
  (c) 28 cuentas con la IA caida (`_openai_disponible` -> False): plan
      completo, limites reales de X, nombres/handles unicos, sin siglas de
      partidos, tipo correcto por seccion, bio no vacia, ubicacion "México",
      sin choques con usuario/handle_actual/nombre_mostrado y sin copiar el
      contexto. Incluye determinismo (misma entrada -> mismo plan).
  (d) `tipo_por_usuario` manda sobre la seccion (con @/mayusculas) y un valor
      desconocido normaliza a movimiento.
  (e) IA simulada con monkeypatch: items validos (origen_ia=True), items
      invalidos (fallback local), handles duplicados reparados, lotes <=15,
      `usar_ia=False` no llama a la IA y una excepcion no rompe el plan.

Uso:
    .venv/Scripts/python.exe tests/run_tests.py
    .venv/Scripts/python.exe tests/test_branding_cuentas.py   (solo este)
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# La raiz del repo a sys.path (mismo patron que los demas tests).
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from cuentas import branding  # noqa: E402

# Contexto con palabras distintivas: NUNCA debe aparecer en nombres/bios.
_CONTEXTO = (
    "NOTICIA: aviario Durango Toño Ochoa zoologico descuentazo familiar"
)
_TOKENS_CONTEXTO = ("aviario", "durango", "toño", "ochoa", "zoologico", "descuentazo")


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def _sin_acentos(texto: str) -> str:
    desc = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in desc if not unicodedata.combining(c))


def _norm(texto) -> str:
    return re.sub(r"\s+", " ", _sin_acentos(str(texto or "").strip().lower()))


def _cuenta(usuario, seccion="", **extra):
    base = {
        "usuario": usuario,
        "seccion": seccion,
        "tipo_cuenta": "",
        "personalidad": "",
        "nombre_mostrado": "",
        "perfil_personalidad": "",
        "handle_actual": "",
    }
    base.update(extra)
    return base


def _lote_28():
    """28 cuentas con secciones rotadas y dos nombres/handles ya ocupados."""
    secciones = ["JUS", "LIB", "CI", "IP"]
    cuentas = []
    for i in range(28):
        extra = {}
        if i == 0:
            extra = {"nombre_mostrado": "Justicia Ya", "handle_actual": "justiciaya"}
        elif i == 4:
            extra = {"nombre_mostrado": "Libertad Ya", "handle_actual": "libertadviva"}
        cuentas.append(
            _cuenta(f"flota_{i:02d}", secciones[i % len(secciones)], **extra)
        )
    return cuentas


def _sin_partido(texto) -> bool:
    plano = _norm(texto)
    compacto = plano.replace(" ", "")
    if "movimientociudadan" in compacto:
        return False
    tokens = [t for t in re.split(r"[^a-z0-9]+", plano) if t]
    return not any(t in branding._TOKENS_PARTIDO for t in tokens)


# --------------------------------------------------------------------------- #
# (a) Normalizacion de tipos
# --------------------------------------------------------------------------- #
def test_normalizar_tipo(check):
    print("(a) normalizar_tipo_branding: acentos, mayusculas y sinonimos")
    casos = [
        ("justicia", "justicia"),
        ("JUSTICIA", "justicia"),
        ("Justice", "justicia"),
        ("  jus  ", "justicia"),
        ("JUS", "justicia"),
        ("libertad", "libertad"),
        ("LIB", "libertad"),
        ("Libre", "libertad"),
        ("movimiento", "movimiento"),
        ("MOV", "movimiento"),
        ("CI", "movimiento"),
        ("ciudadanía", "movimiento"),
        ("Ciudadano", "movimiento"),
        ("institucional", "institucional"),
        ("IP", "institucional"),
        ("Institución Privada", "institucional"),
        ("privada", "institucional"),
        ("", "movimiento"),
        (None, "movimiento"),
        ("xyz", "movimiento"),
        ("tier1", "movimiento"),
    ]
    for valor, esperado in casos:
        obtenido = branding.normalizar_tipo_branding(valor)
        check(
            f"tipo: {valor!r} -> {esperado}",
            obtenido == esperado,
            repr(obtenido),
        )


# --------------------------------------------------------------------------- #
# (b) Tipo desde la seccion
# --------------------------------------------------------------------------- #
def test_tipo_desde_cuenta(check):
    print("(b) tipo_branding_desde_cuenta: dict, Cuenta fake y defensivo")
    casos = [
        ({"seccion": "JUS"}, "justicia"),
        ({"seccion": "LIB"}, "libertad"),
        ({"seccion": "CI"}, "movimiento"),
        ({"seccion": "IP"}, "institucional"),
        ({"seccion": "jus"}, "justicia"),
        ({"seccion": "Libertad"}, "libertad"),
        ({"seccion": "IP — Institución Privada"}, "institucional"),
        ({"seccion": ""}, "movimiento"),
        ({"seccion": "CD"}, "movimiento"),
        ({}, "movimiento"),
        (SimpleNamespace(seccion="JUS"), "justicia"),
        (SimpleNamespace(seccion="LIB"), "libertad"),
        (SimpleNamespace(seccion="CI"), "movimiento"),
        (SimpleNamespace(seccion="IP"), "institucional"),
        (SimpleNamespace(), "movimiento"),
        (None, "movimiento"),
    ]
    for cuenta, esperado in casos:
        obtenido = branding.tipo_branding_desde_cuenta(cuenta)
        check(
            f"seccion: {getattr(cuenta, 'seccion', cuenta)!r} -> {esperado}",
            obtenido == esperado,
            repr(obtenido),
        )
    check("seccion: objeto() no lanza", branding.tipo_branding_desde_cuenta(object()) == "movimiento")


# --------------------------------------------------------------------------- #
# (c) 28 cuentas con IA caida
# --------------------------------------------------------------------------- #
def test_local_ia_caida(check):
    print("(c) 28 cuentas con IA caida: plan local completo y valido")
    cuentas = _lote_28()
    with mock.patch.object(branding, "_openai_disponible", return_value=False):
        resultado = branding.generar_branding_por_cuenta(
            cuentas, contexto=_CONTEXTO, usar_ia=True
        )
        repetido = branding.generar_branding_por_cuenta(
            cuentas, contexto=_CONTEXTO, usar_ia=True
        )

    plan = resultado.get("plan") or {}
    check("local: ok=True", resultado.get("ok") is True, repr(resultado.get("error")))
    check("local: sin error", resultado.get("error") == "", repr(resultado.get("error")))
    check("local: origen local", resultado.get("origen") == "local")
    check("local: 28 planes", len(plan) == 28, len(plan))
    check(
        "local: todos los usuarios presentes",
        all(c["usuario"] in plan for c in cuentas),
    )

    esperados = {
        "JUS": "justicia",
        "LIB": "libertad",
        "CI": "movimiento",
        "IP": "institucional",
    }
    check(
        "local: tipo correcto por seccion",
        all(plan[c["usuario"]]["tipo"] == esperados[c["seccion"]] for c in cuentas),
    )

    nombres = [d.get("nombre") for d in plan.values()]
    handles = [d.get("handle") for d in plan.values()]
    bios = [d.get("bio") for d in plan.values()]

    check(
        "local: nombre 1..50",
        all(isinstance(n, str) and 1 <= len(n) <= 50 for n in nombres),
        [n for n in nombres if not (isinstance(n, str) and 1 <= len(n) <= 50)],
    )
    check(
        "local: nombre 2..4 palabras",
        all(2 <= len(str(n).split()) <= 4 for n in nombres),
        [n for n in nombres if not 2 <= len(str(n).split()) <= 4],
    )
    check(
        "local: handle 4..15 [A-Za-z0-9_]",
        all(isinstance(h, str) and branding.HANDLE_RE.match(h) for h in handles),
        [h for h in handles if not (isinstance(h, str) and branding.HANDLE_RE.match(h))],
    )
    check(
        "local: handle no inicia con digito",
        all(not str(h)[0].isdigit() for h in handles),
    )
    check(
        "local: bio no vacia y <=160",
        all(isinstance(b, str) and 0 < len(b) <= 160 for b in bios),
        [(b, len(b)) for b in bios if not (isinstance(b, str) and 0 < len(b) <= 160)],
    )
    check("local: ubicacion Mexico", all(d.get("ubicacion") == "México" for d in plan.values()))
    check(
        "local: origen_ia=False en todos",
        all(d.get("origen_ia") is False for d in plan.values()),
    )

    check(
        "local: handles unicos (case-insensitive)",
        len({str(h).lower() for h in handles}) == len(handles),
        len({str(h).lower() for h in handles}),
    )
    check(
        "local: nombres unicos",
        len({_norm(n) for n in nombres}) == len(nombres),
        len({_norm(n) for n in nombres}),
    )

    check(
        "local: nombres sin siglas de partidos",
        all(_sin_partido(n) for n in nombres),
        [n for n in nombres if not _sin_partido(n)],
    )
    check(
        "local: handles sin siglas de partidos",
        all(_sin_partido(h) and "morena" not in _norm(h) for h in handles),
        [h for h in handles if not (_sin_partido(h) and "morena" not in _norm(h))],
    )

    handles_cuentas = {
        _norm(c["usuario"]).replace(" ", "_") for c in cuentas
    } | {
        _norm(c["handle_actual"]).replace(" ", "_")
        for c in cuentas
        if c.get("handle_actual")
    }
    check(
        "local: handles no chocan con usuario/handle_actual",
        not ({_norm(h).replace(" ", "_") for h in handles} & handles_cuentas),
    )
    nombres_cuentas = {
        _norm(c["nombre_mostrado"]) for c in cuentas if c.get("nombre_mostrado")
    }
    check(
        "local: nombres no chocan con nombre_mostrado",
        not ({_norm(n) for n in nombres} & nombres_cuentas),
    )

    texto_plan = " ".join(_norm(n) + " " + _norm(b) for n, b in zip(nombres, bios))
    check(
        "local: no copia el contexto literal",
        not any(token in texto_plan for token in _TOKENS_CONTEXTO),
        [t for t in _TOKENS_CONTEXTO if t in texto_plan],
    )

    check("local: determinista", repetido.get("plan") == plan)
    check(
        "local: no usa handles genericos de proveedor",
        all(not branding._nombre_prohibido(n) for n in nombres),
    )


# --------------------------------------------------------------------------- #
# (d) Override por tipo_por_usuario
# --------------------------------------------------------------------------- #
def test_override(check):
    print("(d) tipo_por_usuario manda sobre la seccion")
    cuentas = [
        _cuenta("alpha", "CI"),
        _cuenta("beta", "CI"),
        _cuenta("gamma", "JUS"),
        _cuenta("delta", "LIB"),
        _cuenta("epsilon", "IP"),
        _cuenta("zeta", "CI"),
    ]
    overrides = {
        "alpha": "institucional",
        "@BETA": "Libertad",
        "gamma": "justicia",
        "delta": "movimiento",
        "epsilon": "desconocido",
    }
    with mock.patch.object(branding, "_openai_disponible", return_value=False):
        resultado = branding.generar_branding_por_cuenta(
            cuentas, tipo_por_usuario=overrides, usar_ia=True
        )
    plan = resultado["plan"]
    check("override: plan completo", resultado["ok"] and len(plan) == 6)
    check("override: alpha -> institucional", plan["alpha"]["tipo"] == "institucional")
    check("override: @BETA (mayus) -> libertad", plan["beta"]["tipo"] == "libertad")
    check("override: gamma -> justicia", plan["gamma"]["tipo"] == "justicia")
    check("override: delta -> movimiento", plan["delta"]["tipo"] == "movimiento")
    check(
        "override: desconocido -> movimiento (manda sobre IP)",
        plan["epsilon"]["tipo"] == "movimiento",
    )
    check(
        "override: sin entrada conserva seccion (CI)",
        plan["zeta"]["tipo"] == "movimiento",
    )


# --------------------------------------------------------------------------- #
# (e) IA simulada
# --------------------------------------------------------------------------- #
def test_ia_simulada(check):
    print("(e) IA simulada: items validos, invalidos y duplicados")
    cuentas = [
        _cuenta("ia_ok", "JUS"),
        _cuenta("ia_bad", "LIB"),
        _cuenta("ia_dup", "CI"),
        _cuenta("ia_nobio", "IP"),
    ]
    capturado = {}

    def fake_ia(lote, contexto, evitar_handles, evitar_nombres):
        capturado["lote"] = [info["usuario"] for info in lote]
        capturado["contexto"] = contexto
        return [
            {
                "usuario": "ia_ok",
                "nombre": "Justicia Viva",
                "handle": "JusticiaVivaMX",
                "bio": "Justicia, verdad y derechos para las victimas.",
            },
            {
                "usuario": "ia_bad",
                "nombre": "PAN de México",
                "handle": "panmexico",
                "bio": "Una bio valida pero el nombre esta prohibido.",
            },
            {
                "usuario": "ia_dup",
                "nombre": "Libertad Unida",
                "handle": "JusticiaVivaMX",
                "bio": "Libertad y derechos para todas las personas.",
            },
            {
                "usuario": "ia_nobio",
                "nombre": "Observatorio Ciudadano",
                "handle": "observaciudadano",
                "bio": "",
            },
        ]

    with mock.patch.object(branding, "_openai_disponible", return_value=True), \
            mock.patch.object(branding, "_pedir_lote_ia", side_effect=fake_ia):
        resultado = branding.generar_branding_por_cuenta(
            cuentas, contexto=_CONTEXTO, usar_ia=True
        )

    plan = resultado["plan"]
    check("ia: plan completo", resultado["ok"] and len(plan) == 4)
    check("ia: lote de 4 cuentas", capturado.get("lote") == [
        "ia_ok", "ia_bad", "ia_dup", "ia_nobio"
    ])
    check("ia: el contexto llega como referencia", capturado.get("contexto") == _CONTEXTO)
    check("ia: origen mixto", resultado["origen"] == "mixto", resultado["origen"])

    check(
        "ia: item valido usa nombre de IA",
        plan["ia_ok"]["nombre"] == "Justicia Viva",
        plan["ia_ok"]["nombre"],
    )
    check(
        "ia: item valido usa bio de IA",
        plan["ia_ok"]["bio"].startswith("Justicia, verdad y derechos"),
        plan["ia_ok"]["bio"],
    )
    check("ia: item valido origen_ia=True", plan["ia_ok"]["origen_ia"] is True)
    check(
        "ia: handle de IA normalizado a minusculas",
        plan["ia_ok"]["handle"] == "justiciavivamx",
        plan["ia_ok"]["handle"],
    )
    check(
        "ia: nombre prohibido cae a local",
        plan["ia_bad"]["origen_ia"] is False
        and plan["ia_bad"]["nombre"] != "PAN de México",
        plan["ia_bad"]["nombre"],
    )
    check(
        "ia: handle duplicado se repara y sigue siendo unico",
        plan["ia_dup"]["origen_ia"] is True
        and _norm(plan["ia_dup"]["handle"]) != _norm(plan["ia_ok"]["handle"]),
        plan["ia_dup"]["handle"],
    )
    check(
        "ia: bio vacia cae a local",
        plan["ia_nobio"]["origen_ia"] is False and bool(plan["ia_nobio"]["bio"]),
    )

    handles = [str(d["handle"]).lower() for d in plan.values()]
    check("ia: handles unicos tras validar", len(set(handles)) == len(handles))
    check(
        "ia: todos los handles cumplen el patron",
        all(branding.HANDLE_RE.match(str(d["handle"])) for d in plan.values()),
    )
    check(
        "ia: ningun nombre usa siglas de partidos",
        all(_sin_partido(d["nombre"]) for d in plan.values()),
    )


def test_ia_lotes_y_fallos(check):
    print("(e2) IA por lotes <=15, usar_ia=False y excepcion controlada")
    cuentas = [_cuenta(f"lote_{i:02d}", ["JUS", "LIB", "CI", "IP"][i % 4]) for i in range(20)]
    tamanos = []

    def fake_vacio(lote, contexto, evitar_handles, evitar_nombres):
        tamanos.append(len(lote))
        return []

    with mock.patch.object(branding, "_openai_disponible", return_value=True), \
            mock.patch.object(branding, "_pedir_lote_ia", side_effect=fake_vacio):
        resultado = branding.generar_branding_por_cuenta(cuentas, usar_ia=True)
    check("ia: lotes <=15", all(n <= 15 for n in tamanos), tamanos)
    check("ia: 20 cuentas -> lotes 15+5", tamanos == [15, 5], tamanos)
    check(
        "ia: sin items completa local",
        resultado["ok"]
        and len(resultado["plan"]) == 20
        and resultado["origen"] == "local",
        resultado["origen"],
    )

    llamadas = []

    def fake_no_llamar(*args, **kwargs):
        llamadas.append(args)
        return []

    with mock.patch.object(branding, "_openai_disponible", return_value=True), \
            mock.patch.object(branding, "_pedir_lote_ia", side_effect=fake_no_llamar):
        branding.generar_branding_por_cuenta(cuentas[:5], usar_ia=False)
    check("ia: usar_ia=False no llama a la IA", llamadas == [])

    def boom(*args, **kwargs):
        raise RuntimeError("fallo simulado de IA")

    with mock.patch.object(branding, "_openai_disponible", return_value=True), \
            mock.patch.object(branding, "_pedir_lote_ia", side_effect=boom):
        roto = branding.generar_branding_por_cuenta(cuentas[:5], usar_ia=True)
    check("ia: excepcion no rompe (ok=True)", roto["ok"] is True)
    check("ia: excepcion completa el plan", len(roto["plan"]) == 5)
    check("ia: excepcion se reporta en error", bool(roto["error"]), roto["error"])
    check("ia: excepcion deja origen local", roto["origen"] == "local", roto["origen"])
    check(
        "ia: excepcion no marca origen_ia",
        all(d["origen_ia"] is False for d in roto["plan"].values()),
    )


# --------------------------------------------------------------------------- #
# Handles completos (no genericos ni fragmentos colgantes)
# --------------------------------------------------------------------------- #
def test_handles_completos(check):
    print("(f) handles: completos, sin conectores colgantes y unicos")
    import random

    rechazados = (
        "unidos_por",
        "unidospor",
        "instituto_de",
        "unidad",
        "voz",
        "justicia",
        "libertad",
        "observatorio",
    )
    for handle in rechazados:
        check(
            f"handle: rechaza generico/colgante {handle!r}",
            branding._handle_completo(handle) is False,
            handle,
        )
    aceptados = (
        "UnidosPorGente",
        "UnidosNuestra",
        "JusticiaYaMX",
        "VozLibertad",
        "MariaLopez",
        "ComunidadActiva",
        "InstitutoMX",
        "Lupita2026",
    )
    for handle in aceptados:
        check(
            f"handle: acepta completo {handle!r}",
            branding._handle_completo(handle) is True,
            handle,
        )

    nombres = (
        "Unidos por Nuestra Gente",
        "Justicia Ya",
        "Voz de Libertad",
        "Instituto de Estudios",
        "Comunidad Activa",
        "María López",
        "Lupita Hernández",
        "Unidad",
        "Observatorio de Políticas",
        "Movimiento Verde",
        "Fuerza de la Gente",
        "Instituto de Datos",
        "Frente por México",
        "Colectivo de Mujeres",
        "Red de Vecinos",
        "Unidos por el Cambio",
        "Ciudadanía Activa",
        "Por la Verdad",
    )
    usados = set()
    generados = {}
    for nombre in nombres:
        handle = branding._handle_desde_nombre(
            nombre, usados, random.Random(7)
        )
        generados[nombre] = handle
        usados.add(branding._clave_handle(handle))
        check(
            f"handle: {nombre!r} -> valido y completo",
            bool(branding.HANDLE_RE.match(handle))
            and branding._handle_completo(handle)
            and not branding._handle_prohibido(handle),
            handle,
        )
    check(
        "handle: no genera el fragmento 'unidos_por'",
        "unidos_por" not in {h.lower() for h in generados.values()},
        generados,
    )
    check(
        "handle: 'Unidad' no queda como palabra generica sola",
        generados.get("Unidad", "").lower() != "unidad",
        generados.get("Unidad"),
    )
    check(
        "handle: todos unicos en el lote",
        len({branding._clave_handle(h) for h in generados.values()})
        == len(generados),
        generados,
    )
    check(
        "handle: 'Unidos por Nuestra Gente' usa palabras completas",
        generados.get("Unidos por Nuestra Gente")
        in ("UnidosNuestra", "UnidosGente", "UnidosNuestraGente"),
        generados.get("Unidos por Nuestra Gente"),
    )

    info = {"usuario": "u_handle", "tipo": "movimiento", "registro": "activista"}
    item = {
        "nombre": "Unidos por Nuestra Gente",
        "handle": "unidos_por",
        "bio": "Unidos por una causa justa y digna.",
    }
    validado = branding._validar_item_ia(item, info, set(), set(), "")
    check(
        "handle IA: reemplaza 'unidos_por' por uno completo",
        bool(validado)
        and validado.get("handle", "").lower() != "unidos_por"
        and branding._handle_completo(validado.get("handle", "")),
        validado,
    )

    # Planes viejos: reparar handles genericos antes de ejecutar.
    plan_viejo = {
        "u1": {"nombre": "Unidos por Nuestra Gente", "handle": "unidos_por"},
        "u2": {"nombre": "Justicia Ya", "handle": "JusticiaYa"},
        "u3": {"nombre": "Unidad", "handle": "unidad"},
        "u4": {"nombre": "Sin handle", "handle": ""},
    }
    reparado = branding.reparar_handles(
        plan_viejo, cuentas_extra=["UnidosNuestra"]
    )
    plan_nuevo = reparado.get("plan") or {}
    check(
        "reparar: corrige los handles genericos/colgantes",
        reparado.get("reparados") == 2
        and set(reparado.get("usuarios") or []) == {"u1", "u3"},
        reparado.get("usuarios"),
    )
    check(
        "reparar: u1 deja de ser unidos_por y usa handle completo",
        plan_nuevo.get("u1", {}).get("handle", "").lower() != "unidos_por"
        and branding._handle_completo(
            plan_nuevo.get("u1", {}).get("handle", "")
        ),
        plan_nuevo.get("u1"),
    )
    check(
        "reparar: u2 valido no se toca",
        plan_nuevo.get("u2", {}).get("handle") == "JusticiaYa",
        plan_nuevo.get("u2"),
    )
    check(
        "reparar: u3 deja de ser 'unidad' solo y usa handle completo",
        plan_nuevo.get("u3", {}).get("handle", "").lower() != "unidad"
        and branding._handle_completo(
            plan_nuevo.get("u3", {}).get("handle", "")
        ),
        plan_nuevo.get("u3"),
    )
    check(
        "reparar: no inventa handle si la entrada no traia ninguno",
        plan_nuevo.get("u4", {}).get("handle") == "",
        plan_nuevo.get("u4"),
    )
    check(
        "reparar: tolera un plan invalido",
        branding.reparar_handles(None).get("reparados") == 0,
        branding.reparar_handles(None),
    )


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
def run(check):
    """Ejecuta los checks con el `check` del runner (o del marco local)."""
    test_normalizar_tipo(check)
    test_tipo_desde_cuenta(check)
    test_local_ia_caida(check)
    test_override(check)
    test_ia_simulada(check)
    test_ia_lotes_y_fallos(check)
    test_handles_completos(check)


if __name__ == "__main__":
    # Ejecucion suelta: `python tests/test_branding_cuentas.py`.
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
