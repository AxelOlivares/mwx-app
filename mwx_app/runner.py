# -*- coding: utf-8 -*-
"""Orquestador de la campana local del ejecutable MWX APP.

Reutiliza `activaciones.local.ejecutar_campana_local` (import perezoso) y se
encarga de lo propio del ejecutable: inyectar el token de sesion como clave
del proxy OpenAI, descargar las imagenes del administrador, aplicar los
ajustes permitidos y enviar los eventos de inicio/fin.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from mwx_app import store
from mwx_app.api_client import MWXClient
from mwx_app.config import dir_datos, machine_id, normalizar_url_api, ruta_datos

ejecutar_campana_local = None

_EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def _cargar_ejecutor():
    """Resuelve el motor local una sola vez (monkeypatcheable en tests)."""
    global ejecutar_campana_local
    if ejecutar_campana_local is None:
        from activaciones.local import ejecutar_campana_local as funcion

        ejecutar_campana_local = funcion
    return ejecutar_campana_local


def configurar_token(token: str, api_url: str) -> dict:
    """Apunta el SDK de OpenAI al proxy de la API usando el token de sesion."""
    token = str(token or "").strip()
    base_api = normalizar_url_api(api_url)
    base_openai = f"{base_api}/v1" if base_api else ""

    os.environ["OPENAI_API_KEY"] = token or "mwx-session"
    if base_openai:
        os.environ["OPENAI_API_BASE"] = base_openai
        os.environ["OPENAI_BASE_URL"] = base_openai
    else:
        os.environ.pop("OPENAI_API_BASE", None)
        os.environ.pop("OPENAI_BASE_URL", None)

    clave_ok = False
    base_ok = False
    try:
        from core.config import settings

        settings.openai_api_key = token or "mwx-session"
        settings.openai_api_base = base_openai
        clave_ok = str(getattr(settings, "openai_api_key", "")) == (
            token or "mwx-session"
        )
        base_ok = str(getattr(settings, "openai_api_base", "")) == base_openai
    except Exception as error:
        logger.debug(f"MWX APP: no se pudo ajustar settings de OpenAI: {error}")

    return {
        "api_key": token,
        "api_base": base_openai,
        "settings_api_key": clave_ok,
        "settings_api_base": base_ok,
    }


def limpiar_token() -> None:
    """Quita el token de sesion del proceso (al cerrar sesion)."""
    configurar_token("", "")


def _entero(valor: Any, defecto: int, minimo: int, maximo: int) -> int:
    try:
        numero = int(float(str(valor).strip()))
    except (TypeError, ValueError):
        numero = defecto
    return max(minimo, min(maximo, numero))


def _booleano(valor: Any, defecto: bool = True) -> bool:
    """bool tolerante (None -> `defecto`; acepta bool, 0/1 y si/no/true/false)."""
    if valor is None:
        return bool(defecto)
    if isinstance(valor, str):
        texto = valor.strip().lower()
        if texto in ("1", "true", "si", "sí", "yes", "on"):
            return True
        if texto in ("0", "false", "no", "off", ""):
            return False
        return bool(defecto)
    return bool(valor)


_ROLES_REPARTO = ("hashtags", "cita", "rt", "comentario", "like")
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


def _normalizar_reparto_modo(valor: Any) -> str:
    """'porcentaje' o 'numero' (default 'numero')."""
    texto = str(valor or "").strip().lower()
    if "porcent" in texto or "%" in texto or "percent" in texto:
        return "porcentaje"
    return "numero"


def _normalizar_conteo_reparto(valor: Any) -> dict:
    """Dict {rol: entero>0} desde dict o JSON (descarta roles invalidos)."""
    datos = valor
    if isinstance(datos, str):
        try:
            datos = json.loads(datos)
        except Exception:
            datos = {}
    if not isinstance(datos, dict):
        return {}
    salida: dict = {}
    for clave, cantidad in datos.items():
        rol = _ALIAS_REPARTO.get(str(clave or "").strip().lower())
        if not rol:
            continue
        try:
            numero = int(cantidad)
        except (TypeError, ValueError):
            continue
        if numero > 0:
            salida[rol] = min(100, numero)
    return {rol: salida[rol] for rol in _ROLES_REPARTO if rol in salida}


def _repartir_porcentajes(conteo: dict, total: int) -> dict:
    """Reparte `total` acciones segun pesos/porcentajes (resto mayor)."""
    try:
        total = max(0, int(total))
    except (TypeError, ValueError):
        total = 0
    pesos = []
    for rol, valor in (conteo or {}).items():
        try:
            peso = float(valor)
        except (TypeError, ValueError):
            peso = 0.0
        if peso > 0:
            pesos.append((rol, peso))
    suma = sum(peso for _, peso in pesos)
    if total <= 0 or suma <= 0:
        return {}
    crudos = [(rol, total * peso / suma) for rol, peso in pesos]
    base = {rol: int(valor) for rol, valor in crudos}
    restante = total - sum(base.values())
    orden = sorted(
        crudos, key=lambda par: (par[1] - int(par[1])), reverse=True
    )
    for indice in range(max(0, restante)):
        base[orden[indice % len(orden)][0]] += 1
    return {rol: n for rol, n in base.items() if n > 0}


def _entero_resumen(resumen: dict, clave: str) -> Optional[int]:
    """Entero de un campo del resumen del motor (None si no viene)."""
    if not isinstance(resumen, dict) or clave not in resumen:
        return None
    try:
        return int(resumen.get(clave))
    except (TypeError, ValueError):
        return None


def _lista_usuarios(usuarios: Any) -> list:
    if usuarios is None:
        return []
    if isinstance(usuarios, str):
        crudos = [usuarios]
    else:
        try:
            crudos = list(usuarios)
        except TypeError:
            crudos = [usuarios]
    salida, vistos = [], set()
    for crudo in crudos:
        if isinstance(crudo, dict):
            crudo = crudo.get("usuario") or crudo.get("username") or ""
        usuario = str(crudo or "").strip().lstrip("@")
        if not usuario:
            continue
        clave = usuario.lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(usuario)
    return salida


def _lista_imagenes(valor: Any) -> list:
    if valor is None:
        return []
    if isinstance(valor, (list, tuple)):
        return list(valor)
    return [valor]


def _carpeta_imagenes() -> Path:
    """Carpeta temporal de la app (``DATA_DIR/temp``)."""
    return Path(dir_datos()) / "temp"


def _extension(nombre: str) -> str:
    sufijo = Path(str(nombre or "")).suffix.lower()
    return sufijo if sufijo in _EXTENSIONES_IMAGEN else ".jpg"


def _descargar_imagenes(
    cliente: Any, token: str, imagenes: Any
) -> list:
    """Descarga las imagenes de la campana; las que fallen se omiten."""
    rutas: list = []
    carpeta = _carpeta_imagenes()
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
    except OSError:
        return rutas

    for indice, item in enumerate(_lista_imagenes(imagenes)[:20], start=1):
        if isinstance(item, dict):
            nombre = item.get("nombre") or item.get("name") or ""
        else:
            nombre = item
        nombre = str(nombre or "").strip()
        if not nombre:
            continue
        try:
            contenido = cliente.descargar_imagen(token, nombre)
        except Exception as error:
            logger.warning(f"MWX APP: no se pudo descargar la imagen {nombre}: {error}")
            continue
        if not contenido:
            continue
        destino = carpeta / f"mwx_img_{indice}{_extension(nombre)}"
        try:
            destino.write_bytes(contenido)
            rutas.append(str(destino))
        except OSError as error:
            logger.warning(f"MWX APP: no se pudo guardar {destino}: {error}")
    return rutas


def _imagenes_locales(imagenes: Any) -> list:
    rutas = []
    for item in _lista_imagenes(imagenes):
        ruta = str(item or "").strip()
        try:
            if ruta and os.path.isfile(ruta):
                rutas.append(ruta)
        except OSError:
            continue
    return rutas


def _enviar_evento(
    cliente: Any, token: str, tipo: str, detalle: str = ""
) -> bool:
    if cliente is None or not token:
        return False
    try:
        cliente.evento(token, tipo, detalle)
        return True
    except Exception:
        return False


def _evento_async(
    cliente: Any, token: str, tipo: str, detalle: str = ""
) -> None:
    hilo = threading.Thread(
        target=_enviar_evento,
        args=(cliente, token, tipo, detalle),
        daemon=True,
    )
    hilo.start()


_ARCHIVO_REPORTES_PENDIENTES = "mwx_reportes_pendientes.json"
_REPORTES_LOCK = threading.Lock()
_REPORTES_ENVIO_LOCK = threading.Lock()
_MAX_REPORTES_PENDIENTES = 50


def _ruta_reportes_pendientes():
    return ruta_datos(_ARCHIVO_REPORTES_PENDIENTES)


def _leer_reportes_pendientes() -> list:
    try:
        datos = json.loads(
            Path(_ruta_reportes_pendientes()).read_text(encoding="utf-8")
        )
        return [item for item in datos if isinstance(item, dict)] if isinstance(datos, list) else []
    except (OSError, ValueError, TypeError):
        return []


def _guardar_reportes_pendientes(pendientes: list) -> bool:
    ruta = Path(_ruta_reportes_pendientes())
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + ".tmp")
        temporal.write_text(
            json.dumps(pendientes[-_MAX_REPORTES_PENDIENTES:], ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporal, ruta)
        return True
    except OSError:
        return False


def _mismo_campana(item: dict, campana_id: str) -> bool:
    return str((item or {}).get("campana_id") or "") == str(campana_id or "")


def _enviar_reportes_pendientes(cliente: Any, token: str) -> None:
    """Envía los reportes locales pendientes (best-effort, uno por vuelta)."""
    if cliente is None or not token:
        return
    if not _REPORTES_ENVIO_LOCK.acquire(blocking=False):
        return
    try:
        while True:
            with _REPORTES_LOCK:
                pendientes = _leer_reportes_pendientes()
                if not pendientes:
                    return
                item = pendientes[0]
                _guardar_reportes_pendientes(pendientes[1:])
            try:
                resultado = cliente.registrar_campana(token, item)
            except Exception:
                resultado = {"ok": False}
            if isinstance(resultado, dict) and resultado.get("ok"):
                continue
            with _REPORTES_LOCK:
                actuales = _leer_reportes_pendientes()
                if not any(
                    _mismo_campana(actual, item.get("campana_id"))
                    for actual in actuales
                ):
                    actuales.append(item)
                    _guardar_reportes_pendientes(actuales)
            return
    finally:
        _REPORTES_ENVIO_LOCK.release()


def flush_reportes_pendientes(cliente: Any, token: str) -> None:
    """Lanza el envío de reportes pendientes sin bloquear la interfaz."""
    if cliente is None or not str(token or "").strip():
        return
    threading.Thread(
        target=_enviar_reportes_pendientes,
        args=(cliente, token),
        daemon=True,
    ).start()


def _encolar_reporte_campana(
    cliente: Any, token: str, payload: dict
) -> None:
    """Guarda el reporte ANTES de enviarlo; si falla, queda para el próximo."""
    if (
        not isinstance(payload, dict)
        or cliente is None
        or not str(token or "").strip()
        or not callable(getattr(cliente, "registrar_campana", None))
    ):
        return
    campana_id = str(payload.get("campana_id") or "")
    with _REPORTES_LOCK:
        pendientes = [
            item
            for item in _leer_reportes_pendientes()
            if not _mismo_campana(item, campana_id)
        ]
        pendientes.append(payload)
        _guardar_reportes_pendientes(pendientes)
    flush_reportes_pendientes(cliente, token)


def _payload_reporte_campana(
    campana_id: str,
    resumen: dict,
    inicio: datetime,
    fin: datetime,
) -> dict:
    acciones = []
    eventos = resumen.get("eventos_reporte") or resumen.get("eventos") or []
    for indice, evento in enumerate(eventos):
        if not isinstance(evento, dict) or not bool(evento.get("ok")):
            continue
        acciones.append(
            {
                "cuenta": str(evento.get("usuario") or "")[:100],
                "rol": str(evento.get("rol") or "")[:40],
                "ok": True,
                "url": str(evento.get("url") or "")[:4000],
                "detalle": str(evento.get("detalle") or "")[:500],
                "hora": str(evento.get("hora") or "")[:60],
                "indice": int(indice),
            }
        )
    claves = (
        "exitosas",
        "fallidas",
        "omitidas",
        "planificadas",
        "hechas",
        "total_esperado",
        "cancelada",
        "navegadores",
        "navegadores_usados",
        "cuentas_seleccionadas",
        "por_rol",
        "segundos",
        "motivo",
    )
    resumen_limpio = {}
    for clave in claves:
        if clave not in resumen:
            continue
        valor = resumen.get(clave)
        try:
            json.dumps(valor)
        except (TypeError, ValueError):
            continue
        resumen_limpio[clave] = valor
    return {
        "campana_id": campana_id,
        "machine_id": machine_id(),
        "inicio": inicio.isoformat(timespec="seconds"),
        "fin": fin.isoformat(timespec="seconds"),
        "resumen": resumen_limpio,
        "acciones": acciones,
    }


_ARCHIVO_BACKFILL = "mwx_backfill_reportes.json"


def _backfill_hecho() -> bool:
    try:
        datos = json.loads(
            Path(ruta_datos(_ARCHIVO_BACKFILL)).read_text(encoding="utf-8")
        )
        return bool(isinstance(datos, dict) and datos.get("done"))
    except (OSError, ValueError, TypeError):
        return False


def _marcar_backfill() -> None:
    try:
        ruta = Path(ruta_datos(_ARCHIVO_BACKFILL))
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(
            json.dumps(
                {"done": True, "fecha": datetime.utcnow().isoformat()},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass


def _es_exito(estado: str) -> bool:
    return str(estado or "").strip().lower() in ("exito", "exitoso", "ok")


def sincronizar_historial_local(
    cliente: Any, token: str, dias: int = 7
) -> dict:
    """Sube al servidor las acciones locales recientes (una sola vez).

    Sirve para recuperar campañas ejecutadas antes de esta versión. Lee
    `registro_acciones` de la SQLite local, agrupa por huecos de 60 min y
    encola un reporte por grupo. Se marca como hecho en
    ``mwx_backfill_reportes.json``. Nunca lanza.
    """
    if (
        cliente is None
        or not str(token or "").strip()
        or not callable(getattr(cliente, "registrar_campana", None))
    ):
        return {"ok": False, "motivo": "sin sesión"}
    if _backfill_hecho():
        return {"ok": True, "omitido": True, "campanas": 0}

    try:
        from core.database import get_db_session
        from core.models import RegistroAccion

        desde = datetime.utcnow() - timedelta(days=max(1, int(dias or 7)))
        with get_db_session() as db:
            filas = (
                db.query(RegistroAccion)
                .filter(RegistroAccion.fecha >= desde)
                .order_by(RegistroAccion.fecha.asc(), RegistroAccion.id.asc())
                .all()
            )
            registros = [
                {
                    "usuario": str(fila.usuario or ""),
                    "tipo": str(fila.tipo or ""),
                    "estado": str(fila.estado or ""),
                    "url": str(fila.url_publicacion or ""),
                    "detalle": str(fila.detalle or ""),
                    "fecha": fila.fecha,
                }
                for fila in filas
            ]
    except Exception:
        return {"ok": False, "motivo": "no se pudo leer el historial local"}

    grupos: list = []
    actual: list = []
    previa = None
    for registro in registros:
        fecha = registro.get("fecha")
        if (
            previa is not None
            and fecha is not None
            and (fecha - previa).total_seconds() > 3600
        ):
            if actual:
                grupos.append(actual)
            actual = []
        actual.append(registro)
        if fecha is not None:
            previa = fecha
    if actual:
        grupos.append(actual)

    campanas = 0
    for grupo in grupos:
        exitos = [r for r in grupo if _es_exito(r.get("estado"))]
        if not exitos:
            continue
        fechas = [r["fecha"] for r in grupo if r.get("fecha") is not None]
        inicio = min(fechas) if fechas else datetime.utcnow()
        fin = max(fechas) if fechas else datetime.utcnow()
        firma = hashlib.sha1(
            "|".join(
                f"{r.get('usuario')}|{r.get('tipo')}|{r.get('url')}|"
                f"{r.get('fecha')}"
                for r in exitos
            ).encode("utf-8", "ignore")
        ).hexdigest()[:10]
        campana_id = f"local-{int(inicio.timestamp())}-{firma}"
        acciones = [
            {
                "cuenta": str(r.get("usuario") or "")[:100],
                "rol": str(r.get("tipo") or "")[:40],
                "ok": True,
                "url": str(r.get("url") or "")[:4000],
                "detalle": str(r.get("detalle") or "")[:500],
                "hora": (
                    r["fecha"].isoformat(timespec="seconds")
                    if r.get("fecha")
                    else ""
                ),
                "indice": indice,
            }
            for indice, r in enumerate(exitos)
        ]
        payload = {
            "campana_id": campana_id,
            "machine_id": machine_id(),
            "inicio": inicio.isoformat(timespec="seconds"),
            "fin": fin.isoformat(timespec="seconds"),
            "resumen": {
                "exitosas": len(exitos),
                "fallidas": len(grupo) - len(exitos),
                "omitidas": 0,
                "planificadas": len(grupo),
                "hechas": len(grupo),
                "navegadores_usados": 1,
                "origen": "historial_local",
            },
            "acciones": acciones,
        }
        _encolar_reporte_campana(cliente, token, payload)
        campanas += 1

    _marcar_backfill()
    return {"ok": True, "campanas": campanas, "acciones": sum(
        1 for g in grupos for r in g if _es_exito(r.get("estado"))
    )}


def _normalizar_tier_payload(valor: Any) -> str:
    """Tier normalizado del payload ("tier1"/"tier2"/"tier3"/"")."""
    try:
        from core.tiers import normalizar_tier

        return normalizar_tier(valor)
    except Exception:
        texto = str(valor or "").strip().lower()
        for clave in ("tier1", "tier2", "tier3"):
            if texto == clave or texto.startswith(clave):
                return clave
        return ""


def _cookies_json_payload_con_contenido(cookies_json: Any) -> bool:
    """True si `cookies_json` trae contenido (mismo criterio que el motor)."""
    try:
        if cookies_json is None:
            return False
        if isinstance(cookies_json, str):
            crudo = cookies_json.strip()
            if not crudo or crudo.lower() in ("[]", "{}", "null", "none"):
                return False
            try:
                return bool(json.loads(crudo))
            except (TypeError, ValueError):
                return True
        return bool(cookies_json)
    except Exception:
        return False


def _payload_tiene_sesion(cuenta: dict) -> bool:
    """Sesion segun el payload: auth_token no vacio o cookies_json con datos."""
    try:
        if str(cuenta.get("auth_token") or "").strip():
            return True
        return _cookies_json_payload_con_contenido(cuenta.get("cookies_json"))
    except Exception:
        return False


def diagnostico_cuentas(
    perfil: dict, permitir_pausadas: bool = False
) -> dict:
    """Diagnostico PURO de las cuentas del perfil (sin BD ni red).

    A partir de ``perfil["cuentas"]`` y ``perfil["campana"]`` calcula cuantas
    cuentas puede usar el modo local y por que se omite el resto:

    * ``usadas``: activas, con sesion, no pausadas (salvo
      ``permitir_pausadas``), sin verificacion pendiente y con al menos un rol
      local posible (Tier 1/sin tier con material o URLs; Tier 2 y Tier 3 solo
      si hay URLs para citas/RT).
    * listas de usuarios omitidos: ``sin_sesion``, ``pausadas``,
      ``verificacion``, ``inactivas`` y ``tier`` (sin rol por tier/material).
    * ``por_tier``: conteo de TODAS las cuentas del payload por tier
      (``t1``/``t2``/``t3``/``sin``).

    Nunca lanza: ante un payload raro devuelve el diagnostico en ceros."""
    salida: dict = {
        "ok": True,
        "total": 0,
        "usadas": 0,
        "sin_sesion": [],
        "pausadas": [],
        "verificacion": [],
        "inactivas": [],
        "tier": [],
        "por_tier": {"t1": 0, "t2": 0, "t3": 0, "sin": 0},
        "roles": [],
    }
    try:
        datos = perfil if isinstance(perfil, dict) else {}
        cuentas = datos.get("cuentas") or []
        if not isinstance(cuentas, (list, tuple)):
            cuentas = []
        campana = datos.get("campana") or {}
        if not isinstance(campana, dict):
            campana = {}

        urls = campana.get("urls") or []
        if isinstance(urls, str):
            urls = [urls]
        try:
            tiene_urls = any(
                str(url or "").strip() for url in list(urls)
            )
        except TypeError:
            tiene_urls = False

        hashtags = campana.get("hashtags") or []
        if isinstance(hashtags, str):
            tiene_hashtags = bool(hashtags.strip())
        else:
            try:
                tiene_hashtags = any(
                    str(tag or "").strip() for tag in list(hashtags)
                )
            except TypeError:
                tiene_hashtags = bool(hashtags)
        tiene_material = bool(
            tiene_hashtags
            or str(campana.get("contexto") or "").strip()
            or str(campana.get("narrativa") or "").strip()
        )
        if tiene_urls and tiene_material:
            roles = ["hashtags", "cita"]
        elif tiene_urls:
            roles = ["cita"]
        elif tiene_material:
            roles = ["hashtags"]
        else:
            roles = []
        salida["roles"] = list(roles)

        por_tier = {"t1": 0, "t2": 0, "t3": 0, "sin": 0}
        for cuenta in cuentas:
            if not isinstance(cuenta, dict):
                continue
            usuario = str(cuenta.get("usuario") or "").strip()
            if not usuario:
                continue
            salida["total"] += 1
            tier = _normalizar_tier_payload(cuenta.get("tier_calidad"))
            por_tier[
                {"tier1": "t1", "tier2": "t2", "tier3": "t3"}.get(tier, "sin")
            ] += 1

            if not _booleano(cuenta.get("activa"), True):
                salida["inactivas"].append(usuario)
                continue
            if not _payload_tiene_sesion(cuenta):
                salida["sin_sesion"].append(usuario)
                continue
            if _booleano(cuenta.get("verificacion_pendiente"), False):
                salida["verificacion"].append(usuario)
                continue
            if not permitir_pausadas and _booleano(
                cuenta.get("pausada_activacion"), False
            ):
                salida["pausadas"].append(usuario)
                continue

            if tier == "tier3":
                permitidos = ["rt"] if "cita" in roles else []
            elif tier == "tier2":
                permitidos = ["cita"] if "cita" in roles else []
            else:
                permitidos = list(roles)
            if not permitidos:
                salida["tier"].append(usuario)
                continue
            salida["usadas"] += 1

        salida["por_tier"] = por_tier
    except Exception:
        return salida
    return salida


def _diagnostico_navegadores(config: dict, resumen: dict, usuarios: list) -> dict:
    """Explica por que se usaron menos navegadores que los solicitados."""
    solicitados = int(config.get("navegadores") or 1)
    panel = int(config.get("navegadores_panel") or solicitados)
    origen = str(config.get("navegadores_origen") or "panel")
    usados = _entero_resumen(resumen, "navegadores_usados")
    # Cuentas que el motor REALMENTE selecciono (el payload puede traer mas).
    seleccionadas = _entero_resumen(resumen, "cuentas_seleccionadas")
    if seleccionadas is None:
        try:
            seleccionadas = len(list(usuarios or []))
        except TypeError:
            seleccionadas = 0
    salida: dict = {
        "navegadores_solicitados": solicitados,
        "navegadores_aviso": "",
    }
    if usados is not None:
        salida["navegadores_usados"] = usados
    if solicitados <= 1 and not (origen == "ajustes" and panel > 1):
        return salida
    if usados == 0:
        aviso = (
            "No se pudo abrir ningún Chrome: revisa Chrome instalado / "
            "chromedriver / RAM."
        )
    elif origen == "ajustes" and solicitados != panel:
        aviso = (
            f"El equipo tiene ajustes locales guardados ({solicitados} "
            f"navegador(es)); el panel dice {panel}. Usa «Usar configuración "
            "del panel» en Ajustes."
        )
    elif usados is None:
        if str(resumen.get("error") or "").strip():
            aviso = ""
        else:
            aviso = (
                "La versión del motor no reporta navegadores; actualiza el "
                "ejecutable."
            )
    elif usados < solicitados and seleccionadas < solicitados:
        aviso = (
            f"Solo hay {seleccionadas} cuenta(s) activa(s) asignada(s); se "
            "abrirá 1 Chrome por cuenta disponible. Asigna más cuentas al "
            "usuario."
        )
    elif usados < solicitados:
        aviso = (
            f"Se solicitaron {solicitados} navegadores pero solo se usaron "
            f"{usados}. Revisa RAM/CPU o baja los navegadores."
        )
    else:
        aviso = ""
    if aviso:
        salida["navegadores_aviso"] = aviso
    return salida


def config_efectiva(perfil: dict, ajustes: Optional[dict]) -> dict:
    campana = (perfil or {}).get("campana") or {}
    permitir = bool(campana.get("permitir_ajustes"))
    ajustes = ajustes if (permitir and isinstance(ajustes, dict)) else {}

    acciones = _entero(
        ajustes.get("acciones_por_cuenta", campana.get("acciones_por_cuenta", 10)),
        10,
        1,
        49,
    )
    pausa = _entero(
        ajustes.get("pausa_seg", campana.get("pausa_seg", 2)), 2, 0, 300
    )
    duracion = _entero(
        ajustes.get("duracion_min", campana.get("duracion_min", 60)),
        60,
        1,
        180,
    )
    limite = _entero(
        ajustes.get("limite_dia", campana.get("limite_dia", 49)), 49, 1, 49
    )
    navegadores_panel = _entero(campana.get("navegadores", 1), 1, 1, 3)
    if "navegadores" in ajustes:
        navegadores = _entero(
            ajustes.get("navegadores"), navegadores_panel, 1, 3
        )
        navegadores_origen = "ajustes"
    else:
        navegadores = navegadores_panel
        navegadores_origen = "panel"

    sin_imagenes_panel = _booleano(campana.get("sin_imagenes"), True)
    if "sin_imagenes" in ajustes:
        sin_imagenes = _booleano(
            ajustes.get("sin_imagenes"), sin_imagenes_panel
        )
        sin_imagenes_origen = "ajustes"
    else:
        sin_imagenes = sin_imagenes_panel
        sin_imagenes_origen = "panel"

    hashtags = campana.get("hashtags") or []
    if isinstance(hashtags, str):
        hashtags_texto = hashtags.strip()
    else:
        try:
            hashtags_texto = " ".join(
                str(tag or "").strip() for tag in hashtags if str(tag or "").strip()
            )
        except TypeError:
            hashtags_texto = str(hashtags).strip()

    urls = campana.get("urls") or []
    if isinstance(urls, str):
        urls = [urls]

    # Reparto de acciones por cuenta configurado por el coordinador.
    reparto_modo = _normalizar_reparto_modo(campana.get("reparto_modo"))
    conteo_crudo = _normalizar_conteo_reparto(campana.get("conteo_por_rol"))
    conteo_efectivo: dict = {}
    if reparto_modo == "porcentaje":
        if conteo_crudo:
            conteo_efectivo = _repartir_porcentajes(conteo_crudo, acciones)
    elif conteo_crudo:
        total_num = sum(conteo_crudo.values())
        if total_num > 0:
            if total_num > 49:
                conteo_efectivo = _repartir_porcentajes(conteo_crudo, 49)
            else:
                conteo_efectivo = dict(conteo_crudo)
            acciones = sum(conteo_efectivo.values())
    imagenes_por_cuenta = _entero(
        campana.get("imagenes_por_cuenta", -1), -1, -1, 49
    )
    probabilidad_imagen = _entero(
        campana.get("probabilidad_imagen", 100), 100, 0, 100
    )
    if reparto_modo == "porcentaje":
        imagenes_por_cuenta = -1

    return {
        "permitir_ajustes": permitir,
        "acciones_por_cuenta": acciones,
        "pausa_seg": pausa,
        "duracion_min": duracion,
        "limite_dia": limite,
        "hashtags": hashtags_texto,
        "contexto": str(campana.get("contexto") or ""),
        "narrativa": str(campana.get("narrativa") or ""),
        "texto_base": str(campana.get("texto_base") or ""),
        "urls": [str(url).strip() for url in urls if str(url or "").strip()],
        "imagenes": campana.get("imagenes") or [],
        "navegadores": navegadores,
        "navegadores_origen": navegadores_origen,
        "navegadores_panel": navegadores_panel,
        "sin_imagenes": sin_imagenes,
        "sin_imagenes_origen": sin_imagenes_origen,
        "reparto_modo": reparto_modo,
        "conteo_por_rol": conteo_efectivo,
        "imagenes_por_cuenta": imagenes_por_cuenta,
        "probabilidad_imagen": probabilidad_imagen,
    }


def ejecutar_campana(
    perfil: dict,
    token: str,
    api_url: str,
    ajustes: Optional[dict] = None,
    imagenes_extra: Optional[list] = None,
    cancelar: Optional[threading.Event] = None,
    callback: Optional[Any] = None,
    cliente: Optional[Any] = None,
    usuarios: Optional[list] = None,
) -> dict:
    """Ejecuta la campana local y devuelve el resumen del motor.

    Los ajustes solo se aplican cuando el servidor los permite
    (``permitir_ajustes``). Las imagenes del administrador se descargan a la
    carpeta temporal; si una falla, la campana sigue sin esa imagen.
    """
    perfil = perfil if isinstance(perfil, dict) else {}
    token = str(token or "").strip()
    api_url = normalizar_url_api(api_url)
    config = config_efectiva(perfil, ajustes)
    inicio_dt = datetime.utcnow()

    if usuarios is None:
        usuarios = store.sincronizar_perfil(perfil)
    usuarios = _lista_usuarios(usuarios)

    configurar_token(token, api_url)

    if cliente is None:
        cliente = MWXClient(api_url) if api_url else None
    flush_reportes_pendientes(cliente, token)

    imagenes = _descargar_imagenes(cliente, token, config["imagenes"]) if cliente else []
    if config["permitir_ajustes"]:
        for ruta in _imagenes_locales(imagenes_extra):
            if ruta not in imagenes:
                imagenes.append(ruta)

    if cancelar is None:
        cancelar = threading.Event()

    detalle_inicio = (
        f"cuentas={len(usuarios)} acciones_por_cuenta={config['acciones_por_cuenta']} "
        f"ventana={config['duracion_min']}min imagenes={len(imagenes)} "
        f"navegadores={config['navegadores']} "
        f"navegadores_origen={config['navegadores_origen']} "
        f"sin_imagenes={config['sin_imagenes']}"
    )
    if config.get("conteo_por_rol"):
        detalle_inicio += (
            f" reparto={config['conteo_por_rol']}"
            f" modo={config.get('reparto_modo')}"
        )
    if int(config.get("imagenes_por_cuenta", -1)) >= 0:
        detalle_inicio += (
            f" imagenes_por_cuenta={config['imagenes_por_cuenta']}"
        )
    elif int(config.get("probabilidad_imagen", 100)) != 100:
        detalle_inicio += (
            f" probabilidad_imagen={config['probabilidad_imagen']}"
        )
    _evento_async(cliente, token, "campana_inicio", detalle_inicio)

    resumen: dict
    try:
        ejecutor = _cargar_ejecutor()
        resumen = ejecutor(
            usuarios=usuarios,
            urls=config["urls"],
            hashtags=config["hashtags"],
            texto_base=config["texto_base"],
            contexto=config["contexto"],
            narrativa=config["narrativa"],
            imagenes=imagenes,
            probabilidad_imagen=config.get("probabilidad_imagen", 100),
            acciones_por_cuenta=config["acciones_por_cuenta"],
            duracion_min=config["duracion_min"],
            limite_dia=config["limite_dia"],
            cancelar=cancelar,
            callback=callback,
            pausa_entre_acciones_seg=config["pausa_seg"],
            capturar_url=True,
            navegadores=config["navegadores"],
            sin_imagenes=config["sin_imagenes"],
            conteo_por_rol=config.get("conteo_por_rol") or None,
            imagenes_por_cuenta=(
                int(config["imagenes_por_cuenta"])
                if int(config.get("imagenes_por_cuenta", -1)) >= 0
                else None
            ),
        )
        if not isinstance(resumen, dict):
            resumen = {
                "ok": False,
                "error": "El motor de la campaña devolvió una respuesta inesperada.",
            }
    except Exception as error:
        logger.exception(f"MWX APP: error ejecutando la campana: {error}")
        resumen = {
            "ok": False,
            "error": "No se pudo ejecutar la campaña. Inténtalo de nuevo.",
            "exitosas": 0,
            "fallidas": 0,
            "omitidas": 0,
            "planificadas": 0,
            "hechas": 0,
            "cancelada": False,
            "eventos": [],
        }

    diagnostico = _diagnostico_navegadores(config, resumen, usuarios)
    resumen["navegadores_solicitados"] = diagnostico["navegadores_solicitados"]
    if "navegadores_usados" in diagnostico:
        resumen["navegadores_usados"] = diagnostico["navegadores_usados"]
    if diagnostico.get("navegadores_aviso"):
        resumen["navegadores_aviso"] = diagnostico["navegadores_aviso"]

    detalle_fin = (
        f"exitosas={resumen.get('exitosas', 0)} "
        f"fallidas={resumen.get('fallidas', 0)} "
        f"omitidas={resumen.get('omitidas', 0)} "
        f"cancelada={bool(resumen.get('cancelada'))}"
    )
    _evento_async(cliente, token, "campana_fin", detalle_fin)
    fin_dt = datetime.utcnow()
    campana_id = uuid.uuid4().hex
    resumen["campana_id"] = campana_id
    _encolar_reporte_campana(
        cliente,
        token,
        _payload_reporte_campana(campana_id, resumen, inicio_dt, fin_dt),
    )
    return resumen
