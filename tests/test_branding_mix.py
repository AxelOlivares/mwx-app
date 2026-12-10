# -*- coding: utf-8 -*-
"""MWX BRANDING: mezcla de identidad (activista / ciudadana / politica).

Cubre, sin red, sin Chrome y sin Tk (el reparto se prueba como helper):
  - ``normalizar_registro_branding`` (acentos, sinonimos y vacio);
  - prompt de IA con las 3 reglas de registro y el campo por cuenta;
  - fallback local: ciudadana -> personas comunes, activista -> causa;
  - ``registro_por_usuario`` en el plan y retrocompatibilidad sin el kwarg;
  - reparto "mezcla" equilibrado (diferencia entre conteos <= 1);
  - ``_worker_generar`` pasa el mapa solo cuando no es None;
  - ``_aplicar_generacion`` conserva ``registro`` y descarta ``tipo``;
  - ``plan.json`` persiste registro valido y la seleccion de cuentas.

Uso:
    .venv/Scripts/python.exe tests/test_branding_mix.py
"""
from __future__ import annotations

import os
import queue
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_CLAVES_ENV = (
    "MWX_BRANDING_DATA_DIR",
    "MWX_DATA_DIR",
    "DATABASE_URL",
    "SECRET_KEY",
    "OPENAI_API_KEY",
    "OPENAI_API_BASE",
    "OPENAI_BASE_URL",
    "MWX_API_URL",
)


