# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller (onedir) del ejecutable MWX COORDINADOR.

Uso:
    pyinstaller --noconfirm --clean mwx_coordinador.spec

Genera ``dist/MWX COORDINADOR/MWX COORDINADOR.exe``. El ZIP/carpeta NO incluye
cuentas, cookies, BD, .env ni secretos: solo código, icono y logo. La URL del
servidor se entrega como ``config.json`` junto al .exe.
"""
import os

from PyInstaller.utils.hooks import collect_submodules

RAIZ = os.path.abspath(globals().get("SPECPATH") or os.getcwd())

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
