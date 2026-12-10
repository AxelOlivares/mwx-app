# -*- coding: utf-8 -*-
"""Tests del runner de brandeo (`plataformas/twitter/branding.py`).

Solo stdlib + fakes: sin Chrome, sin red, sin BD real. Se verifica el contrato
de `docs/specs/mwx-branding.md`: orden de cuentas, omisiones sin abrir Chrome,
fotos/portadas, @ apagado por defecto, callback, cancelacion, tolerancia a
fallos, cierre del navegador y deteccion de verificacion humana.
"""
from __future__ import annotations

import contextlib
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import core.registro as registro_mod  # noqa: E402
import core.verificacion as verificacion_mod  # noqa: E402
import plataformas.twitter.branding as branding  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers de test
# ---------------------------------------------------------------------------
@contextlib.contextmanager
def _parches(*cambios):
    originales = []
    try:
        for objeto, nombre, valor in cambios:
            originales.append((objeto, nombre, getattr(objeto, nombre)))
            setattr(objeto, nombre, valor)
        yield
    finally:
        for objeto, nombre, valor in reversed(originales):
            setattr(objeto, nombre, valor)


class _FakeFwd:
    def estadisticas(self):
        return {"subida": 11, "bajada": 22, "total": 33}


class _FakeBot:
    """TwitterBot falso: registra llamadas y devuelve resultados configurables."""

    instancias = []
    config = {}
    _lock = threading.Lock()
    _en_curso = 0
    _max_en_curso = 0

    def __init__(self, usuario, modo_local=False):
        if _FakeBot.config.get("falla_crear") == usuario:
            raise RuntimeError("chrome no arranca")
        self.usuario = usuario
        self.modo_local = bool(modo_local)
        self.driver = object()
        self.ultimo_error = ""
        self.ultimo_refresh = ""
        self._fwd_proxy = _FakeFwd() if _FakeBot.config.get("fwd") else None
        self.driver_ok = bool(_FakeBot.config.get("driver_ok", True))
        self.resultados = dict(_FakeBot.config.get("resultados") or {})
        self.fallos_cambio = {
            clave: list(valor)
            for clave, valor in (_FakeBot.config.get("fallos_cambio") or {}).items()
        }
        self.anti_bot = list(_FakeBot.config.get("anti_bot") or [])
        self.iniciado = False
        self.preparado = False
        self.cerrado = False
        self.guardado = False
        self.cambios = []
        self.aplicaciones = []
        with _FakeBot._lock:
            _FakeBot.instancias.append(self)

    @classmethod
    def reset(cls, **config):
        with cls._lock:
            cls.instancias = []
            cls.config = dict(config)
            cls._en_curso = 0
            cls._max_en_curso = 0
        return cls

    def iniciar_driver(self, proxy_dinamico=False, **_kw):
        self.iniciado = True
        self.proxy_dinamico = bool(proxy_dinamico)
        return self.driver_ok

    def preparar_sesion_cdp(self):
        self.preparado = True
        return True

    def cambiar_cuenta(self, usuario, proxy=""):
        self.cambios.append((usuario, proxy))
        errores = self.fallos_cambio.get(usuario) or []
        if errores:
            self.ultimo_error = errores.pop(0)
            return False
        self.usuario = usuario
        return True

    def actualizar_perfil_completo(self, **kwargs):
        with _FakeBot._lock:
            _FakeBot._en_curso += 1
            _FakeBot._max_en_curso = max(
                _FakeBot._max_en_curso, _FakeBot._en_curso
            )
        try:
            self.aplicaciones.append(dict(kwargs))
            pausa = float(_FakeBot.config.get("pausa_perfil", 0) or 0)
            if pausa > 0:
                time.sleep(pausa)
            callback = kwargs.get("callback")
            pasos = [
                ("login", True, "sesion iniciada"),
                ("nombre", True, "nombre actualizado"),
                ("bio", True, "bio actualizada"),
            ]
            for indice, (paso, ok, detalle) in enumerate(pasos, start=1):
                if callback is not None:
                    callback(indice, len(pasos), paso, ok, detalle)
            valor = self.resultados.get(self.usuario, {"ok": True})
            if isinstance(valor, list):
                valor = valor.pop(0) if valor else {"ok": True}
            if isinstance(valor, Exception):
                raise valor
            if not isinstance(valor, dict):
                valor = {"ok": bool(valor)}
            valor = dict(valor)
            valor.setdefault(
                "pasos",
                [{"paso": p, "ok": o, "detalle": d} for p, o, d in pasos],
            )
            return valor
        finally:
            with _FakeBot._lock:
                _FakeBot._en_curso -= 1

    def es_pagina_anti_bot(self):
        if self.anti_bot:
            return bool(self.anti_bot.pop(0))
        return False

    def guardar_sesion_actual(self):
        self.guardado = True
        return True

    def cerrar(self):
        self.cerrado = True


def _cuenta(usuario, **extra):
    datos = {
        "usuario": usuario,
        "password": f"secreto-{usuario}",
        "auth_token": "token",
        "cookies_json": None,
        "cookies_path": "",
        "activa": True,
        "status": "imported",
        "verificacion_pendiente": False,
        "verificacion_motivo": "",
    }
    datos.update(extra)
    return datos


def _sin_sesion(**extra):
    return _cuenta(
        extra.pop("usuario"),
        auth_token="",
        cookies_json=None,
        cookies_path="",
        **extra,
    )


def _nombre_libre(prefijo="zz_brand_test"):
    """Usuario que no puede tener `.pkl` real en data/cookies/twitter."""
    return f"{prefijo}_{uuid.uuid4().hex[:10]}"


def _plan(usuarios, handle=True):
    salida = {}
    for usuario in usuarios:
        salida[usuario] = {
            "tipo": "justicia",
            "nombre": f"Nombre {usuario}",
            "handle": f"@{usuario}"[:16] if handle else "",
            "bio": f"Bio de {usuario}",
            "ubicacion": "Mexico",
            "origen_ia": True,
        }
    return salida


def _crear_bot_fake(usuario):
    """Mismo contrato que el helper real: bot en modo local."""
    return _FakeBot(usuario, modo_local=True)


