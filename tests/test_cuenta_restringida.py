"""Tests deterministas (sin Chrome) de la cuenta X restringida/read-only.

Caso real reproducido: X dejo a `_Campos_7` en modo restringido. La pagina del
tweet SI carga (title/body con el texto y 3 `article`) pero no pinta NINGUN
boton de interaccion (`retweet`/`unretweet`/`like`/`reply` = 0). El bot esperaba
12s + refresh 8s por accion (30/30 fallos, ~20s perdidos por accion).

Contrato verificado aqui:
  - article con texto + CERO botones => fail-fast con el mensaje exacto
    "cuenta sin botones de interaccion (posible limitacion/restriccion de X)"
    y SIN llegar a la espera de 12s ni clicar nada;
  - pagina con botones => flujo normal (no se lanza el error nuevo);
  - pagina en blanco/cargando (sin article con texto) => se conserva el flujo
    historico de espera/refresh y NO se lanza el error nuevo;
  - responder_tweet: fail-fast en cuenta restringida; "respuestas limitadas"
    conserva su mensaje.
"""
from __future__ import annotations

from unittest import mock

from selenium.common.exceptions import TimeoutException

from plataformas.twitter.selenium_bot import TwitterBot

MENSAJE_RESTRINGIDA = (
    "cuenta sin botones de interaccion (posible limitacion/restriccion de X)"
)
MENSAJE_LIMITADAS = "el tweet ancla tiene las respuestas limitadas"


# --------------------------------------------------------------------------- #
# Fakes minimos (API de Selenium que usa el bot)
# --------------------------------------------------------------------------- #
class _Reloj:
    """Reloj falso: `sleep` avanza el tiempo en vez de esperar de verdad."""

    def __init__(self, t=1000.0):
        self.t = t

    def ahora(self):
        return self.t

    def dormir(self, segundos):
        self.t += max(0.0, float(segundos))


class _Elemento:
    """Elemento minimo: article con texto o boton de accion."""

    def __init__(self, tag="div", texto="", visible=True):
        self.tag = tag
        self.tag_name = tag
        self._texto = texto
        self.visible = visible
        self.clicks = 0

    def is_displayed(self):
        return self.visible

    def is_enabled(self):
        return True

    @property
    def text(self):
        return self._texto

    def find_elements(self, by, sel):
        return []

    def click(self):
        self.clicks += 1


class _Driver:
    """Driver simulado: devuelve los `article` y/o botones configurados."""

    def __init__(self, articulos=None, botones=None):
        self.articulos = list(articulos or [])
        self.botones = list(botones or [])
        self.clicks = []
        self.get_calls = []
        self.refresh_calls = 0
        self.falla_botones = False
        self.current_url = "https://x.com/alguien/status/1"
        self.title = "Post de X"
        self.page_source = "<html></html>"

    def get(self, url):
        self.get_calls.append(url)

    def refresh(self):
        self.refresh_calls += 1

    def execute_script(self, script, *args):
        if args and isinstance(args[0], _Elemento):
            args[0].click()
            self.clicks.append(args[0])
        return None

    def find_elements(self, by, sel):
        texto = str(sel or "")
        if "article" in texto:
            return list(self.articulos)
        if "data-testid=" in texto:
            if self.falla_botones:
                raise RuntimeError("consulta de botones rota (test)")
            return list(self.botones)
        return []


class _EsperaTimeout:
    """`WebDriverWait` que siempre agota el plazo (pagina lenta)."""

    def __init__(self, driver, timeout):
        self.driver = driver
        self.timeout = timeout

    def until(self, condicion):
        raise TimeoutException("timeout (test)")


class _EsperaConBoton:
    """`WebDriverWait` que devuelve un boton (retweetConfirm)."""

    def __init__(self, driver, timeout):
        self.driver = driver
        self.timeout = timeout

    def until(self, condicion):
        return _Elemento(texto="confirmar")


def _bot(driver):
    """TwitterBot sin __init__ (no toca BD/Chrome): solo lo que usa el test."""
    bot = TwitterBot.__new__(TwitterBot)
    bot.driver = driver
    bot.usuario = "cuenta_test"
    bot.ultimo_error = ""
    bot.ultima_url_publicada = ""
    bot._sesion_cdp = False
    bot.cuenta_suspendida = False
    bot.modo_local = False
    bot.base_url = "https://x.com"
    return bot


