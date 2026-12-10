"""Regresion del cambio de @ (username) en la UI nueva de X (sin Chrome).

X cambio la pantalla de cambio de @:
  - URL real: `/settings/screen_name` (antes `/settings/username` daba 404).
  - Input real: `input[name='typedScreenName']` (ya no `input[name='username']`).
  - Boton real: `button[data-testid='settingsDetailSave']` ("Save"/"Guardar"),
    que nace `disabled=true` y X habilita ~1-2s despues si el @ es valido y
    disponible.
  - Tras guardar, X redirige a `/settings/account`, el sidebar
    (`SideNav_AccountSwitcher_Button`) muestra `@nuevo` y al recargar
    `/settings/screen_name` el input conserva el @ nuevo (puede pedir
    contrasena).

Estos checks usan fakes: no abren Chrome, no tocan la BD y no cambian cuentas
reales. Contrato del harness: cada check llama `check(nombre, condicion, extra)`.

Uso:
    .venv/Scripts/python.exe tests/run_tests.py
    .venv/Scripts/python.exe tests/test_handle_screen_name.py
"""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from plataformas.twitter.selenium_bot import TwitterBot  # noqa: E402


# --------------------------------------------------------------------------- #
# Reloj falso: los timeouts (10s/15s/20s) se recorren al instante.
# --------------------------------------------------------------------------- #
class RelojFalso:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def monotonic(self):
        return self.t

    def perf_counter(self):
        return self.t

    def sleep(self, segundos):
        self.t += max(0.0, float(segundos))


@contextlib.contextmanager
def reloj_falso():
    """Reemplaza SOLO el `time` de selenium_bot (no afecta a otros modulos)."""
    reloj = RelojFalso()
    with mock.patch("plataformas.twitter.selenium_bot.time", reloj):
        yield reloj


# --------------------------------------------------------------------------- #
# Fakes minimos de Selenium.
# --------------------------------------------------------------------------- #
class ElementoFake:
    def __init__(
        self,
        driver,
        tipo="div",
        texto="",
        value="",
        enabled=True,
        visible=True,
    ):
        self.driver = driver
        self.tipo = tipo
        self._texto = texto
        self.value = value
        self.enabled = enabled
        self.visible = visible

    def is_displayed(self):
        return self.visible

    def is_enabled(self):
        if self.tipo == "save":
            self.driver.save_checks += 1
            if self.driver.save_enabled_after is None:
                return False
            return self.driver.save_checks >= self.driver.save_enabled_after
        return self.enabled

    def get_attribute(self, nombre):
        if nombre == "value":
            return self.value
        if nombre == "aria-disabled":
            return "false" if self.enabled else "true"
        return None

    @property
    def text(self):
        return self._texto

    def click(self):
        self.driver.clic_en(self)

    def find_elements(self, by, sel):
        return []