def _correr(
    plan,
    cuentas=None,
    extras=(),
    parchear_verificacion=True,
    parchear_registro=True,
    parchear_suspension=True,
    **kwargs,
):
    """Ejecuta el runner con fakes (sin BD ni Chrome)."""
    cuentas = list(cuentas or [])
    _FakeBot.reset(**kwargs.pop("bot_config", {}))
    indice = {c["usuario"].lower(): c for c in cuentas}
    parches = [
        (branding, "_crear_bot", _crear_bot_fake),
        (
            branding,
            "_cargar_cuentas_bd",
            lambda usuarios: (dict(indice), ""),
        ),
        (branding, "_asignar_proxies", lambda usuarios, pais: ({}, "")),
        (branding, "_dormir", lambda segundos, cancelar=None: None),
    ]
    if parchear_verificacion:
        parches.append((branding, "_marcar_pendiente", lambda u, m: True))
    if parchear_registro:
        parches.append((branding, "_registrar", lambda u, e, d="": None))
    if parchear_suspension:
        parches.append(
            (branding, "_marcar_suspendida", lambda u, m="": True)
        )
    parches.extend(extras)
    with _parches(*parches):
        return branding.ejecutar_branding(plan, **kwargs)


def _tipos(eventos):
    return [evento.get("tipo") for evento in eventos]


# ---------------------------------------------------------------------------
# Casos
# ---------------------------------------------------------------------------
def test_orden_y_usuarios(check):
    usuarios = ["zz_brand_b", "zz_brand_a", "zz_brand_c"]
    plan = _plan(usuarios)
    cuentas = [_cuenta(u) for u in usuarios]

    resumen = _correr(plan, cuentas=cuentas)
    check("orden: respeta el orden del plan", [
        cambio[0] for cambio in _FakeBot.instancias[0].cambios
    ] == usuarios)
    check("orden: un solo bot reutilizado", len(_FakeBot.instancias) == 1)
    check(
        "orden: el bot se crea en modo_local",
        getattr(_FakeBot.instancias[0], "modo_local", False) is True,
    )
    check("orden: total correcto", resumen["total"] == 3)
    check("orden: 3 exitosas", resumen["exitosas"] == 3)
    check("orden: ok global true", resumen["ok"] is True)
    check(
        "orden: usa un solo iniciar_driver",
        sum(1 for b in _FakeBot.instancias if b.iniciado) == 1,
    )
    check(
        "orden: prepara la sesion CDP una vez",
        _FakeBot.instancias[0].preparado is True,
    )

    # `usuarios` limita y ordena; los que no estan en el plan se ignoran.
    resumen2 = _correr(
        plan,
        cuentas=cuentas,
        usuarios=["zz_brand_c", "zz_brand_a", "no_existe"],
    )
    check(
        "orden: usuarios limita y ordena",
        [cambio[0] for cambio in _FakeBot.instancias[0].cambios]
        == ["zz_brand_c", "zz_brand_a"],
    )
    check("orden: total con usuarios", resumen2["total"] == 2)
    check("orden: 2 exitosas con usuarios", resumen2["exitosas"] == 2)

    # Plan vacio: no abre Chrome y no lanza.
    _FakeBot.reset()
    eventos = []
    resumen3 = _correr({}, cuentas=cuentas, callback=eventos.append)
    check("orden: plan vacio no crea bot", len(_FakeBot.instancias) == 0)
    check("orden: plan vacio total 0", resumen3["total"] == 0)
    check("orden: plan vacio emite fin", "fin" in _tipos(eventos))
    check("orden: plan vacio no es ok", resumen3["ok"] is False)


def test_omisiones(check):
    sin_sesion = _nombre_libre("zz_brand_sin_sesion")
    verificada = _nombre_libre("zz_brand_verificada")
    buena = _nombre_libre("zz_brand_buena")
    plan = _plan([sin_sesion, verificada, buena])
    cuentas = [
        _sin_sesion(usuario=sin_sesion),
        _cuenta(
            verificada,
            verificacion_pendiente=True,
            verificacion_motivo="bloqueo de identidad",
        ),
        _cuenta(buena),
    ]
    resumen = _correr(plan, cuentas=cuentas)

    check("omision: sin sesion no se aplica", resumen["omitidas_sin_sesion"] == 1)
    check(
        "omision: usuario sin sesion listado",
        resumen["usuarios_sin_sesion"] == [sin_sesion],
    )
    check(
        "omision: verificacion no se aplica",
        resumen["omitidas_verificacion"] == 1,
    )
    check(
        "omision: usuario en verificacion listado",
        resumen["usuarios_verificacion"] == [verificada],
    )
    check("omision: solo 1 exitosa", resumen["exitosas"] == 1)
    check("omision: no hay fallidas", resumen["fallidas"] == 0)
    check(
        "omision: solo se cambio a la cuenta buena",
        [cambio[0] for cambio in _FakeBot.instancias[0].cambios] == [buena],
    )
    check(
        "omision: detalle de sin sesion en resultados",
        "cuenta no encontrada" not in resumen["resultados"][sin_sesion]["detalle"]
        and "sin auth_token" in resumen["resultados"][sin_sesion]["detalle"],
    )

    # Si TODAS estan omitidas, NO se abre Chrome.
    _FakeBot.reset()
    plan2 = _plan([sin_sesion])
    resumen2 = _correr(plan2, cuentas=[_sin_sesion(usuario=sin_sesion)])
    check("omision: todas omitidas no abren Chrome", len(_FakeBot.instancias) == 0)
    check("omision: total incluye omitidas", resumen2["total"] == 1)
    check("omision: resumen no ok", resumen2["ok"] is False)

    # Error de BD: no lanza, omite y deja el motivo en `error`.
    _FakeBot.reset()
    resumen3 = _correr(
        _plan([buena]),
        cuentas=[_cuenta(buena)],
        extras=[(branding, "_cargar_cuentas_bd", lambda usuarios: ({}, "BD caida"))],
    )
    check("omision: error de BD no lanza", isinstance(resumen3, dict))
    check("omision: error de BD en resumen", "BD caida" in resumen3["error"])
    check("omision: BD caida omite la cuenta", resumen3["omitidas_sin_sesion"] == 1)
    check("omision: BD caida no abre Chrome", len(_FakeBot.instancias) == 0)


