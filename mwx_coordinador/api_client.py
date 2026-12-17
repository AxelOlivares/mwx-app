# -*- coding: utf-8 -*-
"""Cliente HTTP del ejecutable MWX COORDINADOR (`/v1/login` y `/v1/admin/*`).

Reutiliza las excepciones y mensajes de `mwx_app.api_client` y agrega los
metodos de coordinacion (usuarios, asignaciones, campana, imagenes, eventos y
releases). Nunca registra tokens, contrasenas ni cookies.
"""
from __future__ import annotations

import base64
import re
from typing import Any, Optional

import requests

from mwx_app.api_client import (
    MENSAJE_RESPUESTA,
    MENSAJE_SERVIDOR,
    MENSAJE_SERVIDOR_SIN_CONFIGURAR,
    MENSAJE_SIN_CONEXION,
    CuentaDesactivadaError,
    CredencialesError,
    DemasiadosIntentosError,
    MWXAPIError,
    MWXClient,
    ServidorError,
    SesionExpiradaError,
    SinConexionError,
    _detalle_error,
)
from mwx_coordinador import __version__ as APP_VERSION

TIMEOUT_API = 25
TIMEOUT_DESCARGA = 300
TIMEOUT_SUBIDA = 600


class CoordinadorError(MWXAPIError):
    """Error de coordinacion con mensaje listo para la interfaz."""


def _base64_bytes(datos: bytes) -> str:
    return base64.b64encode(datos).decode("ascii")


def _entero(valor, defecto: int = 0) -> int:
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return defecto


