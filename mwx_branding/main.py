# -*- coding: utf-8 -*-
"""Punto de entrada del ejecutable MWX BRANDING.

PRIMERO fija ``DATA_DIR``, ``DATABASE_URL``, ``HEADLESS=false`` y las claves
locales que ``core.config`` necesita; recien despues importa la interfaz (que
carga ``core`` de forma perezosa). Asi la base SQLite y la sesion son PROPIAS
de MWX BRANDING y nunca se mezclan con MWX APP.

Modos de consola (el .exe es windowed, por eso el selftest SIEMPRE escribe un
JSON en disco):

    MWX BRANDING.exe --selftest --selftest-out selftest.json
    MWX BRANDING.exe --version
"""
from __future__ import annotations

import argparse
import importlib
import json
import multiprocessing
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

APP_NOMBRE = "MWX BRANDING"
_ARCHIVO_DB = "gestor_redes.db"

MODULOS_SELFTEST = (
    "mwx_branding",
    "mwx_branding.config",
    "mwx_branding.plan",
    "mwx_branding.app",
    "mwx_app.config",
    "mwx_app.api_client",
    "mwx_app.store",
    "mwx_app.theme",
    "core.config",
    "core.database",
    "core.models",
    "core.registro",
    "core.verificacion",
    "cuentas.branding",
    "cuentas.generador_identidades",
    "plataformas.chrome_driver",
    "plataformas.twitter.branding",
    "plataformas.twitter.selenium_bot",
    "activaciones.local",
    "utils.proxies",
    "utils.forward_proxy",
    "utils.anti_detection",
    "PIL.Image",
    "PIL.ImageTk",
)

_CLAVES_SECRETAS = frozenset(
    {
        "password",
        "passwd",
        "contrasena",
        "contraseña",
        "token",
        "cookies",
        "cookie",
        "cookies_json",
        "auth_token",
        "totp",
        "totp_secret",
        "secret",
        "secret_key",
        "api_key",
        "openai_api_key",
        "email_password",
        "authorization",
    }
)
_SUFIJOS_SECRETOS = ("_password", "_token", "_secret", "_cookie", "_cookies")
_RE_URL_CREDENCIALES = re.compile(r"(?i)\b(https?://)[^/\s:@]+(?::[^/\s@]*)?@")


# ---------------------------------------------------------------------------
# Bootstrap de entorno (ANTES de importar core)
# ---------------------------------------------------------------------------
def _dir_datos(override: str = "") -> Path:
    """Resuelve ``DATA_DIR`` propio (override > env > macOS/Windows/Linux).

    En macOS siempre ``~/.mwx_branding`` (nunca LOCALAPPDATA/APPDATA).
    """
    if override:
        return Path(override).expanduser().resolve()
    valor = (os.environ.get("MWX_BRANDING_DATA_DIR") or "").strip()
    if valor:
        return Path(valor).expanduser()
    if sys.platform == "darwin":
        return Path.home() / ".mwx_branding"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "MWX Branding"
        return Path.home() / "AppData" / "Local" / "MWX Branding"
    return Path.home() / ".mwx_branding"


def _preparar_entorno(data_dir: str = "") -> dict:
    """Fija rutas y valores seguros ANTES de importar ``core``.

    Devuelve un dict informativo (sin secretos) con la carpeta y la BD usadas.
    Nunca lanza: si una carpeta no se puede crear, se informa en ``error``.
    """
    info = {"data_dir": "", "database_url": "", "db_path": "", "error": ""}
    try:
        base = _dir_datos(data_dir)
        (base / "data").mkdir(parents=True, exist_ok=True)
        (base / "logs").mkdir(parents=True, exist_ok=True)
        base = base.resolve()
        db_path = base / "data" / _ARCHIVO_DB

        os.environ["MWX_BRANDING_DATA_DIR"] = str(base)
        os.environ["MWX_DATA_DIR"] = str(base)
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        os.environ["HEADLESS"] = "false"
        os.environ.setdefault("SECRET_KEY", "mwx-branding-local")
        os.environ.setdefault("OPENAI_API_KEY", "mwx-branding-session")

        info["data_dir"] = str(base)
        info["database_url"] = os.environ["DATABASE_URL"]
        info["db_path"] = str(db_path)
    except Exception as error:
        info["error"] = _describir_error(error)
    return info


def _version() -> str:
    try:
        from mwx_branding import __version__

        return str(__version__ or "1.0.11")
    except Exception:
        return "1.0.11"


# ---------------------------------------------------------------------------
# Utilidades del selftest
# ---------------------------------------------------------------------------
def _imprimir_seguro(texto: str) -> None:
    try:
        if sys.stdout is not None:
            print(texto, flush=True)
    except Exception:
        pass


