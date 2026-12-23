# -*- coding: utf-8 -*-
"""Configuracion local del ejecutable MWX BRANDING.

Envuelve ``mwx_app.config`` (misma logica ya probada) pero con archivos y
carpeta de datos PROPIOS, para no compartir nada con MWX APP:

- ``DATA_DIR``: ``MWX_BRANDING_DATA_DIR`` si existe; si no,
  ``%LOCALAPPDATA%/MWX Branding`` (Windows) o ``~/.mwx_branding``.
- ``mwx_branding_sesion.json``: token + usuario (NUNCA la contrasena).
- ``mwx_branding_recordar.json``: ultimo usuario recordado.
- ``mwx_branding_machine.json``: UUID estable de este equipo.
- ``config.json`` PROPIO: junto al .exe (Windows), en
  ``~/.mwx_branding/config.json`` (macOS congelado) o en su ``.app``.

El bootstrap de entorno (``mwx_branding.main._preparar_entorno``) fija
``MWX_DATA_DIR`` y ``DATABASE_URL`` ANTES de importar ``core``; este modulo
solamente resuelve rutas y persistencia.
"""
from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

from mwx_app import config as _base

APP_NOMBRE = "MWX Branding"
ARCHIVO_SESION = "mwx_branding_sesion.json"
ARCHIVO_RECORDAR = "mwx_branding_recordar.json"
ARCHIVO_MAQUINA = "mwx_branding_machine.json"
CARPETA_CONFIG_MAC = ".mwx_branding"
SESION_HORAS = int(getattr(_base, "SESION_HORAS", 12) or 12)
URL_API_DEFECTO = "https://mwx-api-production.up.railway.app"

# Parcha las constantes del modulo base: si cualquier codigo de ``mwx_app``
# usa ``config.ruta_datos(config.ARCHIVO_SESION)`` dentro de ESTE proceso,
# escribira los archivos propios de MWX BRANDING (nunca los de MWX APP).
_base.APP_NOMBRE = APP_NOMBRE
_base.ARCHIVO_SESION = ARCHIVO_SESION
_base.ARCHIVO_RECORDAR = ARCHIVO_RECORDAR
_base.ARCHIVO_MAQUINA = ARCHIVO_MAQUINA

__all__ = [
    "APP_NOMBRE",
    "ARCHIVO_SESION",
    "ARCHIVO_RECORDAR",
    "ARCHIVO_MAQUINA",
    "SESION_HORAS",
    "URL_API_DEFECTO",
    "api_url",
    "borrar_sesion",
    "cargar_sesion",
    "cargar_usuario_recordado",
    "dir_datos",
    "guardar_api_url",
    "guardar_sesion",
    "guardar_usuario_recordado",
    "machine_id",
    "normalizar_url_api",
    "ruta_config",
    "ruta_datos",
]


def _dir_datos_propio() -> Path:
    """Carpeta de escritura de MWX BRANDING (nunca la de MWX APP)."""
    for variable in ("MWX_BRANDING_DATA_DIR", "MWX_DATA_DIR"):
        valor = (os.environ.get(variable) or "").strip()
        if valor:
            return Path(valor).expanduser()
    if sys.platform == "darwin":
        return Path.home() / ".mwx_branding"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NOMBRE
        return Path.home() / "AppData" / "Local" / APP_NOMBRE
    return Path.home() / ".mwx_branding"


def dir_datos() -> Path:
    """Carpeta raiz de escritura de la app (``DATA_DIR``)."""
    return _dir_datos_propio()


def ruta_datos(nombre: str) -> Path:
    """Ruta absoluta dentro de ``DATA_DIR/data`` (crea la carpeta padre)."""
    destino = dir_datos() / "data" / str(nombre)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return destino


def normalizar_url_api(valor) -> str:
    """Normaliza la URL base (delegado al helper ya probado de MWX APP)."""
    try:
        return _base.normalizar_url_api(valor)
    except Exception:
        return str(valor or "").strip().rstrip("/")


def ruta_config() -> Path:
    """Ruta del ``config.json`` PROPIO de MWX BRANDING.

    En macOS congelado: ``~/.mwx_branding/config.json`` (nunca el de MWX APP);
    en Windows congelado: junto al .exe; en desarrollo: raiz del repo.
    """
    parcheada = _base._ruta_config_parcheada()
    if parcheada is not None:
        return parcheada
    return _base.ruta_config_para(CARPETA_CONFIG_MAC)


def api_url() -> str:
    """URL base de la API (env > config.json propio > settings); nunca lanza."""
    try:
        return _base._api_url_en(ruta_config())
    except Exception:
        return ""


def guardar_api_url(valor) -> str:
    """Guarda la URL en el ``config.json`` propio. ``""`` si falla."""
    try:
        return _base._guardar_api_url_en(valor, ruta_config())
    except Exception:
        return ""


def _uuid_valido(valor: str) -> bool:
    try:
        uuid.UUID(str(valor))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def machine_id() -> str:
    """UUID estable de esta maquina (crea el archivo la primera vez)."""
    ruta = ruta_datos(ARCHIVO_MAQUINA)
    valor = str(_base._leer_json(ruta).get("machine_id") or "").strip()
    if _uuid_valido(valor):
        return valor
    nuevo = str(uuid.uuid4())
    _base._escribir_json(ruta, {"machine_id": nuevo})
    return nuevo


def cargar_sesion() -> dict:
    """Sesion persistida y vigente (< 12 h) o ``{}`` si no sirve."""
    datos = _base._leer_json(ruta_datos(ARCHIVO_SESION))
    token = str(datos.get("token") or "").strip()
    usuario = str(datos.get("usuario") or "").strip()
    if not token or not usuario:
        return {}
    try:
        guardado = float(datos.get("guardado") or 0)
    except (TypeError, ValueError):
        guardado = 0.0
    if guardado <= 0 or (time.time() - guardado) > (SESION_HORAS * 3600):
        return {}
    return {
        "token": token,
        "usuario": usuario,
        "nombre": str(datos.get("nombre") or usuario),
        "guardado": guardado,
    }


def guardar_sesion(token: str, usuario: str, nombre: str = "") -> bool:
    """Guarda token + usuario (sin contrasena) para reconectar dentro de 12 h."""
    token = str(token or "").strip()
    usuario = str(usuario or "").strip()
    if not token or not usuario:
        return False
    return _base._escribir_json(
        ruta_datos(ARCHIVO_SESION),
        {
            "token": token,
            "usuario": usuario,
            "nombre": str(nombre or usuario),
            "guardado": time.time(),
        },
    )


def borrar_sesion() -> None:
    """Elimina la sesion persistida (nunca lanza)."""
    try:
        ruta_datos(ARCHIVO_SESION).unlink(missing_ok=True)
    except OSError:
        pass


def cargar_usuario_recordado() -> str:
    """Usuario del ultimo login exitoso (solo el nombre, sin secretos)."""
    datos = _base._leer_json(ruta_datos(ARCHIVO_RECORDAR))
    return str(datos.get("usuario") or "").strip()


def guardar_usuario_recordado(usuario: str) -> None:
    """Recuerda (o borra, con texto vacio) el usuario de la pantalla de login."""
    usuario = str(usuario or "").strip()
    if not usuario:
        try:
            ruta_datos(ARCHIVO_RECORDAR).unlink(missing_ok=True)
        except OSError:
            pass
        return
    _base._escribir_json(ruta_datos(ARCHIVO_RECORDAR), {"usuario": usuario})
