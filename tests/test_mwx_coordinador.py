# -*- coding: utf-8 -*-
"""Tests del ejecutable MWX COORDINADOR (sin red y sin tocar `data/`).

Cubre:
  - configuracion local propia (sesion, recordar, machine_id, API URL);
  - migracion SQLite de `app_usuario.es_coordinador`;
  - `core.app_releases` con la app `coordinador`;
  - `CoordinadorClient` (URLs, cuerpos, cabeceras, errores traducidos);
  - interfaz Tkinter (login + 5 pestanas con un cliente falso);
  - selftest y `--version` del entrypoint.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


class _RespuestaFalsa:
    def __init__(self, status=200, payload=None, content=b"", headers=None):
        self.status_code = status
        self._payload = payload
        self.content = content
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("sin json")
        return self._payload


class _SesionFalsa:
    def __init__(self, respuestas=None):
        self.llamadas = []
        self.respuestas = list(respuestas or [])

    def request(self, metodo, url, **kwargs):
        self.llamadas.append({"metodo": metodo, "url": url, **kwargs})
        if self.respuestas:
            respuesta = self.respuestas.pop(0)
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta
        return _RespuestaFalsa(200, {"ok": True})

    def last(self):
        return self.llamadas[-1]


def _probar_config(check) -> None:
    from mwx_coordinador import config as coord_config

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_cfg_"))
    env_previo = {
        clave: os.environ.get(clave)
        for clave in ("MWX_COORDINADOR_DATA_DIR", "MWX_DATA_DIR", "MWX_API_URL")
    }
    os.environ["MWX_COORDINADOR_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ.pop("MWX_API_URL", None)
    try:
        check(
            "config: usa su propia carpeta DATA_DIR",
            coord_config.dir_datos() == tmp,
            str(coord_config.dir_datos()),
        )
        check("config: sin sesion inicial", coord_config.cargar_sesion() == {})
        ok = coord_config.guardar_sesion("token-abc", "coordinador", "Coordinador")
        sesion = coord_config.cargar_sesion()
        check(
            "config: guardar/cargar sesion (sin contrasena)",
            ok and sesion.get("token") == "token-abc"
            and sesion.get("usuario") == "coordinador"
            and "password" not in sesion,
            str(sesion),
        )
        coord_config.borrar_sesion()
        check("config: borrar sesion", coord_config.cargar_sesion() == {})
        coord_config.guardar_usuario_recordado("Operador")
        check(
            "config: recuerda usuario",
            coord_config.cargar_usuario_recordado() == "Operador",
        )
        coord_config.guardar_usuario_recordado("")
        check("config: borra usuario recordado", coord_config.cargar_usuario_recordado() == "")
        maquina = coord_config.machine_id()
        check(
            "config: machine_id estable",
            bool(maquina) and coord_config.machine_id() == maquina,
        )
        check(
            "config: normaliza URL del API",
            coord_config.normalizar_url_api("https://api.test/v1/")
            == "https://api.test"
            and coord_config.normalizar_url_api("api.test")
            == "https://api.test",
        )
        from mwx_app import config as app_config

        ruta_cfg_original = app_config.ruta_config
        app_config.ruta_config = lambda: tmp / "config.json"
        try:
            check(
                "config: sin config.json devuelve URL vacia",
                coord_config.api_url() == "",
                repr(coord_config.api_url()),
            )
            guardada = coord_config.guardar_api_url("https://mi-servidor.test/v1")
            check(
                "config: guardar_api_url normaliza y persiste",
                guardada == "https://mi-servidor.test"
                and coord_config.api_url() == "https://mi-servidor.test",
                str(guardada),
            )
        finally:
            app_config.ruta_config = ruta_cfg_original
        check(
            "config: archivos propios distintos de MWX APP",
            coord_config.ARCHIVO_SESION == "mwx_coordinador_sesion.json"
            and coord_config.APP_NOMBRE == "MWX Coordinador",
        )
    finally:
        for clave, valor in env_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


def _probar_migracion(check) -> None:
    import core.database as cdb
    from sqlalchemy import create_engine, text

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_migra_"))
    try:
        engine = create_engine("sqlite:///" + (tmp / "legacy.db").as_posix())
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE app_usuario ("
                    "id INTEGER PRIMARY KEY, username VARCHAR(100), "
                    "password_hash VARCHAR(256), nombre VARCHAR(150), "
                    "activo BOOLEAN, token_version INTEGER)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO app_usuario (id, username, password_hash, nombre, activo, token_version) "
                    "VALUES (1, 'viejo', 'x', 'Viejo', 1, 0)"
                )
            )
            agregada = cdb._migrar_app_usuario_sqlite(conn)
            segunda = cdb._migrar_app_usuario_sqlite(conn)
            columnas = [
                fila[1]
                for fila in conn.execute(text("PRAGMA table_info(app_usuario)"))
            ]
            valor = conn.execute(
                text("SELECT es_coordinador FROM app_usuario WHERE id=1")
            ).scalar()
        check(
            "migracion: agrega es_coordinador a SQLite vieja",
            agregada is True and "es_coordinador" in columnas,
            str(columnas),
        )
        check("migracion: idempotente", segunda is False)
        check(
            "migracion: filas viejas quedan en False/0",
            not bool(valor),
            repr(valor),
        )
        engine.dispose()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _probar_releases(check) -> None:
    from core import app_releases as releases

    check(
        "releases: plataforma_de_version detecta coordinador",
        releases.plataforma_de_version("coordinador-1.0.0") == "coordinador",
        releases.plataforma_de_version("coordinador-1.0.0"),
    )
    check(
        "releases: orden branding > coordinador > mac > windows",
        releases.plataforma_de_version("branding-1.0.10") == "branding"
        and releases.plataforma_de_version("1.1.4-mac-arm64") == "mac-arm64"
        and releases.plataforma_de_version("1.1.4") == "windows",
    )
    check(
        "releases: normalizacion de app",
        releases._app_normalizada("coordinador") == "coordinador"
        and releases._app_normalizada("mwx_coordinador") == "coordinador"
        and releases._app_normalizada("branding") == "branding"
        and releases._app_normalizada("") == "mwx_app",
    )
    check(
        "releases: version con prefijo unico",
        releases._version_coordinador("1.0.0") == "coordinador-1.0.0"
        and releases._version_coordinador("coordinador-1.0.0")
        == "coordinador-1.0.0",
    )
    check(
        "releases: version_actual de coordinador",
        releases.version_actual("coordinador") == "1.0.2",
        releases.version_actual("coordinador"),
    )
    check(
        "releases: zip de coordinador detectado por nombre",
        releases._es_zip_coordinador("MWX-COORDINADOR-1.0.0.zip") is True
        and releases._es_zip_coordinador("MWX-APP-1.0.0.zip") is False,
    )
    check(
        "releases: version desde nombre MVX-COORDINADOR",
        releases._version_desde_nombre("MWX-COORDINADOR-1.2.3.zip") == "1.2.3",
    )


def _probar_cliente(check) -> None:
    from mwx_app.api_client import (
        CuentaDesactivadaError,
        CredencialesError,
        DemasiadosIntentosError,
        ServidorError,
        SesionExpiradaError,
        SinConexionError,
    )
    from mwx_coordinador.api_client import CoordinadorClient, CoordinadorError

    # login + verificar
    sesion = _SesionFalsa(
        [
            _RespuestaFalsa(
                200,
                {
                    "ok": True,
                    "token": "tok-1",
                    "usuario": {"username": "coord", "nombre": "Coord"},
                },
            )
        ]
    )
    cliente = CoordinadorClient("https://api.test/v1/", session=sesion)
    datos = cliente.login("coord", "clave", "maquina-1")
    llamada = sesion.last()
    check(
        "cliente: login hace POST /v1/login con body y URL normalizada",
        datos.get("token") == "tok-1"
        and llamada["metodo"] == "POST"
        and llamada["url"] == "https://api.test/v1/login"
        and llamada["json"]
        == {"username": "coord", "password": "clave", "machine_id": "maquina-1"},
        str(llamada["url"]),
    )
    cabeceras = llamada["headers"]
    check(
        "cliente: User-Agent propio de MWX COORDINADOR",
        cabeceras.get("User-Agent", "").startswith("MWX-COORDINADOR/"),
        str(cabeceras.get("User-Agent")),
    )

    sesion = _SesionFalsa(
        [
            _RespuestaFalsa(
                200,
                {
                    "ok": True,
                    "coordinador": True,
                    "usuario": {"username": "coord", "nombre": "Coord"},
                },
            )
        ]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    datos = cliente.verificar("tok-1")
    check(
        "cliente: verificar exige coordinador y manda Bearer",
        datos.get("coordinador") is True
        and sesion.last()["url"].endswith("/v1/admin/verificar")
        and sesion.last()["headers"].get("Authorization") == "Bearer tok-1",
    )

    # Errores HTTP
    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa([_RespuestaFalsa(401, {"ok": False, "error": "x"})]),
    )
    try:
        cliente.login("coord", "mala")
        credenciales_ok = False
    except CredencialesError:
        credenciales_ok = True
    check("cliente: login 401 -> CredencialesError", credenciales_ok)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa(
            [_RespuestaFalsa(403, {"ok": False, "error": "cuenta desactivada"})]
        ),
    )
    try:
        cliente.login("coord", "clave")
        desactivada_ok = False
    except CuentaDesactivadaError:
        desactivada_ok = True
    check("cliente: login 403 -> CuentaDesactivadaError", desactivada_ok)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa([_RespuestaFalsa(401, {"ok": False, "error": "x"})]),
    )
    try:
        cliente.listar_usuarios("tok")
        expirada_ok = False
    except SesionExpiradaError:
        expirada_ok = True
    check("cliente: 401 en admin -> SesionExpiradaError", expirada_ok)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa(
            [
                _RespuestaFalsa(
                    403,
                    {"ok": False, "error": "se requieren permisos de coordinador"},
                )
            ]
        ),
    )
    try:
        cliente.verificar("tok")
        permisos_ok = False
    except CoordinadorError as error:
        permisos_ok = "coordinador" in str(error).lower()
    check("cliente: 403 de permisos -> CoordinadorError claro", permisos_ok)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa(
            [_RespuestaFalsa(429, {"ok": False, "error": "demasiados intentos"})]
        ),
    )
    try:
        cliente.login("coord", "clave")
        rate_ok = False
    except DemasiadosIntentosError:
        rate_ok = True
    check("cliente: 429 -> DemasiadosIntentosError", rate_ok)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa(
            [_RespuestaFalsa(400, {"ok": False, "error": "Ese usuario ya existe."})]
        ),
    )
    try:
        cliente.crear_usuario("tok", "x", "clave-larga")
        error400 = ""
    except CoordinadorError as error:
        error400 = str(error)
    check(
        "cliente: 400 conserva el detalle del servidor",
        "ya existe" in error400,
        error400,
    )

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa([_RespuestaFalsa(500, {"ok": False, "error": "boom"})]),
    )
    try:
        cliente.listar_usuarios("tok")
        error500 = False
    except ServidorError:
        error500 = True
    check("cliente: 500 -> ServidorError", error500)

    cliente = CoordinadorClient(
        "https://api.test",
        session=_SesionFalsa([requests.ConnectionError("sin red")]),
    )
    try:
        cliente.listar_usuarios("tok")
        sin_red = False
    except SinConexionError:
        sin_red = True
    check("cliente: sin red -> SinConexionError", sin_red)

    cliente = CoordinadorClient("", session=_SesionFalsa())
    try:
        cliente.login("coord", "clave")
        sin_url = False
    except SinConexionError as error:
        sin_url = "servidor" in str(error).lower()
    check("cliente: sin URL configurada -> SinConexionError claro", sin_url)

    # Llamadas de administracion: URLs y cuerpos
    sesion = _SesionFalsa()
    cliente = CoordinadorClient("https://api.test", session=sesion)
    cliente.listar_usuarios("tok")
    check(
        "cliente: listar_usuarios devuelve lista",
        sesion.last()["url"].endswith("/v1/admin/usuarios")
        and sesion.last()["metodo"] == "GET",
    )
    cliente.crear_usuario("tok", "ana", "clave-1234", "Ana", True, True)
    cuerpo = sesion.last()["json"]
    check(
        "cliente: crear_usuario envia es_coordinador",
        sesion.last()["metodo"] == "POST"
        and sesion.last()["url"].endswith("/v1/admin/usuarios")
        and cuerpo == {
            "username": "ana",
            "password": "clave-1234",
            "nombre": "Ana",
            "activo": True,
            "es_coordinador": True,
        },
    )
    cliente.cambiar_estado("tok", 7, False)
    check(
        "cliente: cambiar_estado",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/estado")
        and sesion.last()["json"] == {"activo": False},
    )
    cliente.resetear_password("tok", 7, "nueva-clave")
    check(
        "cliente: resetear_password",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/password")
        and sesion.last()["json"] == {"password": "nueva-clave"},
    )
    cliente.revocar_sesiones("tok", 7)
    check(
        "cliente: revocar_sesiones",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/revocar"),
    )
    cliente.revocar_todas("tok")
    check(
        "cliente: revocar_todas",
        sesion.last()["url"].endswith("/v1/admin/sesiones/revocar-todas"),
    )
    cliente.cambiar_coordinador("tok", 7, True)
    check(
        "cliente: cambiar_coordinador",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/coordinador")
        and sesion.last()["json"] == {"es_coordinador": True},
    )
    cliente.eliminar_usuario("tok", 7)
    check(
        "cliente: eliminar_usuario",
        sesion.last()["metodo"] == "DELETE"
        and sesion.last()["url"].endswith("/v1/admin/usuarios/7"),
    )

    cliente.listar_cuentas(
        "tok",
        busqueda="ana",
        seccion="JUS",
        tier="tier1",
        solo_con_sesion=True,
        mostrar_pausadas=False,
        incluir_ids=[3, 4],
    )
    params = sesion.last()["params"]
    check(
        "cliente: listar_cuentas envia filtros e incluir_ids",
        sesion.last()["url"].endswith("/v1/admin/cuentas")
        and params.get("busqueda") == "ana"
        and params.get("seccion") == "JUS"
        and params.get("tier") == "tier1"
        and params.get("solo_con_sesion") == "true"
        and params.get("mostrar_pausadas") == "false"
        and params.get("incluir_ids") == "3,4",
        str(params),
    )
    cliente.listar_asignaciones("tok", 7)
    check(
        "cliente: listar_asignaciones",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/asignaciones"),
    )
    cliente.guardar_asignaciones("tok", 7, [3, 4])
    check(
        "cliente: guardar_asignaciones usa PUT",
        sesion.last()["metodo"] == "PUT"
        and sesion.last()["json"] == {"cuenta_ids": [3, 4]},
    )
    cliente.asignar_seccion("tok", 7, "JUS")
    check(
        "cliente: asignar_seccion",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/asignar-seccion")
        and sesion.last()["json"] == {"seccion": "JUS"},
    )
    cliente.obtener_config("tok", 7)
    check(
        "cliente: obtener_config",
        sesion.last()["url"].endswith("/v1/admin/usuarios/7/config"),
    )
    cliente.guardar_config("tok", 7, {"contexto": "tema"})
    check(
        "cliente: guardar_config usa PUT",
        sesion.last()["metodo"] == "PUT"
        and sesion.last()["json"] == {"contexto": "tema"},
    )

    sesion = _SesionFalsa(
        [
            _RespuestaFalsa(
                200,
                {
                    "ok": True,
                    "imagenes": ["foto.png"],
                    "errores": [],
                },
            )
        ]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    cliente.subir_imagen("tok", 7, "foto.png", b"\x89PNGdata")
    cuerpo = sesion.last()["json"]
    check(
        "cliente: subir_imagen envia base64",
        cuerpo["archivos"][0]["filename"] == "foto.png"
        and cuerpo["archivos"][0]["contenido_b64"]
        == base64.b64encode(b"\x89PNGdata").decode("ascii"),
        str(cuerpo)[:120],
    )
    sesion = _SesionFalsa(
        [_RespuestaFalsa(200, content=b"\x89PNGbytes", headers={})]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    datos_img = cliente.descargar_imagen("tok", 7, "foto uno.png")
    check(
        "cliente: descargar_imagen devuelve bytes y codifica el nombre",
        datos_img == b"\x89PNGbytes"
        and "/v1/admin/usuarios/7/imagenes/foto%20uno.png" in sesion.last()["url"],
        sesion.last()["url"],
    )
    cliente.eliminar_imagen("tok", 7, "foto.png")
    check(
        "cliente: eliminar_imagen usa DELETE",
        sesion.last()["metodo"] == "DELETE"
        and sesion.last()["url"].endswith("/v1/admin/usuarios/7/imagenes/foto.png"),
    )

    cliente.listar_eventos("tok", 7, "login", 25)
    check(
        "cliente: listar_eventos con filtros",
        sesion.last()["url"].endswith("/v1/admin/eventos")
        and sesion.last()["params"]
        == {"usuario_id": 7, "tipo": "login", "limite": 25},
        str(sesion.last()["params"]),
    )
    cliente.tipos_evento("tok")
    check(
        "cliente: tipos_evento",
        sesion.last()["url"].endswith("/v1/admin/eventos/tipos"),
    )

    sesion = _SesionFalsa(
        [
            _RespuestaFalsa(
                200,
                {
                    "ok": True,
                    "releases": [{"version": "1.1.8"}],
                    "version_actual": "1.1.8",
                },
            )
        ]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    rel = cliente.listar_releases("tok", "mwx_app", "windows", 10)
    check(
        "cliente: listar_releases devuelve releases y version_actual",
        rel.get("version_actual") == "1.1.8"
        and rel["releases"][0]["version"] == "1.1.8"
        and sesion.last()["params"]
        == {"app": "mwx_app", "plataforma": "windows", "limite": 10},
        str(sesion.last()["params"]),
    )
    sesion = _SesionFalsa(
        [
            _RespuestaFalsa(
                200,
                content=b"PKzip",
                headers={
                    "Content-Disposition": 'attachment; filename="MWX-APP-1.1.8.zip"'
                },
            )
        ]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    contenido, nombre = cliente.descargar_release("tok", "1.1.8")
    check(
        "cliente: descargar_release devuelve bytes y filename",
        contenido == b"PKzip"
        and nombre == "MWX-APP-1.1.8.zip"
        and sesion.last()["url"].endswith("/v1/admin/releases/1.1.8/descargar"),
        f"{nombre} {len(contenido)}",
    )
    sesion = _SesionFalsa(
        [_RespuestaFalsa(200, {"ok": True, "version": "coordinador-1.0.0"})]
    )
    cliente = CoordinadorClient("https://api.test", session=sesion)
    publicado = cliente.publicar_release(
        "tok", "coordinador", "1.0.0", False, "notas", "MWX-COORDINADOR-1.0.0.zip", b"PKdatos"
    )
    llamada = sesion.last()
    check(
        "cliente: publicar_release manda ZIP crudo y parametros",
        publicado.get("version") == "coordinador-1.0.0"
        and llamada["metodo"] == "POST"
        and llamada["url"].endswith("/v1/admin/releases")
        and llamada["data"] == b"PKdatos"
        and llamada["headers"].get("Content-Type") == "application/zip"
        and llamada["params"].get("obligatorio") == "false"
        and llamada["params"].get("app") == "coordinador"
        and llamada["params"].get("filename") == "MWX-COORDINADOR-1.0.0.zip",
        str(llamada["params"]),
    )


def _probar_ui(check) -> None:
    import tkinter as tk

    from mwx_coordinador import config as coord_config
    from mwx_coordinador.app import (
        CoordinadorApp,
        _normalizar_hashtags,
        _validar_nombre_plataforma,
        _validar_version_plataforma,
    )

    check(
        "ui: validaciones de plataforma",
        _validar_nombre_plataforma("MWX-APP-1.1.8.zip", "windows") == ""
        and "mac-arm64" in _validar_nombre_plataforma(
            "MWX-APP-1.1.8.zip", "mac-arm64"
        )
        and _validar_nombre_plataforma(
            "MWX-APP-1.1.8-mac-arm64.zip", "mac-arm64"
        )
        == ""
        and "macOS" in _validar_nombre_plataforma(
            "MWX-APP-1.1.8-mac-intel.zip", "windows"
        )
        and "mac-arm64" in _validar_version_plataforma("1.1.8", "mac-arm64")
        and _validar_version_plataforma("1.1.8-mac-intel", "mac-intel") == "",
    )
    check(
        "ui: normaliza hashtags localmente",
        _normalizar_hashtags("#uno, dos #UNO tres")
        == ["#uno", "#dos", "#tres"],
    )

    class _FakeClient:
        def listar_usuarios(self, token):
            return [
                {
                    "id": 1,
                    "username": "operador",
                    "nombre": "Operador",
                    "activo": True,
                    "es_coordinador": False,
                    "cuentas": 1,
                    "ultimo_acceso": "2026-12-10T10:00:00",
                    "creado": "2026-12-01T09:00:00",
                }
            ]

        def listar_asignaciones(self, token, uid):
            return [10]

        def listar_cuentas(self, token, **kwargs):
            return [
                {
                    "id": 10,
                    "usuario": "cuenta_uno",
                    "handle": "c1",
                    "nombre": "Cuenta Uno",
                    "seccion": "JUS",
                    "tier": "tier1",
                    "pausada": False,
                    "activa": True,
                    "con_sesion": True,
                    "label": "@cuenta_uno · Cuenta Uno · JUS · Tier 1",
                },
                {
                    "id": 11,
                    "usuario": "cuenta_dos",
                    "handle": "c2",
                    "nombre": "Cuenta Dos",
                    "seccion": "CI",
                    "tier": "",
                    "pausada": False,
                    "activa": True,
                    "con_sesion": False,
                    "label": "@cuenta_dos · Cuenta Dos · CI · Sin tier",
                },
            ]

        def obtener_config(self, token, uid):
            return {
                "hashtags": ["#uno"],
                "contexto": "ctx",
                "narrativa": "nar",
                "urls": ["https://x.com/a/status/1"],
                "texto_base": "base",
                "acciones_por_cuenta": 10,
                "pausa_seg": 2,
                "duracion_min": 60,
                "limite_dia": 49,
                "navegadores": 2,
                "sin_imagenes": True,
                "imagenes": [],
                "permitir_ajustes": False,
            }

        def tipos_evento(self, token):
            return ["login", "config_guardada"]

        def listar_eventos(self, token, uid=None, tipo="", limite=50):
            return [
                {
                    "fecha": "2026-12-10 10:00",
                    "usuario": "operador",
                    "tipo": "login",
                    "detalle": "machine_id=abc",
                }
            ]

        def listar_releases(self, token, app="mwx_app", plataforma="", limite=20):
            versiones = {"mwx_app": "1.1.8", "branding": "1.0.10", "coordinador": "1.0.0"}
            return {
                "releases": [
                    {
                        "version": versiones.get(app, "1.0.0"),
                        "obligatorio": app == "mwx_app",
                        "notas": "notas",
                        "sha256": "a" * 64,
                        "tamano": 34000000,
                        "filename": f"MWX-{app}.zip",
                        "fecha": "2026-12-10T10:00:00",
                    }
                ],
                "version_actual": versiones.get(app, "1.0.0"),
            }

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_ui_"))
    env_previo = {
        clave: os.environ.get(clave)
        for clave in ("MWX_COORDINADOR_DATA_DIR", "MWX_DATA_DIR", "MWX_API_URL")
    }
    os.environ["MWX_COORDINADOR_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ["MWX_API_URL"] = "https://ejemplo.invalid"
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        app = CoordinadorApp(root, auto_reconectar=False)
        root.update()
        check(
            "ui: arranca en login con usuario y contrasena",
            hasattr(app, "_entry_user") and hasattr(app, "_entry_pass")
            and app.token == "",
        )
        app._aplicar_sesion(
            {
                "cliente": _FakeClient(),
                "token": "tok",
                "usuario": {"username": "operador", "nombre": "Operador"},
                "reconectado": False,
            }
        )
        root.update()
        check(
            "ui: pantalla principal con 5 pestanas",
            len(app.notebook.tabs()) == 5,
            str(len(app.notebook.tabs())),
        )
        app.tab_usuarios.recargar()
        root.update()
        check(
            "ui: usuarios lista y muestra coordinador/activo",
            len(app.tab_usuarios.tree.get_children()) == 1
            and app.tab_usuarios.tree.item("1", "values")[0] == "@operador",
        )
        app.tab_asignar.recargar()
        root.update()
        check(
            "ui: asignar carga asignaciones y cuentas",
            app.tab_asignar._seleccion_ids == {10}
            and len(app.tab_asignar.tree.get_children()) == 2
            and "1 cuenta(s)" in app.tab_asignar.lbl_resumen.cget("text"),
            app.tab_asignar.lbl_resumen.cget("text"),
        )
        app.tab_asignar._seleccionar_visibles()
        check(
            "ui: seleccionar todas visibles suma ids",
            app.tab_asignar._seleccion_ids == {10, 11},
            str(app.tab_asignar._seleccion_ids),
        )
        app.tab_asignar._limpiar_seleccion()
        check(
            "ui: limpiar seleccion deja vacio",
            app.tab_asignar._seleccion_ids == set(),
        )
        app.tab_campana.recargar()
        root.update()
        check(
            "ui: campana precarga configuracion y resumen",
            app.tab_campana.var_hashtags.get() == "#uno"
            and app.tab_campana.var_navegadores.get() == "2"
            and "Cuentas asignadas: 1" in app.tab_campana.lbl_preview_cfg.cget("text"),
            app.tab_campana.lbl_preview_cfg.cget("text")[:80],
        )
        datos = app.tab_campana._recolectar()
        check(
            "ui: campana recolecta configuracion editable",
            datos["hashtags"] == "#uno"
            and datos["contexto"] == "ctx"
            and datos["urls"].startswith("https://")
            and datos["navegadores"] == 2,
        )
        app.tab_actividad.recargar()
        root.update()
        check(
            "ui: actividad carga eventos y tipos",
            len(app.tab_actividad.tree.get_children()) == 1
            and "login" in app.tab_actividad.combo_tipo.cget("values"),
        )
        app.tab_releases.recargar()
        root.update()
        check(
            "ui: releases consulta mwx_app y prellena version",
            len(app.tab_releases.tree.get_children()) == 1
            and app.tab_releases.var_version.get() == "1.1.8",
            app.tab_releases.var_version.get(),
        )
        app.tab_releases.var_app.set("MWX BRANDING")
        app.tab_releases._cambio_app()
        root.update()
        check(
            "ui: releases cambia a branding y deshabilita plataforma",
            app.tab_releases.var_version.get() == "1.0.10"
            and str(app.tab_releases.combo_plataforma.cget("state")) == "disabled",
            app.tab_releases.var_version.get(),
        )
        app.tab_releases.var_app.set("MWX APP")
        app.tab_releases._cambio_app()
        app.tab_releases.var_plataforma.set("macOS Apple Silicon (arm64)")
        app.tab_releases._prellenar_version()
        check(
            "ui: version mac agrega sufijo de plataforma",
            app.tab_releases.var_version.get() == "1.1.8-mac-arm64",
            app.tab_releases.var_version.get(),
        )
        from mwx_coordinador import __version__ as coord_version
        from mwx_coordinador.app import VERSIONES_DEFECTO

        check(
            "ui: versiones por defecto actuales y coordinador usa __version__",
            VERSIONES_DEFECTO.get("mwx_app") == "1.1.10"
            and VERSIONES_DEFECTO.get("branding") == "1.0.11"
            and VERSIONES_DEFECTO.get("coordinador") == coord_version,
            str(VERSIONES_DEFECTO),
        )
        app.tab_releases.var_plataforma.set("Windows (.exe)")
        app.tab_releases.var_version.set("9.9.9")
        app.tab_releases._consultar()
        root.update()
        check(
            "ui: version_actual de la API pisa una version precargada obsoleta",
            app.tab_releases.var_version.get() == "1.1.8",
            app.tab_releases.var_version.get(),
        )
        check(
            "ui: estado de la barra inferior se actualiza",
            isinstance(app._var_estado.get(), str),
        )
        check(
            "ui: sesion persistida tras aplicar sesion",
            coord_config.cargar_sesion().get("usuario") == "operador",
        )
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        for clave, valor in env_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


def _probar_ui_campana_multi(check) -> None:
    import tkinter as tk

    from mwx_coordinador.app import (
        CoordinadorApp,
        _activar_dpi_awareness,
        _area_trabajo,
        _etiqueta_usuario,
    )

    class _FakeClientMulti:
        def __init__(self):
            self.usuarios = [
                {
                    "id": 1,
                    "username": "operador",
                    "nombre": "Operador",
                    "activo": True,
                    "es_coordinador": False,
                    "cuentas": 1,
                },
                {
                    "id": 2,
                    "username": "segundo",
                    "nombre": "Segundo",
                    "activo": True,
                    "es_coordinador": False,
                    "cuentas": 0,
                },
            ]
            base = {
                "hashtags": ["#uno"],
                "contexto": "ctx",
                "narrativa": "",
                "urls": ["https://x.com/a/status/1"],
                "texto_base": "",
                "acciones_por_cuenta": 10,
                "pausa_seg": 2,
                "duracion_min": 60,
                "limite_dia": 49,
                "navegadores": 1,
                "sin_imagenes": True,
                "imagenes": ["foto.png"],
                "permitir_ajustes": False,
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 2, "cita": 1},
                "imagenes_por_cuenta": 1,
                "probabilidad_imagen": 50,
            }
            self.configs = {
                1: dict(base),
                2: dict(base, hashtags=["#dos"], imagenes=["vieja.png"]),
            }
            self.imagenes = {
                1: {"foto.png": b"PNGDATA"},
                2: {"vieja.png": b"VIEJA"},
            }
            self.asignaciones = {1: [10], 2: []}
            self.guardadas: list = []
            self.guardados_asig: list = []
            self.subidas: list = []
            self.eliminadas: list = []

        def listar_usuarios(self, token):
            return [dict(u) for u in self.usuarios]

        def listar_asignaciones(self, token, uid):
            return list(self.asignaciones.get(int(uid), []))

        def listar_cuentas(self, token, **kwargs):
            return []

        def guardar_asignaciones(self, token, uid, ids):
            self.guardados_asig.append((int(uid), list(ids)))
            self.asignaciones[int(uid)] = list(ids)
            return {"ok": True, "total": len(ids)}

        def obtener_config(self, token, uid):
            return dict(self.configs.get(int(uid)) or {})

        def guardar_config(self, token, uid, datos):
            self.configs[int(uid)] = dict(datos)
            self.guardadas.append((int(uid), dict(datos)))
            return dict(datos)

        def descargar_imagen(self, token, uid, nombre):
            return self.imagenes.get(int(uid), {}).get(nombre, b"")

        def subir_imagen(self, token, uid, filename, contenido):
            self.imagenes.setdefault(int(uid), {})[filename] = contenido
            self.subidas.append((int(uid), filename, contenido))
            cfg = self.configs.setdefault(int(uid), {})
            cfg["imagenes"] = list(cfg.get("imagenes") or []) + [filename]
            return {"ok": True, "imagenes": cfg["imagenes"], "errores": []}

        def eliminar_imagen(self, token, uid, nombre):
            self.imagenes.get(int(uid), {}).pop(nombre, None)
            self.eliminadas.append((int(uid), nombre))
            cfg = self.configs.setdefault(int(uid), {})
            cfg["imagenes"] = [
                n for n in (cfg.get("imagenes") or []) if n != nombre
            ]
            return {"ok": True}

    def _lado_y_orden(widget, contenido, otro_widget):
        actual = widget
        while actual.master is not contenido:
            actual = actual.master
        orden = list(contenido.pack_slaves())
        lado = actual.pack_info().get("side", "")
        idx_acciones = orden.index(actual) if actual in orden else -1
        idx_otro = (
            orden.index(otro_widget)
            if otro_widget in orden
            else (
                orden.index(otro_widget.master)
                if otro_widget.master in orden
                else -1
            )
        )
        return lado, idx_acciones, idx_otro

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_ui_multi_"))
    env_previo = {
        clave: os.environ.get(clave)
        for clave in ("MWX_COORDINADOR_DATA_DIR", "MWX_DATA_DIR", "MWX_API_URL")
    }
    os.environ["MWX_COORDINADOR_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ["MWX_API_URL"] = "https://ejemplo.invalid"
    root = None
    try:
        _activar_dpi_awareness()
        root = tk.Tk()
        root.withdraw()
        ancho_area, alto_area = _area_trabajo(root)[2:]
        check(
            "ui: area de trabajo y geometria caben en la pantalla",
            ancho_area > 200 and alto_area > 200,
            f"{ancho_area}x{alto_area}",
        )
        app = CoordinadorApp(root, auto_reconectar=False)
        root.update()
        geometria = str(app.root.geometry())
        try:
            medidas = geometria.split("+")[0]
            ancho_ventana, alto_ventana = [int(x) for x in medidas.split("x")]
        except Exception:
            ancho_ventana = alto_ventana = 0
        check(
            "ui: la ventana se adapta al area de trabajo",
            ancho_ventana > 0
            and alto_ventana > 0
            and ancho_ventana <= ancho_area
            and alto_ventana <= alto_area,
            geometria,
        )
        minimo = app.root.minsize()
        check(
            "ui: minsize reducido para laptops chicas",
            len(minimo) == 2
            and 0 < int(minimo[0]) <= 860
            and 0 < int(minimo[1]) <= 540,
            str(minimo),
        )
        cliente = _FakeClientMulti()
        app._aplicar_sesion(
            {
                "cliente": cliente,
                "token": "tok",
                "usuario": {"username": "operador", "nombre": "Operador"},
                "reconectado": False,
            }
        )
        root.update()

        # ---- Asignar cuentas: boton visible y guardado ----
        tab_asig = app.tab_asignar
        tab_asig.recargar()
        root.update()
        contenido_asig = tab_asig.winfo_children()[0]
        lado, idx_acciones, idx_tabla = _lado_y_orden(
            tab_asig.btn_guardar, contenido_asig, tab_asig.tree
        )
        check(
            "ui asignar: boton Actualizar cuentas visible (bottom antes de la tabla)",
            "Actualizar cuentas" in str(tab_asig.btn_guardar.cget("text"))
            and lado == "bottom"
            and 0 <= idx_acciones < idx_tabla,
            f"lado={lado} idx={idx_acciones}/{idx_tabla}",
        )
        check(
            "ui asignar: existe boton Refrescar y Cargar cuentas",
            any(
                "Refrescar" in str(b.cget("text"))
                for b in contenido_asig.winfo_children()[0].winfo_children()[0].winfo_children()
                if isinstance(b, tk.Button)
            ),
        )
        tab_asig._guardar()
        check(
            "ui asignar: guardar llama a la API de asignaciones",
            cliente.guardados_asig
            and cliente.guardados_asig[-1] == (1, [10])
            and "Cuentas actualizadas" in app._var_estado.get(),
            str((cliente.guardados_asig, app._var_estado.get())),
        )

        # ---- Usuarios y releases: acciones bottom ----
        tab_usu = app.tab_usuarios
        tab_usu.recargar()
        root.update()
        contenido_usu = tab_usu.winfo_children()[0]
        lado_usu, idx_usu_acc, idx_usu_tabla = _lado_y_orden(
            tab_usu.btn_eliminar, contenido_usu, tab_usu.tree
        )
        check(
            "ui usuarios: acciones fijadas abajo y tabla expandible",
            lado_usu == "bottom" and 0 <= idx_usu_acc < idx_usu_tabla,
            f"lado={lado_usu} idx={idx_usu_acc}/{idx_usu_tabla}",
        )
        tab_rel = app.tab_releases
        contenido_rel = tab_rel.winfo_children()[0]
        lado_rel, idx_rel_acc, idx_rel_tabla = _lado_y_orden(
            tab_rel.btn_publicar, contenido_rel, tab_rel.tree
        )
        check(
            "ui releases: publicar fijado abajo y tabla expandible",
            lado_rel == "bottom" and 0 <= idx_rel_acc < idx_rel_tabla,
            f"lado={lado_rel} idx={idx_rel_acc}/{idx_rel_tabla}",
        )

        # ---- Campana: varios usuarios + reparto ----
        tab_camp = app.tab_campana
        tab_camp.recargar()
        root.update()
        check(
            "ui campana: lista de usuarios con seleccion multiple",
            str(tab_camp.lst_usuarios.cget("selectmode")) == "extended"
            and tab_camp.lst_usuarios.size() == 2
            and tab_camp._origen_config_uid == 1,
            f"{tab_camp.lst_usuarios.size()} origen={tab_camp._origen_config_uid}",
        )
        check(
            "ui campana: carga el reparto guardado del usuario",
            tab_camp.var_rep_posts.get() == "2"
            and tab_camp.var_rep_cita.get() == "1"
            and tab_camp.var_rep_img_num.get() == "1"
            and tab_camp.var_rep_prob_img.get() == "50",
            str(
                (
                    tab_camp.var_rep_posts.get(),
                    tab_camp.var_rep_cita.get(),
                    tab_camp.var_rep_img_num.get(),
                    tab_camp.var_rep_prob_img.get(),
                )
            ),
        )
        tab_camp.var_modo_reparto.set("Porcentaje")
        tab_camp.var_rep_posts.set("50")
        tab_camp.var_rep_cita.set("30")
        tab_camp.var_rep_rt.set("20")
        tab_camp.var_rep_comentario.set("0")
        tab_camp.var_rep_like.set("0")
        tab_camp.var_rep_img_num.set("")
        root.update()
        datos_pct = tab_camp._recolectar()
        check(
            "ui campana: recolecta reparto en porcentaje",
            datos_pct["reparto_modo"] == "porcentaje"
            and datos_pct["conteo_por_rol"]
            == {"hashtags": 50, "cita": 30, "rt": 20}
            and datos_pct["imagenes_por_cuenta"] == -1
            and datos_pct["probabilidad_imagen"] == 50
            and "100%" in tab_camp.lbl_suma_rep.cget("text"),
            str(datos_pct)[:260],
        )
        tab_camp.var_modo_reparto.set("Números")
        tab_camp.var_rep_posts.set("3")
        tab_camp.var_rep_cita.set("2")
        tab_camp.var_rep_rt.set("1")
        tab_camp.var_rep_img_num.set("2")
        root.update()
        datos_num = tab_camp._recolectar()
        check(
            "ui campana: recolecta reparto en numeros e imagenes exactas",
            datos_num["reparto_modo"] == "numero"
            and datos_num["conteo_por_rol"]
            == {"hashtags": 3, "cita": 2, "rt": 1}
            and datos_num["imagenes_por_cuenta"] == 2
            and "6 acciones" in tab_camp.lbl_suma_rep.cget("text"),
            str(datos_num)[:260],
        )

        tab_camp.lst_usuarios.selection_clear(0, "end")
        tab_camp.lst_usuarios.selection_set(0)
        tab_camp.lst_usuarios.selection_set(1)
        tab_camp._cargar_config()
        root.update()
        check(
            "ui campana: varios usuarios seleccionados y aviso de aplicacion",
            len(tab_camp._seleccionados()) == 2
            and "2 usuarios" in tab_camp.lbl_usuario_info.cget("text"),
            tab_camp.lbl_usuario_info.cget("text"),
        )
        resultado = tab_camp._aplicar_config_a_usuarios(
            [(1, "operador"), (2, "segundo")],
            1,
            datos_num,
            ["foto.png"],
        )
        check(
            "ui campana: aplica la campana a varios usuarios",
            resultado == {"aplicados": 2, "total": 2, "avisos": []}
            and resultado.get("aplicados") == 2
            and any(uid == 1 for uid, _ in cliente.guardadas)
            and any(uid == 2 for uid, _ in cliente.guardadas),
            str(resultado),
        )
        check(
            "ui campana: el segundo usuario recibe reparto e imagen",
            cliente.configs[2].get("conteo_por_rol")
            == {"hashtags": 3, "cita": 2, "rt": 1}
            and cliente.configs[2].get("imagenes_por_cuenta") == 2
            and cliente.configs[2].get("imagenes") == ["foto.png"]
            and (2, "vieja.png") in cliente.eliminadas
            and (2, "foto.png", b"PNGDATA") in cliente.subidas,
            str(
                (
                    cliente.configs[2].get("conteo_por_rol"),
                    cliente.configs[2].get("imagenes"),
                    cliente.eliminadas,
                    cliente.subidas,
                )
            ),
        )
        cliente.guardadas.clear()
        tab_camp.lst_usuarios.selection_clear(0, "end")
        tab_camp.lst_usuarios.selection_set(0)
        tab_camp._cargar_config()
        tab_camp.var_modo_reparto.set("Números")
        tab_camp.var_rep_posts.set("2")
        tab_camp.var_rep_cita.set("1")
        tab_camp.var_rep_rt.set("0")
        tab_camp.var_rep_img_num.set("1")
        tab_camp._guardar()
        check(
            "ui campana: guardar con un usuario es sincrono y confirma",
            len(cliente.guardadas) == 1
            and cliente.guardadas[0][0] == 1
            and "Configuración guardada para @operador"
            in app._var_estado.get(),
            str((cliente.guardadas, app._var_estado.get())),
        )
        tab_camp._seleccionar_todos()
        check(
            "ui campana: seleccionar todos marca ambos usuarios",
            len(tab_camp._seleccionados()) == 2,
        )
        tab_camp._limpiar_seleccion_usuarios()
        check(
            "ui campana: limpiar seleccion deja lista vacia",
            tab_camp._seleccionados() == []
            and "Selecciona" in tab_camp.lbl_usuario_info.cget("text"),
        )
    finally:
        try:
            if root is not None:
                if "app" in locals():
                    app._cerrar()
                else:
                    root.destroy()
        except Exception:
            pass
        for clave, valor in env_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


def _probar_ui_campana_copias_y_flota(check) -> None:
    import tkinter as tk

    from mwx_coordinador import app as coord_app
    from mwx_coordinador.app import CoordinadorApp, _activar_dpi_awareness

    class _FakeCopias:
        def __init__(self):
            self.usuarios = [
                {
                    "id": 1,
                    "username": "operador",
                    "nombre": "Operador",
                    "activo": True,
                    "es_coordinador": False,
                    "cuentas": 1,
                },
                {
                    "id": 2,
                    "username": "segundo",
                    "nombre": "Segundo",
                    "activo": True,
                    "es_coordinador": False,
                    "cuentas": 0,
                },
            ]
            base = {
                "hashtags": ["#uno"],
                "contexto": "ctx",
                "narrativa": "",
                "urls": ["https://x.com/a/status/1"],
                "texto_base": "",
                "acciones_por_cuenta": 10,
                "pausa_seg": 2,
                "duracion_min": 60,
                "limite_dia": 49,
                "navegadores": 1,
                "sin_imagenes": True,
                "imagenes": ["foto.png"],
                "permitir_ajustes": False,
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 2, "cita": 1},
                "imagenes_por_cuenta": 1,
                "probabilidad_imagen": 50,
            }
            self.configs = {
                1: dict(base),
                2: dict(base, hashtags=["#dos"], imagenes=["vieja.png"]),
            }
            self.imagenes = {
                1: {"foto.png": b"PNGDATA"},
                2: {"vieja.png": b"VIEJA"},
            }
            self.asignaciones = {1: [10], 2: []}
            self.guardadas: list = []
            self.subidas: list = []
            self.eliminadas: list = []

        def listar_usuarios(self, token):
            return [dict(u) for u in self.usuarios]

        def listar_asignaciones(self, token, uid):
            return list(self.asignaciones.get(int(uid), []))

        def listar_cuentas(self, token, **kwargs):
            return []

        def obtener_config(self, token, uid):
            return dict(self.configs.get(int(uid)) or {})

        def guardar_config(self, token, uid, datos):
            self.configs[int(uid)] = dict(datos)
            self.guardadas.append((int(uid), dict(datos)))
            return dict(datos)

        def descargar_imagen(self, token, uid, nombre):
            return self.imagenes.get(int(uid), {}).get(nombre, b"")

        def subir_imagen(self, token, uid, filename, contenido):
            self.imagenes.setdefault(int(uid), {})[filename] = contenido
            self.subidas.append((int(uid), filename, contenido))
            cfg = self.configs.setdefault(int(uid), {})
            cfg["imagenes"] = list(cfg.get("imagenes") or []) + [filename]
            return {"ok": True, "imagenes": cfg["imagenes"], "errores": []}

        def eliminar_imagen(self, token, uid, nombre):
            self.imagenes.get(int(uid), {}).pop(nombre, None)
            self.eliminadas.append((int(uid), nombre))
            cfg = self.configs.setdefault(int(uid), {})
            cfg["imagenes"] = [
                n for n in (cfg.get("imagenes") or []) if n != nombre
            ]
            return {"ok": True}

        def tipos_evento(self, token):
            return []

        def listar_eventos(self, token, uid=None, tipo="", limite=50):
            return []

        def listar_releases(self, token, app="mwx_app", plataforma="", limite=20):
            return {"releases": [], "version_actual": ""}

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_ui_copias_"))
    env_previo = {
        clave: os.environ.get(clave)
        for clave in ("MWX_COORDINADOR_DATA_DIR", "MWX_DATA_DIR", "MWX_API_URL")
    }
    os.environ["MWX_COORDINADOR_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ["MWX_API_URL"] = "https://ejemplo.invalid"
    root = None
    try:
        _activar_dpi_awareness()
        root = tk.Tk()
        root.withdraw()
        app = CoordinadorApp(root, auto_reconectar=False)
        root.update()
        cliente = _FakeCopias()
        app._aplicar_sesion(
            {
                "cliente": cliente,
                "token": "tok",
                "usuario": {"username": "operador", "nombre": "Operador"},
                "reconectado": False,
            }
        )
        root.update()
        tab = app.tab_campana
        tab.recargar()
        root.update()

        # Origen real = usuario 2 aunque el primer seleccionado sea el usuario 1.
        tab.lst_usuarios.selection_clear(0, "end")
        tab.lst_usuarios.selection_set(1)
        tab._cargar_config()
        root.update()
        check(
            "ui copias: el origen se carga del usuario elegido (2)",
            tab._origen_config_uid == 2 and tab.lbl_usuario_info.cget("text"),
            str(tab._origen_config_uid),
        )
        tab.lst_usuarios.selection_clear(0, "end")
        tab.lst_usuarios.selection_set(0)
        tab.lst_usuarios.selection_set(1)
        root.update()
        preguntas: list = []
        ask_original = coord_app.messagebox.askyesno

        def _ask_falso(*args, **kwargs):
            preguntas.append(args[1] if len(args) > 1 else "")
            return False

        coord_app.messagebox.askyesno = _ask_falso
        try:
            guardadas_previas = len(cliente.guardadas)
            tab._guardar()
            texto_dialogo = preguntas[-1] if preguntas else ""
            check(
                "ui copias: confirmacion usa el origen real (no el primer seleccionado)",
                len(preguntas) == 1
                and "Origen: @segundo" in texto_dialogo
                and "Origen: @operador" not in texto_dialogo
                and "Destinatarios:" in texto_dialogo
                and "@operador" in texto_dialogo,
                texto_dialogo[:240],
            )
            check(
                "ui copias: si se cancela la confirmacion no guarda nada",
                len(cliente.guardadas) == guardadas_previas,
            )

            # Un solo destinatario distinto del origen TAMBIEN confirma.
            tab.lst_usuarios.selection_clear(0, "end")
            tab.lst_usuarios.selection_set(0)
            preguntas.clear()
            tab._guardar()
            texto_uno = preguntas[-1] if preguntas else ""
            check(
                "ui copias: un solo destinatario distinto del origen confirma",
                len(preguntas) == 1
                and "Origen: @segundo" in texto_uno
                and "@operador" in texto_uno
                and len(cliente.guardadas) == guardadas_previas
                and not tab._guardando,
                texto_uno[:240],
            )

            # Aceptar la copia a un destinatario la aplica de verdad.
            tarea_original = app.tarea

            def _tarea_sincrona(funcion, al_terminar):
                try:
                    resultado = funcion()
                except Exception as error:
                    al_terminar(None, error)
                else:
                    al_terminar(resultado, None)

            coord_app.messagebox.askyesno = lambda *a, **k: True
            app.tarea = _tarea_sincrona
            try:
                tab._guardar()
            finally:
                app.tarea = tarea_original
            check(
                "ui copias: aceptar aplica la configuracion al destinatario unico",
                any(uid == 1 for uid, _ in cliente.guardadas)
                and not tab._guardando,
                str((cliente.guardadas[-1][0] if cliente.guardadas else None, tab._guardando)),
            )
        finally:
            coord_app.messagebox.askyesno = ask_original

        # Imagenes: si falla la descarga/validacion NO se borran las viejas.
        cliente.configs[2] = {"hashtags": ["#dos"], "imagenes": ["vieja.png"]}
        cliente.imagenes[2] = {"vieja.png": b"VIEJA"}
        cliente.imagenes[1] = {"foto.png": b"OK", "foto2.png": b""}
        cliente.subidas.clear()
        cliente.eliminadas.clear()
        resultado_img = tab._aplicar_config_a_usuarios(
            [(2, "segundo")],
            1,
            {"hashtags": "#uno", "imagenes": ["foto.png", "foto2.png"]},
            ["foto.png", "foto2.png"],
        )
        check(
            "ui copias: fallo de descarga conserva imagenes viejas del destino",
            bool(resultado_img.get("avisos"))
            and cliente.configs[2].get("imagenes") == ["vieja.png"]
            and not any(uid == 2 for uid, _ in cliente.eliminadas)
            and not any(uid == 2 for uid, _ in cliente.subidas),
            str(
                (
                    resultado_img,
                    cliente.configs[2].get("imagenes"),
                    cliente.eliminadas,
                    cliente.subidas,
                )
            ),
        )
        # Excepcion al descargar: mismo comportamiento seguro.
        cliente.subidas.clear()
        cliente.eliminadas.clear()
        descargar_original = cliente.descargar_imagen

        def _descargar_falla(token, uid, nombre):
            if int(uid) == 1 and nombre == "foto.png":
                raise RuntimeError("red caida")
            return descargar_original(token, uid, nombre)

        cliente.descargar_imagen = _descargar_falla
        try:
            resultado_exc = tab._aplicar_config_a_usuarios(
                [(2, "segundo")],
                1,
                {"hashtags": "#uno", "imagenes": ["foto.png"]},
                ["foto.png"],
            )
        finally:
            cliente.descargar_imagen = descargar_original
        check(
            "ui copias: excepcion al descargar conserva imagenes viejas",
            bool(resultado_exc.get("avisos"))
            and cliente.configs[2].get("imagenes") == ["vieja.png"]
            and not any(uid == 2 for uid, _ in cliente.eliminadas)
            and not any(uid == 2 for uid, _ in cliente.subidas),
            str(resultado_exc),
        )

        # Vista previa plegada por defecto y ... flota local desplazable.
        try:
            root.deiconify()
            root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        app.notebook.select(tab)
        root.update()
        tab.mini.select(2)
        root.update()
        check(
            "ui campana: vista previa plegada por defecto con boton Ver resumen",
            not tab._marco_preview_cfg.winfo_ismapped()
            and "resumen" in str(tab.btn_toggle_preview.cget("text")).lower(),
        )
        tab._alternar_preview_cfg()
        root.update_idletasks()
        visible_abierta = bool(tab._marco_preview_cfg.winfo_ismapped())
        tab._alternar_preview_cfg()
        root.update_idletasks()
        check(
            "ui campana: el boton pliega y despliega la vista previa",
            visible_abierta and not tab._marco_preview_cfg.winfo_ismapped(),
            f"abierta={visible_abierta} cerrada={tab._marco_preview_cfg.winfo_ismapped()}",
        )
        for geo in ("1280x750+0+0", "1240x660+0+0"):
            try:
                root.geometry(geo)
                root.update_idletasks()
                root.update()
            except tk.TclError:
                continue
            tab.mini.select(2)
            root.update_idletasks()
            root.update()
            lienzo = tab.lienzo_flota
            marco = tab.marco_flota
            spin = tab.spin_esperar_captcha
            btn = tab.btn_guardar
            lienzo.yview_moveto(1.0)
            root.update_idletasks()
            root.update()
            canvas_top = lienzo.winfo_rooty()
            canvas_bottom = canvas_top + lienzo.winfo_height()
            spin_top = spin.winfo_rooty()
            spin_bottom = spin_top + spin.winfo_height()
            root_top = root.winfo_rooty()
            root_bottom = root_top + root.winfo_height()
            btn_top = btn.winfo_rooty()
            btn_bottom = btn_top + btn.winfo_height()
            check(
                f"ui flota local {geo}: ultimo campo alcanzable con scroll",
                lienzo.winfo_height() > 40
                and spin.winfo_ismapped() == 1
                and spin_top >= canvas_top - 2
                and spin_bottom <= canvas_bottom + 4
                and lienzo.yview()[1] >= 0.999,
                str(
                    (
                        lienzo.winfo_height(),
                        marco.winfo_reqheight(),
                        (canvas_top, canvas_bottom),
                        (spin_top, spin_bottom),
                        lienzo.yview(),
                    )
                ),
            )
            check(
                f"ui flota local {geo}: boton Guardar fijo visible abajo",
                btn.winfo_ismapped() == 1
                and btn_top >= root_top
                and btn_bottom <= root_bottom + 2,
                str((root_top, root_bottom, btn_top, btn_bottom)),
            )
    finally:
        try:
            if root is not None:
                if "app" in locals():
                    app._cerrar()
                else:
                    root.destroy()
        except Exception:
            pass
        for clave, valor in env_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


def _probar_entrypoint(check) -> None:
    from mwx_coordinador import main as coord_main

    tmp = Path(tempfile.mkdtemp(prefix="mwxcoord_selftest_"))
    env_previo = {
        clave: os.environ.get(clave)
        for clave in (
            "MWX_COORDINADOR_DATA_DIR",
            "MWX_DATA_DIR",
            "MWX_API_URL",
            "SECRET_KEY",
            "OPENAI_API_KEY",
        )
    }
    try:
        check(
            "entrypoint: version 1.0.2",
            coord_main._version() == "1.0.2",
            coord_main._version(),
        )
        salida = tmp / "selftest.json"
        codigo = coord_main.main(
            [
                "--selftest",
                "--selftest-out",
                str(salida),
                "--data-dir",
                str(tmp / "datos"),
            ]
        )
        datos = json.loads(salida.read_text(encoding="utf-8")) if salida.is_file() else {}
        check(
            "entrypoint: selftest devuelve 0 y ok=true",
            codigo == 0 and datos.get("ok") is True,
            f"{codigo} {datos.get('ok')} {datos.get('error')}",
        )
        check(
            "entrypoint: selftest importa todos los modulos",
            datos.get("imports_ok") is True
            and all(v.get("ok") for v in (datos.get("imports") or {}).values()),
            str(datos.get("imports")),
        )
        check(
            "entrypoint: selftest valida config y los 25 metodos del cliente",
            datos.get("config", {}).get("ok") is True
            and datos.get("cliente", {}).get("ok") is True
            and datos.get("cliente", {}).get("metodos") == 25,
            str(datos.get("cliente")),
        )
        check(
            "entrypoint: selftest sin secretos",
            "password" not in json.dumps(datos).lower()
            and "token" not in json.dumps(datos).lower(),
        )
        codigo_version = coord_main.main(["--version"])
        check("entrypoint: --version devuelve 0", codigo_version == 0)
    finally:
        for clave, valor in env_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


def run(check) -> None:
    _probar_config(check)
    _probar_migracion(check)
    _probar_releases(check)
    _probar_cliente(check)
    _probar_ui(check)
    _probar_ui_campana_multi(check)
    _probar_ui_campana_copias_y_flota(check)
    _probar_entrypoint(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
