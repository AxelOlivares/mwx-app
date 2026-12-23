# -*- coding: utf-8 -*-
"""Tests del ejecutable MWX BRANDING (sin red, sin Chrome, sin datos reales).

Cubre:
  - bootstrap propio: ``DATA_DIR``/``DATABASE_URL`` de MWX BRANDING y archivos
    de sesion/recordar con nombre propio (no los de MWX APP);
  - config: sesion (<12 h), usuario recordado, machine_id estable y UUID;
  - plan: persistencia, saneado de credenciales y orden natural de imagenes;
  - integracion con ``cuentas.branding`` (IA apagada) y limites de X;
  - firma congelada de ``plataformas.twitter.branding.ejecutar_branding``;
  - ``--selftest`` real en subproceso: JSON sin secretos y log escrito;
  - smoke de Tkinter del login SI hay display (si no, se omite).

Uso:
    .venv/Scripts/python.exe tests/test_mwx_branding_app.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_CLAVES_ENV = (
    "MWX_BRANDING_DATA_DIR",
    "MWX_DATA_DIR",
    "DATABASE_URL",
    "HEADLESS",
    "OPENAI_API_KEY",
    "OPENAI_API_BASE",
    "OPENAI_BASE_URL",
    "SECRET_KEY",
    "MWX_API_URL",
)

_CLAVES_SECRETAS = {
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


def _contiene_clave_secreta(datos, ruta="") -> str:
    """Devuelve la ruta de la primera clave sensible encontrada (o "")."""
    if isinstance(datos, dict):
        for clave, valor in datos.items():
            nombre = str(clave).strip().lower()
            if nombre in _CLAVES_SECRETAS or nombre.endswith(
                ("_password", "_token", "_secret", "_cookie", "_cookies")
            ):
                return f"{ruta}.{clave}" if ruta else str(clave)
            encontrada = _contiene_clave_secreta(valor, f"{ruta}.{clave}")
            if encontrada:
                return encontrada
    elif isinstance(datos, list):
        for indice, valor in enumerate(datos):
            encontrada = _contiene_clave_secreta(valor, f"{ruta}[{indice}]")
            if encontrada:
                return encontrada
    return ""


def _entorno_aislado(tmp: Path) -> dict:
    env = dict(os.environ)
    env["MWX_BRANDING_DATA_DIR"] = str(tmp)
    env["MWX_DATA_DIR"] = str(tmp)
    env["HEADLESS"] = "false"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("OPENAI_API_KEY", "sk-test-mwx-branding")
    env.setdefault("SECRET_KEY", "mwx-branding-test")
    return env


def run(check) -> None:
    previos = {clave: os.environ.get(clave) for clave in _CLAVES_ENV}
    tmp = Path(tempfile.mkdtemp(prefix="mwx_branding_test_"))
    constantes_base = {}
    try:
        os.environ["MWX_BRANDING_DATA_DIR"] = str(tmp)
        os.environ["MWX_DATA_DIR"] = str(tmp)
        os.environ.setdefault("OPENAI_API_KEY", "sk-test-mwx-branding")
        os.environ.setdefault("SECRET_KEY", "mwx-branding-test")

        # ------------------------------------------------------------------
        # Bootstrap / config
        # ------------------------------------------------------------------
        from mwx_branding import main as branding_main

        info = branding_main._preparar_entorno()
        check(
            "bootstrap: DATA_DIR propio bajo MWX_BRANDING_DATA_DIR",
            Path(info.get("data_dir", "")).resolve() == tmp.resolve(),
            info.get("data_dir", ""),
        )
        check(
            "bootstrap: DATABASE_URL propio (gestor_redes.db)",
            "gestor_redes.db" in os.environ.get("DATABASE_URL", "")
            and str(tmp).replace("\\", "/") in os.environ.get(
                "DATABASE_URL", ""
            ).replace("\\", "/"),
            os.environ.get("DATABASE_URL", ""),
        )
        check(
            "bootstrap: HEADLESS=false para Chrome visible",
            os.environ.get("HEADLESS", "").lower() == "false",
        )
        check(
            "bootstrap: SECRET_KEY y OPENAI_API_KEY configuradas",
            bool(os.environ.get("SECRET_KEY"))
            and bool(os.environ.get("OPENAI_API_KEY")),
        )

        from mwx_branding import config as branding_config
        from mwx_app import config as base_config

        constantes_base = {
            "APP_NOMBRE": base_config.APP_NOMBRE,
            "ARCHIVO_SESION": base_config.ARCHIVO_SESION,
            "ARCHIVO_RECORDAR": base_config.ARCHIVO_RECORDAR,
            "ARCHIVO_MAQUINA": base_config.ARCHIVO_MAQUINA,
        }
        # Si otro test restauro `mwx_app.config`, reaplicamos el parche de
        # MWX BRANDING para que este check no dependa del orden de la suite.
        base_config.APP_NOMBRE = branding_config.APP_NOMBRE
        base_config.ARCHIVO_SESION = branding_config.ARCHIVO_SESION
        base_config.ARCHIVO_RECORDAR = branding_config.ARCHIVO_RECORDAR
        base_config.ARCHIVO_MAQUINA = branding_config.ARCHIVO_MAQUINA
        check(
            "config: constantes del modulo base parchadas",
            base_config.ARCHIVO_SESION == "mwx_branding_sesion.json"
            and base_config.ARCHIVO_RECORDAR == "mwx_branding_recordar.json"
            and base_config.ARCHIVO_MAQUINA == "mwx_branding_machine.json",
        )
        check(
            "config: dir_datos usa la carpeta propia",
            branding_config.dir_datos().resolve() == tmp.resolve(),
            str(branding_config.dir_datos()),
        )

        check(
            "config: guardar_sesion escribe mwx_branding_sesion.json",
            branding_config.guardar_sesion("token-falso", "cuenta1", "Cuenta Uno"),
        )
        ruta_sesion = tmp / "data" / "mwx_branding_sesion.json"
        check("config: archivo de sesion propio existe", ruta_sesion.is_file())
        check(
            "config: NO crea mwx_sesion.json de MWX APP",
            not (tmp / "data" / "mwx_sesion.json").exists(),
        )
        sesion = branding_config.cargar_sesion()
        check(
            "config: sesion vigente conserva token y usuario",
            sesion.get("token") == "token-falso"
            and sesion.get("usuario") == "cuenta1",
        )
        branding_config.borrar_sesion()
        check("config: borrar_sesion elimina la sesion", branding_config.cargar_sesion() == {})

        branding_config.guardar_usuario_recordado("cuenta1")
        check(
            "config: usuario recordado propio",
            branding_config.cargar_usuario_recordado() == "cuenta1"
            and (tmp / "data" / "mwx_branding_recordar.json").is_file(),
        )
        branding_config.guardar_usuario_recordado("")
        check(
            "config: borrar usuario recordado",
            branding_config.cargar_usuario_recordado() == "",
        )

        primero = branding_config.machine_id()
        segundo = branding_config.machine_id()
        try:
            uuid.UUID(primero)
            uuid_ok = True
        except (ValueError, AttributeError, TypeError):
            uuid_ok = False
        check(
            "config: machine_id estable y UUID valido",
            primero == segundo and uuid_ok,
            primero,
        )
        check(
            "config: maquina usa archivo propio",
            (tmp / "data" / "mwx_branding_machine.json").is_file(),
        )

        # ------------------------------------------------------------------
        # Plan: persistencia y saneado
        # ------------------------------------------------------------------
        from mwx_branding import plan as plan_mod

        guardado = plan_mod.guardar_plan(
            {
                "cuenta1": {
                    "tipo": "justicia",
                    "nombre": "Justicia Viva",
                    "handle": "justicia_viva",
                    "bio": "Por la verdad y los derechos.",
                    "ubicacion": "México",
                    "password": "NO-DEBE-SALIR",
                    "cookies_json": "[{\"auth_token\": \"NO\"}]",
                }
            },
            {"cuenta1": str(tmp / "foto.png")},
            {"cuenta1": str(tmp / "portada.png")},
        )
        check("plan: guardar_plan devuelve True", guardado)
        ruta_plan = tmp / "data" / "branding" / "plan.json"
        check("plan: plan.json se escribe en DATA_DIR", ruta_plan.is_file())
        texto_plan = ruta_plan.read_text(encoding="utf-8") if ruta_plan.is_file() else ""
        check(
            "plan: plan.json NO incluye credenciales",
            "NO-DEBE-SALIR" not in texto_plan
            and '"password"' not in texto_plan
            and '"cookies_json"' not in texto_plan,
        )
        check(
            "plan: plan.json NO persiste el tipo (se deduce de la seccion)",
            '"tipo"' not in texto_plan,
        )
        cargado = plan_mod.cargar_plan()
        check(
            "plan: cargar_plan recupera nombre/handle/bio",
            (cargado.get("plan") or {}).get("cuenta1", {}).get("nombre")
            == "Justicia Viva"
            and (cargado.get("fotos") or {}).get("cuenta1", "").endswith("foto.png"),
        )
        saneado = plan_mod.sanear(
            {"token": "abc", "ok": {"password": "x", "valor": "https://u:p@host"}}
        )
        check(
            "plan: sanear elimina claves secretas y credenciales de URL",
            "token" not in saneado
            and "password" not in saneado.get("ok", {})
            and "***" in saneado.get("ok", {}).get("valor", ""),
        )

        carpeta = tmp / "imagenes"
        carpeta.mkdir()
        for nombre in ("foto10.png", "foto2.png", "nota.txt", "z.JPG"):
            (carpeta / nombre).write_bytes(b"x")
        imagenes = plan_mod.listar_imagenes(carpeta)
        check(
            "plan: listar_imagenes filtra y ordena natural",
            [r.name for r in imagenes] == ["foto2.png", "foto10.png", "z.JPG"],
            [r.name for r in imagenes],
        )

        # ------------------------------------------------------------------
        # App / selftest / generador / runner
        # ------------------------------------------------------------------
        import mwx_branding.app as branding_app

        check(
            "app: expone BrandingApp y ejecutar_app",
            hasattr(branding_app, "BrandingApp")
            and callable(getattr(branding_app, "ejecutar_app", None)),
        )
        check(
            "app: version del paquete disponible",
            isinstance(branding_app.__version__, str)
            and bool(branding_app.__version__),
        )

        from cuentas.branding import (
            TIPOS_BRANDING,
            generar_branding_por_cuenta,
            tipo_branding_desde_cuenta,
        )

        cuentas_fake = [
            {
                "usuario": "branding_jus",
                "seccion": "JUS",
                "tipo_cuenta": "politica",
                "personalidad": "formal",
                "nombre_mostrado": "",
                "perfil_personalidad": "formal",
                "handle_actual": "",
            },
            {
                "usuario": "branding_lib",
                "seccion": "LIB",
                "tipo_cuenta": "activista",
                "personalidad": "critico",
                "nombre_mostrado": "",
                "perfil_personalidad": "ciudadano",
                "handle_actual": "",
            },
        ]
        generado = generar_branding_por_cuenta(cuentas_fake, usar_ia=False)
        plan = generado.get("plan") or {}
        check(
            "generador: plan local de 2 cuentas con IA apagada",
            bool(generado.get("ok"))
            and len(plan) == 2
            and generado.get("origen") == "local",
            generado.get("origen", ""),
        )
        check(
            "generador: mapea JUS->justicia y LIB->libertad",
            tipo_branding_desde_cuenta(cuentas_fake[0]) == "justicia"
            and tipo_branding_desde_cuenta(cuentas_fake[1]) == "libertad",
        )
        import re

        limites_ok = True
        nombres = set()
        handles = set()
        for entrada in plan.values():
            nombre = str(entrada.get("nombre") or "")
            handle = str(entrada.get("handle") or "")
            bio = str(entrada.get("bio") or "")
            if (
                not nombre
                or len(nombre) > 50
                or not re.match(r"^[A-Za-z0-9_]{4,15}$", handle)
                or not bio
                or len(bio) > 160
                or not entrada.get("ubicacion")
                or entrada.get("tipo") not in TIPOS_BRANDING
            ):
                limites_ok = False
            nombres.add(nombre.lower())
            handles.add(handle.lower())
        check(
            "generador: respeta limites de X y unicidad",
            limites_ok and len(nombres) == 2 and len(handles) == 2,
        )

        import inspect

        from plataformas.twitter.branding import ejecutar_branding

        firma = inspect.signature(ejecutar_branding)
        esperados = (
            "plan",
            "usuarios",
            "fotos",
            "portadas",
            "usar_proxy",
            "proxies_pais",
            "esperar_captcha_seg",
            "pausa_seg",
            "cancelar",
            "callback",
        )
        check(
            "runner: firma congelada con todos los parametros",
            all(nombre in firma.parameters for nombre in esperados),
        )
        check(
            "runner: proxy/captcha apagados por defecto",
            firma.parameters["usar_proxy"].default is False
            and firma.parameters["esperar_captcha_seg"].default == 0
            and firma.parameters["proxies_pais"].default == "mexico",
        )
        check(
            "runner: navegadores al final con default 1",
            firma.parameters.get("navegadores") is not None
            and firma.parameters["navegadores"].default == 1,
        )

        # ------------------------------------------------------------------
        # Navegadores: spin 1..4 y wiring del worker
        # ------------------------------------------------------------------
        check(
            "app: _ejecutar_branding lee el spin de navegadores",
            "_var_navegadores" in inspect.getsource(
                branding_app.BrandingApp._ejecutar_branding
            ),
        )
        fuente_opciones = inspect.getsource(
            branding_app.BrandingApp._construir_opciones
        )
        check(
            "app: _construir_opciones crea Navegadores 1..4 default 4",
            "_var_navegadores" in fuente_opciones
            and 'tk.StringVar(value="4")' in fuente_opciones
            and "Navegadores:" in fuente_opciones,
        )
        fuente_principal = inspect.getsource(
            branding_app.BrandingApp.mostrar_principal
        )
        check(
            "app: pantalla principal ofrece 'Usar mi internet (sin proxy)' "
            "para cargar/subir fotos",
            "Usar mi internet (sin proxy)" in fuente_principal
            and "_var_sin_proxy" in fuente_principal
            and "_lbl_conexion" in fuente_principal,
        )
        fuente_ejecutar = inspect.getsource(
            branding_app.BrandingApp._ejecutar_branding
        )
        check(
            "app: _ejecutar_branding lee _var_sin_proxy con fallback "
            "_var_usar_proxy",
            "_var_sin_proxy" in fuente_ejecutar
            and "_var_usar_proxy" in fuente_ejecutar,
        )
        firma_worker = inspect.signature(
            branding_app.BrandingApp._worker_branding
        )
        check(
            "app: _worker_branding acepta navegadores (default 1)",
            "navegadores" in firma_worker.parameters
            and firma_worker.parameters["navegadores"].default == 1,
        )

        import queue
        import threading
        from types import SimpleNamespace

        from plataformas.twitter import branding as runner_mod

        capturado = {}

        def _runner_fake(plan, **kwargs):
            capturado.update(kwargs)
            return {
                "ok": True,
                "total": len(kwargs.get("usuarios") or []),
                "exitosas": 0,
                "fallidas": 0,
                "resultados": {},
                "cancelada": False,
                "duracion_seg": 0,
                "error": "",
            }

        def _runner_viejo(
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
        ):
            capturado["viejo"] = True
            return {
                "ok": True,
                "total": len(usuarios or []),
                "exitosas": 0,
                "fallidas": 0,
                "resultados": {},
                "cancelada": False,
                "duracion_seg": 0,
                "error": "",
            }

        def _app_falsa():
            return SimpleNamespace(
                _cola=queue.Queue(),
                cancelar=threading.Event(),
                _inyectar_token_ia=lambda: None,
                _registrar_error=lambda error: None,
            )

        original_runner = runner_mod.ejecutar_branding
        try:
            runner_mod.ejecutar_branding = _runner_fake
            app_falsa = _app_falsa()
            branding_app.BrandingApp._worker_branding(
                app_falsa, {"u1": {}}, ["u1"], {}, {}, False, 0, 0, 3
            )
            tipo, _resumen_fin = app_falsa._cola.get(timeout=3)
        finally:
            runner_mod.ejecutar_branding = original_runner
        check(
            "worker: pasa navegadores a ejecutar_branding",
            capturado.get("navegadores") == 3,
            sorted(capturado),
        )
        check("worker: emite branding_fin", tipo == "branding_fin")

        capturado.clear()
        try:
            runner_mod.ejecutar_branding = _runner_viejo
            app_falsa = _app_falsa()
            branding_app.BrandingApp._worker_branding(
                app_falsa, {"u1": {}}, ["u1"], {}, {}, False, 0, 0, 4
            )
            app_falsa._cola.get(timeout=3)
        finally:
            runner_mod.ejecutar_branding = original_runner
        check(
            "worker: backend viejo sin navegadores no rompe",
            capturado.get("viejo") is True
            and "navegadores" not in capturado,
            sorted(capturado),
        )

        # ------------------------------------------------------------------
        # Suspendidas: estado, exclusion del plan y callback a la API
        # ------------------------------------------------------------------
        check(
            "app: ESTADOS incluye suspendida",
            branding_app.ESTADOS.get("suspendida") == "Suspendida"
            and "Suspendida" in branding_app.FILTRO_ESTADOS,
            str(branding_app.ESTADOS),
        )
        _estado_cuenta = branding_app.BrandingApp._estado_cuenta
        check(
            "app: _estado_cuenta status suspended -> suspendida",
            _estado_cuenta(
                object(),
                {"usuario": "u", "status": "Suspended", "activa": True},
            )
            == "suspendida",
        )
        check(
            "app: _estado_cuenta activa=False -> inactiva",
            _estado_cuenta(
                object(),
                {"usuario": "u", "status": "imported", "activa": False},
            )
            == "inactiva",
        )

        _mensajes_info = []
        _mensajes_warning = []

        def _showinfo(*args, **_kwargs):
            _mensajes_info.append(args[1] if len(args) > 1 else "")

        def _showwarning(*args, **_kwargs):
            _mensajes_warning.append(args[1] if len(args) > 1 else "")

        def _app_ejecutar(cuentas, plan, seleccionados):
            _logs = []
            _lanzados = []

            class _Var:
                def __init__(self, valor):
                    self._valor = valor

                def get(self):
                    return self._valor

            def _cuenta_por_usuario(usuario):
                return next(
                    (fila for fila in cuentas if fila["usuario"] == usuario), {}
                )

            app = SimpleNamespace(
                root=None,
                _branding_activo=False,
                plan=plan,
                cuentas=cuentas,
                seleccionados=set(seleccionados),
                fotos={},
                portadas={},
                cancelar=threading.Event(),
                _btn_detener=SimpleNamespace(configure=lambda **_kw: None),
                _var_solo_sesion=_Var(False),
                _var_cambiar_handle=_Var(False),
                _var_cambiar_portada=_Var(False),
                _var_pausa=_Var(0),
                _var_captcha=_Var(0),
                _var_navegadores=_Var(1),
                _var_usar_proxy=_Var(False),
                _cuenta_por_usuario=_cuenta_por_usuario,
                _usuarios_marcados=lambda: list(seleccionados),
                _guardar_detalle_actual=lambda avisar=True: None,
                _actualizar_proxy_nota=lambda usar: None,
                _tiene_sesion=lambda cuenta: True,
                _log=_logs.append,
                _mensaje=lambda texto, error=False: None,
                _limpiar_progreso=lambda: None,
                _habilitar_acciones=lambda: None,
                _worker_branding=lambda *args: None,
                _hilo=lambda funcion, *args: _lanzados.append((funcion, args)),
            )
            return app, _logs, _lanzados

        cuentas_plan = [
            {"usuario": "buena", "activa": True, "status": "imported"},
            {"usuario": "inactiva", "activa": False, "status": "imported"},
            {"usuario": "suspendida", "activa": True, "status": "suspended"},
        ]
        plan_fake = {
            "buena": {
                "nombre": "Unidad Buena",
                "handle": "UnidadBuena",
                "bio": "Bio de prueba",
                "ubicacion": "México",
            },
            "inactiva": {
                "nombre": "Unidad Inactiva",
                "handle": "UnidadInactiva",
                "bio": "Bio de prueba",
                "ubicacion": "México",
            },
            "suspendida": {
                "nombre": "Unidad Suspendida",
                "handle": "UnidadSuspendida",
                "bio": "Bio de prueba",
                "ubicacion": "México",
            },
        }

        from unittest import mock as _mock

        app_ej, _logs, _lanzados = _app_ejecutar(
            cuentas_plan, dict(plan_fake), plan_fake.keys()
        )
        with _mock.patch.object(branding_app.messagebox, "showinfo", _showinfo):
            with _mock.patch.object(
                branding_app.messagebox, "showwarning", _showwarning
            ):
                branding_app.BrandingApp._ejecutar_branding(app_ej)
        check(
            "app: _ejecutar_branding excluye suspendidas/inactivas del plan",
            app_ej._usuarios_ejecutados == ["buena"]
            and list(app_ej._plan_ejecutado) == ["buena"]
            and len(_lanzados) == 1,
            f"{app_ej._usuarios_ejecutados} / {list(app_ej._plan_ejecutado)}",
        )
        check(
            "app: log/mensaje con el conteo de omitidas",
            any(
                "Cuentas suspendidas/inactivas omitidas: 2 (no se intentan)"
                in texto
                for texto in _logs
            ),
            str(_logs),
        )

        _mensajes_info.clear()
        app_ej, _logs, _lanzados = _app_ejecutar(
            cuentas_plan, {"inactiva": plan_fake["inactiva"]}, ["inactiva"]
        )
        with _mock.patch.object(branding_app.messagebox, "showinfo", _showinfo):
            branding_app.BrandingApp._ejecutar_branding(app_ej)
        check(
            "app: plan solo bloqueadas -> aviso claro y no lanza brandeo",
            not _lanzados
            and any("suspendidas o inactivas" in m for m in _mensajes_info),
            str(_mensajes_info),
        )

        # Solo visibles: si la marcada no está en el filtro actual, no se ejecuta.
        app_vis, _logs_vis, lanzados_vis = _app_ejecutar(
            cuentas_plan, dict(plan_fake), ["buena"]
        )
        app_vis._filtrados = [{"usuario": "inactiva"}]
        app_vis._var_solo_visibles_ejecutar = SimpleNamespace(
            get=lambda: True
        )
        _mensajes_info.clear()
        with _mock.patch.object(branding_app.messagebox, "showinfo", _showinfo):
            branding_app.BrandingApp._ejecutar_branding(app_vis)
        check(
            "app: solo visibles no ejecuta marcadas fuera del filtro",
            not lanzados_vis
            and any(
                "No hay cuentas marcadas en el filtro actual" in m
                for m in _mensajes_info
            ),
            str(_mensajes_info),
        )
        app_vis._filtrados = [{"usuario": "buena"}]
        _mensajes_info.clear()
        with _mock.patch.object(branding_app.messagebox, "showinfo", _showinfo):
            branding_app.BrandingApp._ejecutar_branding(app_vis)
        check(
            "app: solo visibles ejecuta la marcada visible",
            len(lanzados_vis) == 1
            and app_vis._usuarios_ejecutados == ["buena"],
            f"{lanzados_vis} / {app_vis._usuarios_ejecutados}",
        )

        app_cliente = SimpleNamespace(
            cliente=SimpleNamespace(
                marcar_suspendidas=lambda token, usuarios, motivo="": {
                    "ok": True,
                    "actualizadas": 1,
                }
            ),
            token="token-fake",
        )
        check(
            "app: _marcar_suspendida_api llama al cliente y devuelve True",
            branding_app.BrandingApp._marcar_suspendida_api(
                app_cliente, "beta", "suspendida por X"
            )
            is True,
        )
        check(
            "app: _marcar_suspendida_api sin cliente/token -> False",
            branding_app.BrandingApp._marcar_suspendida_api(
                SimpleNamespace(cliente=None, token=""), "beta", ""
            )
            is False,
        )

        class _ClienteRoto:
            def marcar_suspendidas(self, *_args, **_kwargs):
                raise RuntimeError("sin red")

        check(
            "app: _marcar_suspendida_api no lanza si el cliente falla",
            branding_app.BrandingApp._marcar_suspendida_api(
                SimpleNamespace(cliente=_ClienteRoto(), token="t"), "beta", ""
            )
            is False,
        )

        capturado.clear()
        try:
            runner_mod.ejecutar_branding = _runner_fake
            app_falsa = _app_falsa()
            app_falsa._marcar_suspendida_api = lambda usuario, motivo="": True
            branding_app.BrandingApp._worker_branding(
                app_falsa, {"u1": {}}, ["u1"], {}, {}, False, 0, 0, 2
            )
            app_falsa._cola.get(timeout=3)
        finally:
            runner_mod.ejecutar_branding = original_runner
        check(
            "worker: pasa marcar_suspendida_callback si el runner lo acepta",
            callable(capturado.get("marcar_suspendida_callback")),
            sorted(capturado),
        )

        _logs_evento = []
        eliminadas_evento = []
        app_evento = SimpleNamespace(
            _log=_logs_evento.append,
            _quitar_cuenta_suspendida=lambda usuario: (
                eliminadas_evento.append(usuario) or True
            ),
        )
        branding_app.BrandingApp._procesar_evento_branding(
            app_evento,
            {
                "tipo": "suspendida",
                "usuario": "suspendida",
                "motivo": "Your account is suspended",
            },
        )
        check(
            "app: evento suspendida ELIMINA la cuenta de la lista y deja log",
            eliminadas_evento == ["suspendida"]
            and any(
                "eliminada" in texto.lower() for texto in _logs_evento
            ),
            str(eliminadas_evento) + " / " + str(_logs_evento),
        )

        fuente_fin = inspect.getsource(
            branding_app.BrandingApp._finalizar_branding
        )
        check(
            "app: _finalizar_branding limpia usuarios suspendidos/eliminados",
            "usuarios_suspendidos" in fuente_fin
            and "usuarios_eliminados" in fuente_fin
            and "_quitar_cuenta_suspendida" in fuente_fin
            and "Eliminadas por suspensión:" in fuente_fin,
        )
        check(
            "app: boton de limpieza de suspendidas presente",
            hasattr(branding_app.BrandingApp, "_eliminar_suspendidas"),
        )

        # ------------------------------------------------------------------
        # --selftest real en subproceso (sin red)
        # ------------------------------------------------------------------
        salida = tmp / "selftest.json"
        proceso = subprocess.run(
            [
                sys.executable,
                "-m",
                "mwx_branding.main",
                "--selftest",
                "--selftest-out",
                str(salida),
            ],
            cwd=str(RAIZ),
            env=_entorno_aislado(tmp),
            capture_output=True,
            timeout=240,
        )
        check(
            "selftest: termina con codigo 0",
            proceso.returncode == 0,
            proceso.stderr.decode("utf-8", "ignore")[-300:],
        )
        check("selftest: escribe el JSON pedido", salida.is_file())
        datos_selftest = {}
        if salida.is_file():
            try:
                datos_selftest = json.loads(salida.read_text(encoding="utf-8"))
            except ValueError:
                datos_selftest = {}
        check(
            "selftest: JSON con ok/imports/plan/limites",
            bool(datos_selftest.get("ok"))
            and bool(datos_selftest.get("imports_ok"))
            and bool((datos_selftest.get("db") or {}).get("ok"))
            and bool((datos_selftest.get("plan") or {}).get("ok"))
            and bool(datos_selftest.get("limites_ok")),
            str(datos_selftest.get("error") or "")[:200],
        )
        check(
            "selftest: plan de 2 cuentas con origen local",
            int((datos_selftest.get("plan") or {}).get("cuentas") or 0) == 2
            and (datos_selftest.get("plan") or {}).get("origen") == "local",
        )
        check(
            "selftest: JSON sin claves secretas",
            _contiene_clave_secreta(datos_selftest) == "",
            _contiene_clave_secreta(datos_selftest),
        )
        texto_selftest = (
            salida.read_text(encoding="utf-8") if salida.is_file() else ""
        )
        check(
            "selftest: JSON sin valores de credenciales conocidos",
            "sk-test-mwx-branding" not in texto_selftest
            and "token-falso" not in texto_selftest
            and "NO-DEBE-SALIR" not in texto_selftest,
        )
        check(
            "selftest: escribe logs/selftest.log",
            (tmp / "logs" / "selftest.log").is_file(),
        )

        # ------------------------------------------------------------------
        # Ventana acotada a pantallas chicas + rueda del raton del panel
        # ------------------------------------------------------------------
        geo_chica = branding_app._geometria_ventana(1024, 600)
        check(
            "ventana: geometria y minimo se acotan a una pantalla chica",
            geo_chica[0] <= 1024
            and geo_chica[1] <= 600
            and geo_chica[4] <= 1024
            and geo_chica[5] <= 600
            and geo_chica[4] <= geo_chica[0] <= 1024
            and geo_chica[5] <= geo_chica[1] <= 600,
            str(geo_chica),
        )
        geo_normal = branding_app._geometria_ventana(1920, 1080)
        check(
            "ventana: en escritorio normal conserva 1320x900 y minimo 1080x700",
            geo_normal[:2] == (1320, 900)
            and geo_normal[4:] == (1080, 700)
            and geo_normal[0] <= 1920
            and geo_normal[1] <= 1080,
            str(geo_normal),
        )
        fuente_app_branding = (RAIZ / "mwx_branding" / "app.py").read_text(
            encoding="utf-8"
        )
        check(
            "ventana: rueda del detalle sin bind_all global y con limpieza",
            'bind_all("<MouseWheel>"' not in fuente_app_branding
            and "unbind_all" not in fuente_app_branding
            and "_rueda_bindings" in fuente_app_branding
            and "_limpiar_rueda_detalle" in fuente_app_branding
            and "_limpiar_rueda_detalle()" in fuente_app_branding,
        )

        # ------------------------------------------------------------------
        # Smoke de Tkinter (si hay display)
        # ------------------------------------------------------------------
        try:
            import tkinter as tk
        except Exception as error:
            print(f"  SKIP app: tkinter no disponible ({error})", flush=True)
            check("app: smoke del login (omitido sin tkinter)", True)
        else:
            try:
                raiz = tk.Tk()
                raiz.withdraw()
            except tk.TclError as error:
                print(f"  SKIP app: no hay display ({error})", flush=True)
                check("app: smoke del login (omitido sin display)", True)
            else:
                app = None
                try:
                    app = branding_app.BrandingApp(raiz, auto_reconectar=False)
                    raiz.update_idletasks()
                    check(
                        "app: login se construye sin red",
                        app._pantalla == "login"
                        and app._boton_login is not None
                        and "http" in app._var_url.get(),
                    )
                    check(
                        "app: sin cuentas y sin campana al abrir",
                        app.cuentas == [] and app.plan == {},
                    )
                    datos_falsos = {
                        "token": "token-fake",
                        "usuario": {"username": "demo", "nombre": "Demo"},
                        "campana": {},
                        "cuentas": [
                            {
                                "usuario": "cuenta_uno",
                                "seccion": "JUS",
                                "tipo_cuenta": "politica",
                                "nombre_mostrado": "Nombre Actual",
                                "handle_actual": "cuenta_uno",
                                "auth_token": "token-de-sesion",
                                "cookies_json": "[]",
                                "activa": True,
                                "pausada_activacion": False,
                                "verificacion_pendiente": False,
                            }
                        ],
                    }
                    app._aplicar_sesion(
                        {
                            "url": branding_app.URL_API_DEFECTO,
                            "respuesta": datos_falsos,
                            "perfil": datos_falsos,
                        }
                    )
                    raiz.update_idletasks()
                    check(
                        "app: pantalla principal con 1 cuenta (sin red)",
                        app._pantalla == "principal"
                        and app._arbol is not None
                        and len(app._arbol.get_children()) == 1,
                    )
                    check(
                        "app: el detalle muestra la seccion y ya no hay combo Tipo",
                        not hasattr(app, "_var_tipo")
                        and not hasattr(app, "_combo_tipo")
                        and "JUS — Justicia" in app._lbl_detalle_seccion.cget("text")
                        and app._detalle_usuario == "cuenta_uno",
                        app._lbl_detalle_seccion.cget("text"),
                    )
                    check(
                        "app: tabla sin columna Tipo y filtro Sección",
                        "tipo" not in tuple(app._arbol["columns"])
                        and list(app._combo_filtro_seccion.cget("values"))
                        == ["Todas", "JUS — Justicia"],
                        list(app._combo_filtro_seccion.cget("values")),
                    )
                    check(
                        "app: Navegadores default 4 en pantalla principal",
                        hasattr(app, "_var_navegadores")
                        and app._var_navegadores.get() == "4",
                        getattr(
                            getattr(app, "_var_navegadores", None), "get", lambda: "?"
                        )(),
                    )
                    check(
                        "app: conexion local (sin proxy) activa por defecto "
                        "para cargar y subir fotos",
                        hasattr(app, "_var_sin_proxy")
                        and app._var_sin_proxy.get() is True
                        and "sin bloqueo" in app._lbl_conexion.cget("text"),
                        getattr(
                            getattr(app, "_var_sin_proxy", None),
                            "get",
                            lambda: "?",
                        )(),
                    )
                    app._var_nombre.set("Justicia Viva")
                    app._marcar_detalle_sucio()
                    app._guardar_detalle_actual()
                    check(
                        "app: guardar detalle actualiza el plan en memoria",
                        (app.plan.get("cuenta_uno") or {}).get("nombre")
                        == "Justicia Viva",
                    )
                    app._toggle_usuario("cuenta_uno")
                    check(
                        "app: la casilla marca y desmarca cuentas",
                        app.seleccionados == set()
                        and app._valores_fila(app.cuentas[0])[0] == "☐",
                    )
                    app._restaurar_ia()
                    check(
                        "app: rueda del detalle limitada al panel (sin bind_all)",
                        hasattr(app, "_rueda_bindings")
                        and len(app._rueda_bindings) > 0
                        and getattr(app, "_lienzo_detalle", None) is not None
                        and 'bind_all("<MouseWheel>"' not in fuente_app_branding,
                        f"bindings={len(getattr(app, '_rueda_bindings', []) or [])}",
                    )
                    app._destruir()
                    check(
                        "app: rueda del detalle se limpia al destruir",
                        getattr(app, "_rueda_bindings", None) == [],
                        str(getattr(app, "_rueda_bindings", None)),
                    )
                except Exception as error:
                    check(
                        "app: smoke del login sin excepciones",
                        False,
                        f"{type(error).__name__}: {error}",
                    )
                finally:
                    if app is not None:
                        app._destruir()
                    else:
                        try:
                            raiz.destroy()
                        except Exception:
                            pass
    finally:
        if constantes_base:
            try:
                from mwx_app import config as base_config

                for clave, valor in constantes_base.items():
                    setattr(base_config, clave, valor)
            except Exception:
                pass
        for clave, valor in previos.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