def test_fotos(check):
    usuario = _nombre_libre("zz_brand_foto")
    carpeta = Path(tempfile.mkdtemp(prefix="brand_test_"))
    foto = carpeta / "perfil.png"
    portada = carpeta / "portada.jpg"
    foto.write_bytes(b"png")
    portada.write_bytes(b"jpg")

    plan = _plan([usuario])
    resumen = _correr(
        plan,
        cuentas=[_cuenta(usuario)],
        fotos={usuario: str(foto)},
        portadas={usuario: str(portada)},
    )
    aplicado = _FakeBot.instancias[0].aplicaciones[0]
    check("fotos: foto de perfil pasada", aplicado["foto_perfil_path"] == str(foto))
    check("fotos: portada pasada", aplicado["foto_portada_path"] == str(portada))
    check("fotos: texto del plan aplicado", aplicado["nombre"] == f"Nombre {usuario}")
    check("fotos: bio aplicada", aplicado["bio"] == f"Bio de {usuario}")
    check("fotos: ubicacion aplicada", aplicado["ubicacion"] == "Mexico")
    check("fotos: dry_run false", aplicado["dry_run"] is False)
    check("fotos: sin avisos con archivos validos", "no encontrada" not in resumen["resultados"][usuario]["detalle"])

    # Archivo inexistente: se ignora la foto, se aplica el texto y se avisa.
    _FakeBot.reset()
    resumen2 = _correr(
        plan,
        cuentas=[_cuenta(usuario)],
        fotos={usuario: str(carpeta / "no_existe.png")},
        portadas=None,
    )
    aplicado2 = _FakeBot.instancias[0].aplicaciones[0]
    check("fotos: archivo inexistente no se pasa", aplicado2["foto_perfil_path"] is None)
    check("fotos: portada ausente es None", aplicado2["foto_portada_path"] is None)
    check(
        "fotos: aviso de foto inexistente en detalle",
        "foto de perfil no encontrada" in resumen2["resultados"][usuario]["detalle"],
    )
    check("fotos: sin foto sigue exitosa", resumen2["exitosas"] == 1)


def test_handle_apagado_por_defecto(check):
    usuario = _nombre_libre("zz_brand_handle")
    plan = _plan([usuario], handle=True)
    resumen = _correr(plan, cuentas=[_cuenta(usuario)])
    aplicado = _FakeBot.instancias[0].aplicaciones[0]
    check("handle: por defecto no se cambia el @", aplicado["handle"] is None)
    check("handle: por defecto password vacia", aplicado["password"] == "")
    check(
        "handle: no expone la password en el resumen",
        "secreto-" not in str(resumen),
    )

    # Autorizacion explicita en el plan -> se aplica el handle y la password.
    _FakeBot.reset()
    plan2 = _plan([usuario])
    plan2[usuario]["aplicar_handle"] = True
    plan2[usuario]["handle"] = "BrandOk1"
    resumen2 = _correr(plan2, cuentas=[_cuenta(usuario)])
    aplicado2 = _FakeBot.instancias[0].aplicaciones[0]
    check("handle: flag explicito aplica el @", aplicado2["handle"] == "BrandOk1")
    check(
        "handle: usa la password de la cuenta",
        aplicado2["password"] == f"secreto-{usuario}",
    )
    check("handle: exito con handle", resumen2["exitosas"] == 1)

    # Handle invalido con flag: no se pasa y se anota el aviso.
    _FakeBot.reset()
    plan3 = _plan([usuario])
    plan3[usuario]["aplicar_handle"] = True
    plan3[usuario]["handle"] = "mal handle!"
    resumen3 = _correr(plan3, cuentas=[_cuenta(usuario)])
    aplicado3 = _FakeBot.instancias[0].aplicaciones[0]
    check("handle: handle invalido no se pasa", aplicado3["handle"] is None)
    check(
        "handle: aviso de handle invalido",
        "handle del plan invalido" in resumen3["resultados"][usuario]["detalle"],
    )


def test_callback(check):
    usuarios = ["zz_brand_cb1", "zz_brand_cb2"]
    eventos = []
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        callback=eventos.append,
    )
    tipos = _tipos(eventos)
    check("callback: emite inicio", tipos.count("inicio") == 1)
    check("callback: inicio lleva el total", eventos[0].get("total") == 2)
    check("callback: emite cuenta_inicio por cuenta", tipos.count("cuenta_inicio") == 2)
    check("callback: indices 1..N", [
        evento["indice"] for evento in eventos if evento["tipo"] == "cuenta_inicio"
    ] == [1, 2])
    check("callback: reenvia los pasos", tipos.count("paso") == 6)
    check(
        "callback: paso lleva usuario/paso/ok",
        all(
            evento.get("usuario") and evento.get("paso") and "ok" in evento
            for evento in eventos
            if evento["tipo"] == "paso"
        ),
    )
    check("callback: emite cuenta_fin por cuenta", tipos.count("cuenta_fin") == 2)
    check("callback: emite fin", tipos.count("fin") == 1)
    check(
        "callback: fin trae el resumen",
        isinstance(eventos[-1].get("resumen"), dict)
        and eventos[-1]["resumen"]["exitosas"] == 2,
    )
    check("callback: resumen devuelto", resumen["exitosas"] == 2)

    # Callback que lanza: el brandeo termina igual.
    _FakeBot.reset()

    def _rompe(_evento):
        raise RuntimeError("callback roto")

    resumen2 = _correr(
        _plan([usuarios[0]]),
        cuentas=[_cuenta(usuarios[0])],
        callback=_rompe,
    )
    check("callback: si el callback lanza no rompe", resumen2["exitosas"] == 1)


def test_cancelacion(check):
    cancelar = threading.Event()
    cancelar.set()
    eventos = []
    llamadas_bd = []

    def _bd(usuarios):
        llamadas_bd.append(list(usuarios))
        return {}, ""

    resumen = _correr(
        _plan(["zz_brand_x", "zz_brand_y"]),
        cuentas=[_cuenta("zz_brand_x"), _cuenta("zz_brand_y")],
        cancelar=cancelar,
        callback=eventos.append,
        extras=[(branding, "_cargar_cuentas_bd", _bd)],
    )
    check("cancelacion: no abre Chrome", len(_FakeBot.instancias) == 0)
    check("cancelacion: ni siquiera lee la BD", llamadas_bd == [])
    check("cancelacion: marca cancelada", resumen["cancelada"] is True)
    check("cancelacion: 0 exitosas", resumen["exitosas"] == 0)
    check("cancelacion: 0 fallidas", resumen["fallidas"] == 0)
    check("cancelacion: total conservado", resumen["total"] == 2)
    check("cancelacion: no emite cuenta_inicio", "cuenta_inicio" not in _tipos(eventos))
    check("cancelacion: emite fin", "fin" in _tipos(eventos))
    check("cancelacion: resumen no ok", resumen["ok"] is False)


