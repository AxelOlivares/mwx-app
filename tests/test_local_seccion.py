"""Tests de la activacion POR SECCION en local (sin Chrome y sin red).

Cubre:
  - Normalizacion de cantidades por rol (alias: post/reply/retweet/likes).
  - Elegibilidad por tier en modo seccion: sin tier todo, Tier 2 sin posts,
    Tier 3 solo rt/like.
  - `_construir_plan` con `conteo_por_rol` (intercala roles, asigna URLs y
    respeta el tope diario por cuenta).
  - `_ejecutar_accion_local` para `comentario` (responder_tweet) y `like`
    (asegurar_like).
  - `_generar_comentarios` usa el TEXTO REAL del ancla por grupo y no deja
    textos vacios/repetidos.
  - E2E de `ejecutar_campana_local` con fakes: 2 cuentas JUS, 1 cita + 1
    comentario cada una, sin abrir Chrome real ni llamar a la IA/BD.
"""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from activaciones import local as local_mod  # noqa: E402
from ia import generador_contenido as generador_mod  # noqa: E402
from activaciones import variaciones as variaciones_mod  # noqa: E402
from core import registro as registro_mod  # noqa: E402


@contextlib.contextmanager
def _parches(cambios):
    previos = [(objeto, nombre, getattr(objeto, nombre)) for objeto, nombre, _ in cambios]
    try:
        for objeto, nombre, valor in cambios:
            setattr(objeto, nombre, valor)
        yield
    finally:
        for objeto, nombre, valor in reversed(previos):
            setattr(objeto, nombre, valor)


def _cuenta(usuario, seccion="JUS", tier="", pausada=False, verificacion=False):
    return {
        "usuario": usuario,
        "seccion": seccion,
        "tier_calidad": tier,
        "tipo_cuenta": "ciudadana",
        "perfil_personalidad": "popular",
        "personalidad": "espontanea",
        "nombre_mostrado": "",
        "auth_token": "token",
        "cookies_json": None,
        "cookies_path": "",
        "pausada_activacion": pausada,
        "verificacion_pendiente": verificacion,
    }


class _BotFake:
    creados = []

    def __init__(self, usuario, modo_local=False):
        self.usuario = usuario
        self.modo_local = modo_local
        self.ultimo_error = ""
        self.ultima_url_publicada = ""
        self.comentarios = []
        self.likes = []
        self.citas = []
        type(self).creados.append(self)

    def iniciar_driver(self, **kwargs):
        return True

    def preparar_sesion_cdp(self):
        return True

    def cambiar_cuenta(self, usuario, **kwargs):
        self.usuario = usuario
        return True

    def esta_vivo(self):
        return True

    def solo_retwittear(self, targets, usuario, mensaje_cita=None, dar_like=False, **kwargs):
        self.citas.append(
            {"targets": list(targets), "mensaje": mensaje_cita, "usuario": usuario}
        )
        return {"exitos": 1, "fallidos": 0, "urls": []}

    def responder_tweet(self, url, texto, imagen_path=None):
        self.comentarios.append({"url": url, "texto": texto})
        self.ultima_url_publicada = (
            f"https://x.com/{self.usuario}/status/900{len(self.comentarios)}"
        )
        return self.ultima_url_publicada

    def asegurar_like(self, url):
        self.likes.append(url)
        return True

    def cerrar(self):
        pass