class DriverFake:
    """Simula /settings/screen_name, el guardado y la verificacion."""

    def __init__(self):
        self.get_calls = []
        self.current_url = "https://x.com/home"
        self.page_source = ""
        self.pagina = "home"
        self.saved = False
        self.nuevo_handle = ""
        self.handle_inicial = "AisHiteRuFatfiE"
        self.usar_typed = True
        self.typed_input = ElementoFake(
            self, "typedScreenName", value=self.handle_inicial
        )
        self.old_input = None
        self.autocomplete_input = None
        self.save = ElementoFake(self, "save", texto="Guardar")
        self.save_enabled_after = 1
        self.save_checks = 0
        self.save_clicks = 0
        self.redirige_al_guardar = True
        self.sidebar_after_save = False
        self.sidebar_text = ""
        self.toast_text = ""
        self.prompt_password = False
        self.prompt_on_reload = False
        self.reload_value_viejo = False
        self.password_input = ElementoFake(self, "password")
        self.form_text = ""
        self.fila_username = None
        self.consulto_text_generico = False

    # --- Selenium API usada por el bot ---
    def get(self, url):
        self.get_calls.append(url)
        self.current_url = url
        if url.rstrip("/").endswith("/settings/screen_name"):
            self.pagina = "screen_name"
            if self.saved:
                if self.reload_value_viejo:
                    self.typed_input.value = self.handle_inicial
                else:
                    self.typed_input.value = self.nuevo_handle
                self.prompt_password = bool(self.prompt_on_reload)
            else:
                self.typed_input.value = self.handle_inicial
        elif url.rstrip("/").endswith("/settings/account"):
            self.pagina = "account"

    def execute_script(self, script, *args):
        if "document.readyState" in script:
            return "complete"
        if "arguments[0].click()" in script and args:
            self.clic_en(args[0])
            return None
        return None

    def execute_cdp_cmd(self, cmd, params):
        return {}

    def find_elements(self, by, sel):
        if sel == "input[type='text']":
            self.consulto_text_generico = True
            return []
        if sel == "input[name='typedScreenName']":
            if self.usar_typed and self.pagina == "screen_name":
                return [self.typed_input]
            return []
        if sel == "input[name='username']":
            if self.old_input is not None and self.pagina == "screen_name":
                return [self.old_input]
            return []
        if sel == "input[autocomplete='username']":
            if self.autocomplete_input is not None and self.pagina == "screen_name":
                return [self.autocomplete_input]
            return []
        if (
            "settingsDetailSave" in sel
            or "UserName_Save_Button" in sel
            or "Profile_Save_Button" in sel
        ):
            return [self.save]
        if sel in ("input[type='password']", "input[name='password']"):
            return [self.password_input] if self.prompt_password else []
        if sel == "[data-testid='toast'], div[role='alert']":
            if self.toast_text:
                return [ElementoFake(self, "toast", texto=self.toast_text)]
            return []
        if sel == "[data-testid='SideNav_AccountSwitcher_Button']":
            return [ElementoFake(self, "sidebar", texto=self.sidebar_text)]
        if sel == "[data-testid='Username']":
            return [self.fila_username] if self.fila_username is not None else []
        if sel == "form":
            return [ElementoFake(self, "form", texto=self.form_text)]
        return []

    def clic_en(self, elemento):
        if elemento is self.save:
            self.save_clicks += 1
            self.saved = True
            self.typed_input.value = self.nuevo_handle
            if self.redirige_al_guardar:
                self.pagina = "account"
                self.current_url = "https://x.com/settings/account"
            if self.sidebar_after_save:
                self.sidebar_text = f"@{self.nuevo_handle}"
        elif elemento is self.fila_username:
            self.pagina = "screen_name"
            self.current_url = "https://x.com/settings/screen_name"


def bot_con_driver(driver):
    """TwitterBot sin __init__ (sin BD, sin Chrome): solo lo usado por el flujo."""
    bot = TwitterBot.__new__(TwitterBot)
    bot.driver = driver
    bot.usuario = "cuenta_test"
    bot.base_url = "https://x.com"
    bot.ultimo_error = ""
    bot.ultima_url_publicada = ""
    bot._sesion_cdp = False
    bot.cuenta_suspendida = False
    return bot


def _preparar_verificacion(bot, driver, enviados=None):
    """Necesario para los tests que SI ejecutan la verificacion real."""
    bot._hay_prompt_password = lambda: driver.prompt_password

    def _enviar(password, timeout=15):
        if enviados is not None:
            enviados.append(password)
        driver.prompt_password = False
        return True

    bot._enviar_prompt_password = _enviar


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
def test_url_e_input_typed(check):
    print("UI nueva: URL /settings/screen_name e input typedScreenName")
    driver = DriverFake()
    bot = bot_con_driver(driver)
    escritos = []

    def _escribir(elemento, texto):
        escritos.append((elemento.tipo, texto))
        return True

    bot._escribir_input = _escribir
    bot._guardar_handle_y_confirmar = lambda handle, password="": True

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("cambiar_handle devuelve True", ok is True, repr(bot.ultimo_error))
    check(
        "usa la URL /settings/screen_name",
        bool(driver.get_calls) and driver.get_calls[0].endswith("/settings/screen_name"),
        str(driver.get_calls),
    )
    check(
        "no usa /settings/username",
        all("/settings/username" not in url for url in driver.get_calls),
        str(driver.get_calls),
    )
    check(
        "localiza y escribe en typedScreenName",
        escritos == [("typedScreenName", "JusticiaMx2026")],
        str(escritos),
    )
    check(
        "NO consulta input[type='text'] (buscador global)",
        driver.consulto_text_generico is False,
    )


