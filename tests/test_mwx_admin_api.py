# -*- coding: utf-8 -*-
"""Tests de los endpoints `/v1/admin/*` (MWX COORDINADOR) y releases.

Sin red real y SIN tocar `data/` ni la BD del proyecto: SQLite temporal
re-apuntando `core.database.SessionLocal` (mismo patrón que
`tests/test_mwx_api.py`).
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_ENV_COORD = "MWX_COORDINADOR_USERS"
_PNG = b"\x89PNG\r\n\x1a\n" + b"contenido-de-imagen-coordinador" * 4


def _zip_valido() -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("LEEME.txt", os.urandom(3000))
    return buf.getvalue()


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(cliente, username: str, password: str = "clave-segura") -> str:
    r = cliente.post(
        "/v1/login",
        json={
            "username": username,
            "password": password,
            "machine_id": "maquina-coord-test",
        },
    )
    if r.status_code != 200:
        return ""
    return r.json().get("token") or ""


def run(check) -> None:
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine

    import core.database as cdb
    from api.deps import limpiar_rate_limit
    from core.app_auth import hash_password
    from core.models import AppAsignacion, AppConfig, AppEvento, AppUsuario, Cuenta

    tmp = Path(tempfile.mkdtemp(prefix="mwx_admin_api_test_"))
    db_path = tmp / "admin_api_test.db"
    url_temp = f"sqlite:///{db_path.as_posix()}"

    coord_previo = os.environ.get(_ENV_COORD)
    url_previo = os.environ.get("DATABASE_URL")
    openai_previo = os.environ.get("OPENAI_API_KEY")
    os.environ["DATABASE_URL"] = url_temp
    os.environ.setdefault("OPENAI_API_KEY", "sk-test-mwx-admin-import")
    os.environ.pop(_ENV_COORD, None)

    engine_previo = cdb.engine
    es_sqlite_previo = cdb._ES_SQLITE
    engine_temp = create_engine(url_temp, connect_args={"check_same_thread": False})
    cdb.engine = engine_temp
    cdb._ES_SQLITE = True
    cdb.SessionLocal.configure(bind=engine_temp)
    limpiar_rate_limit()

    try:
        cdb.init_db()
        with cdb.get_db_session() as db:
            coord = AppUsuario(
                username="coord",
                password_hash=hash_password("clave-segura"),
                nombre="Coordinador",
                activo=True,
                es_coordinador=True,
                token_version=0,
            )
            operador = AppUsuario(
                username="operador",
                password_hash=hash_password("clave-segura"),
                nombre="Operador",
                activo=True,
                es_coordinador=False,
                token_version=0,
            )
            envcoord = AppUsuario(
                username="envcoord",
                password_hash=hash_password("clave-segura"),
                nombre="Por variable",
                activo=True,
                es_coordinador=False,
                token_version=0,
            )
            db.add_all([coord, operador, envcoord])
            db.flush()
            ids_base = {"coord": coord.id, "operador": operador.id, "envcoord": envcoord.id}

            def _cuenta(usuario, **extra):
                datos = {
                    "usuario": usuario,
                    "password": f"pw-{usuario}",
                    "plataforma": "twitter",
                    "activa": True,
                    "nombre_mostrado": f"Nombre {usuario}",
                    "handle_actual": f"{usuario}_x",
                    "seccion": "JUS",
                    "tier_calidad": "tier1",
                    "auth_token": f"auth-{usuario}",
                    "cookies_json": [],
                    "pausada_activacion": False,
                }
                datos.update(extra)
                return Cuenta(**datos)

            cuenta_jus = _cuenta("cuenta_jus")
            cuenta_jus_pausada = _cuenta(
                "cuenta_jus_pausada", pausada_activacion=True
            )
            cuenta_ci = _cuenta(
                "cuenta_ci",
                seccion="CI",
                tier_calidad="tier2",
                auth_token="",
                cookies_json=[],
            )
            cuenta_lib = _cuenta("cuenta_lib", seccion="LIB", tier_calidad="")
            cuenta_fb = _cuenta("cuenta_fb", plataforma="facebook")
            cuenta_inactiva = _cuenta("cuenta_inactiva", activa=False)
            db.add_all(
                [
                    cuenta_jus,
                    cuenta_jus_pausada,
                    cuenta_ci,
                    cuenta_lib,
                    cuenta_fb,
                    cuenta_inactiva,
                ]
            )
            db.flush()
            cuentas_ids = {
                "jus": cuenta_jus.id,
                "jus_pausada": cuenta_jus_pausada.id,
                "ci": cuenta_ci.id,
                "lib": cuenta_lib.id,
            }

        import api.main as api_main

        with TestClient(api_main.app) as cliente:
            # ---- autorizacion ----
            r = cliente.get("/v1/admin/verificar")
            check(
                "admin: sin bearer -> 401 uniforme",
                r.status_code == 401 and r.json().get("ok") is False,
                str(r.status_code),
            )
            token_coord = _login(cliente, "coord")
            token_op = _login(cliente, "operador")
            token_env = _login(cliente, "envcoord")
            check(
                "admin: logins de prueba OK",
                bool(token_coord and token_op and token_env),
            )
            r = cliente.get("/v1/admin/verificar", headers=_bearer(token_op))
            check(
                "admin: usuario normal -> 403 permisos",
                r.status_code == 403
                and "coordinador" in str(r.json().get("error", "")).lower(),
                str(r.status_code),
            )
            r = cliente.get("/v1/admin/usuarios", headers=_bearer(token_op))
            check(
                "admin: usuario normal no puede listar usuarios",
                r.status_code == 403,
            )
            r = cliente.get("/v1/admin/verificar", headers=_bearer(token_coord))
            datos = r.json()
            check(
                "admin: coordinador verificado",
                r.status_code == 200
                and datos.get("coordinador") is True
                and datos.get("usuario", {}).get("username") == "coord",
                str(datos),
            )
            os.environ[_ENV_COORD] = "envcoord"
            r = cliente.get("/v1/admin/verificar", headers=_bearer(token_env))
            check(
                "admin: MWX_COORDINADOR_USERS da acceso alternativo",
                r.status_code == 200 and r.json().get("coordinador") is True,
            )
            r = cliente.get("/v1/admin/verificar", headers=_bearer(token_op))
            check(
                "admin: la variable no da acceso a otros",
                r.status_code == 403,
            )
            os.environ.pop(_ENV_COORD, None)

            # ---- usuarios ----
            r = cliente.get("/v1/admin/usuarios", headers=_bearer(token_coord))
            usuarios = r.json().get("usuarios", [])
            check(
                "usuarios: lista completa sin secretos",
                r.status_code == 200
                and len(usuarios) == 3
                and all("password_hash" not in u and "password" not in u for u in usuarios),
                str(len(usuarios)),
            )
            coord_fila = next(u for u in usuarios if u["username"] == "coord")
            check(
                "usuarios: incluye es_coordinador y fechas ISO",
                coord_fila.get("es_coordinador") is True
                and isinstance(coord_fila.get("creado"), str),
                str(coord_fila),
            )

            r = cliente.post(
                "/v1/admin/usuarios",
                headers=_bearer(token_coord),
                json={
                    "username": "Nuevo.Uno",
                    "password": "clave-nueva-1",
                    "nombre": "Nuevo Uno",
                    "activo": True,
                    "es_coordinador": False,
                },
            )
            check(
                "usuarios: crear -> 200 con usuario_id",
                r.status_code == 200 and r.json().get("usuario_id"),
                r.text[:200],
            )
            nuevo_id = int(r.json().get("usuario_id") or 0)
            r = cliente.post(
                "/v1/admin/usuarios",
                headers=_bearer(token_coord),
                json={"username": "nuevo.uno", "password": "otra-clave-1"},
            )
            check(
                "usuarios: duplicado case-insensitive -> 400",
                r.status_code == 400 and "existe" in r.json().get("error", "").lower(),
                r.text[:200],
            )
            r = cliente.post(
                "/v1/admin/usuarios",
                headers=_bearer(token_coord),
                json={"username": "ab", "password": "clave-nueva-1"},
            )
            check("usuarios: username invalido -> 400", r.status_code == 400)
            r = cliente.post(
                "/v1/admin/usuarios",
                headers=_bearer(token_coord),
                json={"username": "corta", "password": "corta"},
            )
            check("usuarios: password corta -> 400", r.status_code == 400)
            token_nuevo = _login(cliente, "nuevo.uno", "clave-nueva-1")
            check("usuarios: el usuario nuevo puede iniciar sesion", bool(token_nuevo))

            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/estado",
                headers=_bearer(token_coord),
                json={"activo": False},
            )
            check("usuarios: desactivar -> ok", r.status_code == 200 and r.json().get("ok"))
            r = cliente.get("/v1/perfil", headers=_bearer(token_nuevo))
            check(
                "usuarios: desactivar revoca/invalida la sesion",
                r.status_code in (401, 403),
                str(r.status_code),
            )
            r = cliente.post(
                "/v1/login",
                json={
                    "username": "nuevo.uno",
                    "password": "clave-nueva-1",
                    "machine_id": "m",
                },
            )
            check("usuarios: desactivado no puede entrar", r.status_code == 403)
            cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/estado",
                headers=_bearer(token_coord),
                json={"activo": True},
            )
            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/password",
                headers=_bearer(token_coord),
                json={"password": "clave-nueva-2"},
            )
            check("usuarios: resetear password -> ok", r.status_code == 200)
            check(
                "usuarios: clave vieja ya no entra",
                not _login(cliente, "nuevo.uno", "clave-nueva-1"),
            )
            token_nuevo = _login(cliente, "nuevo.uno", "clave-nueva-2")
            check("usuarios: clave nueva entra", bool(token_nuevo))
            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/revocar",
                headers=_bearer(token_coord),
            )
            check(
                "usuarios: revocar sesiones incrementa version",
                r.status_code == 200 and int(r.json().get("version") or 0) >= 1,
                r.text[:200],
            )
            r = cliente.get("/v1/perfil", headers=_bearer(token_nuevo))
            check("usuarios: token revocado -> 401", r.status_code == 401)
            token_nuevo = _login(cliente, "nuevo.uno", "clave-nueva-2")

            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/coordinador",
                headers=_bearer(token_coord),
                json={"es_coordinador": True},
            )
            check("usuarios: marcar coordinador -> ok", r.status_code == 200)
            r = cliente.get("/v1/admin/verificar", headers=_bearer(token_nuevo))
            check(
                "usuarios: el nuevo coordinador ya puede verificar",
                r.status_code == 200 and r.json().get("coordinador") is True,
            )
            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/coordinador",
                headers=_bearer(token_coord),
                json={"es_coordinador": False},
            )
            r2 = cliente.get("/v1/admin/verificar", headers=_bearer(token_nuevo))
            check(
                "usuarios: quitar coordinador -> 403",
                r.status_code == 200 and r2.status_code == 403,
            )

            # ---- cuentas / asignaciones ----
            r = cliente.get("/v1/admin/cuentas", headers=_bearer(token_coord))
            cuentas = r.json().get("cuentas", [])
            nombres = [c["usuario"] for c in cuentas]
            check(
                "cuentas: solo twitter (sin facebook) y con campos",
                r.status_code == 200
                and "cuenta_fb" not in nombres
                and "cuenta_jus" in nombres
                and all(
                    set(("id", "usuario", "seccion", "tier", "con_sesion", "label"))
                    <= set(c)
                    for c in cuentas
                ),
                str(nombres),
            )
            check(
                "cuentas: pausadas ocultas por defecto",
                "cuenta_jus_pausada" not in nombres,
            )
            r = cliente.get(
                "/v1/admin/cuentas",
                headers=_bearer(token_coord),
                params={"mostrar_pausadas": "true"},
            )
            check(
                "cuentas: mostrar_pausadas=true las incluye",
                "cuenta_jus_pausada"
                in [c["usuario"] for c in r.json().get("cuentas", [])],
            )
            r = cliente.get(
                "/v1/admin/cuentas",
                headers=_bearer(token_coord),
                params={"seccion": "JUS", "mostrar_pausadas": "true"},
            )
            check(
                "cuentas: filtro por seccion",
                {c["usuario"] for c in r.json().get("cuentas", [])}
                == {"cuenta_jus", "cuenta_jus_pausada", "cuenta_inactiva"},
            )
            r = cliente.get(
                "/v1/admin/cuentas",
                headers=_bearer(token_coord),
                params={"solo_con_sesion": "true", "busqueda": "lib"},
            )
            check(
                "cuentas: filtro solo_con_sesion + busqueda",
                [c["usuario"] for c in r.json().get("cuentas", [])] == ["cuenta_lib"],
            )
            r = cliente.get(
                "/v1/admin/cuentas",
                headers=_bearer(token_coord),
                params={"tier": "tier2"},
            )
            check(
                "cuentas: filtro tier",
                [c["usuario"] for c in r.json().get("cuentas", [])] == ["cuenta_ci"],
            )
            r = cliente.get(
                "/v1/admin/cuentas",
                headers=_bearer(token_coord),
                params={"seccion": "LIB", "incluir_ids": str(cuentas_ids["jus"])},
            )
            check(
                "cuentas: incluir_ids conserva asignadas fuera del filtro",
                {c["usuario"] for c in r.json().get("cuentas", [])}
                == {"cuenta_lib", "cuenta_jus"},
            )

            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/asignaciones",
                headers=_bearer(token_coord),
            )
            check(
                "asignaciones: inicio vacio",
                r.status_code == 200 and r.json().get("cuenta_ids") == [],
            )
            r = cliente.put(
                f"/v1/admin/usuarios/{ids_base['operador']}/asignaciones",
                headers=_bearer(token_coord),
                json={
                    "cuenta_ids": [
                        cuentas_ids["lib"],
                        cuentas_ids["lib"],
                        cuentas_ids["ci"],
                    ]
                },
            )
            check(
                "asignaciones: guardar reemplaza y deduplica",
                r.status_code == 200 and r.json().get("total") == 2,
                r.text[:200],
            )
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/asignaciones",
                headers=_bearer(token_coord),
            )
            check(
                "asignaciones: GET devuelve las guardadas",
                set(r.json().get("cuenta_ids", []))
                == {int(cuentas_ids["lib"]), int(cuentas_ids["ci"])},
            )
            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/asignar-seccion",
                headers=_bearer(token_coord),
                json={"seccion": "JUS"},
            )
            datos = r.json()
            check(
                "asignaciones: atajo por seccion agrega activas",
                r.status_code == 200
                and datos.get("agregadas") == 2
                and datos.get("total") == 2
                and datos.get("seccion") == "JUS",
                str(datos),
            )
            r = cliente.post(
                f"/v1/admin/usuarios/{nuevo_id}/asignar-seccion",
                headers=_bearer(token_coord),
                json={"seccion": "XX"},
            )
            check("asignaciones: seccion invalida -> 400", r.status_code == 400)
            r = cliente.put(
                "/v1/admin/usuarios/999999/asignaciones",
                headers=_bearer(token_coord),
                json={"cuenta_ids": []},
            )
            check("asignaciones: usuario inexistente -> 400", r.status_code == 400)

            # ---- configuracion ----
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/config",
                headers=_bearer(token_coord),
            )
            check(
                "config: defaults del modelo",
                r.status_code == 200
                and r.json()["config"]["acciones_por_cuenta"] == 10
                and r.json()["config"]["navegadores"] == 1,
                r.text[:200],
            )
            r = cliente.put(
                f"/v1/admin/usuarios/{ids_base['operador']}/config",
                headers=_bearer(token_coord),
                json={
                    "hashtags": "#Mexico, #Unidad, #mexico, #Tres #Cuatro #Cinco #Seis #Siete",
                    "contexto": "  Contexto  ",
                    "narrativa": "Trasfondo",
                    "urls": "https://x.com/a/status/1\nno-url\nhttps://x.com/b/status/2",
                    "texto_base": "Base",
                    "acciones_por_cuenta": 99,
                    "pausa_seg": 0,
                    "duracion_min": 5,
                    "limite_dia": 100,
                    "navegadores": 9,
                    "sin_imagenes": False,
                    "imagenes": ["foto.jpg", "../malo.png"],
                    "permitir_ajustes": True,
                },
            )
            cfg = r.json().get("config", {})
            check(
                "config: guardar normaliza listas y topes",
                r.status_code == 200
                and cfg.get("hashtags") == ["#Mexico", "#Unidad", "#Tres", "#Cuatro", "#Cinco", "#Seis"]
                and cfg.get("urls") == ["https://x.com/a/status/1", "https://x.com/b/status/2"]
                and cfg.get("acciones_por_cuenta") == 49
                and cfg.get("pausa_seg") == 1
                and cfg.get("duracion_min") == 10
                and cfg.get("limite_dia") == 49
                and cfg.get("navegadores") == 3
                and cfg.get("sin_imagenes") is False
                and cfg.get("imagenes") == ["foto.jpg"]
                and cfg.get("permitir_ajustes") is True,
                str(cfg),
            )
            token_op = _login(cliente, "operador")
            r = cliente.get("/v1/perfil", headers=_bearer(token_op))
            campana = r.json().get("campana", {})
            check(
                "config: el ejecutable recibe la configuracion",
                campana.get("contexto") == "Contexto"
                and campana.get("navegadores") == 3
                and campana.get("hashtags") == cfg.get("hashtags"),
                str(campana)[:300],
            )
            check(
                "config: defaults del reparto de acciones",
                cfg.get("reparto_modo") == "numero"
                and cfg.get("conteo_por_rol") == {}
                and int(cfg.get("imagenes_por_cuenta")) == -1
                and int(cfg.get("probabilidad_imagen")) == 100,
                str(
                    {
                        k: cfg.get(k)
                        for k in (
                            "reparto_modo",
                            "conteo_por_rol",
                            "imagenes_por_cuenta",
                            "probabilidad_imagen",
                        )
                    }
                ),
            )
            r = cliente.put(
                f"/v1/admin/usuarios/{ids_base['operador']}/config",
                headers=_bearer(token_coord),
                json={
                    "reparto_modo": "porcentaje",
                    "conteo_por_rol": {
                        "hashtags": 50,
                        "cita": 30,
                        "rt": 20,
                        "inventado": 9,
                    },
                    "imagenes_por_cuenta": 5,
                    "probabilidad_imagen": 40,
                },
            )
            cfg_pct = r.json().get("config", {})
            check(
                "config: reparto porcentual normaliza claves y modo",
                r.status_code == 200
                and cfg_pct.get("reparto_modo") == "porcentaje"
                and cfg_pct.get("conteo_por_rol")
                == {"hashtags": 50, "cita": 30, "rt": 20}
                and int(cfg_pct.get("imagenes_por_cuenta")) == -1
                and int(cfg_pct.get("probabilidad_imagen")) == 40,
                str(cfg_pct),
            )
            r = cliente.put(
                f"/v1/admin/usuarios/{ids_base['operador']}/config",
                headers=_bearer(token_coord),
                json={
                    "reparto_modo": "numero",
                    "conteo_por_rol": {
                        "hashtags": 2,
                        "cita": 1,
                        "rt": 99,
                        "comentario": 0,
                    },
                    "imagenes_por_cuenta": 2,
                    "probabilidad_imagen": 999,
                },
            )
            cfg_num = r.json().get("config", {})
            check(
                "config: reparto numerico acota cantidades y probabilidad",
                r.status_code == 200
                and cfg_num.get("reparto_modo") == "numero"
                and cfg_num.get("conteo_por_rol")
                == {"hashtags": 2, "cita": 1, "rt": 49}
                and int(cfg_num.get("imagenes_por_cuenta")) == 2
                and int(cfg_num.get("probabilidad_imagen")) == 100,
                str(cfg_num),
            )
            token_op = _login(cliente, "operador")
            campana = cliente.get(
                "/v1/perfil", headers=_bearer(token_op)
            ).json().get("campana", {})
            check(
                "config: el ejecutable recibe el reparto y las imagenes",
                campana.get("reparto_modo") == "numero"
                and campana.get("conteo_por_rol")
                == {"hashtags": 2, "cita": 1, "rt": 49}
                and int(campana.get("imagenes_por_cuenta")) == 2
                and int(campana.get("probabilidad_imagen")) == 100,
                str(campana)[:300],
            )

            # ---- imagenes ----
            r = cliente.post(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes",
                headers=_bearer(token_coord),
                json={
                    "archivos": [
                        {
                            "filename": "foto_prueba.png",
                            "contenido_b64": base64.b64encode(_PNG).decode("ascii"),
                        }
                    ]
                },
            )
            datos_img = r.json()
            check(
                "imagenes: subir base64 -> ok y agrega a la config",
                r.status_code == 200
                and "foto_prueba.png" in datos_img.get("imagenes", [])
                and not datos_img.get("errores"),
                str(datos_img)[:250],
            )
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes",
                headers=_bearer(token_coord),
            )
            check(
                "imagenes: listar metadatos",
                r.status_code == 200
                and any(
                    i.get("nombre") == "foto_prueba.png"
                    for i in r.json().get("imagenes", [])
                ),
            )
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes/foto_prueba.png",
                headers=_bearer(token_coord),
            )
            check(
                "imagenes: descargar devuelve los bytes",
                r.status_code == 200 and r.content == _PNG,
                f"{r.status_code} {len(r.content)}",
            )
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes/no_existe.png",
                headers=_bearer(token_coord),
            )
            check("imagenes: inexistente -> 404", r.status_code == 404)
            r = cliente.post(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes",
                headers=_bearer(token_coord),
                json={"archivos": [{"filename": "malo.png", "contenido_b64": "%%%"}]},
            )
            check(
                "imagenes: base64 invalido se reporta en errores",
                r.status_code == 200 and bool(r.json().get("errores")),
            )
            r = cliente.delete(
                f"/v1/admin/usuarios/{ids_base['operador']}/imagenes/foto_prueba.png",
                headers=_bearer(token_coord),
            )
            check("imagenes: eliminar -> ok", r.status_code == 200)
            r = cliente.get(
                f"/v1/admin/usuarios/{ids_base['operador']}/config",
                headers=_bearer(token_coord),
            )
            check(
                "imagenes: eliminada sale de la config",
                "foto_prueba.png" not in r.json()["config"].get("imagenes", []),
            )

            # ---- eventos ----
            r = cliente.get(
                "/v1/admin/eventos",
                headers=_bearer(token_coord),
                params={"limite": 200},
            )
            eventos = r.json().get("eventos", [])
            tipos = {e.get("tipo") for e in eventos}
            check(
                "eventos: contiene eventos generados por la API",
                r.status_code == 200
                and "usuario_creado" in tipos
                and "config_guardada" in tipos
                and "asignacion_guardada" in tipos,
                str(sorted(t for t in tipos if t)),
            )
            r = cliente.get(
                "/v1/admin/eventos",
                headers=_bearer(token_coord),
                params={"usuario_id": ids_base["operador"], "tipo": "password_reset"},
            )
            check(
                "eventos: filtro por usuario y tipo",
                r.status_code == 200
                and all(
                    e.get("tipo") == "password_reset"
                    and e.get("usuario") == "operador"
                    for e in r.json().get("eventos", [])
                ),
            )
            r = cliente.get(
                "/v1/admin/eventos/tipos", headers=_bearer(token_coord)
            )
            check(
                "eventos: tipos distintos",
                r.status_code == 200
                and "usuario_creado" in r.json().get("tipos", []),
            )

            # ---- releases ----
            zip_bytes = _zip_valido()
            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={
                    "version": "1.2.3",
                    "obligatorio": "true",
                    "notas": "Notas de prueba",
                    "app": "mwx_app",
                    "filename": "MWX-APP-1.2.3.zip",
                },
                content=zip_bytes,
            )
            check(
                "releases: publicar mwx_app -> ok",
                r.status_code == 200
                and r.json().get("version") == "1.2.3"
                and int(r.json().get("tamano") or 0) == len(zip_bytes),
                r.text[:250],
            )
            r = cliente.get(
                "/v1/admin/releases",
                headers=_bearer(token_coord),
                params={"app": "mwx_app", "plataforma": "windows"},
            )
            datos_rel = r.json()
            check(
                "releases: listar mwx_app windows incluye version_actual",
                r.status_code == 200
                and [x.get("version") for x in datos_rel.get("releases", [])]
                == ["1.2.3"]
                and datos_rel.get("version_actual") == "1.1.11",
                str(datos_rel)[:300],
            )
            r = cliente.get(
                "/v1/admin/releases/1.2.3/descargar",
                headers=_bearer(token_coord),
            )
            check(
                "releases: descargar admin devuelve el ZIP",
                r.status_code == 200
                and r.content == zip_bytes
                and "MWX-APP-1.2.3.zip" in r.headers.get("content-disposition", ""),
                str(r.headers.get("content-disposition")),
            )

            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={
                    "version": "9.9.9",
                    "obligatorio": "false",
                    "notas": "",
                    "app": "branding",
                    "filename": "MWX-BRANDING-9.9.9.zip",
                },
                content=zip_bytes,
            )
            check(
                "releases: publicar branding prefija la version",
                r.status_code == 200 and r.json().get("version") == "branding-9.9.9",
                r.text[:200],
            )
            r = cliente.get("/v1/app/version?app=branding")
            check(
                "releases: /v1/app/version?app=branding publico",
                r.status_code == 200
                and r.json().get("version") == "branding-9.9.9"
                and r.json().get("disponible") is True,
                r.text[:200],
            )
            r = cliente.get("/v1/app/descargar?app=branding")
            check(
                "releases: /v1/app/descargar?app=branding devuelve ZIP",
                r.status_code == 200
                and r.content == zip_bytes
                and "MWX-BRANDING-9.9.9.zip"
                in r.headers.get("content-disposition", ""),
                str(r.headers.get("content-disposition")),
            )

            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={"version": "1.0.0", "obligatorio": "false", "app": "coordinador"},
                content=zip_bytes,
            )
            check(
                "releases: publicar coordinador prefija la version",
                r.status_code == 200
                and r.json().get("version") == "coordinador-1.0.0",
                r.text[:200],
            )
            r = cliente.get("/v1/app/version?app=coordinador")
            check(
                "releases: /v1/app/version?app=coordinador publico",
                r.status_code == 200
                and r.json().get("version") == "coordinador-1.0.0",
                r.text[:200],
            )
            r = cliente.get("/v1/app/descargar?app=coordinador")
            check(
                "releases: /v1/app/descargar?app=coordinador devuelve ZIP",
                r.status_code == 200
                and r.content == zip_bytes
                and "MWX-COORDINADOR-1.0.0.zip"
                in r.headers.get("content-disposition", ""),
                str(r.headers.get("content-disposition")),
            )
            r = cliente.get("/v1/app/version")
            check(
                "releases: mwx_app no recibe branding ni coordinador",
                r.status_code == 200 and r.json().get("version") == "1.2.3",
                r.text[:200],
            )
            r = cliente.get(
                "/v1/admin/releases",
                headers=_bearer(token_coord),
                params={"app": "mwx_app", "plataforma": "windows"},
            )
            check(
                "releases: listar mwx_app excluye otras apps",
                [x.get("version") for x in r.json().get("releases", [])] == ["1.2.3"],
            )
            r = cliente.get(
                "/v1/admin/releases",
                headers=_bearer(token_coord),
                params={"app": "coordinador"},
            )
            check(
                "releases: listar coordinador",
                [x.get("version") for x in r.json().get("releases", [])]
                == ["coordinador-1.0.0"]
                and r.json().get("version_actual") == "1.0.2",
                r.text[:200],
            )
            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={"version": "1.2.3", "app": "mwx_app"},
                content=zip_bytes,
            )
            r2 = cliente.get("/v1/admin/releases?app=mwx_app", headers=_bearer(token_coord))
            check(
                "releases: republicar misma version es UPSERT",
                r.status_code == 200
                and [x.get("version") for x in r2.json().get("releases", [])]
                == ["1.2.3"],
            )
            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={"version": "1.2.3", "app": "mwx_app"},
                content=b"",
            )
            check("releases: body vacio -> 400", r.status_code == 400)
            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_coord), "Content-Type": "application/zip"},
                params={"app": "mwx_app"},
                content=zip_bytes,
            )
            check("releases: sin version -> 422 uniforme", r.status_code == 422)
            r = cliente.post(
                "/v1/admin/releases",
                headers={**_bearer(token_op), "Content-Type": "application/zip"},
                params={"version": "7.7.7", "app": "mwx_app"},
                content=zip_bytes,
            )
            check(
                "releases: usuario normal no puede publicar",
                r.status_code == 403,
            )

            # ---- revocar todas / eliminar ----
            r = cliente.post(
                "/v1/admin/sesiones/revocar-todas", headers=_bearer(token_coord)
            )
            check(
                "sesiones: revocar todas -> total >= usuarios",
                r.status_code == 200 and int(r.json().get("total") or 0) >= 3,
                r.text[:200],
            )
            r = cliente.get("/v1/perfil", headers=_bearer(token_op))
            check("sesiones: token viejo invalidado -> 401", r.status_code == 401)
            token_coord = _login(cliente, "coord")

            r = cliente.delete(
                f"/v1/admin/usuarios/{nuevo_id}", headers=_bearer(token_coord)
            )
            check(
                "usuarios: eliminar devuelve conteos",
                r.status_code == 200
                and r.json().get("ok") is True
                and int(r.json().get("asignaciones") or 0) == 2
                and int(r.json().get("config") or 0) == 0,
                r.text[:200],
            )
            r = cliente.get("/v1/admin/usuarios", headers=_bearer(token_coord))
            check(
                "usuarios: eliminado ya no aparece",
                "nuevo.uno"
                not in [u.get("username") for u in r.json().get("usuarios", [])],
            )
            with cdb.get_db_session() as db:
                quedan_asig = (
                    db.query(AppAsignacion)
                    .filter(AppAsignacion.usuario_id == nuevo_id)
                    .count()
                )
                quedan_eventos = (
                    db.query(AppEvento)
                    .filter(AppEvento.usuario_id == nuevo_id)
                    .count()
                )
            check(
                "usuarios: eliminar limpia asignaciones y eventos",
                quedan_asig == 0 and quedan_eventos == 0,
                f"{quedan_asig}/{quedan_eventos}",
            )
            token_op = _login(cliente, "operador")
            r = cliente.delete(
                f"/v1/admin/usuarios/{ids_base['envcoord']}",
                headers=_bearer(token_op),
            )
            check(
                "usuarios: usuario normal eliminar -> 403",
                r.status_code == 403,
                str(r.status_code),
            )
    finally:
        if coord_previo is None:
            os.environ.pop(_ENV_COORD, None)
        else:
            os.environ[_ENV_COORD] = coord_previo
        if url_previo is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = url_previo
        if openai_previo is None:
            os.environ.pop("OPENAI_API_KEY", None)
        else:
            os.environ["OPENAI_API_KEY"] = openai_previo
        cdb.SessionLocal.configure(bind=engine_previo)
        cdb.engine = engine_previo
        cdb._ES_SQLITE = es_sqlite_previo
        engine_temp.dispose()
        shutil.rmtree(tmp, ignore_errors=True)
        limpiar_rate_limit()


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
