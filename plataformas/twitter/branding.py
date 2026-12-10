# -*- coding: utf-8 -*-
"""Runner de brandeo masivo de cuentas de X.

Aplica el plan que genera ``cuentas.branding`` (foto de perfil, portada,
nombre, bio, ubicacion y, opcionalmente, el @) sobre Chrome visible:

1. Lee de la BD la sesion de cada cuenta (``auth_token``/``cookies_json``/
   ``.pkl``) y omite SIN abrir Chrome las que no tienen sesion o estan en el
   cajon de verificacion humana.
2. Reparte las cuentas elegibles en 1..4 lotes balanceados
   (``navegadores``, default 1). Cada lote abre su PROPIO
   ``TwitterBot(primer_usuario, modo_local=True)`` al primer trabajo y
   reutiliza ese navegador cambiando la sesion en caliente con
   ``cambiar_cuenta``; los lotes corren en paralelo con hilos.
3. Aplica el perfil con ``actualizar_perfil_completo``.

Reglas del contrato (``docs/specs/mwx-branding.md``):

* Por DEFECTO **no se cambia el @**: solo se aplica si la entrada del plan
  trae ``aplicar_handle=True`` (alias ``cambiar_handle``/``permitir_handle``)
  y un handle valido. En ese caso se usa ``Cuenta.password`` como contrasena.
* ``fotos``/``portadas`` son ``{usuario: ruta}``. Si el archivo no existe se
  ignora (se aplica solo texto) y se anota en el detalle.
* Si X pide verificacion/bloqueo humano se marca la cuenta con
  ``core.verificacion.marcar_pendiente(..., origen="branding")`` y se omite.
* Cuenta SUSPENDIDA por X ("Your account is suspended and is not permitted to
  perform this action"): se comprueba ANTES de la verificacion, se desactiva
  en la BD local (``activa=False``/``status="suspended"``), se avisa al panel
  con ``marcar_suspendida_callback`` (best-effort) y se omite sin reintentar ni
  contar como fallo (ver ``omitidas_suspendidas``/``usuarios_suspendidos``).
* Anti-bot/Cloudflare: si ``esperar_captcha_seg > 0`` se avisa por callback y
  se espera (poll 2s, cancelable) a que el humano lo resuelva; luego se guarda
  la sesion y se reintenta UNA vez.
* ``usar_proxy=True`` asigna/persiste un proxy sticky valido por cuenta con
  ``activaciones.local._asignar_proxies_cuentas`` (import perezoso). Si falla,
  el brandeo sigue SIN proxy y el aviso queda en ``error``.
* Nunca lanza, nunca imprime ni devuelve contrasenas/cookies/tokens y SIEMPRE
  cierra Chrome en ``finally``.

Uso:
    from plataformas.twitter.branding import ejecutar_branding

    resumen = ejecutar_branding(plan, fotos=fotos, callback=print)
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import List, Optional

from core.config import resolver_ruta

logger = logging.getLogger(__name__)

# Handle valido en X (misma regla que `TwitterBot.cambiar_handle`).
_RE_HANDLE = re.compile(r"^[A-Za-z0-9_]{4,15}$")

# Claves del plan que autorizan a cambiar el @. Sin ninguna de ellas (o con
# False) el runner pasa handle=None: el brandeo por defecto NO toca el @.
_CLAVES_APLICAR_HANDLE = (
    "aplicar_handle",
    "cambiar_handle",
    "permitir_handle",
    "handle_habilitado",
)

# Senales de verificacion/bloqueo humano (fallback si `activaciones.local` no
# se puede importar). Se comparan normalizadas (sin tildes y en minusculas).
_SENALES_VERIFICACION = (
    "your account has locked",
    "account locked",
    "unusual activity",
    "confirm your identity",
    "pass a challenge",
    "cuenta bloqueada",
    "actividad inusual",
    "confirma tu identidad",
    "verifica tu identidad",
    "captcha",
    "muro de login",
    "login",
    "sesion expirada",
    "sesión expirada",
    "se pidio login",
    "se pidió login",
    "login required",
    "session expired",
    "onboarding",
    "introduce tu numero de telefono",
    "introduce tu número de teléfono",
    "add phone number",
    "sign up",
)

# Senales de cuenta SUSPENDIDA por X (texto real reportado por el dueño:
# "Your account is suspended and is not permitted to perform this action").
# Se comparan normalizadas (sin tildes y en minusculas) y SIEMPRE antes de
# `_SENALES_VERIFICACION`: una suspension definitiva no es un bloqueo humano
# recuperable ni debe mandar la cuenta al cajon de verificacion.
_SENALES_SUSPENSION = (
    "account is suspended",
    "account suspended",
    "your account is suspended",
    "this account is suspended",
    "account has been suspended",
    "suspended and is not permitted",
    "not permitted to perform this action",
    "cuenta suspendida",
    "tu cuenta esta suspendida",
    "cuenta ha sido suspendida",
    "suspendida permanentemente",
    "account_suspended",
)

# Senales especificas de un reto anti-bot/Cloudflare (para el modo asistido).
_SENALES_ANTI_BOT = (
    "anti-bot",
    "anti bot",
    "cloudflare",
    "just a moment",
    "verifying you are human",
    "challenge",
    "access denied",
)


# ---------------------------------------------------------------------------
# Utilidades internas (sin dependencias de Chrome/BD al importar el modulo)
# ---------------------------------------------------------------------------
def _normalizar_texto(valor) -> str:
    """minusculas + sin tildes + espacios colapsados. Nunca lanza."""
    try:
        texto = str(valor or "")
    except Exception:
        return ""
    try:
        import unicodedata

        texto = unicodedata.normalize("NFKD", texto)
        texto = "".join(c for c in texto if not unicodedata.combining(c))
    except Exception:
        pass
    try:
        return " ".join(texto.lower().split())
    except Exception:
        return ""


def _limpiar_usuario(usuario) -> str:
    try:
        return str(usuario or "").strip().lstrip("@").strip()
    except Exception:
        return ""


def _normalizar_usuarios(usuarios) -> List[str]:
    """Lista de usuarios limpios y sin duplicados (case-insensitive).

    Acepta ``None``, lista/tupla/set o un CSV en texto. Nunca lanza.
    """
    if usuarios is None:
        return []
    if isinstance(usuarios, str):
        candidatos = usuarios.split(",")
    else:
        try:
            candidatos = list(usuarios)
        except Exception:
            return []
    vistos, salida = set(), []
    for candidato in candidatos:
        usuario = _limpiar_usuario(candidato)
        clave = usuario.lower()
        if not usuario or clave in vistos:
            continue
        vistos.add(clave)
        salida.append(usuario)
    return salida


def _cancelado(cancelar) -> bool:
    """True si el ``threading.Event`` (o cualquier objeto truthy) se activo."""
    if cancelar is None:
        return False
    try:
        is_set = getattr(cancelar, "is_set", None)
        if callable(is_set):
            return bool(is_set())
        return bool(cancelar)
    except Exception:
        return False


def _dormir(segundos, cancelar=None) -> None:
    """Duerme en tramos cortos para atender la cancelacion. Nunca lanza."""
    try:
        restante = float(segundos or 0)
    except (TypeError, ValueError):
        restante = 0.0
    if restante <= 0:
        return
    fin = time.monotonic() + restante
    while True:
        if _cancelado(cancelar):
            return
        queda = fin - time.monotonic()
        if queda <= 0:
            return
        time.sleep(min(0.2, queda))


def _emitir(callback, evento: dict) -> None:
    """Envia un evento al callback; cualquier fallo del callback se ignora."""
    if callback is None:
        return
    try:
        callback(evento)
    except Exception as e:
        logger.debug(f"Branding: callback de progreso fallo: {e}")


def _cargar_cuentas_bd(usuarios) -> tuple:
    """Lee las cuentas de Twitter de la BD. Devuelve ``(dict, error)``.

    El dict va indexado por ``usuario.lower()`` y solo con los campos que el
    runner necesita (NUNCA se loguean password/cookies). Tolerante a fallos:
    si la BD no esta disponible devuelve ``({}, error)``.
    """
    solicitados = _normalizar_usuarios(usuarios)
    if not solicitados:
        return {}, ""
    try:
        from core.database import get_db_session
        from core.models import Cuenta
    except Exception as e:
        return {}, f"no se pudo importar la BD: {e}"
    buscados = {usuario.lower() for usuario in solicitados}
    try:
        with get_db_session() as db:
            filas = (
                db.query(Cuenta)
                .filter(Cuenta.plataforma == "twitter")
                .all()
            )
            datos = {}
            for fila in filas:
                usuario = _limpiar_usuario(getattr(fila, "usuario", ""))
                if not usuario or usuario.lower() not in buscados:
                    continue
                datos[usuario.lower()] = {
                    "usuario": usuario,
                    "password": getattr(fila, "password", "") or "",
                    "auth_token": getattr(fila, "auth_token", "") or "",
                    "cookies_json": getattr(fila, "cookies_json", None),
                    "cookies_path": getattr(fila, "cookies_path", "") or "",
                    "activa": bool(getattr(fila, "activa", True)),
                    "status": str(getattr(fila, "status", "") or ""),
                    "verificacion_pendiente": bool(
                        getattr(fila, "verificacion_pendiente", False)
                    ),
                    "verificacion_motivo": str(
                        getattr(fila, "verificacion_motivo", "") or ""
                    ),
                }
            return datos, ""
    except Exception as e:
        return {}, f"error leyendo cuentas: {e}"


def _cookies_json_con_contenido(valor) -> bool:
    """True si `cookies_json` trae cookies (lista/dict) o texto util."""
    if not valor:
        return False
    try:
        if isinstance(valor, (list, tuple, set, dict)):
            return bool(valor)
        return bool(str(valor).strip())
    except Exception:
        return False


def _tiene_sesion(datos: Optional[dict], usuario: str) -> bool:
    """Mismo criterio que la campaña local: token, cookies_json o `.pkl`."""
    datos = datos or {}
    try:
        if str(datos.get("auth_token") or "").strip():
            return True
    except Exception:
        pass
    if _cookies_json_con_contenido(datos.get("cookies_json")):
        return True
    try:
        ruta = str(datos.get("cookies_path") or "").strip()
        if ruta and os.path.isfile(resolver_ruta(ruta)):
            return True
    except Exception:
        pass
    try:
        ruta_pkl = resolver_ruta(f"data/cookies/twitter/{usuario}.pkl")
        return bool(os.path.isfile(ruta_pkl))
    except Exception:
        return False


def _crear_bot(usuario: str):
    """Crea el ``TwitterBot`` local (import perezoso; monkeypatcheable)."""
    from plataformas.twitter.selenium_bot import TwitterBot

    try:
        return TwitterBot(usuario, modo_local=True)
    except TypeError:
        # Version vieja sin `modo_local`: el runner sigue funcionando.
        return TwitterBot(usuario)


def _error_bot(bot=None, defecto: str = "") -> str:
    """`ultimo_error` del bot sin credenciales, recortado. Nunca lanza."""
    try:
        detalle = str(getattr(bot, "ultimo_error", "") or "").strip()
    except Exception:
        detalle = ""
    return (detalle or defecto or "")[:400]


def _motivo_verificacion(detalle, bot=None) -> str:
    """Motivo de verificacion/bloqueo humano; "" si NO aplica.

    Reutiliza ``activaciones.local._motivo_verificacion`` (import perezoso) y,
    si no esta disponible, aplica el fallback local con las senales conocidas.
    Solo se llama ante fallos: un detalle de exito nunca llega aqui.
    """
    try:
        from activaciones.local import _motivo_verificacion as _motivo_local

        motivo = _motivo_local(detalle, bot)
        if motivo:
            return str(motivo)[:300]
    except Exception as e:
        logger.debug(f"Branding: no se pudo usar el detector de local.py: {e}")
    texto = _normalizar_texto(detalle)
    if not texto:
        texto = _normalizar_texto(getattr(bot, "ultimo_error", "") if bot else "")
    for senal in _SENALES_VERIFICACION:
        if _normalizar_texto(senal) in texto:
            return str(detalle or getattr(bot, "ultimo_error", "") or senal)[:300]
    try:
        estado = str(getattr(bot, "ultimo_refresh", "") or "").lower()
    except Exception:
        estado = ""
    if estado in ("login", "anti_bot"):
        return f"refresh={estado}: {texto}"[:300] if texto else f"refresh={estado}"
    return ""


def _es_suspension(detalle, bot=None) -> bool:
    """True si el fallo apunta a una cuenta SUSPENDIDA por X.

    Revisa el detalle y ``bot.ultimo_error`` normalizados (sin tildes y en
    minusculas). Tambien acepta ``bot.cuenta_suspendida``, que
    ``TwitterBot`` solo activa tras su deteccion (nunca en un anti-bot/ID
    challenge). Debe llamarse ANTES de ``_motivo_verificacion``: "cuenta
    bloqueada"/"login"/"captcha" son recuperables, una suspension no. Nunca
    lanza.
    """
    try:
        texto = _normalizar_texto(detalle)
        if not texto and bot is not None:
            texto = _normalizar_texto(getattr(bot, "ultimo_error", ""))
        if texto:
            for senal in _SENALES_SUSPENSION:
                if _normalizar_texto(senal) in texto:
                    return True
    except Exception as e:
        logger.debug(f"Branding: no se pudo revisar la suspension: {e}")
    try:
        return bool(getattr(bot, "cuenta_suspendida", False))
    except Exception:
        return False


def _es_anti_bot(detalle, bot=None) -> bool:
    """True si el fallo (o la pagina actual) apunta a un reto anti-bot."""
    comprobar = getattr(bot, "es_pagina_anti_bot", None) if bot is not None else None
    if callable(comprobar):
        try:
            if comprobar():
                return True
        except Exception as e:
            logger.debug(f"Branding: es_pagina_anti_bot fallo: {e}")
    texto = _normalizar_texto(detalle)
    if not texto and bot is not None:
        texto = _normalizar_texto(getattr(bot, "ultimo_error", ""))
    for senal in _SENALES_ANTI_BOT:
        if _normalizar_texto(senal) in texto:
            return True
    return False


def _esperar_anti_bot(bot, segundos, cancelar=None) -> bool:
    """Espera (poll 2s, cancelable) a que el reto desaparezca.

    Devuelve True si el humano lo resolvio antes del tope; False si se agoto,
    el bot no expone ``es_pagina_anti_bot`` o se cancelo. Nunca lanza.
    """
    comprobar = getattr(bot, "es_pagina_anti_bot", None) if bot is not None else None
    if not callable(comprobar):
        return False
    try:
        tope = float(segundos or 0)
    except (TypeError, ValueError):
        tope = 0.0
    if tope <= 0:
        return False
    fin = time.monotonic() + tope
    while True:
        if _cancelado(cancelar):
            return False
        try:
            if not comprobar():
                return True
        except Exception as e:
            logger.debug(f"Branding: sondeo anti-bot fallo: {e}")
            return False
        restante = fin - time.monotonic()
        if restante <= 0:
            return False
        time.sleep(min(2.0, restante))


def _guardar_sesion(bot) -> bool:
    """`bot.guardar_sesion_actual()` duck-typed (conserva cf_clearance)."""
    guardar = getattr(bot, "guardar_sesion_actual", None) if bot is not None else None
    if not callable(guardar):
        return False
    try:
        return bool(guardar())
    except Exception as e:
        logger.debug(f"Branding: no se pudo guardar la sesion: {e}")
        return False


def _marcar_pendiente(usuario: str, motivo: str) -> bool:
    """Manda la cuenta al cajon de verificacion con origen ``branding``."""
    try:
        from core.verificacion import marcar_pendiente

        return bool(
            marcar_pendiente(
                usuario,
                motivo=(motivo or "")[:300],
                origen="branding",
            )
        )
    except Exception as e:
        logger.debug(f"Branding: no se pudo marcar la verificacion: {e}")
        return False


def _marcar_suspendida(usuario: str, motivo: str = "") -> bool:
    """ELIMINA de la BD local una cuenta suspendida por X (limpieza).

    Borra la fila de ``Cuenta`` (y sus filas de ``AppAsignacion`` si la tabla
    existe) y el archivo de cookies ``data/cookies/twitter/<usuario>.pkl``.
    Busca por ``usuario`` sin distinguir mayusculas y solo en twitter. Nunca
    lanza: devuelve True solo si encontro y elimino la cuenta.
    """
    usuario = _limpiar_usuario(usuario)
    if not usuario:
        return False
    try:
        from core.database import get_db_session
        from core.models import Cuenta
    except Exception as e:
        logger.debug(f"Branding: no se pudo importar la BD: {e}")
        return False
    try:
        from sqlalchemy import func

        eliminada = False
        with get_db_session() as db:
            filas = (
                db.query(Cuenta)
                .filter(Cuenta.plataforma == "twitter")
                .filter(func.lower(Cuenta.usuario) == usuario.lower())
                .all()
            )
            if not filas:
                return False
            ids = [int(fila.id) for fila in filas if getattr(fila, "id", None)]
            # Asignaciones del panel: sin esto un FK podria impedir el DELETE.
            try:
                from core.models import AppAsignacion

                if ids:
                    db.query(AppAsignacion).filter(
                        AppAsignacion.cuenta_id.in_(ids)
                    ).delete(synchronize_session=False)
            except Exception as e:
                logger.debug(
                    f"Branding: no se pudieron borrar asignaciones: {e}"
                )
            for fila in filas:
                db.delete(fila)
            db.commit()
            eliminada = True
        # Cookies locales de esa cuenta (si existen).
        try:
            ruta = resolver_ruta(f"data/cookies/twitter/{usuario}.pkl")
            if os.path.isfile(ruta):
                os.remove(ruta)
        except Exception as e:
            logger.debug(f"Branding: no se pudo borrar el .pkl: {e}")
        logger.warning(
            f"Branding: @{usuario} ELIMINADA por suspension"
            + (f" ({str(motivo).strip()[:200]})" if motivo else "")
        )
        return eliminada
    except Exception as e:
        logger.debug(f"Branding: no se pudo eliminar la cuenta suspendida: {e}")
        return False


def _registrar(usuario: str, estado: str, detalle: str = "") -> None:
    """Registra la accion (``tipo="branding"``); tolerante a fallos."""
    try:
        from core.registro import registrar_accion

        registrar_accion(
            usuario,
            "branding",
            estado,
            detalle=(detalle or "")[:500],
        )
    except Exception as e:
        logger.debug(f"Branding: no se pudo registrar la accion: {e}")


def _asignar_proxies(usuarios, pais: str):
    """Pre-vuelo de proxies con import perezoso. Devuelve ``(mapa, error)``."""
    try:
        from activaciones.local import _asignar_proxies_cuentas

        proxy_por_usuario, _invalidos, error = _asignar_proxies_cuentas(
            usuarios, pais
        )
        return dict(proxy_por_usuario or {}), str(error or "")
    except Exception as e:
        return {}, f"no se pudieron asignar proxies: {type(e).__name__}: {e}"


def _acumular_datos_proxy(bot, resumen: dict) -> None:
    """Suma los bytes del forward proxy al resumen (best-effort)."""
    fwd = getattr(bot, "_fwd_proxy", None) if bot is not None else None
    estadisticas = getattr(fwd, "estadisticas", None)
    if not callable(estadisticas):
        return
    try:
        datos = estadisticas()
    except Exception:
        return
    if not isinstance(datos, dict):
        return
    for clave_resumen, clave_datos in (
        ("datos_proxy_subida", "subida"),
        ("datos_proxy_bajada", "bajada"),
        ("datos_proxy_total", "total"),
    ):
        try:
            resumen[clave_resumen] = int(resumen.get(clave_resumen, 0) or 0) + int(
                datos.get(clave_datos, 0) or 0
            )
        except Exception:
            continue


def _ruta_foto(mapa, usuario: str, etiqueta: str) -> tuple:
    """Valida la ruta de una foto. Devuelve ``(ruta_o_None, aviso)``."""
    if not isinstance(mapa, dict):
        return None, ""
    ruta = mapa.get(usuario)
    if ruta in (None, ""):
        return None, ""
    try:
        ruta = str(ruta).strip()
        absoluta = os.path.abspath(ruta)
        if ruta and os.path.isfile(absoluta):
            return absoluta, ""
        return None, f"{etiqueta} no encontrada: {os.path.basename(ruta) or ruta}"
    except Exception as e:
        return None, f"{etiqueta} invalida: {type(e).__name__}"


def _handle_permitido(entrada: dict) -> bool:
    """True solo si el plan autoriza explicitamente cambiar el @."""
    if not isinstance(entrada, dict):
        return False
    for clave in _CLAVES_APLICAR_HANDLE:
        if clave in entrada:
            try:
                return bool(entrada.get(clave))
            except Exception:
                return False
    return False


def _handle_del_plan(entrada: dict) -> str:
    """Handle valido del plan o "" (sin `@`, 4-15 [A-Za-z0-9_])."""
    if not isinstance(entrada, dict):
        return ""
    try:
        handle = str(entrada.get("handle") or "").strip().lstrip("@")
    except Exception:
        return ""
    return handle if _RE_HANDLE.match(handle) else ""


def _cambiar_cuenta(bot, usuario: str, proxy: str = "") -> bool:
    """`bot.cambiar_cuenta(usuario, proxy=...)` con fallback de firma vieja."""
    cambiar = getattr(bot, "cambiar_cuenta", None) if bot is not None else None
    if not callable(cambiar):
        return True
    try:
        return bool(cambiar(usuario, proxy=proxy))
    except TypeError:
        try:
            return bool(cambiar(usuario))
        except Exception as e:
            logger.debug(f"Branding: cambiar_cuenta fallo: {e}")
            return False
    except Exception as e:
        logger.debug(f"Branding: cambiar_cuenta fallo: {e}")
        return False


def _resultado(ok: bool, detalle: str, pasos=None) -> dict:
    return {
        "ok": bool(ok),
        "detalle": (detalle or "")[:500],
        "pasos": list(pasos or []),
    }


def _normalizar_navegadores(valor) -> int:
    """Cantidad de navegadores 1..4; None/0/texto invalido -> 1."""
    try:
        cantidad = int(valor)
    except (TypeError, ValueError):
        return 1
    if cantidad < 1:
        return 1
    return min(4, cantidad)


def _partir_en_lotes(usuarios, cantidad) -> List[list]:
    """Reparte en ``cantidad`` lotes balanceados conservando el orden.

    Cada cuenta queda ENTERA en un solo lote (nunca se parte) y los tamanos
    difieren como maximo en 1. Lista vacia -> ``[]``.
    """
    lista = list(usuarios or [])
    if not lista:
        return []
    try:
        cantidad = int(cantidad)
    except (TypeError, ValueError):
        cantidad = 1
    cantidad = max(1, min(cantidad, len(lista)))
    base, resto = divmod(len(lista), cantidad)
    lotes, inicio = [], 0
    for indice in range(cantidad):
        tamano = base + (1 if indice < resto else 0)
        lotes.append(lista[inicio:inicio + tamano])
        inicio += tamano
    return [lote for lote in lotes if lote]


# SQLite no soporta bien escrituras concurrentes: las acciones a BD se
# serializan con este lock de modulo (los callbacks/progreso NO lo usan).
_DB_LOCK = threading.Lock()


def _registrar_seguro(usuario: str, estado: str, detalle: str = "") -> None:
    """``_registrar`` serializado entre navegadores. Nunca lanza."""
    try:
        with _DB_LOCK:
            _registrar(usuario, estado, detalle)
    except Exception as e:
        logger.debug(f"Branding: no se pudo registrar (lock): {e}")


def _marcar_pendiente_seguro(usuario: str, motivo: str) -> bool:
    """``_marcar_pendiente`` serializado entre navegadores. Nunca lanza."""
    try:
        with _DB_LOCK:
            return bool(_marcar_pendiente(usuario, motivo))
    except Exception as e:
        logger.debug(f"Branding: no se pudo marcar la verificacion (lock): {e}")
        return False


def _marcar_suspendida_seguro(usuario: str, motivo: str = "") -> bool:
    """``_marcar_suspendida`` serializado entre navegadores. Nunca lanza."""
    try:
        with _DB_LOCK:
            return bool(_marcar_suspendida(usuario, motivo))
    except Exception as e:
        logger.debug(f"Branding: no se pudo marcar la suspension (lock): {e}")
        return False


def _notificar_suspension(
    usuario: str,
    motivo: str,
    resumen: dict,
    lock,
    callback,
    marcar_suspendida_callback=None,
) -> str:
    """Marca la cuenta, avisa al panel y actualiza el resumen compartido.

    Orden: BD local (bajo ``_DB_LOCK``) -> callback del panel (try/except) ->
    contadores/eventos. Devuelve el detalle usado en ``resultados`` y emite
    ``cuenta_fin``. Nunca lanza por el callback remoto.
    """
    motivo = str(motivo or "").strip()[:300]
    _marcar_suspendida_seguro(usuario, motivo)
    if marcar_suspendida_callback is not None:
        try:
            marcar_suspendida_callback(usuario, motivo)
        except Exception as e:
            logger.debug(f"Branding: callback de suspendida fallo: {e}")
    with lock:
        resumen["omitidas_suspendidas"] += 1
        resumen["usuarios_suspendidos"].append(usuario)
    _emitir(
        callback,
        {"tipo": "suspendida", "usuario": usuario, "motivo": motivo},
    )
    texto = f"cuenta suspendida: {motivo}"[:500]
    with lock:
        resumen["resultados"][usuario] = _resultado(False, texto)
    _emitir(
        callback,
        {
            "tipo": "cuenta_fin",
            "usuario": usuario,
            "ok": False,
            "detalle": texto,
        },
    )
    return texto


def _procesar_cuenta(
    bot,
    usuario: str,
    entrada: dict,
    datos: dict,
    fotos,
    portadas,
    proxy: str,
    esperar_captcha_seg,
    cancelar,
    callback,
    resumen: dict,
    lock,
    marcar_suspendida_callback=None,
) -> str:
    """Aplica el plan a UNA cuenta con un ``bot`` ya inicializado.

    Devuelve ``"ok"``, ``"fallo"``, ``"verificacion"``, ``"suspendida"`` o
    ``"cancelada"``. El resumen compartido se actualiza bajo ``lock``
    (secciones cortas); la BD se escribe fuera de ese lock (serializada por
    ``_DB_LOCK``). No emite ``cuenta_inicio``/``cuenta_fin`` del callback de
    lote salvo el cierre de esta cuenta. Una suspension de X se comprueba
    ANTES de la verificacion: no cuenta como fallida ni se reintenta.
    """
    cambio_ok = _cambiar_cuenta(bot, usuario, proxy)
    captcha_intentado = False
    if not cambio_ok:
        detalle = _error_bot(bot, "no se pudo cambiar la sesion")
        if (
            _es_anti_bot(detalle, bot)
            and float(esperar_captcha_seg or 0) > 0
            and not captcha_intentado
        ):
            captcha_intentado = True
            _emitir(
                callback,
                {
                    "tipo": "espera_captcha",
                    "usuario": usuario,
                    "segundos": float(esperar_captcha_seg or 0),
                },
            )
            resuelto = _esperar_anti_bot(bot, esperar_captcha_seg, cancelar)
            if resuelto:
                _guardar_sesion(bot)
                cambio_ok = _cambiar_cuenta(bot, usuario, proxy)
                detalle = _error_bot(bot, detalle)
        if not cambio_ok:
            if _cancelado(cancelar):
                with lock:
                    resumen["cancelada"] = True
                    resumen["resultados"][usuario] = _resultado(
                        False, "cancelada por el usuario"
                    )
                _emitir(
                    callback,
                    {
                        "tipo": "cuenta_fin",
                        "usuario": usuario,
                        "ok": False,
                        "detalle": "cancelada por el usuario",
                    },
                )
                return "cancelada"
            if _es_suspension(detalle, bot):
                _notificar_suspension(
                    usuario,
                    detalle or "cuenta suspendida por X",
                    resumen,
                    lock,
                    callback,
                    marcar_suspendida_callback,
                )
                return "suspendida"
            motivo = _motivo_verificacion(detalle, bot)
            if motivo:
                with lock:
                    resumen["omitidas_verificacion"] += 1
                    resumen["usuarios_verificacion"].append(usuario)
                _marcar_pendiente_seguro(usuario, motivo)
                _emitir(
                    callback,
                    {
                        "tipo": "verificacion",
                        "usuario": usuario,
                        "motivo": motivo[:200],
                    },
                )
                texto = f"verificacion requerida: {motivo[:300]}"
                with lock:
                    resumen["resultados"][usuario] = _resultado(False, texto)
                _emitir(
                    callback,
                    {
                        "tipo": "cuenta_fin",
                        "usuario": usuario,
                        "ok": False,
                        "detalle": texto,
                    },
                )
                return "verificacion"
            texto = f"no se pudo cambiar la sesion: {detalle}"
            with lock:
                resumen["fallidas"] += 1
                resumen["resultados"][usuario] = _resultado(False, texto)
            _registrar_seguro(usuario, "fallido", texto)
            _emitir(
                callback,
                {
                    "tipo": "cuenta_fin",
                    "usuario": usuario,
                    "ok": False,
                    "detalle": texto,
                },
            )
            return "fallo"

    foto, aviso_foto = _ruta_foto(fotos, usuario, "foto de perfil")
    portada, aviso_portada = _ruta_foto(portadas, usuario, "portada")
    avisos = [aviso for aviso in (aviso_foto, aviso_portada) if aviso]

    handle = None
    password = ""
    if _handle_permitido(entrada):
        handle_plan = _handle_del_plan(entrada)
        if handle_plan:
            handle = handle_plan
            password = str(datos.get("password") or "")
        else:
            avisos.append("handle del plan invalido o vacio; no se cambia")

    def _paso(actual, total, paso, ok, detalle, _usuario=usuario):
        _emitir(
            callback,
            {
                "tipo": "paso",
                "usuario": _usuario,
                "paso": str(paso or ""),
                "ok": bool(ok),
                "detalle": str(detalle or "")[:400],
                "actual": int(actual or 0),
                "total": int(total or 0),
            },
        )

    def _aplicar():
        return bot.actualizar_perfil_completo(
            foto_perfil_path=foto,
            foto_portada_path=portada,
            nombre=str(entrada.get("nombre") or ""),
            bio=str(entrada.get("bio") or ""),
            ubicacion=str(entrada.get("ubicacion") or ""),
            handle=handle,
            password=password,
            dry_run=False,
            callback=_paso,
        )

    try:
        resultado = _aplicar()
    except Exception as e:
        resultado = {
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
            "pasos": [],
        }
    if not isinstance(resultado, dict):
        resultado = {
            "ok": bool(resultado),
            "error": "",
            "pasos": [],
        }

    # Anti-bot: espera al humano y reintenta UNA sola vez.
    if not resultado.get("ok"):
        detalle_err = str(
            resultado.get("error")
            or _error_bot(bot, "no se pudo completar el brandeo")
        )
        if (
            _es_anti_bot(detalle_err, bot)
            and float(esperar_captcha_seg or 0) > 0
            and not captcha_intentado
        ):
            captcha_intentado = True
            _emitir(
                callback,
                {
                    "tipo": "espera_captcha",
                    "usuario": usuario,
                    "segundos": float(esperar_captcha_seg or 0),
                },
            )
            resuelto = _esperar_anti_bot(bot, esperar_captcha_seg, cancelar)
            if resuelto:
                _guardar_sesion(bot)
                try:
                    resultado = _aplicar()
                except Exception as e:
                    resultado = {
                        "ok": False,
                        "error": f"{type(e).__name__}: {e}",
                        "pasos": [],
                    }
                if not isinstance(resultado, dict):
                    resultado = {
                        "ok": bool(resultado),
                        "error": "",
                        "pasos": [],
                    }

    if _cancelado(cancelar):
        with lock:
            resumen["cancelada"] = True
            resumen["resultados"][usuario] = _resultado(
                False, "cancelada por el usuario"
            )
        _emitir(
            callback,
            {
                "tipo": "cuenta_fin",
                "usuario": usuario,
                "ok": False,
                "detalle": "cancelada por el usuario",
            },
        )
        return "cancelada"

    # Verificacion/bloqueo -> cajon humano y omitir la cuenta.
    if not resultado.get("ok"):
        detalle_err = str(
            resultado.get("error")
            or _error_bot(bot, "no se pudo completar el brandeo")
        )
        if _es_suspension(detalle_err, bot):
            _notificar_suspension(
                usuario,
                detalle_err or "cuenta suspendida por X",
                resumen,
                lock,
                callback,
                marcar_suspendida_callback,
            )
            return "suspendida"
        motivo = _motivo_verificacion(detalle_err, bot)
        if motivo:
            with lock:
                resumen["omitidas_verificacion"] += 1
                resumen["usuarios_verificacion"].append(usuario)
            _marcar_pendiente_seguro(usuario, motivo)
            _emitir(
                callback,
                {
                    "tipo": "verificacion",
                    "usuario": usuario,
                    "motivo": motivo[:200],
                },
            )
            texto = f"verificacion requerida: {motivo[:300]}"
            if avisos:
                texto = f"{texto} | {'; '.join(avisos)}"
            with lock:
                resumen["resultados"][usuario] = _resultado(
                    False, texto, resultado.get("pasos")
                )
            _emitir(
                callback,
                {
                    "tipo": "cuenta_fin",
                    "usuario": usuario,
                    "ok": False,
                    "detalle": texto,
                },
            )
            return "verificacion"

    # Resultado real de la cuenta.
    ok = bool(resultado.get("ok"))
    pasos = resultado.get("pasos") or []
    if ok:
        texto = "perfil actualizado"
    else:
        texto = str(
            resultado.get("error")
            or _error_bot(bot, "no se pudo completar el brandeo")
        )
    if avisos:
        texto = f"{texto} | {'; '.join(avisos)}"
    with lock:
        resumen["resultados"][usuario] = _resultado(ok, texto, pasos)
        if ok:
            resumen["exitosas"] += 1
        else:
            resumen["fallidas"] += 1
    _registrar_seguro(usuario, "exito" if ok else "fallido", texto)
    _emitir(
        callback,
        {
            "tipo": "cuenta_fin",
            "usuario": usuario,
            "ok": ok,
            "detalle": texto,
        },
    )
    return "ok" if ok else "fallo"


# ---------------------------------------------------------------------------
# Contrato publico
# ---------------------------------------------------------------------------
def ejecutar_branding(
    plan,
    usuarios=None,
    fotos=None,
    portadas=None,
    usar_proxy=False,
    proxies_pais="mexico",
    esperar_captcha_seg=0,
    pausa_seg=6,
    cancelar=None,
    callback=None,
    navegadores: int = 1,
    marcar_suspendida_callback=None,
) -> dict:
    """Aplica el plan de brandeo sobre las cuentas indicadas.

    ``navegadores`` (1..4) reparte las cuentas elegibles en lotes balanceados;
    cada lote abre su propio Chrome y procesa sus cuentas en serie. ``1``
    (default) conserva el flujo secuencial historico. Los omitidos (sin sesion,
    en verificacion o suspendidos) nunca abren Chrome y se procesan primero.

    ``marcar_suspendida_callback(usuario, motivo)`` (opcional, AL FINAL) se
    llama SOLO despues de desactivar la cuenta en la BD local (best-effort:
    si el callback falla el brandeo continua). Lo usa la app para persistir la
    suspension en el panel remoto. Las cuentas suspendidas no cuentan como
    ``fallidas``: suman ``omitidas_suspendidas``/``usuarios_suspendidos`` y
    emiten el evento ``{"tipo": "suspendida", "usuario", "motivo"}``.

    Ver el docstring del modulo y ``docs/specs/mwx-branding.md``. Nunca lanza:
    los errores quedan en ``resultados[usuario]["detalle"]`` y en ``error``.
    """
    inicio = time.monotonic()
    n_navegadores = _normalizar_navegadores(navegadores)
    resumen = {
        "ok": False,
        "total": 0,
        "exitosas": 0,
        "fallidas": 0,
        "omitidas_sin_sesion": 0,
        "omitidas_verificacion": 0,
        "omitidas_suspendidas": 0,
        "usuarios_sin_sesion": [],
        "usuarios_verificacion": [],
        "usuarios_suspendidos": [],
        "resultados": {},
        "cancelada": False,
        "duracion_seg": 0.0,
        "datos_proxy_subida": 0,
        "datos_proxy_bajada": 0,
        "datos_proxy_total": 0,
        "navegadores": n_navegadores,
        "navegadores_usados": 0,
        "error": "",
    }
    lock = threading.Lock()
    try:
        # 1) Normaliza el plan y respeta el orden pedido por el llamador.
        plan_norm = {}
        if isinstance(plan, dict):
            for clave, entrada in plan.items():
                usuario = _limpiar_usuario(clave)
                if usuario and usuario.lower() not in plan_norm:
                    plan_norm[usuario.lower()] = (
                        usuario,
                        dict(entrada) if isinstance(entrada, dict) else {},
                    )
        orden = [valor[0] for valor in plan_norm.values()]
        solicitados = _normalizar_usuarios(usuarios)
        if usuarios is not None:
            orden = [
                plan_norm[usuario.lower()][0]
                for usuario in solicitados
                if usuario.lower() in plan_norm
            ]
        resumen["total"] = len(orden)
        _emitir(callback, {"tipo": "inicio", "total": len(orden)})
        if not orden:
            resumen["duracion_seg"] = round(time.monotonic() - inicio, 2)
            return resumen
        if _cancelado(cancelar):
            # Paro pedido antes de arrancar: ni BD, ni proxies, ni Chrome.
            resumen["cancelada"] = True
            resumen["duracion_seg"] = round(time.monotonic() - inicio, 2)
            return resumen

        # 2) Datos de BD (sesion/verificacion/password) y pre-vuelo de proxies.
        datos_cuentas, error_bd = _cargar_cuentas_bd(orden)
        if error_bd:
            resumen["error"] = error_bd
        elegibles = []
        omitidos = {}
        for usuario in orden:
            datos = datos_cuentas.get(usuario.lower())
            if datos is None:
                omitidos[usuario] = (
                    "sin_sesion",
                    "cuenta no encontrada en la BD",
                )
            elif bool(datos.get("activa") is False) or "suspend" in str(
                datos.get("status") or ""
            ).lower():
                omitidos[usuario] = (
                    "suspendida",
                    "cuenta suspendida/inactiva",
                )
            elif not _tiene_sesion(datos, usuario):
                omitidos[usuario] = (
                    "sin_sesion",
                    "sin auth_token/cookies_json/.pkl",
                )
            elif bool(datos.get("verificacion_pendiente")):
                omitidos[usuario] = (
                    "verificacion",
                    str(datos.get("verificacion_motivo") or "")
                    or "pendiente de verificacion humana",
                )
            else:
                elegibles.append(usuario)

        proxy_por_usuario = {}
        if usar_proxy and elegibles:
            proxy_por_usuario, error_proxy = _asignar_proxies(
                elegibles, proxies_pais or "mexico"
            )
            if error_proxy:
                # El contrato manda seguir SIN proxy, no abortar el brandeo.
                resumen["error"] = (
                    f"{resumen['error']} | {error_proxy}"
                    if resumen["error"] else error_proxy
                )
                logger.warning(
                    f"Branding: se continua sin proxy ({error_proxy})"
                )

        # 3) Omisiones primero: NO abren Chrome y llevan su indice real.
        posiciones = {
            usuario: indice for indice, usuario in enumerate(orden, start=1)
        }
        for usuario in orden:
            omitido = omitidos.get(usuario)
            if omitido is None:
                continue
            if _cancelado(cancelar):
                resumen["cancelada"] = True
                break
            _emitir(
                callback,
                {
                    "tipo": "cuenta_inicio",
                    "usuario": usuario,
                    "indice": posiciones[usuario],
                    "total": len(orden),
                },
            )
            clase, motivo = omitido
            if clase == "verificacion":
                resumen["omitidas_verificacion"] += 1
                resumen["usuarios_verificacion"].append(usuario)
                detalle = f"omitida: {motivo}" if motivo else "omitida"
            elif clase == "suspendida":
                resumen["omitidas_suspendidas"] += 1
                resumen["usuarios_suspendidos"].append(usuario)
                detalle = (
                    "omitida: cuenta suspendida/inactiva "
                    "(no se abre Chrome)"
                )
            else:
                resumen["omitidas_sin_sesion"] += 1
                resumen["usuarios_sin_sesion"].append(usuario)
                detalle = f"omitida: {motivo}" if motivo else "omitida"
            resumen["resultados"][usuario] = _resultado(False, detalle)
            _emitir(
                callback,
                {
                    "tipo": "cuenta_fin",
                    "usuario": usuario,
                    "ok": False,
                    "detalle": detalle,
                },
            )

        # 4) Un worker por lote; cada lote abre su Chrome de forma perezosa.
        elegibles_lista = [
            usuario for usuario in orden if usuario not in omitidos
        ]
        if elegibles_lista:
            if _cancelado(cancelar):
                resumen["cancelada"] = True
            else:
                from concurrent.futures import ThreadPoolExecutor

                cantidad_lotes = min(
                    n_navegadores, len(elegibles_lista)
                )
                lotes = _partir_en_lotes(
                    elegibles_lista, cantidad_lotes
                )

                def _procesar_lote(lote):
                    bot = None
                    error_driver = ""
                    iniciadas = set()
                    try:
                        for posicion_lote, usuario in enumerate(lote):
                            if _cancelado(cancelar):
                                with lock:
                                    resumen["cancelada"] = True
                                break
                            iniciadas.add(usuario)
                            _emitir(
                                callback,
                                {
                                    "tipo": "cuenta_inicio",
                                    "usuario": usuario,
                                    "indice": posiciones[usuario],
                                    "total": len(orden),
                                },
                            )

                            # Driver de ESTE lote que no se pudo iniciar.
                            if error_driver:
                                detalle = f"sin navegador: {error_driver}"
                                with lock:
                                    resumen["fallidas"] += 1
                                    resumen["resultados"][usuario] = _resultado(
                                        False, detalle
                                    )
                                _registrar_seguro(usuario, "fallido", detalle)
                                _emitir(
                                    callback,
                                    {
                                        "tipo": "cuenta_fin",
                                        "usuario": usuario,
                                        "ok": False,
                                        "detalle": detalle,
                                    },
                                )
                                continue

                            # Primer trabajo del lote: crear y preparar Chrome.
                            if bot is None:
                                try:
                                    bot = _crear_bot(usuario)
                                except Exception as e:
                                    error_driver = (
                                        f"no se pudo crear TwitterBot: {e}"
                                    )
                                    logger.error(f"Branding: {error_driver}")
                                else:
                                    try:
                                        inicio_ok = bool(
                                            bot.iniciar_driver(
                                                proxy_dinamico=bool(usar_proxy)
                                            )
                                        )
                                    except Exception as e:
                                        inicio_ok = False
                                        logger.error(
                                            f"Branding: iniciar_driver lanzo: {e}"
                                        )
                                    if inicio_ok:
                                        with lock:
                                            resumen["navegadores_usados"] += 1
                                    else:
                                        error_driver = _error_bot(
                                            bot, "no se pudo iniciar Chrome"
                                        )
                                        logger.error(
                                            f"Branding: {error_driver}"
                                        )
                                if not error_driver:
                                    # Deja las cookies sin navegar; si falla,
                                    # `cambiar_cuenta`/`actualizar_perfil` la
                                    # reportan.
                                    preparar = getattr(
                                        bot, "preparar_sesion_cdp", None
                                    )
                                    if callable(preparar):
                                        try:
                                            preparar()
                                        except Exception as e:
                                            logger.debug(
                                                "Branding: "
                                                f"preparar_sesion_cdp fallo: {e}"
                                            )
                                if error_driver:
                                    detalle = f"sin navegador: {error_driver}"
                                    with lock:
                                        resumen["fallidas"] += 1
                                        resumen["resultados"][usuario] = (
                                            _resultado(False, detalle)
                                        )
                                    _registrar_seguro(
                                        usuario, "fallido", detalle
                                    )
                                    _emitir(
                                        callback,
                                        {
                                            "tipo": "cuenta_fin",
                                            "usuario": usuario,
                                            "ok": False,
                                            "detalle": detalle,
                                        },
                                    )
                                    continue

                            entrada = plan_norm.get(
                                usuario.lower(), (usuario, {})
                            )[1]
                            datos = datos_cuentas.get(usuario.lower()) or {}
                            proxy = (
                                proxy_por_usuario.get(usuario, "")
                                if usar_proxy else ""
                            )
                            estado = _procesar_cuenta(
                                bot,
                                usuario,
                                entrada,
                                datos,
                                fotos,
                                portadas,
                                proxy,
                                esperar_captcha_seg,
                                cancelar,
                                callback,
                                resumen,
                                lock,
                                marcar_suspendida_callback=(
                                    marcar_suspendida_callback
                                ),
                            )
                            if estado == "cancelada":
                                break

                            # Pausa por navegador SOLO entre cuentas del lote.
                            if posicion_lote < len(lote) - 1:
                                if _cancelado(cancelar):
                                    with lock:
                                        resumen["cancelada"] = True
                                    break
                                _dormir(pausa_seg, cancelar)
                    except Exception as e:
                        # Un lote nunca tumba la campana: sus cuentas restantes
                        # se marcan como fallidas y los demas lotes siguen.
                        logger.error(f"Branding: lote inesperado fallo: {e}")
                        detalle = (
                            "error inesperado del lote: "
                            f"{type(e).__name__}: {e}"
                        )
                        for usuario in lote:
                            with lock:
                                ya = usuario in resumen["resultados"]
                            if ya:
                                continue
                            if usuario not in iniciadas:
                                iniciadas.add(usuario)
                                _emitir(
                                    callback,
                                    {
                                        "tipo": "cuenta_inicio",
                                        "usuario": usuario,
                                        "indice": posiciones[usuario],
                                        "total": len(orden),
                                    },
                                )
                            with lock:
                                resumen["fallidas"] += 1
                                resumen["resultados"][usuario] = _resultado(
                                    False, detalle
                                )
                            _registrar_seguro(usuario, "fallido", detalle)
                            _emitir(
                                callback,
                                {
                                    "tipo": "cuenta_fin",
                                    "usuario": usuario,
                                    "ok": False,
                                    "detalle": detalle,
                                },
                            )
                    finally:
                        if bot is not None:
                            with lock:
                                _acumular_datos_proxy(bot, resumen)
                            try:
                                cerrar = getattr(bot, "cerrar", None)
                                if callable(cerrar):
                                    cerrar()
                            except Exception as e:
                                logger.debug(
                                    "Branding: error cerrando el navegador: "
                                    f"{e}"
                                )

                with ThreadPoolExecutor(max_workers=len(lotes)) as ejecutor:
                    list(ejecutor.map(_procesar_lote, lotes))

        # 5) Resumen final.
        resumen["ok"] = bool(
            not resumen["cancelada"]
            and resumen["fallidas"] == 0
            and resumen["exitosas"] > 0
        )
        resumen["duracion_seg"] = round(time.monotonic() - inicio, 2)
        return resumen
    except Exception as e:
        # Red de seguridad: el contrato exige que nunca lance.
        logger.error(f"Branding: error inesperado: {e}")
        resumen["error"] = str(resumen.get("error") or "") or (
            f"error inesperado: {type(e).__name__}: {e}"
        )
        resumen["duracion_seg"] = round(time.monotonic() - inicio, 2)
        resumen["ok"] = False
        return resumen
    finally:
        try:
            _emitir(callback, {"tipo": "fin", "resumen": resumen})
        except Exception:
            pass


__all__ = ["ejecutar_branding"]
