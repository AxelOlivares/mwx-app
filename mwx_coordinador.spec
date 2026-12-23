# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller (onedir) del ejecutable MWX COORDINADOR.

Uso:
    pyinstaller --noconfirm --clean mwx_coordinador.spec

En Windows genera ``dist/MWX COORDINADOR/MWX COORDINADOR.exe``; en macOS
envuelve el resultado en ``dist/MWX COORDINADOR.app`` (icono ``.icns``, sin
firma). El ZIP/carpeta NO incluye cuentas, cookies, BD, .env ni secretos: solo
código, icono y logo. La URL del servidor se entrega como ``config.json`` junto
al ejecutable/.app.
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


VERSION = _leer_version("mwx_coordinador")
MIN_MACOS = "14.0"

if sys.platform == "darwin":
    ICONO = os.path.join(RAIZ, "assets", "mwx_coordinador.icns")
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
    "api",
    "psycopg2",
    "sqlalchemy",
    "openpyxl",
    "feedparser",
    "curl_cffi",
    "googleapiclient",
    "google.auth",
    "openai",
    "selenium",
    "undetected_chromedriver",
    "websockets",
    "pyotp",
    "core",
    "cuentas",
    "plataformas",
    "activaciones",
    "ia",
    "integraciones",
    "mwx_app.main",
    "mwx_app.ui",
    "mwx_app.runner",
    "mwx_app.store",
    "mwx_app.updater",
    "mwx_branding",
    "utils",
]

OCULTOS = [
    "mwx_coordinador",
    "mwx_coordinador.config",
    "mwx_coordinador.api_client",
    "mwx_coordinador.app",
    "mwx_coordinador.main",
    "mwx_app",
    "mwx_app.config",
    "mwx_app.api_client",
    "mwx_app.theme",
    "requests",
    "urllib3",
    "certifi",
    "charset_normalizer",
    "idna",
    "loguru",
    "PIL",
    "PIL.Image",
    "PIL.ImageTk",
]

OCULTOS += collect_submodules("tkinter")

a = Analysis(
    [os.path.join(RAIZ, "mwx_coordinador", "main.py")],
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
    name="MWX COORDINADOR",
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
    name="MWX COORDINADOR",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="MWX COORDINADOR.app",
        icon=ICONO,
        bundle_identifier="com.mwxapp.coordinador",
        info_plist={
            "CFBundleName": "MWX COORDINADOR",
            "CFBundleDisplayName": "MWX COORDINADOR",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": MIN_MACOS,
        },
    )