def test_save_deshabilitado_se_habilita(check):
    print("UI nueva: settingsDetailSave deshabilitado -> habilitado -> clic")
    driver = DriverFake()
    driver.save_enabled_after = 3
    driver.nuevo_handle = "JusticiaMx2026"
    driver.redirige_al_guardar = True
    bot = bot_con_driver(driver)
    bot._escribir_input = lambda elemento, texto: True
    _preparar_verificacion(bot, driver)

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("espera el boton y devuelve True", ok is True, repr(bot.ultimo_error))
    check(
        "espero a que se habilitara (>=3 comprobaciones)",
        driver.save_checks >= 3,
        str(driver.save_checks),
    )
    check("clico settingsDetailSave UNA vez", driver.save_clicks == 1, str(driver.save_clicks))
    recargas = [u for u in driver.get_calls if u.endswith("/settings/screen_name")]
    check(
        "verificacion recarga /settings/screen_name",
        len(recargas) == 2,
        str(driver.get_calls),
    )


def test_save_sigue_deshabilitado_error_claro(check):
    print("UI nueva: si Guardar sigue deshabilitado, error con validacion de X")
    driver = DriverFake()
    driver.save_enabled_after = None
    driver.form_text = "Username is taken. Try another."
    bot = bot_con_driver(driver)
    bot._escribir_input = lambda elemento, texto: True
    _preparar_verificacion(bot, driver)

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("devuelve False", ok is False)
    check(
        "error es 'X no habilito Guardar del @'",
        "X no habilito Guardar del @" in bot.ultimo_error,
        repr(bot.ultimo_error),
    )
    check(
        "incluye el texto visible de validacion",
        "Username is taken" in bot.ultimo_error,
        repr(bot.ultimo_error),
    )
    check("no clico Guardar", driver.save_clicks == 0, str(driver.save_clicks))


def test_verificacion_por_sidebar(check):
    print("Verificacion: el sidebar muestra @nuevo (aunque la recarga de control falle)")
    driver = DriverFake()
    driver.save_enabled_after = 1
    driver.nuevo_handle = "JusticiaMx2026"
    driver.redirige_al_guardar = False
    driver.sidebar_after_save = True
    driver.reload_value_viejo = True  # la recarga devuelve el @ viejo a proposito
    bot = bot_con_driver(driver)
    bot._escribir_input = lambda elemento, texto: True
    _preparar_verificacion(bot, driver)

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("sidebar con @nuevo confirma el cambio", ok is True, repr(bot.ultimo_error))
    check("clico Guardar", driver.save_clicks == 1, str(driver.save_clicks))


def test_verificacion_por_recarga_con_password(check):
    print("Verificacion: recarga /settings/screen_name manejando el prompt de contrasena")
    driver = DriverFake()
    driver.save_enabled_after = 1
    driver.nuevo_handle = "JusticiaMx2026"
    driver.redirige_al_guardar = False
    driver.sidebar_after_save = False
    driver.prompt_on_reload = True
    enviados = []
    bot = bot_con_driver(driver)
    bot._escribir_input = lambda elemento, texto: True
    _preparar_verificacion(bot, driver, enviados=enviados)

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("recarga con contrasena confirma el cambio", ok is True, repr(bot.ultimo_error))
    check("envio la contrasena al prompt", enviados == ["secreta"], str(enviados))
    recargas = [u for u in driver.get_calls if u.endswith("/settings/screen_name")]
    check("hubo recarga de control", len(recargas) == 2, str(driver.get_calls))