def test_errores_no_abortan(check):
    usuario_a = _nombre_libre("zz_brand_err_a")
    usuario_b = _nombre_libre("zz_brand_err_b")
    resumen = _correr(
        _plan([usuario_a, usuario_b]),
        cuentas=[_cuenta(usuario_a), _cuenta(usuario_b)],
        bot_config={"resultados": {usuario_a: RuntimeError("boom controlado")}},
    )
    check("errores: una cuenta con excepcion no aborta", "exitosas" in resumen)
    check("errores: 1 exitosa", resumen["exitosas"] == 1)
    check("errores: 1 fallida", resumen["fallidas"] == 1)
    check(
        "errores: detalle de la fallida",
        "boom controlado" in resumen["resultados"][usuario_a]["detalle"],
    )
    check(
        "errores: la siguiente cuenta si se aplica",
        [aplicado["nombre"] for aplicado in _FakeBot.instancias[0].aplicaciones]
        == [f"Nombre {usuario_a}", f"Nombre {usuario_b}"],
    )
    check("errores: cierra el bot al terminar", _FakeBot.instancias[0].cerrado is True)

    # Driver que no inicia: todas fallan, se cierra y no se aplica nada.
    resumen2 = _correr(
        _plan([usuario_a, usuario_b]),
        cuentas=[_cuenta(usuario_a), _cuenta(usuario_b)],
        bot_config={"driver_ok": False},
    )
    bot2 = _FakeBot.instancias[0]
    check("errores: fallo de driver no lanza", isinstance(resumen2, dict))
    check("errores: fallo de driver = 2 fallidas", resumen2["fallidas"] == 2)
    check("errores: fallo de driver no aplica", bot2.aplicaciones == [])
    check("errores: fallo de driver cierra el bot", bot2.cerrado is True)
    check(
        "errores: fallo de driver explica",
        "sin navegador" in resumen2["resultados"][usuario_a]["detalle"],
    )
    check("errores: solo se creo un bot", len(_FakeBot.instancias) == 1)


def test_verificacion(check):
    usuario = _nombre_libre("zz_brand_verif")
    usuario_ok = _nombre_libre("zz_brand_verif_ok")
    marcadas = []

    def _marcar(usuario_arg, motivo, origen=""):
        marcadas.append((usuario_arg, motivo, origen))
        return True

    eventos = []
    with _parches((verificacion_mod, "marcar_pendiente", _marcar)):
        resumen = _correr(
            _plan([usuario, usuario_ok]),
            cuentas=[_cuenta(usuario), _cuenta(usuario_ok)],
            parchear_verificacion=False,
            callback=eventos.append,
            bot_config={
                "fallos_cambio": {
                    usuario: [
                        "Your account has locked: unusual activity, confirm your identity"
                    ]
                }
            },
        )
    check("verificacion: se marca la cuenta", len(marcadas) == 1)
    check("verificacion: usuario correcto", marcadas and marcadas[0][0] == usuario)
    check(
        "verificacion: motivo real",
        marcadas and "unusual activity" in marcadas[0][1],
    )
    check("verificacion: origen branding", marcadas and marcadas[0][2] == "branding")
    check(
        "verificacion: no cuenta como fallida",
        resumen["fallidas"] == 0 and resumen["omitidas_verificacion"] == 1,
    )
    check(
        "verificacion: usuario listado",
        resumen["usuarios_verificacion"] == [usuario],
    )
    check(
        "verificacion: no se aplica el perfil de la marcada",
        all(
            aplicado["nombre"] != f"Nombre {usuario}"
            for aplicado in _FakeBot.instancias[0].aplicaciones
        ),
    )
    check("verificacion: la otra cuenta sigue", resumen["exitosas"] == 1)
    check("verificacion: emite evento", "verificacion" in _tipos(eventos))
    check(
        "verificacion: evento con motivo",
        any(
            evento.get("tipo") == "verificacion" and evento.get("motivo")
            for evento in eventos
        ),
    )

    # Verificacion detectada por el resultado de actualizar_perfil_completo.
    _FakeBot.reset()
    usuario2 = _nombre_libre("zz_brand_verif2")
    marcadas2 = []

    with _parches((verificacion_mod, "marcar_pendiente", lambda u, motivo, origen="": marcadas2.append((u, motivo, origen)))):  # noqa: E501
        resumen2 = _correr(
            _plan([usuario2]),
            cuentas=[_cuenta(usuario2)],
            parchear_verificacion=False,
            bot_config={
                "resultados": {
                    usuario2: {
                        "ok": False,
                        "error": "pass a challenge: confirma tu identidad",
                        "pasos": [],
                    }
                }
            },
        )
    check("verificacion: detecta 'pass a challenge'", len(marcadas2) == 1)
    check(
        "verificacion: omitida por resultado",
        resumen2["omitidas_verificacion"] == 1 and resumen2["fallidas"] == 0,
    )
    check("verificacion: sin exito en esa cuenta", resumen2["exitosas"] == 0)


def test_anti_bot(check):
    usuario = _nombre_libre("zz_brand_ab")
    eventos = []
    with _parches((branding.time, "sleep", lambda _s: None)):
        resumen = _correr(
            _plan([usuario]),
            cuentas=[_cuenta(usuario)],
            esperar_captcha_seg=30,
            callback=eventos.append,
            bot_config={
                "fallos_cambio": {usuario: ["anti-bot cloudflare: just a moment"]},
                "anti_bot": [True, True, False],
            },
        )
    bot = _FakeBot.instancias[0]
    check("anti-bot: avisa por callback", "espera_captcha" in _tipos(eventos))
    check(
        "anti-bot: evento con usuario y segundos",
        any(
            evento.get("tipo") == "espera_captcha"
            and evento.get("usuario") == usuario
            and evento.get("segundos") == 30
            for evento in eventos
        ),
    )
    check("anti-bot: espera y reintenta", len(bot.cambios) == 2)
    check("anti-bot: guarda la sesion", bot.guardado is True)
    check("anti-bot: la cuenta termina exitosa", resumen["exitosas"] == 1)
    check("anti-bot: no queda como verificacion", resumen["omitidas_verificacion"] == 0)

    # Con esperar_captcha_seg=0 no se espera ni se avisa.
    _FakeBot.reset(
        fallos_cambio={usuario: ["anti-bot cloudflare: just a moment"]},
        anti_bot=[True, True],
    )
    eventos2 = []
    resumen2 = _correr(
        _plan([usuario]),
        cuentas=[_cuenta(usuario)],
        esperar_captcha_seg=0,
        callback=eventos2.append,
        bot_config={
            "fallos_cambio": {usuario: ["anti-bot cloudflare: just a moment"]},
            "anti_bot": [True, True],
        },
    )
    check("anti-bot: con 0 NO emite espera", "espera_captcha" not in _tipos(eventos2))
    check(
        "anti-bot: con 0 NO lo manda a verificacion (sin cajon permanente)",
        resumen2["omitidas_verificacion"] == 0,
    )
    check(
        "anti-bot: con 0 cuenta como fallo de la cuenta (la campana sigue)",
        resumen2["fallidas"] == 1,
    )


