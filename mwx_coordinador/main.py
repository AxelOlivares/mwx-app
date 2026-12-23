# -*- coding: utf-8 -*-
"""Punto de entrada del ejecutable MWX COORDINADOR.

PRIMERO fija ``DATA_DIR`` propio y valores seguros que ``mwx_app.config``
necesita; recien despues importa la interfaz. El coordinador no usa base de
datos local ni Chrome: todo pasa por la API (`/v1/admin/*`).

Modos de consola (el .exe es windowed, por eso el selftest SIEMPRE escribe un
JSON en disco):

    MWX COORDINADOR.exe --selftest --selftest-out selftest.json
    MWX COORDINADOR.exe --version
"""
from __future__ import annotations

import argparse
import importlib
import json
import multiprocessing
import os
import re
import sys
import time
from pathlib import Path

APP_NOMBRE = "MWX COORDINADOR"

MODULOS_SELFTEST = (
    "mwx_coordinador",
    "mwx_coordinador.config",
    "mwx_coordinador.api_client",
    "mwx_coordinador.app",
    "mwx_app.config",
    "mwx_app.api_client",
    "mwx_app.theme",
    "requests",
)

_METODOS_CLIENTE = (
    "login",
    "verificar",
    "listar_usuarios",
    "crear_usuario",
    "cambiar_estado",
    "resetear_password",
    "revocar_sesiones",
    "revocar_todas",
    "cambiar_coordinador",
    "eliminar_usuario",
    "listar_cuentas",
    "listar_asignaciones",
    "guardar_asignaciones",
    "asignar_seccion",
    "obtener_config",
    "guardar_config",
    "listar_imagenes",
    "subir_imagen",
    "descargar_imagen",
    "eliminar_imagen",
    "listar_eventos",
    "tipos_evento",
    "listar_releases",
    "descargar_release",
    "publicar_release",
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
        "authorization",
    }
)
_SUFIJOS_SECRETOS = ("_password", "_token", "_secret", "_cookie", "_cookies")
_RE_URL_CREDENCIALES = re.compile(r"(?i)\b(https?://)[^/\s:@]+(?::[^/\s@]*)?@")


# ---------------------------------------------------------------------------
# Bootstrap de entorno (ANTES de importar la app)
# ---------------------------------------------------------------------------
def _dir_datos(override: str = "") -> Path:
    """Resuelve ``DATA_DIR`` propio (override > env > macOS/Windows/Linux).

    En macOS siempre ``~/.mwx_coordinador`` (nunca LOCALAPPDATA/APPDATA).
    """
    if override:
        return Path(override).expanduser().resolve()
    valor = (os.environ.get("MWX_COORDINADOR_DATA_DIR") or "").strip()
    if valor:
        return Path(valor).expanduser()
    if sys.platform == "darwin":
        return Path.home() / ".mwx_coordinador"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "MWX Coordinador"
        return Path.home() / "AppData" / "Local" / "MWX Coordinador"
    return Path.home() / ".mwx_coordinador"


def _preparar_entorno(data_dir: str = "") -> dict:
    """Fija rutas y valores seguros ANTES de importar la interfaz."""
    info = {"data_dir": "", "error": ""}
    try:
        base = _dir_datos(data_dir)
        (base / "data").mkdir(parents=True, exist_ok=True)
        (base / "logs").mkdir(parents=True, exist_ok=True)
        base = base.resolve()

        os.environ["MWX_COORDINADOR_DATA_DIR"] = str(base)
        os.environ["MWX_DATA_DIR"] = str(base)
        os.environ["HEADLESS"] = "false"
        os.environ.setdefault("SECRET_KEY", "mwx-coordinador-local")
        os.environ.setdefault("OPENAI_API_KEY", "mwx-coordinador-session")

        info["data_dir"] = str(base)
    except Exception as error:
        info["error"] = _describir_error(error)
    return info