def _preparar_rt(bot, reloj, articulo=None):
    """Neutraliza navegacion/diagnosticos; aterriza en la deteccion nueva."""
    bot._ahora = reloj.ahora
    bot._get_acotado = lambda url, timeout_max=20.0: None
    bot._recuperar_interstitial = lambda url: "ok"
    bot._hay_muro_login = lambda: False
    bot._detectar_limite_cuenta = lambda: False
    bot._esperar_article_tweet = lambda timeout=8: articulo
    bot.es_pagina_error_chrome = lambda: False


def _preparar_responder(bot, reloj, articulo=None):
    bot._ahora = reloj.ahora
    bot._get_acotado = lambda url, timeout_max=20.0: None
    bot._recuperar_interstitial = lambda url: "ok"
    bot._hay_muro_login = lambda: False
    bot._asegurar_pagina_tweet = lambda url: None
    bot._detectar_limite_cuenta = lambda: False
    bot._esperar_article_tweet = lambda timeout=10: articulo


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
def test_rt_cuenta_restringida(check):
    """solo_retwittear: article con texto y cero botones => fail-fast exacto."""
    print("X restringida: RT simple corta con el mensaje exacto y sin 12s")
    articulo = _Elemento("article", "Post Conversacion REDAMLO 4T ...")
    driver = _Driver(articulos=[articulo], botones=[])
    bot = _bot(driver)
    reloj = _Reloj()
    _preparar_rt(bot, reloj, articulo)
    inicio = reloj.t

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        resultado = bot.solo_retwittear(
            ["https://x.com/alguien/status/1"], "cuenta_test"
        )

    transcurrido = reloj.t - inicio
    check(
        "restringida: 1 fallido (no exito)",
        resultado.get("fallidos") == 1 and resultado.get("exitos") == 0,
        str(resultado),
    )
    check(
        "restringida: ultimo_error con el mensaje EXACTO",
        bot.ultimo_error == f"Exception: {MENSAJE_RESTRINGIDA}",
        repr(bot.ultimo_error),
    )
    check(
        "restringida: corta en la gracia corta (no espera 12s)",
        transcurrido < 12.0,
        f"{transcurrido:.1f}s",
    )
    check(
        "restringida: no hace ningun clic",
        articulo.clicks == 0 and not driver.clicks,
        f"article={articulo.clicks} driver={driver.clicks}",
    )


def test_rt_pagina_normal(check):
    """solo_retwittear: con botones presentes el flujo normal continua."""
    print("X normal: con boton de RT el helper NO lanza el error nuevo")
    articulo = _Elemento("article", "Post Conversacion REDAMLO 4T ...")
    boton_rt = _Elemento("div", "")
    driver = _Driver(articulos=[articulo], botones=[boton_rt])
    bot = _bot(driver)
    reloj = _Reloj()
    _preparar_rt(bot, reloj, articulo)
    bot._esperar_rt_confirmado = lambda: True
    inicio = reloj.t

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ), mock.patch(
        "plataformas.twitter.selenium_bot.WebDriverWait", _EsperaConBoton
    ):
        resultado = bot.solo_retwittear(
            ["https://x.com/alguien/status/1"], "cuenta_test"
        )

    transcurrido = reloj.t - inicio
    check(
        "normal: el RT se completa (1 exito)",
        resultado.get("exitos") == 1 and resultado.get("fallidos") == 0,
        str(resultado),
    )
    check(
        "normal: NO aparece el mensaje de cuenta restringida",
        MENSAJE_RESTRINGIDA not in (bot.ultimo_error or ""),
        repr(bot.ultimo_error),
    )
    check(
        "normal: el helper no regala la gracia (corta al instante)",
        transcurrido < 1.0,
        f"{transcurrido:.1f}s",
    )
    check(
        "normal: el boton de RT SI se pulso (flujo historico)",
        boton_rt.clicks == 1,
        f"{boton_rt.clicks}",
    )


