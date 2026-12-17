# -*- coding: utf-8 -*-
"""Endpoints de administracion (`/v1/admin/*`) para MWX COORDINADOR.

Reutilizan la logica de BD de `core/app_admin.py` (la misma del panel web) y
exigen un usuario del APP con permiso de coordinador (`es_coordinador` o
`MWX_COORDINADOR_USERS`). Nunca devuelven hashes, contrasenas ni cookies.
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response

from api.deps import obtener_usuario_coordinador
from api.schemas import (
    AsignacionesRequest,
    AsignarSeccionRequest,
    CoordinadorUsuarioRequest,
    EstadoUsuarioRequest,
    PasswordUsuarioRequest,
    SubirImagenesRequest,
    UsuarioAdminCreate,
)
from core import app_admin, app_releases
from core.models import AppUsuario

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_APPS_RELEASE = ("mwx_app", "branding", "coordinador")
_MAX_RELEASE_BYTES = 150 * 1024 * 1024


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    try:
        return str(valor).strip()
    except Exception:
        return ""


def _iso(valor: Any) -> str:
    try:
        if isinstance(valor, datetime):
            return valor.isoformat()
        return _texto(valor)
    except Exception:
        return ""


def _fallo(codigo: int, mensaje: str) -> HTTPException:
    return HTTPException(status_code=codigo, detail=mensaje)


def _exigir_ok(datos: dict, defecto: str = "operación no completada") -> dict:
    if isinstance(datos, dict) and datos.get("ok"):
        return datos
    mensaje = _texto((datos or {}).get("error")) or defecto
    raise _fallo(status.HTTP_400_BAD_REQUEST, mensaje)


def _usuario_o_404(usuario_id: int) -> dict:
    usuario = app_admin.obtener_usuario_app(usuario_id)
    if not usuario:
        raise _fallo(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    return usuario


def _app_clave(app: Any) -> str:
    texto = _texto(app).lower().replace("_", "-").replace(" ", "")
    if "branding" in texto:
        return "branding"
    if "coordinador" in texto:
        return "coordinador"
    return "mwx_app"


def _plataforma_clave(plataforma: Any) -> str:
    texto = _texto(plataforma).lower().replace("_", "-").replace(" ", "")
    if texto in ("", "all", "todas", "todos"):
        return ""
    if texto in ("windows", "win", "win64"):
        return "windows"
    if "arm64" in texto:
        return "mac-arm64"
    if "intel" in texto or "x86" in texto:
        return "mac-intel"
    return texto


class _ArchivoSimple:
    """Adaptador minimo (name + getbuffer) para `guardar_imagenes_mwx`."""

    def __init__(self, name: str, datos: bytes):
        self.name = name
        self._datos = datos

    def getbuffer(self) -> bytes:
        return self._datos


# ---------------------------------------------------------------------------
# Verificacion / usuarios
# ---------------------------------------------------------------------------
@router.get("/verificar")
def verificar(
    usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return {
        "ok": True,
        "coordinador": True,
        "usuario": {
            "username": _texto(usuario.username),
            "nombre": _texto(usuario.nombre),
        },
    }


@router.get("/usuarios")
def listar_usuarios(
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    filas = []
    for item in app_admin.listar_usuarios_app():
        fila = dict(item)
        fila["ultimo_acceso"] = _iso(fila.get("ultimo_acceso"))
        fila["creado"] = _iso(fila.get("creado"))
        filas.append(fila)
    return {"ok": True, "usuarios": filas}


@router.post("/usuarios")
def crear_usuario(
    datos: UsuarioAdminCreate,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    resultado = app_admin.crear_usuario_app(
        datos.username,
        datos.password,
        datos.nombre,
        datos.activo,
        datos.es_coordinador,
    )
    if not resultado.get("ok"):
        raise _fallo(
            status.HTTP_400_BAD_REQUEST,
            _texto(resultado.get("error")) or "No se pudo crear el usuario.",
        )
    return {"ok": True, "usuario_id": resultado.get("usuario_id")}


@router.post("/usuarios/{usuario_id}/estado")
def cambiar_estado(
    usuario_id: int,
    datos: EstadoUsuarioRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.cambiar_estado_usuario(usuario_id, datos.activo),
        "No se pudo cambiar el estado del usuario.",
    )


@router.post("/usuarios/{usuario_id}/password")
def resetear_password(
    usuario_id: int,
    datos: PasswordUsuarioRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.resetear_password_usuario(usuario_id, datos.password),
        "No se pudo cambiar la contrasena.",
    )


@router.post("/usuarios/{usuario_id}/revocar")
def revocar_sesiones(
    usuario_id: int,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.revocar_sesiones_usuario(usuario_id),
        "No se pudieron revocar las sesiones.",
    )


@router.post("/usuarios/{usuario_id}/coordinador")
def cambiar_coordinador(
    usuario_id: int,
    datos: CoordinadorUsuarioRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.cambiar_coordinador_usuario(
            usuario_id, datos.es_coordinador
        ),
        "No se pudo cambiar el permiso de coordinador.",
    )


@router.delete("/usuarios/{usuario_id}")
def eliminar_usuario(
    usuario_id: int,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.eliminar_usuario_app(usuario_id),
        "No se pudo eliminar el usuario.",
    )


@router.post("/sesiones/revocar-todas")
def revocar_todas(
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.revocar_todas_las_sesiones(),
        "No se pudieron revocar las sesiones.",
    )


# ---------------------------------------------------------------------------
# Cuentas y asignaciones
# ---------------------------------------------------------------------------
@router.get("/cuentas")
def listar_cuentas(
    busqueda: str = "",
    seccion: str = "",
    tier: str = "",
    solo_con_sesion: bool = False,
    mostrar_pausadas: bool = False,
    incluir_ids: str = "",
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    ids: list = []
    for parte in str(incluir_ids or "").split(","):
        parte = parte.strip()
        if parte:
            try:
                ids.append(int(parte))
            except ValueError:
                continue
    filas = app_admin.listar_cuentas_app(
        busqueda=busqueda,
        seccion=seccion,
        tier=tier,
        solo_con_sesion=bool(solo_con_sesion),
        mostrar_pausadas=bool(mostrar_pausadas),
        incluir_ids=tuple(ids),
    )
    return {"ok": True, "cuentas": filas}


@router.get("/usuarios/{usuario_id}/asignaciones")
def obtener_asignaciones(
    usuario_id: int,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    _usuario_o_404(usuario_id)
    return {"ok": True, "cuenta_ids": app_admin.listar_asignaciones(usuario_id)}


@router.put("/usuarios/{usuario_id}/asignaciones")
def guardar_asignaciones(
    usuario_id: int,
    datos: AsignacionesRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.guardar_asignaciones(usuario_id, datos.cuenta_ids),
        "No se pudieron guardar las asignaciones.",
    )


@router.post("/usuarios/{usuario_id}/asignar-seccion")
def asignar_seccion(
    usuario_id: int,
    datos: AsignarSeccionRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return _exigir_ok(
        app_admin.asignar_todas_seccion(usuario_id, datos.seccion),
        "No se pudieron asignar las cuentas.",
    )


# ---------------------------------------------------------------------------
# Configuracion de campana
# ---------------------------------------------------------------------------
@router.get("/usuarios/{usuario_id}/config")
def obtener_config(
    usuario_id: int,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    _usuario_o_404(usuario_id)
    return {"ok": True, "config": app_admin.obtener_config_app(usuario_id)}


@router.put("/usuarios/{usuario_id}/config")
def guardar_config(
    usuario_id: int,
    datos: dict[str, Any] = Body(default_factory=dict),
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    _usuario_o_404(usuario_id)
    resultado = app_admin.guardar_config_app(usuario_id, datos or {})
    if not resultado.get("ok"):
        raise _fallo(
            status.HTTP_400_BAD_REQUEST,
            _texto(resultado.get("error"))
            or "No se pudo guardar la configuracion.",
        )
    return {"ok": True, "config": resultado.get("config") or {}}


# ---------------------------------------------------------------------------
# Imagenes de campana
# ---------------------------------------------------------------------------
@router.get("/usuarios/{usuario_id}/imagenes")
def listar_imagenes(
    usuario_id: int,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    _usuario_o_404(usuario_id)
    imagenes = []
    for item in app_admin.listar_imagenes_admin(usuario_id):
        fila = dict(item)
        fila["creado"] = _iso(fila.get("creado"))
        imagenes.append(fila)
    return {"ok": True, "imagenes": imagenes}


@router.post("/usuarios/{usuario_id}/imagenes")
def subir_imagenes(
    usuario_id: int,
    datos: SubirImagenesRequest,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    usuario = _usuario_o_404(usuario_id)
    config = app_admin.obtener_config_app(usuario_id)
    archivos = []
    errores: list = []
    for item in datos.archivos or []:
        nombre = _texto(item.filename) or "imagen.png"
        texto = _texto(item.contenido_b64)
        if "," in texto and texto.lower().startswith("data:"):
            texto = texto.split(",", 1)[1]
        try:
            crudo = base64.b64decode(texto, validate=True)
        except (binascii.Error, ValueError):
            errores.append(f"No se pudo leer '{nombre}'.")
            continue
        if not crudo:
            errores.append(f"No se pudo leer '{nombre}'.")
            continue
        archivos.append(_ArchivoSimple(nombre, crudo))

    nombres, errores_guardado = app_admin.guardar_imagenes_mwx(
        usuario["username"],
        archivos,
        existentes=config.get("imagenes") or [],
        usuario_id=usuario_id,
    )
    if archivos:
        resultado = app_admin.guardar_config_app(
            usuario_id, {**config, "imagenes": nombres}
        )
        if not resultado.get("ok"):
            raise _fallo(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "No se pudo actualizar la configuracion con las imagenes.",
            )
        nombres = resultado.get("config", {}).get("imagenes") or nombres
    return {
        "ok": True,
        "imagenes": nombres,
        "errores": errores + errores_guardado,
    }


@router.get("/usuarios/{usuario_id}/imagenes/{nombre}")
def descargar_imagen(
    usuario_id: int,
    nombre: str,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    _usuario_o_404(usuario_id)
    datos = app_admin.leer_imagen_admin(usuario_id, nombre)
    if not datos or not datos.get("contenido"):
        raise _fallo(status.HTTP_404_NOT_FOUND, "imagen no encontrada")
    nombre_seguro = _texto(datos.get("nombre")) or "imagen"
    nombre_seguro = nombre_seguro.replace('"', "").replace("\r", "").replace("\n", "")
    return Response(
        content=datos["contenido"],
        media_type=_texto(datos.get("content_type"))
        or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{nombre_seguro}"',
            "Cache-Control": "private, max-age=60",
        },
    )


@router.delete("/usuarios/{usuario_id}/imagenes/{nombre}")
def eliminar_imagen(
    usuario_id: int,
    nombre: str,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    usuario = _usuario_o_404(usuario_id)
    return _exigir_ok(
        app_admin.eliminar_imagen_mwx(usuario_id, usuario["username"], nombre),
        "No se pudo eliminar la imagen.",
    )


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------
@router.get("/eventos")
def listar_eventos(
    usuario_id: int = 0,
    tipo: str = "",
    limite: int = 50,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    eventos = app_admin.listar_eventos_app(
        None if usuario_id <= 0 else usuario_id, tipo, limite
    )
    return {"ok": True, "eventos": eventos}


@router.get("/eventos/tipos")
def tipos_evento(
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    return {"ok": True, "tipos": app_admin.listar_tipos_evento()}


# ---------------------------------------------------------------------------
# Releases (MWX APP / MWX BRANDING / MWX COORDINADOR)
# ---------------------------------------------------------------------------
@router.get("/releases")
def listar_releases(
    app: str = "mwx_app",
    plataforma: str = "",
    limite: int = 20,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    clave = _app_clave(app)
    plataforma_clave = _plataforma_clave(plataforma)
    try:
        tope = max(1, min(int(limite or 20), 100))
    except (TypeError, ValueError):
        tope = 20
    filas = app_releases.listar_releases(100, "")
    resultado = []
    for fila in filas:
        plataforma_version = app_releases.plataforma_de_version(fila.get("version"))
        if clave == "branding":
            if plataforma_version != "branding":
                continue
        elif clave == "coordinador":
            if plataforma_version != "coordinador":
                continue
        else:
            if plataforma_version in ("branding", "coordinador"):
                continue
            if plataforma_clave and plataforma_version != plataforma_clave:
                continue
        resultado.append(fila)
        if len(resultado) >= tope:
            break
    version_actual = ""
    try:
        version_actual = app_releases.version_actual(clave)
    except Exception:
        version_actual = ""
    return {
        "ok": True,
        "app": clave,
        "releases": resultado,
        "version_actual": version_actual,
    }


@router.get("/releases/{version}/descargar")
def descargar_release(
    version: str,
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    datos = app_releases.leer_release(_texto(version))
    contenido = datos.get("contenido") or b""
    if not datos.get("disponible") or not contenido:
        raise _fallo(
            status.HTTP_404_NOT_FOUND, "actualización no disponible"
        )
    version_txt = _texto(datos.get("version"))
    clave = app_releases.plataforma_de_version(version_txt)
    nombre = _texto(datos.get("filename"))
    if not nombre:
        if clave == "branding":
            corta = version_txt[len("branding-"):] if version_txt.startswith("branding-") else version_txt
            nombre = f"MWX-BRANDING-{corta or 'release'}.zip"
        elif clave == "coordinador":
            corta = version_txt[len("coordinador-"):] if version_txt.startswith("coordinador-") else version_txt
            nombre = f"MWX-COORDINADOR-{corta or 'release'}.zip"
        else:
            nombre = f"MWX-APP-{version_txt or 'release'}.zip"
    nombre = nombre.replace('"', "").replace("\r", "").replace("\n", "")[:200]
    return Response(
        content=contenido,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Content-Length": str(len(contenido)),
            "Cache-Control": "no-store",
        },
    )


@router.post("/releases")
async def publicar_release(
    request: Request,
    version: str = Query(..., min_length=1),
    obligatorio: bool = True,
    notas: str = "",
    app: str = "mwx_app",
    filename: str = "",
    _usuario: AppUsuario = Depends(obtener_usuario_coordinador),
):
    contenido = await request.body()
    if not contenido:
        raise _fallo(status.HTTP_400_BAD_REQUEST, "falta el ZIP del release")
    if len(contenido) > _MAX_RELEASE_BYTES:
        raise _fallo(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "el ZIP supera el limite de 150 MB",
        )
    clave = _app_clave(app)
    if clave not in _APPS_RELEASE:
        clave = "mwx_app"
    resultado = app_releases.publicar_release(
        contenido,
        version,
        obligatorio,
        notas,
        filename,
        app=clave,
    )
    if not resultado.get("ok"):
        raise _fallo(
            status.HTTP_400_BAD_REQUEST,
            _texto(resultado.get("error"))
            or "No se pudo publicar el release.",
        )
    return {
        "ok": True,
        "version": resultado.get("version"),
        "sha256": resultado.get("sha256"),
        "tamano": resultado.get("tamano"),
    }