def test_suspension(check):
    # --- Deteccion directa: ingles/espanol y sin falsos positivos de red ---
    textos_suspension = (
        "Your account is suspended and is not permitted to perform this action",
        "This account is suspended.",
        "Account has been suspended",
        "account_suspended",
        "Tu cuenta ha sido suspendida",
        "Cuenta suspendida permanentemente",
        "tu cuenta esta suspendida",
        "not permitted to perform this action",
    )
    fallos = [
        texto for texto in textos_suspension
        if not branding._es_suspension(texto)
    ]
    check("suspension: detecta ingles/espanol", fallos == [], fallos)
    check(
        "suspension: error de red generico NO es suspension",
        branding._es_suspension("net::ERR_CONNECTION_RESET al cargar x.com")
        is False
        and branding._es_suspension("TimeoutException: timeout") is False,
    )
    check("suspension: detalle vacio no lanza", branding._es_suspension(None) is False)

    class _BotError:
        ultimo_error = "Your account is suspended"
        cuenta_suspendida = False

    check(
        "suspension: revisa bot.ultimo_error",
        branding._es_suspension("", _BotError()) is True,
    )

    class _BotFlag:
        ultimo_error = ""
        cuenta_suspendida = True

    check(
        "suspension: acepta bot.cuenta_suspendida",
        branding._es_suspension("", _BotFlag()) is True,
    )

    # --- Ya marcada en la BD local: NO abre Chrome ---
    sus_activa = _nombre_libre("zz_brand_sus_act")
    sus_status = _nombre_libre("zz_brand_sus_status")
    marcas_bd = []
    marcas_panel = []
    resumen = _correr(
        _plan([sus_activa, sus_status]),
        cuentas=[
            _cuenta(sus_activa, activa=False),
            _cuenta(sus_status, status="suspended"),
        ],
        extras=[
            (
                branding,
                "_marcar_suspendida",
                lambda u, m="": marcas_bd.append((u, m)) or True,
            )
        ],
        marcar_suspendida_callback=lambda u, m: marcas_panel.append((u, m)),
    )
    check("suspension: activa=False/status=suspended no abre Chrome", len(_FakeBot.instancias) == 0)
    check("suspension: omisiones contadas", resumen["omitidas_suspendidas"] == 2)
    check(
        "suspension: usuarios listados",
        sorted(resumen["usuarios_suspendidos"]) == sorted([sus_activa, sus_status]),
    )
    check(
        "suspension: no cuenta como fallidas",
        resumen["fallidas"] == 0 and resumen["exitosas"] == 0,
    )
    check(
        "suspension: detalle de la omision",
        "suspendida/inactiva" in resumen["resultados"][sus_activa]["detalle"]
        and "no se abre Chrome" in resumen["resultados"][sus_activa]["detalle"],
    )
    check(
        "suspension: pre-omision NO reescribe la BD ni avisa al panel",
        marcas_bd == [] and marcas_panel == [],
    )

    # Con una cuenta buena: la suspendida no abre Chrome y la buena si.
    buena = _nombre_libre("zz_brand_sus_ok")
    resumen = _correr(
        _plan([sus_activa, buena]),
        cuentas=[_cuenta(sus_activa, activa=False), _cuenta(buena)],
    )
    bot = _FakeBot.instancias[0]
    check(
        "suspension: solo la buena entra al bot",
        [cambio[0] for cambio in bot.cambios] == [buena],
    )
    check(
        "suspension: la buena termina bien",
        resumen["exitosas"] == 1
        and resumen["fallidas"] == 0
        and resumen["omitidas_suspendidas"] == 1,
    )

    # --- Suspension al cambiar de cuenta (runtime) ---
    usuario = _nombre_libre("zz_brand_sus_cambio")
    otro = _nombre_libre("zz_brand_sus_cambio_ok")
    texto_x = (
        "Your account is suspended and is not permitted to perform this action"
    )
    marcas_bd, marcas_panel, marcas_verif = [], [], []
    eventos = []
    resumen = _correr(
        _plan([usuario, otro]),
        cuentas=[_cuenta(usuario), _cuenta(otro)],
        callback=eventos.append,
        extras=[
            (
                branding,
                "_marcar_suspendida",
                lambda u, m="": marcas_bd.append((u, m)) or True,
            ),
            (branding, "_marcar_pendiente", lambda u, m: marcas_verif.append((u, m))),
        ],
        marcar_suspendida_callback=lambda u, m: marcas_panel.append((u, m)),
        bot_config={"fallos_cambio": {usuario: [texto_x]}},
    )
    bot = _FakeBot.instancias[0]
    check("suspension: no cuenta como fallida", resumen["fallidas"] == 0)
    check("suspension: omitidas_suspendidas == 1", resumen["omitidas_suspendidas"] == 1)
    check("suspension: usuarios_suspendidos", resumen["usuarios_suspendidos"] == [usuario])
    check("suspension: la otra cuenta si publica", resumen["exitosas"] == 1)
    check(
        "suspension: BD local marcada bajo el usuario",
        marcas_bd and marcas_bd[0][0] == usuario and marcas_bd[0][1],
    )
    check(
        "suspension: callback del panel recibe (usuario, motivo)",
        marcas_panel
        and marcas_panel[0][0] == usuario
        and "suspended" in marcas_panel[0][1].lower(),
    )
    check(
        "suspension: NO se manda al cajon de verificacion",
        marcas_verif == [] and resumen["omitidas_verificacion"] == 0,
    )
    check("suspension: emite evento suspendida", "suspendida" in _tipos(eventos))
    check(
        "suspension: evento con usuario y motivo",
        any(
            evento.get("tipo") == "suspendida"
            and evento.get("usuario") == usuario
            and evento.get("motivo")
            for evento in eventos
        ),
    )
    cierres = [
        evento for evento in eventos
        if evento.get("tipo") == "cuenta_fin" and evento.get("usuario") == usuario
    ]
    check(
        "suspension: cuenta_fin con el detalle",
        len(cierres) == 1
        and cierres[0].get("ok") is False
        and "suspendida" in cierres[0].get("detalle", "").lower(),
    )
    check(
        "suspension: resultado de la cuenta",
        "suspendida" in resumen["resultados"][usuario]["detalle"].lower(),
    )
    check("suspension: el bot se cierra", bot.cerrado is True)
    check(
        "suspension: la otra cuenta sigue y termina",
        [aplicado["nombre"] for aplicado in bot.aplicaciones] == [f"Nombre {otro}"],
    )

    # --- Suspension al aplicar el perfil (runtime) ---
    _FakeBot.reset()
    usuario2 = _nombre_libre("zz_brand_sus_perfil")
    marcas_bd2, marcas_panel2, marcas_verif2 = [], [], []
    eventos2 = []
    resumen2 = _correr(
        _plan([usuario2]),
        cuentas=[_cuenta(usuario2)],
        callback=eventos2.append,
        extras=[
            (
                branding,
                "_marcar_suspendida",
                lambda u, m="": marcas_bd2.append((u, m)) or True,
            ),
            (branding, "_marcar_pendiente", lambda u, m: marcas_verif2.append((u, m))),
        ],
        marcar_suspendida_callback=lambda u, m: marcas_panel2.append((u, m)),
        bot_config={
            "resultados": {
                usuario2: {
                    "ok": False,
                    "error": "Tu cuenta ha sido suspendida permanentemente",
                    "pasos": [],
                }
            }
        },
    )
    bot2 = _FakeBot.instancias[0]
    check(
        "suspension: detectada al aplicar el perfil",
        resumen2["omitidas_suspendidas"] == 1
        and resumen2["usuarios_suspendidos"] == [usuario2]
        and resumen2["fallidas"] == 0
        and resumen2["exitosas"] == 0,
    )
    check(
        "suspension: callback en el fallo del perfil",
        marcas_bd2 and marcas_panel2
        and marcas_panel2[0][0] == usuario2,
    )
    check(
        "suspension: no verificacion al aplicar el perfil",
        marcas_verif2 == [] and resumen2["omitidas_verificacion"] == 0,
    )
    check("suspension: evento en el fallo del perfil", "suspendida" in _tipos(eventos2))
    check("suspension: bot cerrado tras el fallo", bot2.cerrado is True)

    # --- Callback del panel que lanza: el brandeo continua ---
    _FakeBot.reset()
    usuario3 = _nombre_libre("zz_brand_sus_cb")
    eventos3 = []

    def _callback_roto(_usuario, _motivo):
        raise RuntimeError("panel remoto caido")

    resumen3 = _correr(
        _plan([usuario3]),
        cuentas=[_cuenta(usuario3)],
        callback=eventos3.append,
        marcar_suspendida_callback=_callback_roto,
        bot_config={"fallos_cambio": {usuario3: [texto_x]}},
    )
    check(
        "suspension: callback que lanza no rompe",
        isinstance(resumen3, dict)
        and resumen3["omitidas_suspendidas"] == 1
        and resumen3["fallidas"] == 0
        and "suspendida" in _tipos(eventos3),
    )
    check(
        "suspension: bot cerrado con callback roto",
        _FakeBot.instancias[0].cerrado is True,
    )

    # --- Un error de red generico sigue siendo fallo (no suspension) ---
    _FakeBot.reset()
    usuario4 = _nombre_libre("zz_brand_sus_red")
    marcas_bd4 = []
    eventos4 = []
    resumen4 = _correr(
        _plan([usuario4]),
        cuentas=[_cuenta(usuario4)],
        callback=eventos4.append,
        extras=[
            (
                branding,
                "_marcar_suspendida",
                lambda u, m="": marcas_bd4.append((u, m)) or True,
            )
        ],
        bot_config={"fallos_cambio": {usuario4: ["net::ERR_CONNECTION_RESET"]}},
    )
    check(
        "suspension: red generica cuenta como fallida",
        resumen4["fallidas"] == 1
        and resumen4["omitidas_suspendidas"] == 0
        and resumen4["usuarios_suspendidos"] == [],
    )
    check(
        "suspension: red generica no marca ni avisa",
        marcas_bd4 == [] and "suspendida" not in _tipos(eventos4),
    )