def _entorno(tmp: Path) -> dict:
    previos = {clave: os.environ.get(clave) for clave in _CLAVES_ENV}
    os.environ["MWX_BRANDING_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp / 'test.db').as_posix()}"
    os.environ.setdefault("SECRET_KEY", "mwx-branding-mix")
    os.environ["OPENAI_API_KEY"] = "sk-test-branding-mix"
    os.environ.pop("OPENAI_API_BASE", None)
    os.environ.pop("OPENAI_BASE_URL", None)
    return previos


def _restaurar(previos: dict) -> None:
    for clave, valor in previos.items():
        if valor is None:
            os.environ.pop(clave, None)
        else:
            os.environ[clave] = valor


def _norm(texto) -> str:
    desc = unicodedata.normalize("NFKD", str(texto or ""))
    plano = "".join(c for c in desc if not unicodedata.combining(c))
    return plano.strip().lower()


def _cuenta(usuario, seccion="CI"):
    return {
        "usuario": usuario,
        "seccion": seccion,
        "tipo_cuenta": "",
        "personalidad": "",
        "nombre_mostrado": "",
        "perfil_personalidad": "",
        "handle_actual": "",
    }


def _lote(registro, cantidad=12, secciones=("CI", "LIB", "JUS")):
    return [
        _cuenta(f"{registro}_{i:02d}", secciones[i % len(secciones)])
        for i in range(cantidad)
    ]


def _generar_local(branding, cuentas, mapa):
    with mock.patch.object(branding, "_openai_disponible", return_value=False):
        return branding.generar_branding_por_cuenta(
            cuentas,
            usar_ia=True,
            registro_por_usuario=mapa,
        )


def _mapa(cuentas, registro):
    return {cuenta["usuario"]: registro for cuenta in cuentas}


# --------------------------------------------------------------------------- #
# (a) Normalizacion del registro
# --------------------------------------------------------------------------- #
def test_normalizar_registro(check, branding):
    print("(a) normalizar_registro_branding: acentos, sinonimos y vacio")
    check(
        "registros: REGISTROS_BRANDING expone los 3",
        set(branding.REGISTROS_BRANDING) == {"politica", "activista", "ciudadana"},
        sorted(branding.REGISTROS_BRANDING),
    )
    casos = [
        ("politica", "politica"),
        ("Política", "politica"),
        ("POLITICA", "politica"),
        (" político ", "politica"),
        ("activista", "activista"),
        ("Activista", "activista"),
        ("activismo", "activista"),
        ("ciudadana", "ciudadana"),
        ("Ciudadana", "ciudadana"),
        ("ciudadano", "ciudadana"),
        ("", ""),
        (None, ""),
        ("xyz", ""),
        ("tier1", ""),
    ]
    for valor, esperado in casos:
        obtenido = branding.normalizar_registro_branding(valor)
        check(
            f"registro: {valor!r} -> {esperado!r}",
            obtenido == esperado,
            repr(obtenido),
        )


# --------------------------------------------------------------------------- #
# (b) Prompt con registro
# --------------------------------------------------------------------------- #
def test_prompt_registro(check, branding):
    print("(b) prompt de IA: 3 reglas de registro y campo por cuenta")
    lote = [
        {
            "usuario": "u_pol",
            "tipo": "institucional",
            "registro": "politica",
        },
        {
            "usuario": "u_act",
            "tipo": "movimiento",
            "registro": "activista",
        },
        {
            "usuario": "u_ciu",
            "tipo": "movimiento",
            "registro": "ciudadana",
        },
    ]
    prompt = branding._construir_prompt_branding(
        lote, "aviario Durango descuentazo", set(), set()
    )
    check(
        "prompt: incluye registro por cuenta",
        all(
            f'"registro": "{registro}"' in prompt
            for registro in ("politica", "activista", "ciudadana")
        ),
        prompt[:200],
    )
    check(
        "prompt: regla de politica",
        "- politica: tono formal y publico" in prompt,
    )
    check(
        "prompt: regla de activista",
        "- activista: colectivo o causa combativa" in prompt,
    )
    check(
        "prompt: regla de ciudadana",
        "- ciudadana: persona comun mexicana" in prompt,
    )
    check(
        "prompt: prohibe copiar el contexto",
        "PROHIBIDO copiar el contexto literal" in prompt,
    )
    sin_registro = branding._construir_prompt_branding(
        [{"usuario": "u1", "tipo": "movimiento"}], "", set(), set()
    )
    check(
        "prompt: sin registro no agrega el campo (retrocompatible)",
        '"registro"' not in sin_registro,
    )


# --------------------------------------------------------------------------- #
# (c) Fallback local por registro
# --------------------------------------------------------------------------- #
def test_local_ciudadana(check, branding):
    print("(c1) fallback ciudadana: personas comunes, sin consignas")
    cuentas = _lote("ciudadana", 12, ("CI", "LIB", "JUS", "IP"))
    resultado = _generar_local(branding, cuentas, _mapa(cuentas, "ciudadana"))
    plan = resultado.get("plan") or {}
    check("ciudadana: plan completo", resultado.get("ok") and len(plan) == 12)
    check(
        "ciudadana: registro en cada entrada",
        all(d.get("registro") == "ciudadana" for d in plan.values()),
    )

    nombres = [str(d.get("nombre") or "") for d in plan.values()]
    handles = [str(d.get("handle") or "") for d in plan.values()]
    bios = [str(d.get("bio") or "") for d in plan.values()]
    causa = ("movimiento", "justicia", "libertad", "voz", "voces", "ciudadan")
    check(
        "ciudadana: nombres de persona (sin consignas de causa)",
        all(
            nombre
            and 2 <= len(nombre.split()) <= 4
            and not any(token in _norm(nombre) for token in causa)
            for nombre in nombres
        ),
        [n for n in nombres if any(t in _norm(n) for t in causa)],
    )
    check(
        "ciudadana: handles validos y unicos",
        len({h.lower() for h in handles}) == len(handles)
        and all(branding.HANDLE_RE.match(h) for h in handles),
        handles,
    )
    check(
        "ciudadana: bios no vacias y <=160",
        all(0 < len(bio) <= 160 for bio in bios),
        [(b, len(b)) for b in bios if not 0 < len(b) <= 160],
    )
    repetido = _generar_local(branding, cuentas, _mapa(cuentas, "ciudadana"))
    check("ciudadana: determinista", repetido.get("plan") == plan)


def test_local_activista(check, branding):
    print("(c2) fallback activista: conserva nombres de causa")
    cuentas = _lote("activista", 12, ("CI", "LIB", "JUS"))
    resultado = _generar_local(branding, cuentas, _mapa(cuentas, "activista"))
    plan = resultado.get("plan") or {}
    check("activista: plan completo", resultado.get("ok") and len(plan) == 12)
    check(
        "activista: registro en cada entrada",
        all(d.get("registro") == "activista" for d in plan.values()),
    )
    tokens_causa = (
        "movimiento",
        "ciudadan",
        "unidos",
        "voces",
        "voz",
        "fuerza",
        "comunidad",
        "barrio",
        "pueblo",
        "red",
        "alianza",
        "causa",
        "gente",
        "corazon",
        "libertad",
        "libre",
        "democracia",
        "derecho",
        "expresion",
        "censura",
        "prensa",
        "justicia",
        "verdad",
        "dignidad",
        "impunidad",
        "memoria",
        "reparacion",
        "paz",
    )
    nombres = [str(d.get("nombre") or "") for d in plan.values()]
    check(
        "activista: nombres con vocabulario de causa",
        all(any(token in _norm(nombre) for token in tokens_causa) for nombre in nombres),
        [n for n in nombres if not any(t in _norm(n) for t in tokens_causa)],
    )
    handles = [str(d.get("handle") or "") for d in plan.values()]
    bios = [str(d.get("bio") or "") for d in plan.values()]
    check(
        "activista: handles validos y unicos",
        len({h.lower() for h in handles}) == len(handles)
        and all(branding.HANDLE_RE.match(h) for h in handles),
    )
    check(
        "activista: bios no vacias y <=160",
        all(0 < len(bio) <= 160 for bio in bios),
    )

    # El registro activista debe mandar incluso en seccion IP (institucional):
    # nada de "Instituto", "Observatorio", "Centro de Analisis", etc.
    cuentas_ip = _lote("activista_ip", 6, ("IP",))
    plan_ip = (_generar_local(
        branding, cuentas_ip, _mapa(cuentas_ip, "activista")
    ).get("plan") or {})
    tokens_institucionales = (
        "instituto",
        "observatorio",
        "centro",
        "laboratorio",
        "consejo",
        "analisis",
        "politicas",
    )
    nombres_ip = [str(d.get("nombre") or "") for d in plan_ip.values()]
    check(
        "activista/IP: el registro manda y no usa nombres de instituto",
        len(plan_ip) == 6
        and all(
            nombre
            and not any(
                token in _norm(nombre) for token in tokens_institucionales
            )
            for nombre in nombres_ip
        ),
        nombres_ip,
    )


# --------------------------------------------------------------------------- #
# (d) Contrato publico
# --------------------------------------------------------------------------- #
def test_contrato(check, branding):
    print("(d) registro_por_usuario en el plan y retrocompatibilidad")
    cuentas = _lote("contrato", 4, ("CI", "LIB", "JUS", "IP"))

    sin_kwarg = branding.generar_branding_por_cuenta(cuentas, usar_ia=False)
    check(
        "contrato: sin kwarg NO incluye registro",
        sin_kwarg.get("ok")
        and all("registro" not in d for d in (sin_kwarg.get("plan") or {}).values()),
        [(u, sorted(d)) for u, d in (sin_kwarg.get("plan") or {}).items()],
    )
    repetido = branding.generar_branding_por_cuenta(cuentas, usar_ia=False)
    check(
        "contrato: sin kwarg es determinista (mismo plan)",
        repetido.get("plan") == sin_kwarg.get("plan"),
    )

    parcial = branding.generar_branding_por_cuenta(
        cuentas,
        usar_ia=False,
        registro_por_usuario={"@CONTRATO_00": "Ciudadana"},
    )
    plan = parcial.get("plan") or {}
    check(
        "contrato: mapa tolera @/mayusculas",
        plan.get("contrato_00", {}).get("registro") == "ciudadana",
        sorted(plan.get("contrato_00") or {}),
    )
    check(
        "contrato: cuentas sin registro no llevan la clave",
        all(
            "registro" not in plan.get(c["usuario"], {})
            for c in cuentas[1:]
        ),
    )
    check(
        "contrato: tipo sigue en el plan del backend",
        all(d.get("tipo") in branding.TIPOS_BRANDING for d in plan.values()),
    )


# --------------------------------------------------------------------------- #
# (e) Reparto "mezcla" de la app
# --------------------------------------------------------------------------- #
def test_reparto_mezcla(check, branding_app):
    print("(e) reparto mezcla equilibrado (activista/ciudadana/politica)")
    usuarios = [f"mix_{i:02d}" for i in range(28)]
    mapa = branding_app._repartir_mezcla_identidad(usuarios)
    conteo = branding_app._conteo_registros(mapa)
    check(
        "mezcla: todas las cuentas repartidas",
        sorted(mapa) == sorted(usuarios) and len(mapa) == len(usuarios),
    )
    check(
        "mezcla: solo los 3 registros",
        set(mapa.values()) == set(branding_app.REGISTROS_IDENTIDAD),
        sorted(set(mapa.values())),
    )
    check(
        "mezcla: diferencia entre conteos <= 1",
        max(conteo.values()) - min(conteo.values()) <= 1,
        conteo,
    )
    for cantidad in (2, 3, 4, 5, 7):
        reparto = branding_app._repartir_mezcla_identidad(
            [f"u{i}" for i in range(cantidad)]
        )
        cuentas = branding_app._conteo_registros(reparto)
        if (
            len(reparto) != cantidad
            or max(cuentas.values()) - min(cuentas.values()) > 1
        ):
            check(f"mezcla: {cantidad} cuentas equilibradas", False, cuentas)
            break
    else:
        check("mezcla: 2/3/4/5/7 cuentas equilibradas", True)
    check("mezcla: lista vacia -> {}", branding_app._repartir_mezcla_identidad([]) == {})


# --------------------------------------------------------------------------- #
# (f) Wiring de la app (sin Tk)
# --------------------------------------------------------------------------- #
def test_worker_y_aplicar(check, branding_app, branding, plan_mod):
    print("(f) _worker_generar y _aplicar_generacion (sin Tk)")
    capturado = {}

    def fake_generar(cuentas, **kwargs):
        capturado["kwargs"] = dict(kwargs)
        return {"ok": True, "plan": {}, "origen": "local", "error": ""}

    original = branding.generar_branding_por_cuenta
    branding.generar_branding_por_cuenta = fake_generar
    try:
        falso = SimpleNamespace(
            _cola=queue.Queue(),
            _registrar_error=lambda error: None,
        )
        branding_app.BrandingApp._worker_generar(
            falso,
            [{"usuario": "u1"}],
            "ctx",
            False,
            {"u1": "activista"},
        )
        evento, _resultado = falso._cola.get(timeout=3)
        check("worker: emite generacion_ok", evento == "generacion_ok")
        check(
            "worker: pasa registro_por_usuario cuando viene",
            capturado.get("kwargs", {}).get("registro_por_usuario")
            == {"u1": "activista"},
            capturado.get("kwargs"),
        )

        capturado.clear()
        branding_app.BrandingApp._worker_generar(
            falso,
            [{"usuario": "u1"}],
            "ctx",
            False,
        )
        falso._cola.get(timeout=3)
        check(
            "worker: sin mapa NO pasa el kwarg (3 args compatibles)",
            "registro_por_usuario" not in capturado.get("kwargs", {}),
            capturado.get("kwargs"),
        )
    finally:
        branding.generar_branding_por_cuenta = original

    class _AppFalso:
        def __init__(self):
            self.plan = {"u1": {"nombre": "Viejo", "registro": "activista"}}
            self._detalle_usuario = ""
            self._arbol = None
            self._lbl_estado = None
            self._txt_log = None

        def _persistir_plan(self):
            plan_mod.guardar_plan(self.plan)

        def _refrescar_tabla(self):
            pass

        def _mensaje(self, *_args, **_kwargs):
            pass

        def _log(self, *_args, **_kwargs):
            pass

    app = _AppFalso()
    branding_app.BrandingApp._aplicar_generacion(
        app,
        {
            "origen": "local",
            "plan": {
                "u1": {
                    "tipo": "justicia",
                    "nombre": "Nombre Nuevo",
                    "handle": "nuevo_handle",
                    "bio": "Bio nueva.",
                    "ubicacion": "México",
                    "registro": "ciudadana",
                    "origen_ia": False,
                }
            },
        },
    )
    check(
        "aplicar: conserva registro y descarta tipo",
        app.plan["u1"].get("registro") == "ciudadana"
        and "tipo" not in app.plan["u1"],
        sorted(app.plan["u1"]),
    )
    branding_app.BrandingApp._aplicar_generacion(
        app,
        {
            "origen": "local",
            "plan": {
                "u1": {
                    "tipo": "libertad",
                    "nombre": "Otro Nombre",
                    "handle": "otro_handle",
                    "bio": "Otra bio.",
                    "ubicacion": "México",
                    "origen_ia": False,
                }
            },
        },
    )
    check(
        "aplicar: sin registro en la entrada se elimina el anterior",
        "registro" not in app.plan["u1"],
        sorted(app.plan["u1"]),
    )


# --------------------------------------------------------------------------- #
# (g) plan.json
# --------------------------------------------------------------------------- #
def test_plan(check, plan_mod):
    print("(g) plan.json: registro valido y seleccion de cuentas")
    guardado = plan_mod.guardar_plan(
        {
            "u1": {
                "nombre": "Nombre Uno",
                "handle": "handle_uno",
                "bio": "Bio uno.",
                "ubicacion": "México",
                "registro": "Activista",
            },
            "u2": {
                "nombre": "Nombre Dos",
                "handle": "handle_dos",
                "bio": "Bio dos.",
                "ubicacion": "México",
                "registro": "desconocido",
            },
        },
        seleccionados=["u1", "@u2", "u1", ""],
    )
    check("plan: guardar_plan devuelve True", guardado)
    cargado = plan_mod.cargar_plan()
    plan = cargado.get("plan") or {}
    check(
        "plan: registro valido se conserva",
        plan.get("u1", {}).get("registro") == "activista",
        sorted(plan.get("u1") or {}),
    )
    check(
        "plan: registro invalido se descarta",
        "registro" not in plan.get("u2", {}),
        sorted(plan.get("u2") or {}),
    )
    check(
        "plan: seleccion normalizada (sin @ ni duplicados)",
        cargado.get("seleccionados") == ["u1", "u2"],
        cargado.get("seleccionados"),
    )
    texto = ""
    try:
        texto = plan_mod.ruta_plan().read_text(encoding="utf-8")
    except OSError:
        texto = ""
    check("plan: sigue sin persistir tipo", '"tipo"' not in texto)


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
def run(check) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="mwx_branding_mix_"))
    previos = _entorno(tmp)
    constantes_base = {}
    try:
        # `mwx_branding.config` parcha `mwx_app.config` al importarse; se
        # restaura al final para no contaminar a los demas tests.
        from mwx_app import config as base_config

        constantes_base = {
            "APP_NOMBRE": base_config.APP_NOMBRE,
            "ARCHIVO_SESION": base_config.ARCHIVO_SESION,
            "ARCHIVO_RECORDAR": base_config.ARCHIVO_RECORDAR,
            "ARCHIVO_MAQUINA": base_config.ARCHIVO_MAQUINA,
        }

        from cuentas import branding
        from mwx_branding import app as branding_app
        from mwx_branding import plan as plan_mod

        test_normalizar_registro(check, branding)
        test_prompt_registro(check, branding)
        test_local_ciudadana(check, branding)
        test_local_activista(check, branding)
        test_contrato(check, branding)
        test_reparto_mezcla(check, branding_app)
        test_worker_y_aplicar(check, branding_app, branding, plan_mod)
        test_plan(check, plan_mod)
    finally:
        if constantes_base:
            try:
                from mwx_app import config as base_config

                for clave, valor in constantes_base.items():
                    setattr(base_config, clave, valor)
            except Exception:
                pass
        _restaurar(previos)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