def test_rt_pagina_cargando(check):
    """solo_retwittear: sin article con texto se conserva espera/refresh."""
    print("X cargando: sin article se conserva el flujo historico (no aplica)")
    driver = _Driver(articulos=[], botones=[])
    bot = _bot(driver)
    reloj = _Reloj()
    _preparar_rt(bot, reloj, articulo=None)
    bot._esperar_article_tweet = lambda timeout=8: None
    bot._buscar_boton_retweet = lambda: None
    bot._detectar_cuenta_propia_suspendida = lambda: False
    bot._detectar_tweet_no_disponible = lambda: ""

    original = bot._detectar_cuenta_sin_botones_interaccion
    consultas = []

    def spy(gracia=5.5):
        respuesta = original(gracia)
        consultas.append(respuesta)
        return respuesta

    bot._detectar_cuenta_sin_botones_interaccion = spy

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ), mock.patch(
        "plataformas.twitter.selenium_bot.WebDriverWait", _EsperaTimeout
    ):
        resultado = bot.solo_retwittear(
            ["https://x.com/alguien/status/1"], "cuenta_test"
        )

    check(
        "cargando: 1 fallido con el mensaje HISTORICO de RT",
        resultado.get("fallidos") == 1
        and "boton de retweet no encontrado" in (bot.ultimo_error or ""),
        repr(bot.ultimo_error),
    )
    check(
        "cargando: NO se lanza el mensaje nuevo",
        MENSAJE_RESTRINGIDA not in (bot.ultimo_error or ""),
        repr(bot.ultimo_error),
    )
    check(
        "cargando: el helper se consulto y se abstuvo (False)",
        consultas == [False],
        str(consultas),
    )
    check(
        "cargando: el flujo historico hizo su refresh",
        driver.refresh_calls == 1,
        f"{driver.refresh_calls}",
    )


def test_responder_cuenta_restringida(check):
    """responder_tweet: article cargado sin boton reply => fail-fast."""
    print("X restringida: responder_tweet corta con el mensaje exacto")
    articulo = _Elemento("article", "Post Conversacion REDAMLO 4T ...")
    driver = _Driver(articulos=[articulo], botones=[])
    bot = _bot(driver)
    reloj = _Reloj()
    _preparar_responder(bot, reloj, articulo)
    bot._motivo_no_respondible = lambda: ""
    inicio = reloj.t

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        resultado = bot.responder_tweet(
            "https://x.com/alguien/status/1", "Comentario de prueba"
        )

    transcurrido = reloj.t - inicio
    check("restringida responder: devuelve None", resultado is None, repr(resultado))
    check(
        "restringida responder: ultimo_error EXACTO",
        bot.ultimo_error == MENSAJE_RESTRINGIDA,
        repr(bot.ultimo_error),
    )
    check(
        "restringida responder: corta antes de los 12s",
        transcurrido < 12.0,
        f"{transcurrido:.1f}s",
    )
    check(
        "restringida responder: no clica nada",
        articulo.clicks == 0 and not driver.clicks,
        f"article={articulo.clicks} driver={driver.clicks}",
    )


def test_responder_respuestas_limitadas(check):
    """responder_tweet: 'Who can reply?' conserva su mensaje exacto."""
    print("Responder: respuestas limitadas conservan su contrato")
    # Caso A: hay botones (like/RT) pero no reply -> el helper NO aplica y el
    # motivo historico gana.
    articulo = _Elemento("article", "Post Conversacion REDAMLO 4T ...")
    boton = _Elemento("div", "")
    driver = _Driver(articulos=[articulo], botones=[boton])
    bot = _bot(driver)
    reloj = _Reloj()
    _preparar_responder(bot, reloj, articulo)
    bot._motivo_no_respondible = lambda: MENSAJE_LIMITADAS
    bot._buscar_boton_responder = lambda timeout=12: None

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        resultado_a = bot.responder_tweet(
            "https://x.com/alguien/status/1", "Comentario de prueba"
        )
    check(
        "limitadas con botones: mensaje historico intacto",
        resultado_a is None and bot.ultimo_error == MENSAJE_LIMITADAS,
        repr(bot.ultimo_error),
    )

    # Caso B: ni un solo boton (el helper SI detecta restriccion) pero el
    # motivo "respuestas limitadas" se revisa ANTES y conserva su mensaje.
    driver_b = _Driver(articulos=[articulo], botones=[])
    bot_b = _bot(driver_b)
    _preparar_responder(bot_b, reloj, articulo)
    bot_b._motivo_no_respondible = lambda: MENSAJE_LIMITADAS

    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        resultado_b = bot_b.responder_tweet(
            "https://x.com/alguien/status/1", "Comentario de prueba"
        )
    check(
        "limitadas sin botones: mensaje historico intacto",
        resultado_b is None and bot_b.ultimo_error == MENSAJE_LIMITADAS,
        repr(bot_b.ultimo_error),
    )
    check(
        "limitadas: NO aparece el mensaje de restriccion",
        MENSAJE_RESTRINGIDA not in (bot_b.ultimo_error or ""),
        repr(bot_b.ultimo_error),
    )