def _version() -> str:
    try:
        from mwx_coordinador import __version__

        return str(__version__ or "1.0.2")
    except Exception:
        return "1.0.2"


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
        description="Aplicacion de escritorio MWX COORDINADOR.",
        exit_on_error=False,
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Verifica imports, configuracion y cliente sin abrir la interfaz.",
    )
    parser.add_argument(
        "--selftest-out",
        default="selftest_mwx_coordinador.json",
        metavar="RUTA",
        help="Archivo JSON donde se escribe el resultado del selftest.",
    )
    parser.add_argument(
        "--data-dir",
        default="",
        metavar="RUTA",
        help="Carpeta de datos aislada para esta ejecucion.",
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
    texto = str(valor or "selftest_mwx_coordinador.json").strip()
    ruta = Path(texto or "selftest_mwx_coordinador.json").expanduser()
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
    try:
        from loguru import logger

        logger.remove()
        destino = Path(os.environ.get("MWX_COORDINADOR_DATA_DIR", "") or ".")
        destino = destino / "logs" / "mwx_coordinador.log"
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
        f"config={bool((resultado.get('config') or {}).get('ok'))} "
        f"cliente={bool((resultado.get('cliente') or {}).get('ok'))} "
        f"out={ruta_out}\n"
    )
    destinos = []
    data_dir = str(os.environ.get("MWX_COORDINADOR_DATA_DIR", "") or "")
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


def _ejecutar_selftest(argumentos) -> int:
    ruta_out = _ruta_salida(argumentos.selftest_out)
    _configurar_logs()
    resultado = {
        "ok": True,
        "app": APP_NOMBRE,
        "version": _version(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": sys.version.split()[0],
        "data_dir": os.environ.get("MWX_COORDINADOR_DATA_DIR", ""),
        "selftest_out": str(ruta_out),
        "imports": {},
        "imports_ok": True,
        "config": {"ok": False, "api_url": "", "error": ""},
        "cliente": {"ok": False, "metodos": 0, "error": ""},
        "error": "",
    }
    try:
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
            from mwx_coordinador import config as coord_config
            from mwx_app import config as base_config

            base = coord_config.dir_datos()
            prueba = coord_config.ruta_datos("_selftest_coordinador.json")
            escrito = base_config._escribir_json(prueba, {"ok": True})
            leido = base_config._leer_json(prueba)
            try:
                prueba.unlink(missing_ok=True)
            except OSError:
                pass
            url_api = coord_config.api_url()
            resultado["config"] = {
                "ok": bool(escrito and leido.get("ok") and base.exists()),
                "api_url": url_api,
                "dir": str(base),
                "error": "" if escrito else "no se pudo escribir en DATA_DIR",
            }
            if not resultado["config"]["ok"]:
                resultado["ok"] = False
        except Exception as error:
            resultado["config"] = {
                "ok": False,
                "api_url": "",
                "error": _describir_error(error),
            }
            resultado["ok"] = False

        try:
            from mwx_coordinador.api_client import CoordinadorClient

            cliente = CoordinadorClient("https://ejemplo.invalid")
            faltantes = [
                metodo
                for metodo in _METODOS_CLIENTE
                if not callable(getattr(cliente, metodo, None))
            ]
            cabeceras = cliente._headers("token-de-prueba")
            tiene_bearer = cabeceras.get("Authorization") == "Bearer token-de-prueba"
            resultado["cliente"] = {
                "ok": bool(not faltantes and tiene_bearer),
                "metodos": len(_METODOS_CLIENTE) - len(faltantes),
                "error": (
                    "faltan metodos: " + ", ".join(faltantes)
                    if faltantes
                    else ("" if tiene_bearer else "header Authorization invalido")
                ),
            }
            if not resultado["cliente"]["ok"]:
                resultado["ok"] = False
        except Exception as error:
            resultado["cliente"] = {
                "ok": False,
                "metodos": 0,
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
    return 0 if resultado.get("ok") else 1


# ---------------------------------------------------------------------------
# GUI / errores fatales
# ---------------------------------------------------------------------------
def _ruta_log() -> str:
    try:
        from mwx_coordinador import config

        return str(config.ruta_datos("logs/mwx_coordinador.log"))
    except Exception:
        try:
            return str(_dir_datos() / "data" / "logs" / "mwx_coordinador.log")
        except Exception:
            return os.path.join(
                os.path.expanduser("~"),
                ".mwx_coordinador",
                "data",
                "logs",
                "mwx_coordinador.log",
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
        from mwx_coordinador.app import ejecutar_app

        ejecutar_app()
        return 0
    except Exception as error:
        _registrar_fatal(error)
        _mostrar_error_fatal(
            "No se pudo abrir MWX COORDINADOR.\n\n"
            "Cierra la aplicación, revisa que tengas conexión a internet "
            "e inténtalo de nuevo. Si el problema continúa, contacta a tu administrador."
        )
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
