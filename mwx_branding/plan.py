# -*- coding: utf-8 -*-
"""Persistencia best-effort del plan de branding (SIN credenciales).

Guarda en ``DATA_DIR/data/branding/``:

- ``plan.json``: nombre/handle/bio/ubicacion/registro por cuenta + rutas de
  fotos + la seleccion de cuentas (``seleccionados``).
- ``reporte_<ts>.json``: resumen de cada ejecucion (sin passwords/cookies).

Todas las funciones son tolerantes a fallos: si el disco falla devuelven
``{}``/``False``/``""`` y NUNCA lanzan. Antes de escribir se aplica
``sanear()``, que elimina claves sensibles y ofusca credenciales en URLs.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

from mwx_branding import config

ARCHIVO_PLAN = "plan.json"
EXTENSIONES_IMAGEN = (".png", ".jpg", ".jpeg", ".webp")
REGISTROS_VALIDOS = ("politica", "activista", "ciudadana")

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
        "bearer",
    }
)
_SUFIJOS_SECRETOS = (
    "_password",
    "_passwd",
    "_token",
    "_secret",
    "_cookie",
    "_cookies",
)
_RE_URL_CREDENCIALES = re.compile(r"(?i)\b(https?://)[^/\s:@]+(?::[^/\s@]*)?@")


def _es_clave_secreta(clave) -> bool:
    nombre = str(clave or "").strip().lower()
    if nombre in _CLAVES_SECRETAS:
        return True
    return nombre.endswith(_SUFIJOS_SECRETOS)


def sanear(valor, secretos=()):
    """Red de seguridad: nunca deja credenciales en un archivo/JSON."""
    if isinstance(valor, dict):
        limpio = {}
        for clave, item in valor.items():
            if _es_clave_secreta(clave):
                continue
            limpio[str(clave)] = sanear(item, secretos)
        return limpio
    if isinstance(valor, (list, tuple)):
        return [sanear(item, secretos) for item in valor]
    if isinstance(valor, str):
        texto = _RE_URL_CREDENCIALES.sub(r"\1***@", valor)
        for secreto in secretos or ():
            clave = str(secreto or "")
            if len(clave) >= 3:
                texto = texto.replace(clave, "***")
        return texto
    return valor


def dir_branding() -> Path:
    """Carpeta ``DATA_DIR/data/branding`` (creada si no existe)."""
    destino = config.dir_datos() / "data" / "branding"
    try:
        destino.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return destino


def ruta_plan() -> Path:
    return dir_branding() / ARCHIVO_PLAN


def _escribir_json(ruta: Path, datos) -> bool:
    """Escritura atomica; nunca lanza."""
    ruta = Path(ruta)
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        texto = json.dumps(datos, ensure_ascii=False, indent=2)
        temporal = ruta.with_name(ruta.name + ".tmp")
        temporal.write_text(texto, encoding="utf-8")
        os.replace(temporal, ruta)
        return True
    except Exception:
        try:
            ruta.write_text(
                json.dumps(datos, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return True
        except Exception:
            return False


def _texto(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _registro_valido(valor) -> str:
    """Registro de identidad canonico ("politica"/"activista"/"ciudadana")."""
    desc = unicodedata.normalize("NFKD", _texto(valor).lower())
    texto = "".join(c for c in desc if not unicodedata.combining(c))
    return texto if texto in REGISTROS_VALIDOS else ""


def _lista_usuarios(valor) -> list:
    """Lista de usuarios sin @, sin vacios y sin duplicados (orden estable)."""
    if not isinstance(valor, (list, tuple)):
        return []
    salida = []
    vistos = set()
    for item in valor:
        clave = _texto(item).lstrip("@")
        if not clave or clave.lower() in vistos:
            continue
        vistos.add(clave.lower())
        salida.append(clave)
    return salida


def _mapa_textos(valor) -> dict:
    """Normaliza ``{usuario: ruta}`` descartando vacios/no-dict."""
    if not isinstance(valor, dict):
        return {}
    salida = {}
    for usuario, ruta in valor.items():
        clave = _texto(usuario)
        destino = _texto(ruta)
        if clave and destino:
            salida[clave] = destino
    return salida


def _entrada(valor) -> dict:
    """Normaliza una entrada del plan (sin credenciales)."""
    if not isinstance(valor, dict):
        return {}
    entrada = {
        "nombre": _texto(valor.get("nombre"))[:50],
        "handle": _texto(valor.get("handle")).lstrip("@")[:15],
        "bio": re.sub(r"\s+", " ", _texto(valor.get("bio")))[:160],
        "ubicacion": _texto(valor.get("ubicacion"))[:30],
        "origen_ia": bool(valor.get("origen_ia")),
    }
    registro = _registro_valido(valor.get("registro"))
    if registro:
        entrada["registro"] = registro
    return entrada


def cargar_plan() -> dict:
    """Devuelve ``{"plan", "fotos", "portadas", "seleccionados"}``."""
    try:
        datos = json.loads(ruta_plan().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(datos, dict):
        return {}
    plan = {}
    crudo_plan = datos.get("plan")
    if isinstance(crudo_plan, dict):
        for usuario, entrada in crudo_plan.items():
            clave = _texto(usuario)
            limpia = _entrada(entrada)
            if clave and any(limpia.values()):
                plan[clave] = limpia
    return {
        "plan": plan,
        "fotos": _mapa_textos(datos.get("fotos")),
        "portadas": _mapa_textos(datos.get("portadas")),
        "seleccionados": _lista_usuarios(datos.get("seleccionados")),
    }


def guardar_plan(plan, fotos=None, portadas=None, seleccionados=None) -> bool:
    """Persiste el plan, las fotos y la seleccion (best-effort, sin secretos)."""
    try:
        plan_limpio = {}
        if isinstance(plan, dict):
            for usuario, entrada in plan.items():
                clave = _texto(usuario)
                limpia = _entrada(entrada)
                if clave and any(limpia.values()):
                    plan_limpio[clave] = limpia
        contenido = {
            "plan": plan_limpio,
            "fotos": _mapa_textos(fotos),
            "portadas": _mapa_textos(portadas),
            "actualizado": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if seleccionados is not None:
            contenido["seleccionados"] = _lista_usuarios(seleccionados)
        return _escribir_json(ruta_plan(), sanear(contenido))
    except Exception:
        return False


def _clave_orden(ruta: Path):
    """Orden natural (foto2 antes que foto10)."""
    partes = re.split(r"(\d+)", Path(ruta).name.lower())
    return [int(parte) if parte.isdigit() else parte for parte in partes]


def listar_imagenes(carpeta) -> list:
    """Imagenes de una carpeta, orden natural. Lista vacia ante cualquier fallo."""
    try:
        base = Path(carpeta)
        if not base.is_dir():
            return []
        archivos = [
            ruta
            for ruta in base.iterdir()
            if ruta.is_file() and ruta.suffix.lower() in EXTENSIONES_IMAGEN
        ]
        return sorted(archivos, key=_clave_orden)
    except Exception:
        return []


def ruta_reporte() -> Path:
    """Ruta (aun sin escribir) del reporte con marca de tiempo."""
    try:
        marca = time.strftime("%Y%m%d_%H%M%S")
        return dir_branding() / f"reporte_{marca}.json"
    except Exception:
        return Path("reporte.json")


def guardar_reporte(datos, ruta=None) -> str:
    """Escribe el reporte saneado y devuelve su ruta (``""`` si falla)."""
    try:
        destino = Path(ruta) if ruta else ruta_reporte()
        contenido = sanear(datos)
        if isinstance(contenido, dict):
            contenido.setdefault(
                "fecha", time.strftime("%Y-%m-%d %H:%M:%S")
            )
        return str(destino) if _escribir_json(destino, contenido) else ""
    except Exception:
        return ""