def test_proxy(check):
    usuario = _nombre_libre("zz_brand_proxy")
    plan = _plan([usuario])
    cuentas = [_cuenta(usuario)]

    resumen = _correr(
        plan,
        cuentas=cuentas,
        usar_proxy=True,
        proxies_pais="mexico",
        extras=[
            (
                branding,
                "_asignar_proxies",
                lambda usuarios, pais: ({usuario: "http://user:pass@1.2.3.4:9"}, ""),
            )
        ],
    )
    bot = _FakeBot.instancias[0]
    check("proxy: inicia driver con proxy dinamico", bot.proxy_dinamico is True)
    check(
        "proxy: pasa el proxy sticky a cambiar_cuenta",
        bot.cambios == [(usuario, "http://user:pass@1.2.3.4:9")],
    )
    check("proxy: brandeo exitoso", resumen["exitosas"] == 1)

    # Falla el pre-vuelo: sigue SIN proxy, no aborta y deja el aviso.
    _FakeBot.reset()
    resumen2 = _correr(
        plan,
        cuentas=cuentas,
        usar_proxy=True,
        extras=[
            (
                branding,
                "_asignar_proxies",
                lambda usuarios, pais: ({}, "No hay proxies validos"),
            )
        ],
    )
    bot2 = _FakeBot.instancias[0]
    check("proxy: fallo no aborta", resumen2["exitosas"] == 1)
    check("proxy: aviso en error", "No hay proxies validos" in resumen2["error"])
    check("proxy: cambia cuenta sin proxy", bot2.cambios == [(usuario, "")])

    # Sin usar_proxy no se consulta el pre-vuelo (directo).
    _FakeBot.reset()
    consultado = []

    def _no_llamar(usuarios, pais):
        consultado.append(True)
        return {}, ""

    resumen3 = _correr(
        plan,
        cuentas=cuentas,
        usar_proxy=False,
        extras=[(branding, "_asignar_proxies", _no_llamar)],
    )
    check("proxy: sin usar_proxy no consulta", consultado == [])
    check("proxy: conexion directa", resumen3["exitosas"] == 1)

    # Bytes del proxy en el resumen (se leen antes de cerrar).
    _FakeBot.reset(fwd=True)
    resumen4 = _correr(plan, cuentas=cuentas, bot_config={"fwd": True})
    check("proxy: suma subida", resumen4["datos_proxy_subida"] == 11)
    check("proxy: suma bajada", resumen4["datos_proxy_bajada"] == 22)
    check("proxy: suma total", resumen4["datos_proxy_total"] == 33)


