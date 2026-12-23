# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller (onedir) del ejecutable MWX BRANDING.

Uso:
    pyinstaller --noconfirm --clean mwx_branding.spec

En Windows genera ``dist/MWX BRANDING/MWX BRANDING.exe``; en macOS envuelve el
resultado en ``dist/MWX BRANDING.app`` (icono ``.icns``, sin firma). El
ZIP/carpeta NO incluye cuentas, cookies, BD, .env ni secretos: solo código,
icono y logo. La URL del servidor se entrega como ``config.json`` junto al
ejecutable/.app.
"""
import os
import re
import sys

from PyInstaller.utils.hooks import collect_submodules

RAIZ = os.path.abspath(globals().get("SPECPATH") or os.getcwd())


def _leer_version(paquete):
    """Lee ``__version__`` de ``<paquete>/__init__.py`` (sin hardcodear)."""
    ruta = os.path.join(RAIZ, paquete, "__init__.py")
    try:
        with open(ruta, encoding="utf-8") as archivo:
            texto = archivo.read()
        encontrado = re.search(
            r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", texto, re.MULTILINE
        )
        return encontrado.group(1) if encontrado else "0.0.0"
    except OSError:
        return "0.0.0"


VERSION = _leer_version("mwx_branding")
MIN_MACOS = "14.0"

if sys.platform == "darwin":
    ICONO = os.path.join(RAIZ, "assets", "mwx_branding.icns")
else:
    ICONO = os.path.join(RAIZ, "assets", "mwx_app.ico")
LOGO = os.path.join(RAIZ, "assets", "mwx_logo.png")

EXCLUIR = [
    "streamlit",
    "pandas",
    "pyarrow",
    "numpy",
    "altair",
    "pydeck",
    "faker",
    "apscheduler",
    "telegram",
    "bot",
    "bot_clientes",
    "alertas",
    "scheduler",
    "web",
    "psycopg2",
    "openpyxl",
    "feedparser",
    "curl_cffi",
    "googleapiclient",
    "google.auth",
    "cuentas.creador",
    "cuentas.perfilador",
    "cuentas.fotos",
    "cuentas.change_org",
    "cuentas.importador",
    "cuentas.eliminador",
    "cuentas.restaurador",
    "cuentas.twitter_signup",
    "cuentas.email_generator",
    "cuentas.grizzly_api",
    "ia.generador_imagenes",
    "ia.filtros_alertas",
    "ia.celulas",
    "ia.contexto_noticias",
    "activaciones.motor",
    "activaciones.cuotas",
    "activaciones.variaciones",
    "plataformas.facebook",
    "plataformas.instagram",
    "plataformas.tiktok",
    "plataformas.twitter.api_http",
    "plataformas.twitter.perfil",
    "plataformas.twitter.session_validator",
    "utils.captcha_solver",
    "utils.humanizer",
    "utils.humaner",
    "utils.lector_correo",
    "utils.url_utils",
]

OCULTOS = [
    "mwx_branding",
    "mwx_branding.config",
    "mwx_branding.plan",
    "mwx_branding.app",
    "mwx_branding.main",
    "mwx_app",
    "mwx_app.config",
    "mwx_app.api_client",
    "mwx_app.store",
    "mwx_app.theme",
    "cuentas",
    "cuentas.branding",
    "cuentas.generador_identidades",
    "plataformas",
    "plataformas.chrome_driver",
    "plataformas.twitter",
    "plataformas.twitter.branding",
    "plataformas.twitter.selenium_bot",
    "core",
    "core.config",
    "core.database",
    "core.models",
    "core.registro",
    "core.verificacion",
    "core.perfiles",
    "core.roles",
    "core.registros",
    "core.secciones",
    "core.tiers",
    "core.pausas",
    "activaciones",
    "activaciones.local",
    "utils",
    "utils.proxies",
    "utils.forward_proxy",
    "utils.anti_detection",
    "undetected_chromedriver",
    "websockets",
    "pydantic_core",
    "sqlalchemy.dialects.sqlite",
    "pyotp",
    "openai",
    "PIL",
    "PIL.Image",
    "PIL.ImageTk",
]

OCULTOS += collect_submodules("selenium.webdriver.chrome")
OCULTOS += collect_submodules("selenium.webdriver.common")
OCULTOS += collect_submodules("undetected_chromedriver")

a = Analysis(
    [os.path.join(RAIZ, "mwx_branding", "main.py")],
    pathex=[RAIZ],
    binaries=[],
    datas=[
        (ICONO, "assets"),
        (LOGO, "assets"),
    ],
    hiddenimports=OCULTOS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUIR,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MWX BRANDING",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICONO,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MWX BRANDING",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="MWX BRANDING.app",
        icon=ICONO,
        bundle_identifier="com.mwxapp.branding",
        info_plist={
            "CFBundleName": "MWX BRANDING",
            "CFBundleDisplayName": "MWX BRANDING",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": MIN_MACOS,
        },
    )