def _describir_error(error: BaseException) -> str:
    try:
        texto = str(error)
    except Exception:
        texto = ""
    nombre = type(error).__name__
    return f"{nombre}: {texto[:300]}" if texto else nombre


def _redactar(texto: str, secretos=()) -> str:
    limpio = _RE_URL_CREDENCIALES.sub(r"\1***@", str(texto or ""))
    for secreto in secretos or ():
        valor = str(secreto or "")
        if len(valor) >= 3:
            limpio = limpio.replace(valor, "***")
    return limpio


def _es_clave_secreta(clave) -> bool:
    nombre = str(clave or "").strip().lower()
    if nombre in _CLAVES_SECRETAS:
        return True
    return nombre.endswith(_SUFIJOS_SECRETOS)


def _sanear_json(valor, secretos=()):
    if isinstance(valor, dict):
        limpio = {}
        for clave, item in valor.items():
            if _es_clave_secreta(clave):
                continue
            limpio[str(clave)] = _sanear_json(item, secretos)
        return limpio
    if isinstance(valor, (list, tuple)):
        return [_sanear_json(item, secretos) for item in valor]
    if isinstance(valor, str):
        return _redactar(valor, secretos)
    return valor


def _crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NOMBRE,
        description="Aplicacion de escritorio MWX BRANDING.",
        exit_on_error=False,
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Verifica imports, BD SQLite y el generador de branding sin abrir la interfaz.",
    )
    parser.add_argument(
        "--selftest-out",
        default="selftest_mwx_branding.json",
        metavar="RUTA",
        help="Archivo JSON donde se escribe el resultado del selftest.",
    )
    parser.add_argument(
        "--data-dir",
        default="",
        metavar="RUTA",
        help="Carpeta de datos aislada (BD, logs) para esta ejecucion.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Muestra la version y termina.",
    )
    return parser


def _parsear_argumentos(argv=None):
    parser = _crear_parser()
    try:
        argumentos, _ = parser.parse_known_args(argv)
        return argumentos
    except SystemExit:
        raise
    except Exception:
        return None


def _ruta_salida(valor: str) -> Path:
    texto = str(valor or "selftest_mwx_branding.json").strip()
    ruta = Path(texto or "selftest_mwx_branding.json").expanduser()
    if not ruta.is_absolute():
        ruta = Path.cwd() / ruta
    return ruta.resolve()


