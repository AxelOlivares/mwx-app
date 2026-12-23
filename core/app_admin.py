# -*- coding: utf-8 -*-
"""Logica de administracion de usuarios/campanas del ejecutable MWX APP.

Es la misma logica de BD que usa el panel del dashboard
(`web/operaciones/mwx_app.py`), extraida SIN Streamlit para que la API
(`api/admin.py`) la exponga al ejecutable MWX COORDINADOR.

Todas las funciones devuelven dicts/listas planos y nunca lanzan ante errores
de base de datos. NUNCA devuelven ni registran hashes/contrasenas.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from core.app_auth import hash_password, revocar_sesiones
from core.app_imagenes import (
    content_type_de,
    eliminar_imagen as eliminar_imagen_bd,
    guardar_imagen as guardar_imagen_bd,
    leer_imagen as leer_imagen_bd,
    listar_imagenes as listar_imagenes_bd,
)
from core.config import resolver_ruta
from core.database import obtener_sesion
from core.models import AppAsignacion, AppConfig, AppEvento, AppUsuario, Cuenta
from core.secciones import SECCIONES, normalizar_seccion
from core.tiers import tier_de_cuenta

# ============================ CONSTANTES ============================

REGEX_USERNAME = re.compile(r"^[a-z0-9._-]{3,20}$")
MIN_PASSWORD = 8
MAX_HASHTAGS = 6
MAX_IMAGENES = 20
MAX_EVENTOS = 50
EXT_IMAGENES = (".png", ".jpg", ".jpeg", ".webp")

CONFIG_DEFECTO = {
    "hashtags": [],
    "contexto": "",
    "narrativa": "",
    "urls": [],
    "texto_base": "",
    "acciones_por_cuenta": 10,
    "pausa_seg": 2,
    "duracion_min": 60,
    "limite_dia": 49,
    "navegadores": 1,
    "sin_imagenes": True,
    "imagenes": [],
    "permitir_ajustes": False,
    "reparto_modo": "numero",
    "conteo_por_rol": {},
    "imagenes_por_cuenta": -1,
    "probabilidad_imagen": 100,
    # Flota local del dashboard (secciones a activar y opciones avanzadas).
    "secciones": [],
    "usar_proxy": False,
    "proxies_pais": "mexico",
    "capturar_url": True,
    "dar_like": False,
    "permitir_pausadas": False,
    "esperar_captcha_seg": 0,
}

# Claves de flota local: al ACTUALIZAR una fila existente, si el payload no
# las trae (p. ej. un coordinador viejo) se conserva el valor de la BD en vez
# de pisarlo con los defaults. Los defaults solo aplican al crear la fila.
_CLAVES_FLOTA_LOCAL = (
    "secciones",
    "usar_proxy",
    "proxies_pais",
    "capturar_url",
    "dar_like",
    "permitir_pausadas",
    "esperar_captcha_seg",
)

# Roles del reparto de acciones por cuenta (el orden es el de la UI).
ROLES_REPARTO = ("hashtags", "cita", "rt", "comentario", "like")
_ALIAS_REPARTO = {
    "hashtags": "hashtags",
    "hashtag": "hashtags",
    "post": "hashtags",
    "posts": "hashtags",
    "posteo": "hashtags",
    "cita": "cita",
    "citas": "cita",
    "quote": "cita",
    "rt": "rt",
    "rts": "rt",
    "retweet": "rt",
    "retweets": "rt",
    "comentario": "comentario",
    "comentarios": "comentario",
    "reply": "comentario",
    "like": "like",
    "likes": "like",
}


def normalizar_reparto_modo(valor) -> str:
    """"porcentaje" o "numero" (default "numero")."""
    texto = _texto(valor).lower()
    if "porcent" in texto or "%" in texto or "percent" in texto:
        return "porcentaje"
    return "numero"


def normalizar_conteo_por_rol(valor, modo: str = "numero") -> dict:
    """Dict limpio `{rol: entero}` con los roles del reparto.

    Acepta dict o string JSON, alias de roles y valores de texto. Descarta
    roles desconocidos y valores <= 0. En modo numero acota a 0..49; en modo
    porcentaje a 0..100. Nunca lanza."""
    datos = valor
    if isinstance(datos, str):
        try:
            datos = json.loads(datos)
        except Exception:
            datos = {}
    if not isinstance(datos, dict):
        return {}
    maximo = 100 if normalizar_reparto_modo(modo) == "porcentaje" else 49
    salida: dict = {}
    for clave, cantidad in datos.items():
        rol = _ALIAS_REPARTO.get(_texto(clave).lower())
        if not rol:
            continue
        try:
            numero = int(cantidad)
        except (TypeError, ValueError):
            continue
        numero = max(0, min(maximo, numero))
        if numero > 0:
            salida[rol] = numero
    return {rol: salida[rol] for rol in ROLES_REPARTO if rol in salida}


def normalizar_imagenes_por_cuenta(valor, modo: str = "numero") -> int:
    """Cantidad exacta de posts con imagen (-1 = no fijada; 0..49)."""
    if normalizar_reparto_modo(modo) == "porcentaje":
        return -1
    if valor is None or _texto(valor) == "":
        return -1
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        return -1
    if numero < 0:
        return -1
    return min(49, numero)


def normalizar_probabilidad_imagen(valor) -> int:
    """Porcentaje de posts con imagen (0..100, default 100)."""
    if valor is None or _texto(valor) == "":
        return 100
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        return 100
    return max(0, min(100, numero))


# Secciones validas de la flota local (las mismas de `core.secciones`).
SECCIONES_FLOTA_VALIDAS = ("CI", "IP", "LIB", "JUS")


def normalizar_secciones_flota(valor) -> list:
    """Lista de secciones CI/IP/LIB/JUS a activar (orden canonico, sin reps).

    Acepta list/tuple, dict o string (JSON o texto separado). Vacia = []
    (modo historico del ejecutable: solo Tier 1). Nunca lanza."""
    datos = valor
    if isinstance(datos, str):
        texto = datos.strip()
        if texto.startswith(("[", "{")):
            try:
                datos = json.loads(texto)
            except Exception:
                datos = []
        elif texto:
            datos = re.split(r"[\s,;|]+", texto)
        else:
            datos = []
    if isinstance(datos, dict):
        datos = list(datos.keys())
    elif isinstance(datos, set):
        datos = list(datos)
    if not isinstance(datos, (list, tuple)):
        return []
    salida: list = []
    for item in datos:
        clave = normalizar_seccion(item)
        if clave in SECCIONES_FLOTA_VALIDAS and clave not in salida:
            salida.append(clave)
    return [clave for clave in SECCIONES_FLOTA_VALIDAS if clave in salida]


def normalizar_proxies_pais(valor) -> str:
    """Pais de proxies para la campana local (texto corto, default mexico)."""
    texto = _texto(valor).lower()
    if not texto:
        return "mexico"
    return texto[:20]

TIER_OPCIONES = {
    "Todos": "",
    "Tier 1": "tier1",
    "Tier 2": "tier2",
    "Tier 3": "tier3",
    "Sin tier": "sin",
}

TIER_CORTO = {"tier1": "Tier 1", "tier2": "Tier 2", "tier3": "Tier 3"}

_ERROR_BD = ""


# ============================ UTILIDADES ============================


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _entero(valor, defecto: int, minimo: int, maximo: int) -> int:
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        numero = int(defecto)
    return max(int(minimo), min(int(maximo), numero))


def _bool(valor) -> bool:
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return False
    texto = str(valor).strip().lower()
    return texto in ("1", "true", "si", "sí", "yes", "y", "on", "activo")


def _lista_json(valor) -> list:
    if isinstance(valor, (list, tuple)):
        return [str(x) for x in valor if _texto(x)]
    if isinstance(valor, str) and valor.strip():
        try:
            datos = json.loads(valor)
        except Exception:
            return []
        if isinstance(datos, list):
            return [str(x) for x in datos if _texto(x)]
    return []


def _dict_json(valor) -> dict:
    """Dict desde un Text JSON (tolera dict nativo, string o basura)."""
    if isinstance(valor, dict):
        return dict(valor)
    if isinstance(valor, str) and valor.strip():
        try:
            datos = json.loads(valor)
        except Exception:
            return {}
        if isinstance(datos, dict):
            return datos
    return {}


def _fmt_fecha(valor) -> str:
    if not valor:
        return "—"
    try:
        if isinstance(valor, str):
            return valor.replace("T", " ")[:16]
        return valor.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "—"


def _normalizar_username(valor) -> str:
    return _texto(valor).lower()


def validar_username(valor) -> str:
    nombre = _normalizar_username(valor)
    if not nombre:
        return "El usuario es obligatorio."
    if len(nombre) < 3 or len(nombre) > 20:
        return "El usuario debe tener entre 3 y 20 caracteres."
    if not REGEX_USERNAME.match(nombre):
        return (
            "Usuario invalido: usa solo minusculas, numeros, punto, guion y "
            "guion bajo (sin espacios ni acentos)."
        )
    return ""


def normalizar_hashtags(valor) -> list:
    try:
        from core.perfiles import normalizar_hashtags as _norm

        return _norm(valor, maximo=MAX_HASHTAGS)
    except Exception:
        return []


def normalizar_urls(valor) -> list:
    if isinstance(valor, (list, tuple)):
        piezas = [str(x) for x in valor]
    else:
        piezas = re.split(r"[\r\n,]+", _texto(valor))
    resultado: list = []
    vistos = set()
    for pieza in piezas:
        url = _texto(pieza)
        if not url.lower().startswith(("http://", "https://")):
            continue
        if url in vistos:
            continue
        vistos.add(url)
        resultado.append(url)
    return resultado


def _cuenta_tiene_sesion(cuenta) -> bool:
    try:
        if _texto(getattr(cuenta, "auth_token", "")):
            return True
        cookies = getattr(cuenta, "cookies_json", None)
        if isinstance(cookies, str):
            texto = cookies.strip()
            if not texto or texto in ("[]", "{}", "null", "None"):
                return False
            try:
                cookies = json.loads(texto)
            except Exception:
                return bool(texto)
        if isinstance(cookies, dict):
            return bool(cookies)
        if isinstance(cookies, (list, tuple, set)):
            return len(cookies) > 0
        return bool(cookies)
    except Exception:
        return False


def _etiqueta_cuenta(fila: dict) -> str:
    usuario = _texto(fila.get("usuario")) or "?"
    nombre = _texto(fila.get("nombre")) or _texto(fila.get("handle")) or "—"
    seccion = _texto(fila.get("seccion")) or "Sin sección"
    tier = TIER_CORTO.get(fila.get("tier"), "Sin tier")
    return f"@{usuario} · {nombre} · {seccion} · {tier}"


# ============================ USUARIOS ============================


def crear_usuario_app(
    username,
    password,
    nombre: str = "",
    activo: bool = True,
    es_coordinador: bool = False,
) -> dict:
    nombre_usuario = _normalizar_username(username)
    error = validar_username(nombre_usuario)
    if error:
        return {"ok": False, "error": error, "usuario_id": None}
    if password is None or len(str(password)) < MIN_PASSWORD:
        return {
            "ok": False,
            "error": f"La contrasena debe tener al menos {MIN_PASSWORD} caracteres.",
            "usuario_id": None,
        }
    try:
        with obtener_sesion() as db:
            existe = (
                db.query(AppUsuario.id)
                .filter(func.lower(AppUsuario.username) == nombre_usuario)
                .first()
            )
            if existe is not None:
                return {
                    "ok": False,
                    "error": "Ese usuario ya existe (la comparacion ignora mayusculas).",
                    "usuario_id": None,
                }
            usuario = AppUsuario(
                username=nombre_usuario,
                password_hash=hash_password(str(password)),
                nombre=_texto(nombre)[:150],
                activo=bool(activo),
                es_coordinador=bool(es_coordinador),
            )
            db.add(usuario)
            db.flush()
            usuario_id = int(usuario.id)
    except IntegrityError:
        return {
            "ok": False,
            "error": "Ese usuario ya existe (la comparacion ignora mayusculas).",
            "usuario_id": None,
        }
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudo crear el usuario (error de base de datos).",
            "usuario_id": None,
        }

    registrar_evento_app(
        usuario_id,
        "usuario_creado",
        f"@{nombre_usuario}" + (" · coordinador" if es_coordinador else ""),
    )
    return {"ok": True, "error": "", "usuario_id": usuario_id}


def listar_usuarios_app() -> list:
    try:
        with obtener_sesion() as db:
            filas = (
                db.query(AppUsuario, func.count(AppAsignacion.id))
                .outerjoin(
                    AppAsignacion, AppAsignacion.usuario_id == AppUsuario.id
                )
                .group_by(AppUsuario.id)
                .order_by(AppUsuario.username)
                .all()
            )
    except SQLAlchemyError:
        return []

    return [
        {
            "id": int(usuario.id),
            "username": _texto(usuario.username),
            "nombre": _texto(usuario.nombre),
            "activo": bool(usuario.activo),
            "es_coordinador": bool(getattr(usuario, "es_coordinador", False)),
            "cuentas": int(cuentas or 0),
            "ultimo_acceso": usuario.ultimo_acceso,
            "creado": usuario.creado,
        }
        for usuario, cuentas in filas
    ]


def obtener_usuario_app(usuario_id) -> dict:
    """Un usuario App como dict (sin hash) o {} si no existe."""
    try:
        with obtener_sesion() as db:
            usuario = db.get(AppUsuario, int(usuario_id))
            if usuario is None:
                return {}
            cuentas = (
                db.query(func.count(AppAsignacion.id))
                .filter(AppAsignacion.usuario_id == int(usuario.id))
                .scalar()
            )
            return {
                "id": int(usuario.id),
                "username": _texto(usuario.username),
                "nombre": _texto(usuario.nombre),
                "activo": bool(usuario.activo),
                "es_coordinador": bool(getattr(usuario, "es_coordinador", False)),
                "cuentas": int(cuentas or 0),
                "ultimo_acceso": usuario.ultimo_acceso,
                "creado": usuario.creado,
            }
    except (SQLAlchemyError, TypeError, ValueError):
        return {}


def _obtener_usuario(db, usuario_id):
    try:
        return db.get(AppUsuario, int(usuario_id))
    except (TypeError, ValueError):
        return None


def cambiar_estado_usuario(usuario_id, activo: bool) -> dict:
    try:
        with obtener_sesion() as db:
            usuario = _obtener_usuario(db, usuario_id)
            if usuario is None:
                return {"ok": False, "error": "El usuario no existe."}
            usuario.activo = bool(activo)
            if not activo:
                usuario.token_version = int(usuario.token_version or 0) + 1
    except SQLAlchemyError:
        return {"ok": False, "error": "No se pudo cambiar el estado del usuario."}

    registrar_evento_app(
        usuario_id,
        "usuario_activado" if activo else "usuario_desactivado",
        "Estado cambiado desde coordinación",
    )
    return {"ok": True, "error": ""}


def resetear_password_usuario(usuario_id, password) -> dict:
    if password is None or len(str(password)) < MIN_PASSWORD:
        return {
            "ok": False,
            "error": f"La contrasena debe tener al menos {MIN_PASSWORD} caracteres.",
        }
    try:
        with obtener_sesion() as db:
            usuario = _obtener_usuario(db, usuario_id)
            if usuario is None:
                return {"ok": False, "error": "El usuario no existe."}
            usuario.password_hash = hash_password(str(password))
    except SQLAlchemyError:
        return {"ok": False, "error": "No se pudo cambiar la contrasena."}

    registrar_evento_app(
        usuario_id, "password_reset", "Contrasena restablecida por coordinación"
    )
    return {"ok": True, "error": ""}


def revocar_sesiones_usuario(usuario_id) -> dict:
    try:
        with obtener_sesion() as db:
            nueva = revocar_sesiones(db, int(usuario_id))
    except (SQLAlchemyError, TypeError, ValueError):
        return {
            "ok": False,
            "error": "No se pudieron revocar las sesiones.",
            "version": None,
        }
    if nueva is None:
        return {"ok": False, "error": "El usuario no existe.", "version": None}

    registrar_evento_app(usuario_id, "sesiones_revocadas", f"token_version={nueva}")
    return {"ok": True, "error": "", "version": int(nueva)}


def revocar_todas_las_sesiones() -> dict:
    try:
        with obtener_sesion() as db:
            total = (
                db.query(AppUsuario)
                .update(
                    {AppUsuario.token_version: AppUsuario.token_version + 1},
                    synchronize_session=False,
                )
            )
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudieron revocar las sesiones (error de base de datos).",
            "total": 0,
        }

    registrar_evento_app(
        None, "sesiones_todas_revocadas", f"{int(total or 0)} usuarios"
    )
    return {"ok": True, "error": "", "total": int(total or 0)}


def cambiar_coordinador_usuario(usuario_id, es_coordinador: bool) -> dict:
    """Marca/quita el permiso de coordinador (ejecutable MWX COORDINADOR)."""
    try:
        with obtener_sesion() as db:
            usuario = _obtener_usuario(db, usuario_id)
            if usuario is None:
                return {"ok": False, "error": "El usuario no existe."}
            usuario.es_coordinador = bool(es_coordinador)
            username = _texto(usuario.username)
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudo cambiar el permiso de coordinador.",
        }

    registrar_evento_app(
        usuario_id,
        "coordinador_activado" if es_coordinador else "coordinador_desactivado",
        f"@{username}",
    )
    return {"ok": True, "error": ""}


def eliminar_usuario_app(usuario_id) -> dict:
    resultado = {
        "ok": False,
        "error": "",
        "asignaciones": 0,
        "config": 0,
        "eventos": 0,
        "username": "",
    }
    try:
        with obtener_sesion() as db:
            usuario = _obtener_usuario(db, usuario_id)
            if usuario is None:
                resultado["error"] = "El usuario no existe."
                return resultado
            uid = int(usuario.id)
            resultado["username"] = _texto(usuario.username)
            resultado["asignaciones"] = (
                db.query(AppAsignacion)
                .filter(AppAsignacion.usuario_id == uid)
                .delete(synchronize_session=False)
            )
            resultado["config"] = (
                db.query(AppConfig)
                .filter(AppConfig.usuario_id == uid)
                .delete(synchronize_session=False)
            )
            resultado["eventos"] = (
                db.query(AppEvento)
                .filter(AppEvento.usuario_id == uid)
                .delete(synchronize_session=False)
            )
            db.delete(usuario)
    except SQLAlchemyError:
        resultado["error"] = "No se pudo eliminar el usuario (error de base de datos)."
        return resultado

    resultado["ok"] = True
    registrar_evento_app(
        None, "usuario_eliminado", f"@{resultado['username']} y sus dependencias"
    )
    return resultado


# ============================ CUENTAS / ASIGNACIONES ============================


def listar_cuentas_app(
    busqueda: str = "",
    seccion: str = "",
    tier: str = "",
    solo_con_sesion: bool = False,
    mostrar_pausadas: bool = False,
    incluir_ids=(),
) -> list:
    try:
        with obtener_sesion() as db:
            cuentas = (
                db.query(Cuenta)
                .filter(Cuenta.plataforma == "twitter")
                .order_by(Cuenta.usuario)
                .all()
            )
    except SQLAlchemyError:
        return []

    try:
        forzadas = {int(x) for x in (incluir_ids or ()) if x is not None}
    except (TypeError, ValueError):
        forzadas = set()

    texto = _texto(busqueda).lower()
    seccion = normalizar_seccion(seccion) if _texto(seccion) else ""
    tier = _texto(tier).lower()
    filas = []

    for cuenta in cuentas:
        cuenta_id = int(cuenta.id)
        forzada = cuenta_id in forzadas
        sec = normalizar_seccion(getattr(cuenta, "seccion", ""))
        tier_cuenta = tier_de_cuenta(cuenta)
        pausada = bool(getattr(cuenta, "pausada_activacion", False))

        if not forzada:
            if not mostrar_pausadas and pausada:
                continue
            if seccion and sec != seccion:
                continue
            if tier == "sin":
                if tier_cuenta:
                    continue
            elif tier and tier_cuenta != tier:
                continue
            if solo_con_sesion and not _cuenta_tiene_sesion(cuenta):
                continue
            if texto:
                pajar = " ".join(
                    [
                        _texto(getattr(cuenta, "usuario", "")),
                        _texto(getattr(cuenta, "handle_actual", "")),
                        _texto(getattr(cuenta, "nombre_mostrado", "")),
                    ]
                ).lower()
                if texto not in pajar:
                    continue

        fila = {
            "id": cuenta_id,
            "usuario": _texto(getattr(cuenta, "usuario", "")),
            "handle": _texto(getattr(cuenta, "handle_actual", "")),
            "nombre": _texto(getattr(cuenta, "nombre_mostrado", "")),
            "seccion": sec,
            "tier": tier_cuenta,
            "pausada": pausada,
            "activa": bool(getattr(cuenta, "activa", True)),
            "con_sesion": _cuenta_tiene_sesion(cuenta),
        }
        fila["label"] = _etiqueta_cuenta(fila)
        filas.append(fila)

    filas.sort(key=lambda f: f["label"].lower())
    return filas


def listar_asignaciones(usuario_id) -> list:
    try:
        with obtener_sesion() as db:
            filas = (
                db.query(AppAsignacion.cuenta_id)
                .filter(AppAsignacion.usuario_id == int(usuario_id))
                .order_by(AppAsignacion.cuenta_id)
                .all()
            )
    except (SQLAlchemyError, TypeError, ValueError):
        return []
    return [int(fila[0]) for fila in filas]


def guardar_asignaciones(usuario_id, cuenta_ids) -> dict:
    try:
        uid = int(usuario_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Usuario invalido.", "total": 0}

    ids: list = []
    for valor in cuenta_ids or []:
        try:
            numero = int(valor)
        except (TypeError, ValueError):
            continue
        if numero not in ids:
            ids.append(numero)

    try:
        with obtener_sesion() as db:
            usuario = db.get(AppUsuario, uid)
            if usuario is None:
                return {"ok": False, "error": "El usuario no existe.", "total": 0}

            validos = []
            if ids:
                validos = [
                    int(fila[0])
                    for fila in db.query(Cuenta.id).filter(Cuenta.id.in_(ids)).all()
                ]

            db.query(AppAsignacion).filter(
                AppAsignacion.usuario_id == uid
            ).delete(synchronize_session=False)

            for cuenta_id in validos:
                db.add(AppAsignacion(usuario_id=uid, cuenta_id=cuenta_id))
    except IntegrityError:
        return {
            "ok": False,
            "error": "No se pudieron guardar las asignaciones (conflicto de datos).",
            "total": 0,
        }
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudieron guardar las asignaciones (error de base de datos).",
            "total": 0,
        }

    registrar_evento_app(
        uid, "asignacion_guardada", f"{len(validos)} cuenta(s) asignada(s)"
    )
    return {"ok": True, "error": "", "total": len(validos)}


def asignar_todas_seccion(usuario_id, seccion) -> dict:
    codigo = normalizar_seccion(seccion)
    if not codigo:
        return {
            "ok": False,
            "error": "Seccion invalida (usa CI, IP, LIB o JUS).",
            "agregadas": 0,
            "total": 0,
            "seccion": "",
        }
    try:
        uid = int(usuario_id)
    except (TypeError, ValueError):
        return {
            "ok": False,
            "error": "Usuario invalido.",
            "agregadas": 0,
            "total": 0,
            "seccion": codigo,
        }

    try:
        with obtener_sesion() as db:
            usuario = db.get(AppUsuario, uid)
            if usuario is None:
                return {
                    "ok": False,
                    "error": "El usuario no existe.",
                    "agregadas": 0,
                    "total": 0,
                    "seccion": codigo,
                }

            existentes = {
                int(fila[0])
                for fila in db.query(AppAsignacion.cuenta_id)
                .filter(AppAsignacion.usuario_id == uid)
                .all()
            }
            candidatas = [
                int(cuenta.id)
                for cuenta in db.query(Cuenta)
                .filter(
                    Cuenta.plataforma == "twitter",
                    Cuenta.activa.is_(True),
                )
                .order_by(Cuenta.usuario)
                .all()
                if normalizar_seccion(getattr(cuenta, "seccion", "")) == codigo
            ]
            nuevas = [cid for cid in candidatas if cid not in existentes]
            for cuenta_id in nuevas:
                db.add(AppAsignacion(usuario_id=uid, cuenta_id=cuenta_id))
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudieron asignar las cuentas (error de base de datos).",
            "agregadas": 0,
            "total": 0,
            "seccion": codigo,
        }

    total = len(existentes) + len(nuevas)
    registrar_evento_app(
        uid,
        "asignacion_seccion",
        f"Seccion {codigo}: {len(nuevas)} agregada(s)",
    )
    return {
        "ok": True,
        "error": "",
        "agregadas": len(nuevas),
        "total": total,
        "seccion": codigo,
    }


# ============================ CONFIGURACION ============================


def _config_desde_fila(fila) -> dict:
    """Config completa (efectiva) leida de una fila `AppConfig`."""
    config = dict(CONFIG_DEFECTO)
    sin_imagenes_fila = getattr(fila, "sin_imagenes", True)
    reparto_modo = normalizar_reparto_modo(getattr(fila, "reparto_modo", "numero"))
    config.update(
        {
            "hashtags": _lista_json(fila.hashtags),
            "contexto": _texto(fila.contexto),
            "narrativa": _texto(fila.narrativa),
            "urls": _lista_json(fila.urls),
            "texto_base": _texto(fila.texto_base),
            "acciones_por_cuenta": int(fila.acciones_por_cuenta or 10),
            "pausa_seg": int(fila.pausa_seg or 2),
            "duracion_min": int(fila.duracion_min or 60),
            "limite_dia": int(fila.limite_dia or 49),
            "navegadores": _entero(getattr(fila, "navegadores", 1), 1, 1, 3),
            "sin_imagenes": (
                True if sin_imagenes_fila is None else _bool(sin_imagenes_fila)
            ),
            "imagenes": [
                nombre
                for nombre in _lista_json(fila.imagenes)
                if _nombre_imagen_permitido(nombre)
            ],
            "permitir_ajustes": bool(fila.permitir_ajustes),
            "reparto_modo": reparto_modo,
            "conteo_por_rol": normalizar_conteo_por_rol(
                _dict_json(getattr(fila, "conteo_por_rol", "{}")), reparto_modo
            ),
            "imagenes_por_cuenta": normalizar_imagenes_por_cuenta(
                getattr(fila, "imagenes_por_cuenta", -1), reparto_modo
            ),
            "probabilidad_imagen": normalizar_probabilidad_imagen(
                getattr(fila, "probabilidad_imagen", 100)
            ),
            "secciones": normalizar_secciones_flota(
                _lista_json(getattr(fila, "secciones", "[]"))
            ),
            "usar_proxy": (
                False
                if getattr(fila, "usar_proxy", None) is None
                else _bool(getattr(fila, "usar_proxy"))
            ),
            "proxies_pais": normalizar_proxies_pais(
                getattr(fila, "proxies_pais", "mexico")
            ),
            "capturar_url": (
                True
                if getattr(fila, "capturar_url", None) is None
                else _bool(getattr(fila, "capturar_url"))
            ),
            "dar_like": (
                False
                if getattr(fila, "dar_like", None) is None
                else _bool(getattr(fila, "dar_like"))
            ),
            "permitir_pausadas": (
                False
                if getattr(fila, "permitir_pausadas", None) is None
                else _bool(getattr(fila, "permitir_pausadas"))
            ),
            "esperar_captcha_seg": _entero(
                getattr(fila, "esperar_captcha_seg", 0), 0, 0, 900
            ),
        }
    )
    return config


def obtener_config_app(usuario_id) -> dict:
    config = dict(CONFIG_DEFECTO)
    try:
        with obtener_sesion() as db:
            fila = (
                db.query(AppConfig)
                .filter(AppConfig.usuario_id == int(usuario_id))
                .first()
            )
    except (SQLAlchemyError, TypeError, ValueError):
        return config

    if fila is None:
        return config
    return _config_desde_fila(fila)


def guardar_config_app(usuario_id, datos: dict) -> dict:
    datos = datos or {}
    try:
        uid = int(usuario_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Usuario invalido.", "config": {}}

    hashtags = normalizar_hashtags(datos.get("hashtags"))
    urls = normalizar_urls(datos.get("urls"))

    imagenes: list = []
    for nombre in datos.get("imagenes") or []:
        limpio = _texto(nombre)
        if _nombre_imagen_permitido(limpio) and limpio not in imagenes:
            imagenes.append(limpio)
    imagenes = imagenes[:MAX_IMAGENES]

    sin_imagenes_dato = datos.get("sin_imagenes", True)
    reparto_modo = normalizar_reparto_modo(datos.get("reparto_modo", "numero"))
    conteo_por_rol = normalizar_conteo_por_rol(
        datos.get("conteo_por_rol"), reparto_modo
    )
    imagenes_por_cuenta = normalizar_imagenes_por_cuenta(
        datos.get("imagenes_por_cuenta", -1), reparto_modo
    )
    probabilidad_imagen = normalizar_probabilidad_imagen(
        datos.get("probabilidad_imagen", 100)
    )
    secciones = normalizar_secciones_flota(datos.get("secciones"))
    usar_proxy = _bool(datos.get("usar_proxy", False))
    proxies_pais = normalizar_proxies_pais(datos.get("proxies_pais", "mexico"))
    capturar_url = _bool(datos.get("capturar_url", True))
    dar_like = _bool(datos.get("dar_like", False))
    permitir_pausadas = _bool(datos.get("permitir_pausadas", False))
    esperar_captcha_seg = _entero(datos.get("esperar_captcha_seg", 0), 0, 0, 900)
    valores = {
        "hashtags": hashtags,
        "contexto": _texto(datos.get("contexto")),
        "narrativa": _texto(datos.get("narrativa")),
        "urls": urls,
        "texto_base": _texto(datos.get("texto_base")),
        "acciones_por_cuenta": _entero(datos.get("acciones_por_cuenta"), 10, 1, 49),
        "pausa_seg": _entero(datos.get("pausa_seg"), 2, 1, 120),
        "duracion_min": _entero(datos.get("duracion_min"), 60, 10, 240),
        "limite_dia": _entero(datos.get("limite_dia"), 49, 1, 49),
        "navegadores": _entero(datos.get("navegadores"), 1, 1, 3),
        "sin_imagenes": (
            True if sin_imagenes_dato is None else _bool(sin_imagenes_dato)
        ),
        "imagenes": imagenes,
        "permitir_ajustes": bool(datos.get("permitir_ajustes", False)),
        "reparto_modo": reparto_modo,
        "conteo_por_rol": conteo_por_rol,
        "imagenes_por_cuenta": imagenes_por_cuenta,
        "probabilidad_imagen": probabilidad_imagen,
        "secciones": secciones,
        "usar_proxy": usar_proxy,
        "proxies_pais": proxies_pais,
        "capturar_url": capturar_url,
        "dar_like": dar_like,
        "permitir_pausadas": permitir_pausadas,
        "esperar_captcha_seg": esperar_captcha_seg,
    }

    try:
        with obtener_sesion() as db:
            if db.get(AppUsuario, uid) is None:
                return {"ok": False, "error": "El usuario no existe.", "config": {}}
            fila = db.query(AppConfig).filter(AppConfig.usuario_id == uid).first()
            if fila is None:
                fila = AppConfig(usuario_id=uid)
                db.add(fila)
            else:
                base_actual = _config_desde_fila(fila)
                for clave in _CLAVES_FLOTA_LOCAL:
                    if clave not in datos:
                        valores[clave] = base_actual[clave]
            fila.hashtags = json.dumps(valores["hashtags"], ensure_ascii=False)
            fila.contexto = valores["contexto"]
            fila.narrativa = valores["narrativa"]
            fila.urls = json.dumps(valores["urls"], ensure_ascii=False)
            fila.texto_base = valores["texto_base"]
            fila.acciones_por_cuenta = valores["acciones_por_cuenta"]
            fila.pausa_seg = valores["pausa_seg"]
            fila.duracion_min = valores["duracion_min"]
            fila.limite_dia = valores["limite_dia"]
            fila.navegadores = valores["navegadores"]
            fila.sin_imagenes = valores["sin_imagenes"]
            fila.imagenes = json.dumps(valores["imagenes"], ensure_ascii=False)
            fila.permitir_ajustes = valores["permitir_ajustes"]
            fila.reparto_modo = valores["reparto_modo"]
            fila.conteo_por_rol = json.dumps(
                valores["conteo_por_rol"], ensure_ascii=False
            )
            fila.imagenes_por_cuenta = valores["imagenes_por_cuenta"]
            fila.probabilidad_imagen = valores["probabilidad_imagen"]
            fila.secciones = json.dumps(
                valores["secciones"], ensure_ascii=False
            )
            fila.usar_proxy = valores["usar_proxy"]
            fila.proxies_pais = valores["proxies_pais"]
            fila.capturar_url = valores["capturar_url"]
            fila.dar_like = valores["dar_like"]
            fila.permitir_pausadas = valores["permitir_pausadas"]
            fila.esperar_captcha_seg = valores["esperar_captcha_seg"]
    except SQLAlchemyError:
        return {
            "ok": False,
            "error": "No se pudo guardar la configuracion (error de base de datos).",
            "config": {},
        }

    registrar_evento_app(
        uid,
        "config_guardada",
        f"{len(hashtags)} hashtag(s), {len(urls)} URL(s), "
        f"{len(imagenes)} imagen(es)",
    )
    return {"ok": True, "error": "", "config": valores}


# ============================ IMAGENES ============================


def _nombre_imagen_permitido(nombre) -> bool:
    base = _texto(nombre)
    if not base or base in (".", ".."):
        return False
    if base != os.path.basename(base) or "/" in base or "\\" in base:
        return False
    raiz, extension = os.path.splitext(base)
    return bool(raiz) and extension.lower() in EXT_IMAGENES


def _nombre_imagen_seguro(nombre) -> str:
    base = os.path.basename(_texto(nombre) or "imagen.png")
    base = unicodedata.normalize("NFKD", base)
    base = "".join(c for c in base if not unicodedata.combining(c))
    raiz, extension = os.path.splitext(base)
    extension = extension.lower()
    if extension not in EXT_IMAGENES:
        extension = ".png"
    raiz = re.sub(r"[^A-Za-z0-9._-]+", "_", raiz).strip("._-")
    if not raiz:
        raiz = f"imagen_{int(time.time())}"
    return f"{raiz[:60]}{extension}"


def _ruta_imagenes_app(username: str) -> str:
    usuario = _normalizar_username(username)
    usuario = re.sub(r"[^a-z0-9._-]", "_", usuario).strip("._-") or "usuario"
    return resolver_ruta(f"data/mwx_app/{usuario}/imagenes")


def ruta_imagen_app(username: str, nombre: str) -> str:
    if not _nombre_imagen_permitido(nombre):
        return ""
    return os.path.join(_ruta_imagenes_app(username), os.path.basename(nombre))


def guardar_imagenes_mwx(
    username: str, archivos, existentes=None, usuario_id=None
) -> tuple:
    nombres = [
        os.path.basename(str(n))
        for n in (existentes or [])
        if _nombre_imagen_permitido(n)
    ]
    nombres = list(dict.fromkeys(nombres))
    errores: list = []
    if not archivos:
        return nombres[:MAX_IMAGENES], errores

    directorio = _ruta_imagenes_app(username)
    try:
        os.makedirs(directorio, exist_ok=True)
    except OSError:
        if usuario_id is None:
            return nombres[:MAX_IMAGENES], ["No se pudo crear la carpeta de imagenes."]

    nombres_db: set = set()
    if usuario_id is not None:
        try:
            with obtener_sesion() as db:
                nombres_db = {
                    str(item.get("nombre"))
                    for item in listar_imagenes_bd(db, int(usuario_id))
                    if item.get("nombre")
                }
        except Exception:
            nombres_db = set()

    for archivo in archivos:
        if len(nombres) >= MAX_IMAGENES:
            errores.append(f"Maximo {MAX_IMAGENES} imagenes; las demas se ignoraron.")
            break
        try:
            contenido = (
                archivo.getbuffer() if hasattr(archivo, "getbuffer") else archivo
            )
            datos = bytes(contenido) if not isinstance(contenido, bytes) else contenido
            nombre = _nombre_imagen_seguro(getattr(archivo, "name", "imagen.png"))
            raiz, extension = os.path.splitext(nombre)
            candidato = nombre
            contador = 1
            while (
                os.path.exists(os.path.join(directorio, candidato))
                or candidato in nombres
                or candidato in nombres_db
            ):
                candidato = f"{raiz}_{contador}{extension}"
                contador += 1

            try:
                with open(os.path.join(directorio, candidato), "wb") as manejador:
                    manejador.write(datos)
            except OSError:
                if usuario_id is None:
                    raise

            if usuario_id is not None:
                try:
                    with obtener_sesion() as db:
                        fila = guardar_imagen_bd(
                            db,
                            int(usuario_id),
                            candidato,
                            datos,
                            content_type_de(candidato),
                        )
                        if fila is None:
                            raise ValueError("imagen rechazada")
                        db.commit()
                    nombres_db.add(candidato)
                except Exception:
                    errores.append(
                        f"No se pudo guardar "
                        f"'{_texto(getattr(archivo, 'name', 'imagen'))}' "
                        "en el servidor (base de datos)."
                    )
                    continue

            nombres.append(candidato)
        except Exception:
            errores.append(
                f"No se pudo guardar '{_texto(getattr(archivo, 'name', 'imagen'))}'."
            )
    return nombres[:MAX_IMAGENES], errores


def eliminar_imagen_mwx(usuario_id, username: str, nombre: str) -> dict:
    if not _nombre_imagen_permitido(nombre):
        return {"ok": False, "error": "Nombre de imagen invalido."}

    try:
        with obtener_sesion() as db:
            eliminar_imagen_bd(db, int(usuario_id), nombre)
            db.commit()
    except Exception:
        return {
            "ok": False,
            "error": (
                "No se pudo eliminar la imagen del servidor "
                "(base de datos)."
            ),
        }

    config = obtener_config_app(usuario_id)
    if not config:
        return {"ok": False, "error": "No se pudo leer la configuracion."}
    nombres = [n for n in config.get("imagenes", []) if n != nombre]
    resultado = guardar_config_app(
        usuario_id,
        {**config, "imagenes": nombres},
    )
    if not resultado.get("ok"):
        return resultado

    ruta = ruta_imagen_app(username, nombre)
    if ruta and os.path.isfile(ruta):
        try:
            os.remove(ruta)
        except OSError:
            pass
    return {"ok": True, "error": ""}


def listar_imagenes_admin(usuario_id) -> list:
    """Metadatos de las imagenes del usuario en la BD (sin contenido)."""
    try:
        with obtener_sesion() as db:
            return listar_imagenes_bd(db, int(usuario_id))
    except Exception:
        return []


def leer_imagen_admin(usuario_id, nombre) -> dict | None:
    """Imagen del usuario desde la BD: dict con contenido o None."""
    try:
        with obtener_sesion() as db:
            return leer_imagen_bd(db, int(usuario_id), nombre)
    except Exception:
        return None


# ============================ EVENTOS ============================


def registrar_evento_app(usuario_id, tipo: str, detalle: str = "") -> bool:
    try:
        with obtener_sesion() as db:
            db.add(
                AppEvento(
                    usuario_id=(
                        int(usuario_id) if usuario_id is not None else None
                    ),
                    tipo=_texto(tipo)[:50],
                    detalle=_texto(detalle)[:2000],
                )
            )
    except (SQLAlchemyError, TypeError, ValueError):
        return False
    return True


def listar_eventos_app(
    usuario_id=None, tipo: str = "", limite: int = MAX_EVENTOS
) -> list:
    limite = _entero(limite, MAX_EVENTOS, 1, 500)
    try:
        with obtener_sesion() as db:
            consulta = db.query(AppEvento, AppUsuario.username).outerjoin(
                AppUsuario, AppEvento.usuario_id == AppUsuario.id
            )
            if usuario_id not in (None, "", 0, "0"):
                consulta = consulta.filter(AppEvento.usuario_id == int(usuario_id))
            if _texto(tipo):
                consulta = consulta.filter(AppEvento.tipo == _texto(tipo))
            filas = (
                consulta.order_by(AppEvento.fecha.desc(), AppEvento.id.desc())
                .limit(limite)
                .all()
            )
    except (SQLAlchemyError, TypeError, ValueError):
        return []

    return [
        {
            "fecha": _fmt_fecha(evento.fecha),
            "usuario": _texto(username) or "—",
            "tipo": _texto(evento.tipo) or "—",
            "detalle": _texto(evento.detalle),
        }
        for evento, username in filas
    ]


def listar_tipos_evento() -> list:
    try:
        with obtener_sesion() as db:
            filas = (
                db.query(AppEvento.tipo)
                .filter(AppEvento.tipo.isnot(None))
                .distinct()
                .order_by(AppEvento.tipo)
                .all()
            )
    except SQLAlchemyError:
        return []
    return [tipo for (tipo,) in filas if _texto(tipo)]


__all__ = [
    "CONFIG_DEFECTO",
    "EXT_IMAGENES",
    "MAX_EVENTOS",
    "MAX_HASHTAGS",
    "MAX_IMAGENES",
    "MIN_PASSWORD",
    "ROLES_REPARTO",
    "SECCIONES",
    "SECCIONES_FLOTA_VALIDAS",
    "TIER_CORTO",
    "TIER_OPCIONES",
    "normalizar_conteo_por_rol",
    "normalizar_imagenes_por_cuenta",
    "normalizar_probabilidad_imagen",
    "normalizar_proxies_pais",
    "normalizar_reparto_modo",
    "normalizar_secciones_flota",
    "asignar_todas_seccion",
    "cambiar_coordinador_usuario",
    "cambiar_estado_usuario",
    "crear_usuario_app",
    "eliminar_imagen_mwx",
    "eliminar_usuario_app",
    "guardar_asignaciones",
    "guardar_config_app",
    "guardar_imagenes_mwx",
    "leer_imagen_admin",
    "listar_asignaciones",
    "listar_cuentas_app",
    "listar_eventos_app",
    "listar_imagenes_admin",
    "listar_tipos_evento",
    "listar_usuarios_app",
    "normalizar_hashtags",
    "normalizar_urls",
    "obtener_config_app",
    "obtener_usuario_app",
    "registrar_evento_app",
    "resetear_password_usuario",
    "revocar_sesiones_usuario",
    "revocar_todas_las_sesiones",
    "validar_username",
]