def test_helper_conservador(check):
    """El helper es conservador: sin texto / sin gracia solo cuando aplica."""
    print("Helper: sin article o sin texto se abstiene; sin botones detecta")
    reloj = _Reloj()

    # Sin article (pagina en blanco/cargando): False inmediato, sin gracia.
    bot_vacio = _bot(_Driver(articulos=[], botones=[]))
    bot_vacio._ahora = reloj.ahora
    inicio = reloj.t
    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        respuesta = bot_vacio._detectar_cuenta_sin_botones_interaccion()
    check(
        "helper: sin article -> False y sin espera",
        respuesta is False and (reloj.t - inicio) < 0.5,
        f"{respuesta} {reloj.t - inicio:.2f}s",
    )

    # Article sin texto (esqueleto de carga): False inmediato, sin gracia.
    bot_esqueleto = _bot(
        _Driver(articulos=[_Elemento("article", "   ")], botones=[])
    )
    bot_esqueleto._ahora = reloj.ahora
    inicio = reloj.t
    with mock.patch(
        "plataformas.twitter.selenium_bot.time.sleep", reloj.dormir
    ):
        respuesta = bot_esqueleto._detectar_cuenta_sin_botones_interaccion()
    check(
        "helper: article sin texto -> False y sin espera",
        respuesta is False and (reloj.t - inicio) < 0.5,
        f"{respuesta} {reloj.t - inicio:.2f}s",
    )

    # Article con texto + cero botones: True tras la gracia (aqui gracia=0).
    bot_rest = _bot(
        _Driver(
            articulos=[_Elemento("article", "Texto real del tweet")], botones=[]
        )
    )
    bot_rest._ahora = reloj.ahora
    respuesta = bot_rest._detectar_cuenta_sin_botones_interaccion(gracia=0.0)
    check(
        "helper: article con texto y cero botones -> True",
        respuesta is True,
        repr(respuesta),
    )

    # Article con texto + un boton visible: False (pagina normal).
    bot_normal = _bot(
        _Driver(
            articulos=[_Elemento("article", "Texto real del tweet")],
            botones=[_Elemento("div", "")],
        )
    )
    bot_normal._ahora = reloj.ahora
    respuesta = bot_normal._detectar_cuenta_sin_botones_interaccion(gracia=0.0)
    check(
        "helper: con un boton visible -> False",
        respuesta is False,
        repr(respuesta),
    )

    # Article con texto pero la consulta de botones FALLA (renderer/transitorio):
    # no se puede concluir restriccion -> False (conservador).
    driver_error = _Driver(
        articulos=[_Elemento("article", "Texto real del tweet")], botones=[]
    )
    driver_error.falla_botones = True
    bot_error = _bot(driver_error)
    bot_error._ahora = reloj.ahora
    respuesta = bot_error._detectar_cuenta_sin_botones_interaccion(gracia=0.0)
    check(
        "helper: consulta de botones con error -> False (no concluye)",
        respuesta is False,
        repr(respuesta),
    )


def run(check):
    test_rt_cuenta_restringida(check)
    test_rt_pagina_normal(check)
    test_rt_pagina_cargando(check)
    test_responder_cuenta_restringida(check)
    test_responder_respuestas_limitadas(check)
    test_helper_conservador(check)