def test_navegadores(check):
    # --- 8 cuentas con 4 navegadores: 4 bots, reparto 2/2/2/2 ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(8)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=4,
    )
    bots = list(_FakeBot.instancias)
    cambios = [cambio for bot in bots for cambio in bot.cambios]
    check("navegadores: 8 cuentas/4 navegadores -> 4 bots", len(bots) == 4)
    check(
        "navegadores: cada cuenta procesada exactamente una vez",
        sorted(cambio[0] for cambio in cambios) == sorted(usuarios),
    )
    check("navegadores: 8 exitosas", resumen["exitosas"] == 8)
    check("navegadores: conserva todas las claves", all(
        clave in resumen
        for clave in (
            "ok", "total", "exitosas", "fallidas", "omitidas_sin_sesion",
            "omitidas_verificacion", "omitidas_suspendidas",
            "usuarios_sin_sesion", "usuarios_verificacion",
            "usuarios_suspendidos", "resultados", "cancelada",
            "duracion_seg", "datos_proxy_subida", "datos_proxy_bajada",
            "datos_proxy_total", "error", "navegadores",
            "navegadores_usados",
        )
    ))
    check("navegadores: solicitados = 4", resumen["navegadores"] == 4)
    check("navegadores: usados = 4", resumen["navegadores_usados"] == 4)
    check(
        "navegadores: lotes balanceados 2/2/2/2",
        sorted(len(bot.cambios) for bot in bots) == [2, 2, 2, 2],
        [len(bot.cambios) for bot in bots],
    )
    check("navegadores: todos los bots cerrados", all(b.cerrado for b in bots))

    # --- 5 cuentas con 2 navegadores: reparto 3/2 ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(5)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=2,
    )
    bots = list(_FakeBot.instancias)
    cambios = [cambio for bot in bots for cambio in bot.cambios]
    check("navegadores: 5 cuentas/2 navegadores -> 2 bots", len(bots) == 2)
    check(
        "navegadores: reparto 3/2",
        sorted(len(bot.cambios) for bot in bots) == [2, 3],
        [len(bot.cambios) for bot in bots],
    )
    check(
        "navegadores: las 5 se procesan con 2 bots",
        resumen["exitosas"] == 5
        and sorted(cambio[0] for cambio in cambios) == sorted(usuarios),
    )

    # --- Clamp: 10 -> 4; 0/None -> 1; 2 elegibles con 4 -> 2 bots ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(8)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=10,
    )
    check("navegadores: 10 solicitados se recortan a 4", resumen["navegadores"] == 4)
    check("navegadores: 10 -> 4 bots", len(_FakeBot.instancias) == 4)

    for valor in (0, None):
        usuarios = [_nombre_libre("zz_brand_nav") for _ in range(2)]
        resumen = _correr(
            _plan(usuarios),
            cuentas=[_cuenta(u) for u in usuarios],
            navegadores=valor,
        )
        check(
            f"navegadores: {valor!r} -> 1 (default)",
            resumen["navegadores"] == 1
            and len(_FakeBot.instancias) == 1
            and resumen["navegadores_usados"] == 1,
        )

    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(2)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=4,
    )
    check(
        "navegadores: 2 elegibles con 4 -> 2 bots",
        len(_FakeBot.instancias) == 2
        and resumen["navegadores_usados"] == 2
        and resumen["exitosas"] == 2,
    )
    check(
        "navegadores: helper recorta valores invalidos",
        [
            branding._normalizar_navegadores(valor)
            for valor in (0, None, "x", -3, 1, 4, 10)
        ]
        == [1, 1, 1, 1, 1, 4, 4],
    )

    # --- navegadores=1: un solo bot y orden de cambios intacto ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(3)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=1,
    )
    check("navegadores: 1 -> un solo bot", len(_FakeBot.instancias) == 1)
    check(
        "navegadores: 1 preserva el orden de cambios",
        [cambio[0] for cambio in _FakeBot.instancias[0].cambios] == usuarios,
    )
    check(
        "navegadores: resumen con 1 navegador",
        resumen["navegadores"] == 1 and resumen["navegadores_usados"] == 1,
    )

    # --- Omisiones + 4 navegadores: no abren Chrome y no gastan lote ---
    sin_sesion = [_nombre_libre("zz_brand_nav_sin") for _ in range(2)]
    verificada = _nombre_libre("zz_brand_nav_ver")
    buenas = [_nombre_libre("zz_brand_nav_ok") for _ in range(3)]
    plan = _plan(sin_sesion + [verificada] + buenas)
    cuentas = [_sin_sesion(usuario=u) for u in sin_sesion]
    cuentas.append(
        _cuenta(
            verificada,
            verificacion_pendiente=True,
            verificacion_motivo="bloqueo de identidad",
        )
    )
    cuentas.extend(_cuenta(u) for u in buenas)
    eventos_om = []
    resumen = _correr(
        plan, cuentas=cuentas, navegadores=4, callback=eventos_om.append
    )
    bots = list(_FakeBot.instancias)
    cambios = [cambio[0] for bot in bots for cambio in bot.cambios]
    check(
        "navegadores: omitidos + 4 -> solo bots para elegibles",
        len(bots) == 3 and resumen["navegadores_usados"] == 3,
    )
    check(
        "navegadores: omitidos no entran a los lotes",
        sorted(cambios) == sorted(buenas),
    )
    check(
        "navegadores: omitidos contados igual",
        resumen["omitidas_sin_sesion"] == 2
        and resumen["omitidas_verificacion"] == 1
        and resumen["exitosas"] == 3,
    )
    inicios = {
        evento.get("usuario"): evento.get("indice")
        for evento in eventos_om
        if evento.get("tipo") == "cuenta_inicio"
    }
    esperados = {
        usuario: indice
        for indice, usuario in enumerate(
            sin_sesion + [verificada] + buenas, start=1
        )
    }
    check(
        "navegadores: indice real por cuenta (1..total)",
        inicios == esperados,
        inicios,
    )

    # --- Chrome de UN lote que no arranca: sus cuentas fallan, el resto sigue ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(4)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=2,
        bot_config={"falla_crear": usuarios[2]},
    )
    bots = list(_FakeBot.instancias)
    check(
        "navegadores: fallo de Chrome de un lote no aborta",
        len(bots) == 1 and resumen["navegadores_usados"] == 1,
        resumen["navegadores_usados"],
    )
    check(
        "navegadores: lote caido reporta 'sin navegador'",
        "sin navegador" in resumen["resultados"][usuarios[2]]["detalle"]
        and "sin navegador" in resumen["resultados"][usuarios[3]]["detalle"],
    )
    check(
        "navegadores: el lote sano sigue publicando",
        resumen["exitosas"] == 2 and resumen["fallidas"] == 2,
        (resumen["exitosas"], resumen["fallidas"]),
    )
    check(
        "navegadores: bots del lote sano cerrados",
        all(bot.cerrado for bot in bots),
    )

    # --- Concurrencia real con 4 navegadores ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(8)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=4,
        bot_config={"pausa_perfil": 0.15},
    )
    check(
        "navegadores: al menos 2 perfiles a la vez",
        _FakeBot._max_en_curso >= 2,
        _FakeBot._max_en_curso,
    )
    check(
        "navegadores: nunca supera los navegadores pedidos",
        _FakeBot._max_en_curso <= 4,
        _FakeBot._max_en_curso,
    )
    check("navegadores: concurrencia no pierde cuentas", resumen["exitosas"] == 8)

    # --- Cancelacion con 4 navegadores: no cuelga y cierra los bots ---
    cancelar = threading.Event()
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(8)]
    eventos = []

    def _evento(evento):
        eventos.append(evento)
        if evento.get("tipo") == "cuenta_fin":
            cancelar.set()

    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=4,
        cancelar=cancelar,
        callback=_evento,
    )
    check("navegadores: cancelacion no lanza", isinstance(resumen, dict))
    check("navegadores: cancelacion marcada", resumen["cancelada"] is True)
    check(
        "navegadores: bots cerrados al cancelar",
        all(bot.cerrado for bot in _FakeBot.instancias),
    )
    check(
        "navegadores: cancelada conserva total",
        resumen["total"] == 8,
    )

    # --- Proxy: los bytes de TODOS los bots se suman ---
    usuarios = [_nombre_libre("zz_brand_nav") for _ in range(8)]
    resumen = _correr(
        _plan(usuarios),
        cuentas=[_cuenta(u) for u in usuarios],
        navegadores=4,
        bot_config={"fwd": True},
    )
    check(
        "navegadores: suma proxy de todos los bots (subida)",
        resumen["datos_proxy_subida"] == 4 * 11,
        resumen["datos_proxy_subida"],
    )
    check(
        "navegadores: suma proxy de todos los bots (bajada)",
        resumen["datos_proxy_bajada"] == 4 * 22,
        resumen["datos_proxy_bajada"],
    )
    check(
        "navegadores: suma proxy de todos los bots (total)",
        resumen["datos_proxy_total"] == 4 * 33,
        resumen["datos_proxy_total"],
    )