class CoordinadorClient(MWXClient):
    """Cliente de la API para el ejecutable de coordinacion."""

    def __init__(self, api_url: str, timeout: int = TIMEOUT_API, session=None):
        super().__init__(api_url, timeout=timeout, session=session)

    def _headers(self, token: str = "") -> dict:
        cabeceras = super()._headers(token)
        cabeceras["User-Agent"] = f"MWX-COORDINADOR/{APP_VERSION} (Windows)"
        return cabeceras

    # ------------------------------------------------------------------
    # Transporte
    # ------------------------------------------------------------------
    def _solicitar(
        self,
        metodo: str,
        ruta: str,
        token: str = "",
        *,
        params: Optional[dict] = None,
        cuerpo: Optional[dict] = None,
        contenido: Optional[bytes] = None,
        cabeceras: Optional[dict] = None,
        timeout: Optional[int] = None,
    ):
        if not self.api_url:
            raise SinConexionError(MENSAJE_SERVIDOR_SIN_CONFIGURAR, 0)
        headers = self._headers(token)
        if cabeceras:
            headers.update(cabeceras)
        try:
            return self._session.request(
                metodo,
                self._url(ruta),
                headers=headers,
                params=params or None,
                json=cuerpo,
                data=contenido,
                timeout=timeout or self.timeout,
            )
        except requests.Timeout:
            raise SinConexionError(MENSAJE_SIN_CONEXION, 0)
        except requests.RequestException:
            raise SinConexionError(MENSAJE_SIN_CONEXION, 0)
        except (OSError, ValueError):
            raise SinConexionError(MENSAJE_SIN_CONEXION, 0)

    def _json(
        self,
        metodo: str,
        ruta: str,
        token: str = "",
        *,
        contexto: str = "api",
        login: bool = False,
        **kwargs,
    ) -> dict:
        respuesta = self._solicitar(metodo, ruta, token, **kwargs)
        codigo = int(getattr(respuesta, "status_code", 0) or 0)
        if 200 <= codigo < 300:
            try:
                datos = respuesta.json()
            except ValueError:
                raise ServidorError(MENSAJE_RESPUESTA, codigo)
            return datos if isinstance(datos, dict) else {"ok": True, "datos": datos}
        detalle = _detalle_error(respuesta)
        bajo = detalle.lower()
        if codigo == 401:
            if login:
                raise CredencialesError()
            raise SesionExpiradaError()
        if codigo == 403:
            if "coordinador" in bajo:
                raise CoordinadorError(
                    detalle or "Esta cuenta no tiene permisos de coordinador.",
                    403,
                )
            if "desactivada" in bajo:
                raise CuentaDesactivadaError()
            raise CoordinadorError(
                detalle or "No tienes permisos para esta acción.", 403
            )
        if codigo == 429 or "demasiados intentos" in bajo:
            raise DemasiadosIntentosError()
        if codigo in (400, 404, 409, 413, 422):
            raise CoordinadorError(
                detalle or "El servidor rechazó la solicitud.", codigo
            )
        if codigo >= 500:
            raise ServidorError(detalle or MENSAJE_SERVIDOR, codigo)
        raise ServidorError(MENSAJE_RESPUESTA, codigo or 500)

    # ------------------------------------------------------------------
    # Sesion
    # ------------------------------------------------------------------
    def login(self, username: str, password: str, machine_id: str = "") -> dict:
        datos = self._json(
            "POST",
            "/v1/login",
            contexto="login",
            login=True,
            cuerpo={
                "username": username,
                "password": password,
                "machine_id": machine_id,
            },
        )
        if not datos.get("ok"):
            raise CredencialesError()
        return datos

    def verificar(self, token: str) -> dict:
        datos = self._json("GET", "/v1/admin/verificar", token)
        if not datos.get("coordinador"):
            raise CoordinadorError(
                "Esta cuenta no tiene permisos de coordinador.", 403
            )
        return datos

    # ------------------------------------------------------------------
    # Usuarios
    # ------------------------------------------------------------------
    def listar_usuarios(self, token: str) -> list:
        datos = self._json("GET", "/v1/admin/usuarios", token)
        return list(datos.get("usuarios") or [])

    def crear_usuario(
        self,
        token: str,
        username: str,
        password: str,
        nombre: str = "",
        activo: bool = True,
        es_coordinador: bool = False,
    ) -> dict:
        return self._json(
            "POST",
            "/v1/admin/usuarios",
            token,
            cuerpo={
                "username": username,
                "password": password,
                "nombre": nombre,
                "activo": bool(activo),
                "es_coordinador": bool(es_coordinador),
            },
        )

    def cambiar_estado(self, token: str, usuario_id: int, activo: bool) -> dict:
        return self._json(
            "POST",
            f"/v1/admin/usuarios/{int(usuario_id)}/estado",
            token,
            cuerpo={"activo": bool(activo)},
        )

    def resetear_password(self, token: str, usuario_id: int, password: str) -> dict:
        return self._json(
            "POST",
            f"/v1/admin/usuarios/{int(usuario_id)}/password",
            token,
            cuerpo={"password": password},
        )

    def revocar_sesiones(self, token: str, usuario_id: int) -> dict:
        return self._json(
            "POST", f"/v1/admin/usuarios/{int(usuario_id)}/revocar", token
        )

    def revocar_todas(self, token: str) -> dict:
        return self._json("POST", "/v1/admin/sesiones/revocar-todas", token)

    def cambiar_coordinador(
        self, token: str, usuario_id: int, es_coordinador: bool
    ) -> dict:
        return self._json(
            "POST",
            f"/v1/admin/usuarios/{int(usuario_id)}/coordinador",
            token,
            cuerpo={"es_coordinador": bool(es_coordinador)},
        )

    def eliminar_usuario(self, token: str, usuario_id: int) -> dict:
        return self._json(
            "DELETE", f"/v1/admin/usuarios/{int(usuario_id)}", token
        )

    # ------------------------------------------------------------------
    # Cuentas y asignaciones
    # ------------------------------------------------------------------
    def listar_cuentas(
        self,
        token: str,
        busqueda: str = "",
        seccion: str = "",
        tier: str = "",
        solo_con_sesion: bool = False,
        mostrar_pausadas: bool = False,
        incluir_ids=(),
    ) -> list:
        params: dict[str, Any] = {
            "busqueda": busqueda or "",
            "seccion": seccion or "",
            "tier": tier or "",
            "solo_con_sesion": "true" if solo_con_sesion else "false",
            "mostrar_pausadas": "true" if mostrar_pausadas else "false",
        }
        ids = [str(int(x)) for x in (incluir_ids or ())]
        if ids:
            params["incluir_ids"] = ",".join(ids)
        datos = self._json(
            "GET", "/v1/admin/cuentas", token, params=params
        )
        return list(datos.get("cuentas") or [])

    def listar_asignaciones(self, token: str, usuario_id: int) -> list:
        datos = self._json(
            "GET",
            f"/v1/admin/usuarios/{int(usuario_id)}/asignaciones",
            token,
        )
        return [int(x) for x in (datos.get("cuenta_ids") or [])]

    def guardar_asignaciones(self, token: str, usuario_id: int, cuenta_ids) -> dict:
        return self._json(
            "PUT",
            f"/v1/admin/usuarios/{int(usuario_id)}/asignaciones",
            token,
            cuerpo={"cuenta_ids": [int(x) for x in (cuenta_ids or [])]},
        )

    def asignar_seccion(self, token: str, usuario_id: int, seccion: str) -> dict:
        return self._json(
            "POST",
            f"/v1/admin/usuarios/{int(usuario_id)}/asignar-seccion",
            token,
            cuerpo={"seccion": seccion},
        )

    # ------------------------------------------------------------------
    # Campana
    # ------------------------------------------------------------------
    def obtener_config(self, token: str, usuario_id: int) -> dict:
        datos = self._json(
            "GET", f"/v1/admin/usuarios/{int(usuario_id)}/config", token
        )
        return dict(datos.get("config") or {})

    def guardar_config(self, token: str, usuario_id: int, datos_config: dict) -> dict:
        datos = self._json(
            "PUT",
            f"/v1/admin/usuarios/{int(usuario_id)}/config",
            token,
            cuerpo=datos_config or {},
        )
        return dict(datos.get("config") or {})

    def listar_imagenes(self, token: str, usuario_id: int) -> list:
        datos = self._json(
            "GET", f"/v1/admin/usuarios/{int(usuario_id)}/imagenes", token
        )
        return list(datos.get("imagenes") or [])

    def subir_imagen(
        self,
        token: str,
        usuario_id: int,
        filename: str,
        contenido: bytes,
    ) -> dict:
        return self._json(
            "POST",
            f"/v1/admin/usuarios/{int(usuario_id)}/imagenes",
            token,
            cuerpo={
                "archivos": [
                    {
                        "filename": str(filename or "imagen.png"),
                        "contenido_b64": _base64_bytes(contenido),
                    }
                ]
            },
            timeout=TIMEOUT_SUBIDA,
        )

    def descargar_imagen(self, token: str, usuario_id: int, nombre: str) -> bytes:
        from urllib.parse import quote

        respuesta = self._solicitar(
            "GET",
            f"/v1/admin/usuarios/{int(usuario_id)}/imagenes/"
            f"{quote(str(nombre), safe='')}",
            token,
            timeout=60,
        )
        codigo = int(getattr(respuesta, "status_code", 0) or 0)
        if 200 <= codigo < 300:
            return respuesta.content or b""
        raise CoordinadorError(
            _detalle_error(respuesta) or "No se pudo descargar la imagen.",
            codigo or 400,
        )

    def eliminar_imagen(self, token: str, usuario_id: int, nombre: str) -> dict:
        from urllib.parse import quote

        return self._json(
            "DELETE",
            f"/v1/admin/usuarios/{int(usuario_id)}/imagenes/"
            f"{quote(str(nombre), safe='')}",
            token,
        )

    # ------------------------------------------------------------------
    # Eventos
    # ------------------------------------------------------------------
    def listar_eventos(
        self,
        token: str,
        usuario_id: Optional[int] = None,
        tipo: str = "",
        limite: int = 50,
    ) -> list:
        params = {
            "usuario_id": int(usuario_id or 0),
            "tipo": tipo or "",
            "limite": int(limite or 50),
        }
        datos = self._json(
            "GET", "/v1/admin/eventos", token, params=params
        )
        return list(datos.get("eventos") or [])

    def tipos_evento(self, token: str) -> list:
        datos = self._json("GET", "/v1/admin/eventos/tipos", token)
        return [str(x) for x in (datos.get("tipos") or [])]

    # ------------------------------------------------------------------
    # Releases
    # ------------------------------------------------------------------
    def listar_releases(
        self,
        token: str,
        app: str = "mwx_app",
        plataforma: str = "",
        limite: int = 20,
    ) -> dict:
        datos = self._json(
            "GET",
            "/v1/admin/releases",
            token,
            params={
                "app": app or "mwx_app",
                "plataforma": plataforma or "",
                "limite": int(limite or 20),
            },
        )
        return {
            "releases": list(datos.get("releases") or []),
            "version_actual": str(datos.get("version_actual") or ""),
        }

    def descargar_release(self, token: str, version: str) -> tuple[bytes, str]:
        from urllib.parse import quote

        respuesta = self._solicitar(
            "GET",
            f"/v1/admin/releases/{quote(str(version), safe='')}/descargar",
            token,
            timeout=TIMEOUT_DESCARGA,
        )
        codigo = int(getattr(respuesta, "status_code", 0) or 0)
        if not (200 <= codigo < 300):
            raise CoordinadorError(
                _detalle_error(respuesta) or "No se pudo descargar el release.",
                codigo or 400,
            )
        contenido = respuesta.content or b""
        nombre = ""
        cabecera = ""
        try:
            cabecera = respuesta.headers.get("Content-Disposition", "") or ""
        except Exception:
            cabecera = ""
        coincidencia = re.search(
            r'filename="?([^";]+)"?', cabecera, flags=re.IGNORECASE
        )
        if coincidencia:
            nombre = coincidencia.group(1).strip()
        return contenido, nombre or f"{version}.zip"

    def publicar_release(
        self,
        token: str,
        app: str,
        version: str,
        obligatorio: bool,
        notas: str,
        filename: str,
        contenido: bytes,
    ) -> dict:
        return self._json(
            "POST",
            "/v1/admin/releases",
            token,
            params={
                "version": version,
                "obligatorio": "true" if obligatorio else "false",
                "notas": notas or "",
                "app": app or "mwx_app",
                "filename": filename or "",
            },
            contenido=contenido,
            cabeceras={"Content-Type": "application/zip"},
            timeout=TIMEOUT_SUBIDA,
        )


def mensaje_error(error: Any) -> str:
    """Mensaje en espanol listo para la interfaz (nunca lanza)."""
    if isinstance(error, MWXAPIError):
        return error.mensaje
    return "Ocurrió un problema inesperado. Inténtalo de nuevo."