def test_fallback_selectores_viejos(check):
    print("Retrocompatible: si no existe typedScreenName usa name/autocomplete")
    driver = DriverFake()
    driver.usar_typed = False
    driver.old_input = ElementoFake(driver, "username")
    bot = bot_con_driver(driver)
    escritos = []

    def _escribir(elemento, texto):
        escritos.append((elemento.tipo, texto))
        return True

    bot._escribir_input = _escribir
    bot._guardar_handle_y_confirmar = lambda handle, password="": True

    with reloj_falso():
        ok = bot.cambiar_handle("JusticiaMx2026", "secreta")

    check("fallback devuelve True", ok is True, repr(bot.ultimo_error))
    check(
        "usa input[name='username'] como respaldo",
        escritos == [("username", "JusticiaMx2026")],
        str(escritos),
    )

    driver2 = DriverFake()
    driver2.usar_typed = False
    driver2.autocomplete_input = ElementoFake(driver2, "autocomplete")
    bot2 = bot_con_driver(driver2)
    escritos2 = []
    bot2._escribir_input = lambda elemento, texto: escritos2.append(elemento.tipo) or True
    bot2._guardar_handle_y_confirmar = lambda handle, password="": True
    with reloj_falso():
        ok2 = bot2.cambiar_handle("JusticiaMx2026", "secreta")
    check(
        "usa input[autocomplete='username'] como segundo respaldo",
        ok2 is True and escritos2 == ["autocomplete"],
        str(escritos2),
    )


def test_account_info_usa_mismo_flujo(check):
    print("Ruta de Ajustes: Account information -> Username -> typedScreenName")
    driver = DriverFake()
    driver.save_enabled_after = 1
    driver.nuevo_handle = "JusticiaMx2026"
    driver.fila_username = ElementoFake(driver, "fila", texto="Username")
    bot = bot_con_driver(driver)
    escritos = []

    def _escribir(elemento, texto):
        escritos.append((elemento.tipo, texto))
        return True

    bot._escribir_input = _escribir
    _preparar_verificacion(bot, driver)

    with reloj_falso():
        ok = bot._cambiar_handle_en_account_info("JusticiaMx2026", "secreta")

    check("Account information devuelve True", ok is True, repr(bot.ultimo_error))
    check(
        "tras Username usa typedScreenName",
        escritos == [("typedScreenName", "JusticiaMx2026")],
        str(escritos),
    )
    check("clico settingsDetailSave", driver.save_clicks == 1, str(driver.save_clicks))


def test_clic_guardar_reconoce_settings_detail_save(check):
    print("_clic_guardar: settingsDetailSave es un testid valido")
    driver = DriverFake()
    driver.save_enabled_after = 1
    bot = bot_con_driver(driver)

    with reloj_falso():
        ok = bot._clic_guardar([])

    check("_clic_guardar encuentra settingsDetailSave", ok is True)
    check("clico el boton", driver.save_clicks == 1, str(driver.save_clicks))


def test_paso_handle_mensaje_screen_name(check):
    print("_paso_handle: el fallback informa /settings/screen_name")
    driver = DriverFake()
    bot = bot_con_driver(driver)
    bot._navegar_account_information = lambda timeout=15: False
    bot.ultimo_error = "ruta de Ajustes no disponible"
    bot.cambiar_handle = lambda handle, password="": True

    with reloj_falso():
        ok, detalle = bot._paso_handle("JusticiaMx2026", "secreta")

    check("_paso_handle devuelve True con el fallback", ok is True, detalle)
    check(
        "menciona /settings/screen_name",
        "/settings/screen_name" in detalle,
        detalle,
    )
    check(
        "no menciona la URL vieja /settings/username",
        "/settings/username" not in detalle,
        detalle,
    )


def run(check):
    test_url_e_input_typed(check)
    test_save_deshabilitado_se_habilita(check)
    test_save_sigue_deshabilitado_error_claro(check)
    test_verificacion_por_sidebar(check)
    test_verificacion_por_recarga_con_password(check)
    test_fallback_selectores_viejos(check)
    test_account_info_usa_mismo_flujo(check)
    test_clic_guardar_reconoce_settings_detail_save(check)
    test_paso_handle_mensaje_screen_name(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