def test_registro(check):
    usuario_ok = _nombre_libre("zz_brand_reg_ok")
    usuario_err = _nombre_libre("zz_brand_reg_err")
    registros = []

    def _registrar(usuario, tipo, estado, **_kw):
        registros.append((usuario, tipo, estado, _kw.get("detalle", "")))

    with _parches((registro_mod, "registrar_accion", _registrar)):
        resumen = _correr(
            _plan([usuario_ok, usuario_err]),
            cuentas=[_cuenta(usuario_ok), _cuenta(usuario_err)],
            parchear_registro=False,
            bot_config={
                "resultados": {usuario_err: {"ok": False, "error": "bio no aceptada"}}
            },
        )
    check("registro: 2 filas", len(registros) == 2)
    check(
        "registro: tipo branding",
        all(fila[1] == "branding" for fila in registros),
    )
    check(
        "registro: exito y fallido",
        sorted(fila[2] for fila in registros) == ["exito", "fallido"],
    )
    check(
        "registro: sin credenciales",
        all(
            "secreto-" not in detalle and "token" not in detalle
            for _u, _t, _e, detalle in registros
        ),
    )
    check("registro: resumen congruente", resumen["exitosas"] == 1 and resumen["fallidas"] == 1)


def test_sesion_util(check):
    check(
        "sesion: auth_token cuenta",
        branding._tiene_sesion({"auth_token": "x"}, "zz_brand_nadie") is True,
    )
    check(
        "sesion: cookies_json lista cuenta",
        branding._tiene_sesion({"cookies_json": [{"name": "auth_token"}]}, "zz_brand_nadie") is True,
    )
    check(
        "sesion: cookies_json vacia no cuenta",
        branding._tiene_sesion({"cookies_json": []}, "zz_brand_nadie") is False,
    )
    carpeta = Path(tempfile.mkdtemp(prefix="brand_sesion_"))
    pkl = carpeta / "cuenta.pkl"
    pkl.write_bytes(b"pickle")
    check(
        "sesion: cookies_path existente cuenta",
        branding._tiene_sesion({"cookies_path": str(pkl)}, "zz_brand_nadie") is True,
    )
    check(
        "sesion: cookies_path inexistente no cuenta",
        branding._tiene_sesion({"cookies_path": str(carpeta / "no.pkl")}, "zz_brand_nadie") is False,
    )
    check(
        "sesion: sin pistas no cuenta",
        branding._tiene_sesion({}, "zz_brand_nadie_" + uuid.uuid4().hex[:8]) is False,
    )


def run(check):
    test_orden_y_usuarios(check)
    test_omisiones(check)
    test_fotos(check)
    test_handle_apagado_por_defecto(check)
    test_callback(check)
    test_cancelacion(check)
    test_errores_no_abortan(check)
    test_verificacion(check)
    test_anti_bot(check)
    test_suspension(check)
    test_proxy(check)
    test_navegadores(check)
    test_registro(check)
    test_sesion_util(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