def run(check):
    # ---------------- Normalizacion de cantidades ----------------
    conteo = local_mod._normalizar_conteo_por_rol(
        {"post": "2", "reply": 1, "retweet": 3, "likes": 4, "basura": 9, "cita": 0}
    )
    check(
        "conteo: alias post/reply/retweet/likes normalizados y ceros fuera",
        conteo == {"hashtags": 2, "comentario": 1, "rt": 3, "like": 4},
        str(conteo),
    )
    check(
        "conteo: valor ilegible no rompe",
        local_mod._normalizar_conteo_por_rol("no-es-dict") == {},
    )

    # ---------------- Elegibilidad por tier ----------------
    roles = ["cita", "comentario", "hashtags", "rt", "like"]
    check(
        "tiers seccion: sin tier -> todos los roles",
        local_mod._roles_para_cuenta_seccion(_cuenta("a", tier=""), roles) == roles,
    )
    check(
        "tiers seccion: Tier 2 -> todo menos posts",
        local_mod._roles_para_cuenta_seccion(_cuenta("b", tier="tier2"), roles)
        == ["cita", "comentario", "rt", "like"],
    )
    check(
        "tiers seccion: Tier 3 -> solo rt/like",
        local_mod._roles_para_cuenta_seccion(_cuenta("c", tier="tier3"), roles)
        == ["rt", "like"],
    )

    cuentas = [
        _cuenta("jus_a"),
        _cuenta("jus_b", tier="tier2"),
        _cuenta("jus_c", tier="tier3"),
        _cuenta("lib_d", seccion="LIB"),
        _cuenta("jus_pausada", pausada=True),
        _cuenta("jus_verif", verificacion=True),
    ]
    seleccion = local_mod._seleccionar_cuentas(
        cuentas,
        None,
        False,
        0,
        roles=["cita", "comentario"],
        secciones=["JUS"],
    )
    nombres = [cuenta["usuario"] for cuenta in seleccion["selected"]]
    check(
        "seleccion seccion: entran JUS con tier permitido (sin exigir Tier 1)",
        nombres == ["jus_a", "jus_b"],
        str(nombres),
    )
    check(
        "seleccion seccion: Tier 3 sin cita/comentario queda en omitidas_tier",
        seleccion["omitidas_tier"] == ["jus_c"],
        str(seleccion["omitidas_tier"]),
    )
    check(
        "seleccion seccion: otra seccion en omitidas_seccion",
        seleccion["omitidas_seccion"] == ["lib_d"],
        str(seleccion["omitidas_seccion"]),
    )
    check(
        "seleccion seccion: pausada/verificacion siguen fuera",
        seleccion["omitidas_pausadas"] == ["jus_pausada"]
        and seleccion["omitidas_verificacion"] == ["jus_verif"],
    )

    # ---------------- Plan por cantidades ----------------
    urls = [
        "https://x.com/RedAMLOmx/status/2127882735364567104",
        "https://x.com/RedAMLOmx/status/2127874314213204196",
    ]
    plan_dict = local_mod._construir_plan(
        seleccion["selected"],
        ["cita", "comentario"],
        2,
        {},
        49,
        urls,
        roles_por_usuario=seleccion["roles_por_usuario"],
        conteo_por_rol={"cita": 1, "comentario": 1},
    )
    plan = plan_dict["plan"]
    por_usuario = {}
    for accion in plan:
        por_usuario.setdefault(accion["usuario"], []).append(accion)
    check(
        "plan seccion: cada cuenta recibe 1 cita + 1 comentario",
        all(
            [a["rol"] for a in acciones] == ["cita", "comentario"]
            for acciones in por_usuario.values()
        )
        and len(por_usuario) == 2,
        str({u: [a["rol"] for a in accs] for u, accs in por_usuario.items()}),
    )
    check(
        "plan seccion: TODAS las acciones con URL piden tweet ancla",
        all(accion.get("url") for accion in plan),
    )
    check(
        "plan seccion: cuota diaria agotada deja la cuenta fuera",
        local_mod._construir_plan(
            seleccion["selected"],
            ["cita", "comentario"],
            2,
            {"jus_a": 49},
            49,
            urls,
            roles_por_usuario=seleccion["roles_por_usuario"],
            conteo_por_rol={"cita": 1, "comentario": 1},
        )["omitidas_cuota"]
        == ["jus_a"],
    )

    # ---------------- Acciones comentario/like ----------------
    bot = _BotFake("jus_a")
    ok, url_publicada, detalle = local_mod._ejecutar_accion_local(
        bot,
        {"url": urls[0], "texto": "Buen punto"},
        "jus_a",
        "comentario",
        urls,
        False,
        False,
        [],
        0,
    )
    check(
        "accion comentario: llama responder_tweet y devuelve el link",
        ok
        and bot.comentarios
        and bot.comentarios[0]["texto"] == "Buen punto"
        and url_publicada.endswith("9001"),
        f"{ok} {url_publicada} {detalle}",
    )
    ok_like, url_like, _ = local_mod._ejecutar_accion_local(
        bot,
        {"url": urls[1]},
        "jus_a",
        "like",
        urls,
        False,
        False,
        [],
        0,
    )
    check(
        "accion like: asegurar_like idempotente y sin link propio",
        ok_like and bot.likes == [urls[1]] and url_like == "",
        f"{ok_like} {url_like} {bot.likes}",
    )
    check(
        "urls: _descartar_url_ancla quita el ancla y conserva el link de la respuesta",
        local_mod._descartar_url_ancla(urls[0], urls) == ""
        and local_mod._descartar_url_ancla(
            "https://x.com/jus_a/status/999", urls
        )
        == "https://x.com/jus_a/status/999",
    )

    class _BotAncla(_BotFake):
        def responder_tweet(self, url, texto, imagen_path=None):
            # X no devolvio el id de la respuesta: el bot queda en el ancla.
            self.ultima_url_publicada = url
            return True

    bot_ancla = _BotAncla("jus_a")
    ok_ancla, url_ancla, _ = local_mod._ejecutar_accion_local(
        bot_ancla,
        {"url": urls[0], "texto": "Buen punto"},
        "jus_a",
        "comentario",
        urls,
        False,
        False,
        [],
        0,
    )
    check(
        "comentario: si X no da link, Reportes NO muestra el tweet ancla",
        ok_ancla and url_ancla == "",
        f"{ok_ancla} {url_ancla!r}",
    )

    # ---------------- Comentarios con ancla real ----------------
    plan_comentarios = [
        {
            "usuario": "jus_a",
            "rol": "comentario",
            "url": urls[0],
            "texto": "",
            "cuenta": _cuenta("jus_a"),
        },
        {
            "usuario": "jus_b",
            "rol": "comentario",
            "url": urls[1],
            "texto": "",
            "cuenta": _cuenta("jus_b"),
        },
    ]
    llamadas = []

    def _comentarios_fake(info, n_por_cuenta=1, narrativa="", tweet_ancla_texto="", **kwargs):
        llamadas.append(
            {
                "usuarios": [c["usuario"] for c in info],
                "ancla": tweet_ancla_texto,
                "n": n_por_cuenta,
            }
        )
        return [
            [f"Comentario de {cuenta['usuario']} sobre {tweet_ancla_texto[:20]}"]
            for cuenta in info
        ]

    with _parches(
        [
            (local_mod, "_textos_ancla_comentarios", lambda urls_: {urls[0]: "Ancla uno", urls[1]: "Ancla dos"}),
            (generador_mod, "generar_textos_comentario", _comentarios_fake),
        ]
    ):
        local_mod._generar_comentarios(plan_comentarios, "", "", 1)

    check(
        "comentarios: una llamada por ancla con su texto real",
        len(llamadas) == 2
        and {llamada["ancla"] for llamada in llamadas} == {"Ancla uno", "Ancla dos"},
        str(llamadas),
    )
    check(
        "comentarios: cada accion recibe un texto y son distintos",
        all(accion["texto"] for accion in plan_comentarios)
        and len({accion["texto"] for accion in plan_comentarios}) == 2,
        str([a["texto"] for a in plan_comentarios]),
    )

    # ---------------- E2E sin Chrome ni IA ----------------
    _BotFake.creados = []
    registros = []

    def _leer(usuarios=None):
        return [_cuenta("jus_a"), _cuenta("jus_b")], [], ""

    def _variaciones(base, cantidad, **kwargs):
        return [f"{base} variante {indice}" for indice in range(int(cantidad))]

    def _comentarios_e2e(info, n_por_cuenta=1, narrativa="", tweet_ancla_texto="", **kwargs):
        return [
            [f"Comentario de {cuenta['usuario']}"]
            for cuenta in info
        ]

    with _parches(
        [
            (local_mod, "_leer_cuentas", _leer),
            (local_mod, "TwitterBot", _BotFake),
            (local_mod, "_textos_ancla_comentarios", lambda urls_: {url: "Ancla" for url in urls_}),
            (generador_mod, "generar_textos_comentario", _comentarios_e2e),
            (variaciones_mod, "generar_pool_variaciones_openai", _variaciones),
            (registro_mod, "contar_acciones_dia_por_usuario", lambda usuarios: {}),
            (registro_mod, "registrar_accion", lambda *args, **kwargs: registros.append(args)),
        ]
    ):
        resumen = local_mod.ejecutar_campana_local(
            usuarios=["jus_a", "jus_b"],
            urls=urls,
            texto_base="Texto base",
            hashtags="",
            contexto="",
            narrativa="",
            imagenes=None,
            probabilidad_imagen=0,
            acciones_por_cuenta=2,
            duracion_min=1,
            limite_dia=49,
            dar_like=False,
            permitir_pausadas=False,
            dejar_abierto=False,
            cancelar=None,
            callback=None,
            pausa_entre_acciones_seg=0,
            capturar_url=False,
            usar_proxy=False,
            sin_imagenes=True,
            esperar_captcha_seg=0,
            navegadores=1,
            secciones=["JUS"],
            conteo_por_rol={"cita": 1, "comentario": 1},
        )

    bot_e2e = _BotFake.creados[0] if _BotFake.creados else None
    check(
        "E2E seccion: 2 cuentas x (1 cita + 1 comentario) planificadas y exitosas",
        resumen.get("ok")
        and resumen.get("planificadas") == 4
        and resumen.get("exitosas") == 4
        and resumen.get("plan_por_rol") == {"cita": 2, "comentario": 2},
        str(
            {
                "ok": resumen.get("ok"),
                "plan": resumen.get("planificadas"),
                "exitosas": resumen.get("exitosas"),
                "por_rol": resumen.get("plan_por_rol"),
                "error": resumen.get("error"),
            }
        ),
    )
    check(
        "E2E seccion: 2 citas y 2 comentarios ejecutados en el bot fake",
        bot_e2e is not None
        and len(bot_e2e.citas) == 2
        and len(bot_e2e.comentarios) == 2,
        f"citas={len(bot_e2e.citas) if bot_e2e else 0} comentarios={len(bot_e2e.comentarios) if bot_e2e else 0}",
    )
    check(
        "E2E seccion: registra cita/comentario en el historial",
        len([r for r in registros if r[1] in ("cita", "comentario")]) == 4,
        str(registros),
    )
    check(
        "E2E seccion: solo se usan las cuentas de la seccion pedida",
        resumen.get("cuentas") == ["jus_a", "jus_b"]
        and resumen.get("omitidas_seccion") == 0,
        str(resumen.get("cuentas")),
    )