def _escribir_json(ruta: Path, datos) -> bool:
    try:
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + ".tmp")
        temporal.write_text(
            json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporal, ruta)
        return True
    except Exception:
        try:
            Path(ruta).write_text(
                json.dumps(datos, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return True
        except Exception:
            return False


def _configurar_logs() -> None:
    """Loguru a archivo (el .exe windowed puede no tener stderr)."""
    try:
        from loguru import logger

        logger.remove()
        destino = Path(os.environ.get("MWX_BRANDING_DATA_DIR", "") or ".")
        destino = destino / "logs" / "mwx_branding.log"
        destino.parent.mkdir(parents=True, exist_ok=True)
        logger.add(
            str(destino),
            level="INFO",
            encoding="utf-8",
            enqueue=False,
            backtrace=False,
            diagnose=False,
        )
    except Exception:
        pass


def _registrar_linea_selftest(resultado: dict, ruta_out: Path) -> None:
    importadas = resultado.get("imports") or {}
    ok_imports = sum(
        1
        for valor in importadas.values()
        if isinstance(valor, dict) and valor.get("ok")
    )
    linea = (
        f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
        f"ok={bool(resultado.get('ok'))} "
        f"imports={ok_imports}/{len(importadas)} "
        f"plan={bool((resultado.get('plan') or {}).get('ok'))} "
        f"limites={bool(resultado.get('limites_ok'))} "
        f"out={ruta_out}\n"
    )
    destinos = []
    data_dir = str(os.environ.get("MWX_BRANDING_DATA_DIR", "") or "")
    if data_dir:
        destinos.append(Path(data_dir) / "logs" / "selftest.log")
    destinos.append(Path.cwd() / "logs" / "selftest.log")
    for destino in destinos:
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            with open(destino, "a", encoding="utf-8") as archivo:
                archivo.write(linea)
            return
        except Exception:
            continue


def _validar_plan_branding(plan: dict) -> dict:
    """Comprueba los limites reales de X y la unicidad del lote."""
    try:
        from cuentas.branding import HANDLE_RE

        patron = HANDLE_RE
    except Exception:
        patron = re.compile(r"^[A-Za-z0-9_]{4,15}$")

    nombres = set()
    handles = set()
    detalles = []
    todo_ok = True
    for usuario, entrada in (plan or {}).items():
        if not isinstance(entrada, dict):
            todo_ok = False
            detalles.append(f"{usuario}: entrada invalida")
            continue
        nombre = str(entrada.get("nombre") or "")
        handle = str(entrada.get("handle") or "").lstrip("@")
        bio = str(entrada.get("bio") or "")
        ubicacion = str(entrada.get("ubicacion") or "")
        tipo = str(entrada.get("tipo") or "")
        errores = []
        if not nombre or len(nombre) > 50:
            errores.append("nombre vacio o >50")
        if not patron.match(handle):
            errores.append("handle invalido")
        if not bio or len(bio) > 160:
            errores.append("bio vacia o >160")
        if not ubicacion:
            errores.append("ubicacion vacia")
        if tipo not in ("justicia", "libertad", "movimiento", "institucional"):
            errores.append("tipo invalido")
        if nombre.lower() in nombres:
            errores.append("nombre repetido")
        if handle.lower() in handles:
            errores.append("handle repetido")
        nombres.add(nombre.lower())
        handles.add(handle.lower())
        if errores:
            todo_ok = False
            detalles.append(f"{usuario}: {', '.join(errores)}")
    return {"ok": bool(todo_ok and plan), "detalle": " | ".join(detalles)[:300]}


def _preparar_db_selftest() -> dict:
    """Crea una SQLite TEMPORAL y las tablas del proyecto."""
    info = {"ok": False, "path": "", "error": ""}
    try:
        carpeta = Path(tempfile.mkdtemp(prefix="mwx_branding_selftest_"))
        db_path = carpeta / _ARCHIVO_DB
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        import core.database as database

        database.init_db()
        info["path"] = str(db_path)
        info["ok"] = db_path.is_file()
        if not info["ok"]:
            info["error"] = "la base de datos temporal no se creo"
    except Exception as error:
        info["error"] = _describir_error(error)
    return info


def _ejecutar_selftest(argumentos) -> int:
    ruta_out = _ruta_salida(argumentos.selftest_out)
    _configurar_logs()
    resultado = {
        "ok": True,
        "app": APP_NOMBRE,
        "version": _version(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": sys.version.split()[0],
        "data_dir": os.environ.get("MWX_BRANDING_DATA_DIR", ""),
        "database_url": os.environ.get("DATABASE_URL", ""),
        "selftest_out": str(ruta_out),
        "imports": {},
        "imports_ok": True,
        "db": {"ok": False, "path": "", "error": ""},
        "plan": {
            "ok": False,
            "cuentas": 0,
            "origen": "",
            "error": "",
        },
        "limites_ok": False,
        "limites_detalle": "",
        "error": "",
    }
    try:
        # La BD TEMPORAL debe existir ANTES de importar `core` (el engine se
        # crea a partir de settings/DATABASE_URL al importar `core.database`).
        resultado["db"] = _preparar_db_selftest()
        resultado["database_url"] = os.environ.get("DATABASE_URL", "")
        if not resultado["db"].get("ok"):
            resultado["ok"] = False

        for nombre in MODULOS_SELFTEST:
            try:
                importlib.import_module(nombre)
                resultado["imports"][nombre] = {"ok": True}
            except Exception as error:
                resultado["imports"][nombre] = {
                    "ok": False,
                    "error": _describir_error(error),
                }
                resultado["imports_ok"] = False
                resultado["ok"] = False

        try:
            from cuentas.branding import (
                TIPOS_BRANDING,
                generar_branding_por_cuenta,
                tipo_branding_desde_cuenta,
            )

            cuentas_fake = [
                {
                    "usuario": "branding_justicia",
                    "seccion": "JUS",
                    "tipo_cuenta": "politica",
                    "personalidad": "formal",
                    "nombre_mostrado": "",
                    "perfil_personalidad": "formal",
                    "handle_actual": "",
                },
                {
                    "usuario": "branding_libertad",
                    "seccion": "LIB",
                    "tipo_cuenta": "activista",
                    "personalidad": "critico",
                    "nombre_mostrado": "",
                    "perfil_personalidad": "ciudadano",
                    "handle_actual": "",
                },
            ]
            generado = generar_branding_por_cuenta(
                cuentas_fake, usar_ia=False
            )
            plan = generado.get("plan") if isinstance(generado, dict) else {}
            plan = plan if isinstance(plan, dict) else {}
            resultado["plan"] = {
                "ok": bool(generado.get("ok")) and len(plan) == len(cuentas_fake),
                "cuentas": len(plan),
                "origen": str(generado.get("origen") or ""),
                "error": str(generado.get("error") or "")[:300],
                "tipos": {
                    usuario: str((entrada or {}).get("tipo") or "")
                    for usuario, entrada in plan.items()
                },
            }
            limites = _validar_plan_branding(plan)
            resultado["limites_ok"] = bool(limites.get("ok"))
            resultado["limites_detalle"] = str(limites.get("detalle") or "")
            if not resultado["plan"]["ok"] or not resultado["limites_ok"]:
                resultado["ok"] = False
            # Verifica el mapeo de secciones del contrato.
            esperado = {"JUS": "justicia", "LIB": "libertad"}
            for cuenta in cuentas_fake:
                tipo = tipo_branding_desde_cuenta(cuenta)
                if tipo != esperado.get(cuenta["seccion"]):
                    resultado["ok"] = False
                    resultado["limites_detalle"] += (
                        f" | seccion {cuenta['seccion']} -> {tipo}"
                    )
                if tipo not in TIPOS_BRANDING:
                    resultado["ok"] = False
        except Exception as error:
            resultado["plan"] = {
                "ok": False,
                "cuentas": 0,
                "origen": "",
                "error": _describir_error(error),
            }
            resultado["ok"] = False
    except Exception as error:
        resultado["ok"] = False
        resultado["error"] = _describir_error(error)

    resultado = _sanear_json(resultado)
    if not _escribir_json(ruta_out, resultado):
        resultado["ok"] = False
        resultado["error"] = "No se pudo escribir el archivo de resultado."
    _registrar_linea_selftest(resultado, ruta_out)
    _limpiar_temp_selftest()
    return 0 if resultado.get("ok") else 1


def _limpiar_temp_selftest() -> None:
    """Borra la carpeta temporal de la BD del selftest (best-effort)."""
    try:
        url = str(os.environ.get("DATABASE_URL") or "")
        if not url.startswith("sqlite:///"):
            return
        ruta = Path(url[len("sqlite:///") :])
        if not ruta.parent.name.startswith("mwx_branding_selftest_"):
            return
        shutil.rmtree(ruta.parent, ignore_errors=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# GUI / errores fatales
# ---------------------------------------------------------------------------
def _ruta_log() -> str:
    try:
        from mwx_branding import config

        return str(config.ruta_datos("logs/mwx_branding.log"))
    except Exception:
        try:
            return str(_dir_datos() / "data" / "logs" / "mwx_branding.log")
        except Exception:
            return os.path.join(
                os.path.expanduser("~"), ".mwx_branding", "data", "logs", "mwx_branding.log"
            )


def _registrar_fatal(error: BaseException) -> None:
    try:
        import traceback

        ruta = _ruta_log()
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "a", encoding="utf-8") as archivo:
            archivo.write(
                f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] FATAL\n"
                f"{''.join(traceback.format_exception(type(error), error, error.__traceback__))}\n"
            )
    except Exception:
        pass


def _mostrar_error_fatal(mensaje: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showerror(APP_NOMBRE, mensaje, parent=raiz)
        raiz.destroy()
        return
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, mensaje, APP_NOMBRE, 0x10)
            return
        except Exception:
            pass
    _imprimir_seguro(f"{APP_NOMBRE}: {mensaje}")


def main(argv=None) -> int:
    argumentos = _parsear_argumentos(argv)
    if argumentos is None:
        return 2
    preparacion = _preparar_entorno(getattr(argumentos, "data_dir", "") or "")
    if preparacion.get("error"):
        _imprimir_seguro(
            f"{APP_NOMBRE}: no se pudo preparar la carpeta de datos: "
            f"{preparacion['error']}"
        )
    if argumentos.version:
        _imprimir_seguro(f"{APP_NOMBRE} {_version()}")
        return 0
    if argumentos.selftest:
        try:
            return _ejecutar_selftest(argumentos)
        except Exception as error:
            fatal = {
                "ok": False,
                "app": APP_NOMBRE,
                "version": _version(),
                "frozen": bool(getattr(sys, "frozen", False)),
                "data_dir": preparacion.get("data_dir", ""),
                "imports": {},
                "imports_ok": False,
                "error": _describir_error(error),
            }
            try:
                _escribir_json(_ruta_salida(argumentos.selftest_out), fatal)
            except Exception:
                pass
            return 1

    _configurar_logs()
    try:
        from mwx_branding.app import ejecutar_app

        ejecutar_app()
        return 0
    except Exception as error:
        _registrar_fatal(error)
        _mostrar_error_fatal(
            "No se pudo abrir MWX BRANDING.\n\n"
            "Cierra la aplicación, revisa que tengas conexión a internet "
            "e inténtalo de nuevo. Si el problema continúa, contacta a tu administrador."
        )
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
