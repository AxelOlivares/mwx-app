# -*- coding: utf-8 -*-
"""Tests del acceso total de branding en la API MWX (`api/main.py`).

Sin red y SIN tocar `data/` ni la BD real: se monta una SQLite temporal
re-apuntando `core.database.SessionLocal` durante la prueba y se restaura al
final (mismo patron que `tests/test_mwx_api.py`).

Cubre:
  - `_usuarios_branding` / `_es_usuario_branding` (CSV tolerante, sin
    mayusculas/espacios y con variable vacia);
  - usuario normal: solo asignadas, twitter y activas (`incluir_inactivas` se
    ignora);
  - usuario de branding (`MWX_BRANDING_USERS`): TODAS las cuentas twitter
    activas por defecto;
  - branding con `?incluir_inactivas=1`: tambien las inactivas;
  - los campos nuevos (`activa`, `status`, `pausada_activacion`,
    `verificacion_pendiente`) viajan en login/perfil;
  - login normal sin cambios de alcance (solo asignadas/activas).

Uso:
    .venv/Scripts/python.exe tests/test_mwx_api_branding.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_ENV_BRANDING = "MWX_BRANDING_USERS"


def _con_bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(cliente, username: str, password: str = "clave-segura"):
    return cliente.post(
        "/v1/login",
        json={
            "username": username,
            "password": password,
            "machine_id": "maquina-branding-test",
        },
    )


def _usuarios(respuesta) -> list:
    datos = respuesta.json() if respuesta.status_code == 200 else {}
    return [cuenta.get("usuario") for cuenta in datos.get("cuentas", [])]


def run(check) -> None:
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select

    import core.database as cdb
    from core.app_auth import hash_password
    from core.models import AppAsignacion, AppUsuario, Cuenta
    from api.deps import limpiar_rate_limit

    tmp = Path(tempfile.mkdtemp(prefix="mwx_api_branding_test_"))
    db_path = tmp / "mwx_api_branding_test.db"
    url_temp = f"sqlite:///{db_path.as_posix()}"

    branding_previo = os.environ.get(_ENV_BRANDING)
    url_previo = os.environ.get("DATABASE_URL")
    openai_previo = os.environ.get("OPENAI_API_KEY")
    os.environ["DATABASE_URL"] = url_temp
    os.environ.setdefault("OPENAI_API_KEY", "sk-test-mwx-branding-import")
    os.environ.pop(_ENV_BRANDING, None)

    engine_previo = cdb.engine
    es_sqlite_previo = cdb._ES_SQLITE
    engine_temp = create_engine(
        url_temp, connect_args={"check_same_thread": False}
    )
    cdb.engine = engine_temp
    cdb._ES_SQLITE = True
    cdb.SessionLocal.configure(bind=engine_temp)
    limpiar_rate_limit()

    try:
        cdb.init_db()

        with cdb.get_db_session() as db:
            normal = AppUsuario(
                username="normal",
                password_hash=hash_password("clave-segura"),
                nombre="Usuario Normal",
                activo=True,
                token_version=0,
            )
            branding = AppUsuario(
                username="branding",
                password_hash=hash_password("clave-segura"),
                nombre="Usuario Branding",
                activo=True,
                token_version=0,
            )
            db.add_all([normal, branding])
            db.flush()

            def _cuenta(usuario, **extra):
                datos = {
                    "usuario": usuario,
                    "password": f"pw-{usuario}",
                    "plataforma": "twitter",
                    "activa": True,
                    "nombre_mostrado": f"Nombre {usuario}",
                    "status": "imported",
                    "pausada_activacion": False,
                    "verificacion_pendiente": False,
                }
                datos.update(extra)
                return Cuenta(**datos)

            alfa = _cuenta(
                "alfa",
                pausada_activacion=True,
                verificacion_pendiente=True,
            )
            beta = _cuenta("beta")
            gamma = _cuenta("gamma", activa=False)
            delta = _cuenta("delta", plataforma="facebook")
            epsilon = _cuenta("epsilon")
            zeta = _cuenta("zeta", activa=False, status="suspendida")
            db.add_all([alfa, beta, gamma, delta, epsilon, zeta])
            db.flush()
            db.add_all(
                [
                    AppAsignacion(usuario_id=normal.id, cuenta_id=alfa.id),
                    AppAsignacion(usuario_id=normal.id, cuenta_id=beta.id),
                    AppAsignacion(usuario_id=normal.id, cuenta_id=gamma.id),
                    AppAsignacion(usuario_id=normal.id, cuenta_id=delta.id),
                ]
            )

        import api.main as api_main

        # --- Helpers de branding (sin red) ------------------------------
        check(
            "branding: variable vacia -> sin usuarios",
            api_main._usuarios_branding() == set()
            and api_main._es_usuario_branding("branding") is False,
        )
        os.environ[_ENV_BRANDING] = " Branding , OtRo,,  "
        check(
            "branding: CSV tolerante (minusculas, espacios y vacios)",
            api_main._usuarios_branding() == {"branding", "otro"},
            str(api_main._usuarios_branding()),
        )
        check(
            "branding: coincide por username case-insensitive",
            api_main._es_usuario_branding("BRANDING") is True
            and api_main._es_usuario_branding(SimpleNamespace(username="OtRo"))
            is True
            and api_main._es_usuario_branding("normal") is False,
        )
        os.environ.pop(_ENV_BRANDING, None)

        with TestClient(api_main.app) as cliente:
            # --- Login normal sin cambios de alcance ---------------------
            limpiar_rate_limit()
            r = _login(cliente, "normal")
            check("login normal: 200", r.status_code == 200)
            check(
                "login normal: solo asignadas/activas/twitter",
                _usuarios(r) == ["alfa", "beta"],
                str(_usuarios(r)),
            )
            cuerpo = r.json() if r.status_code == 200 else {}
            token_normal = cuerpo.get("token") or ""
            alfa_login = (cuerpo.get("cuentas") or [{}])[0]
            check(
                "login normal: campos nuevos presentes",
                alfa_login.get("activa") is True
                and alfa_login.get("status") == "imported"
                and alfa_login.get("pausada_activacion") is True
                and alfa_login.get("verificacion_pendiente") is True,
                str(alfa_login),
            )

            r = cliente.get(
                "/v1/perfil?incluir_inactivas=1", headers=_con_bearer(token_normal)
            )
            check(
                "perfil normal: ignora incluir_inactivas",
                r.status_code == 200
                and _usuarios(r) == ["alfa", "beta"]
                and all("password" not in c for c in r.json().get("cuentas", [])),
                str(_usuarios(r)),
            )

            # --- Sin la env, el usuario de branding no tiene privilegio --
            limpiar_rate_limit()
            r = _login(cliente, "branding")
            check(
                "branding sin env: sin asignaciones -> 0 cuentas",
                r.status_code == 200 and _usuarios(r) == [],
                str(_usuarios(r)),
            )

            # --- Con la env, branding ve TODA la flota twitter activa -----
            os.environ[_ENV_BRANDING] = "branding"
            limpiar_rate_limit()
            r = _login(cliente, "branding")
            check("login branding: 200", r.status_code == 200)
            check(
                "login branding: todas las activas (no inactivas/facebook)",
                _usuarios(r) == ["alfa", "beta", "epsilon"],
                str(_usuarios(r)),
            )
            token_branding = (r.json() if r.status_code == 200 else {}).get(
                "token"
            ) or ""

            r = cliente.get("/v1/perfil", headers=_con_bearer(token_branding))
            check(
                "perfil branding: todas las activas por defecto",
                r.status_code == 200
                and _usuarios(r) == ["alfa", "beta", "epsilon"],
                str(_usuarios(r)),
            )
            check(
                "perfil branding: sin password",
                r.status_code == 200
                and all("password" not in c for c in r.json().get("cuentas", [])),
            )

            r = cliente.get(
                "/v1/perfil?incluir_inactivas=1",
                headers=_con_bearer(token_branding),
            )
            perfil = r.json() if r.status_code == 200 else {}
            cuentas = {c.get("usuario"): c for c in perfil.get("cuentas", [])}
            check(
                "perfil branding: incluir_inactivas=1 devuelve tambien inactivas",
                _usuarios(r) == ["alfa", "beta", "epsilon", "gamma", "zeta"],
                str(_usuarios(r)),
            )
            check(
                "perfil branding: activa refleja la BD (zeta inactiva)",
                cuentas.get("zeta", {}).get("activa") is False
                and cuentas.get("gamma", {}).get("activa") is False
                and cuentas.get("alfa", {}).get("activa") is True,
                str(cuentas.get("zeta")),
            )
            check(
                "perfil branding: status/pausada/verificacion viajan",
                cuentas.get("alfa", {}).get("status") == "imported"
                and cuentas.get("alfa", {}).get("pausada_activacion") is True
                and cuentas.get("alfa", {}).get("verificacion_pendiente")
                is True
                and cuentas.get("zeta", {}).get("status") == "suspendida",
                str(cuentas.get("alfa")),
            )
            check(
                "perfil branding: no incluye cuentas de otras plataformas",
                "delta" not in cuentas,
            )

            # --- Suspender cuentas (marca que X expone en el brandeo) -----
            r = cliente.post(
                "/v1/cuentas/suspender",
                json={"usuarios": ["beta"]},
            )
            check(
                "suspender: sin token -> 401",
                r.status_code == 401 and r.json().get("ok") is False,
                str(r.json()),
            )

            r = cliente.post(
                "/v1/cuentas/suspender",
                json={"usuarios": ["@BETA"], "motivo": "cuenta suspendida por X"},
                headers=_con_bearer(token_branding),
            )
            datos_susp = r.json() if r.status_code == 200 else {}
            check("suspender: 200 con motivo", r.status_code == 200, str(datos_susp))
            check(
                "suspender: cuenta visible eliminada y normalizada",
                datos_susp.get("ok") is True
                and datos_susp.get("eliminadas") == 1
                and datos_susp.get("actualizadas") == 1
                and datos_susp.get("usuarios") == ["beta"],
                str(datos_susp),
            )

            with cdb.get_db_session() as db:
                filas = (
                    db.execute(
                        select(Cuenta).where(
                            Cuenta.usuario.in_(["beta", "epsilon"])
                        )
                    )
                    .scalars()
                    .all()
                )
                por_usuario = {fila.usuario: fila for fila in filas}
                beta_db = por_usuario.get("beta")
                epsilon_db = por_usuario.get("epsilon")
                check(
                    "suspender: beta fue ELIMINADA de la BD",
                    beta_db is None,
                    str(getattr(beta_db, "usuario", None)),
                )
                check(
                    "suspender: epsilon no se toca",
                    epsilon_db is not None
                    and epsilon_db.activa is True
                    and epsilon_db.status == "imported",
                    str(
                        (
                            getattr(epsilon_db, "activa", None),
                            getattr(epsilon_db, "status", None),
                        )
                    ),
                )

            r = cliente.post(
                "/v1/cuentas/suspender",
                json={"usuarios": ["", "  ", "@ "]},
                headers=_con_bearer(token_branding),
            )
            check(
                "suspender: usuarios vacios tras normalizar -> 200/0",
                r.status_code == 200
                and r.json().get("ok") is True
                and r.json().get("eliminadas") == 0
                and r.json().get("actualizadas") == 0
                and r.json().get("usuarios") == [],
                str(r.json()),
            )

            r = cliente.post(
                "/v1/cuentas/suspender",
                json={"usuarios": []},
                headers=_con_bearer(token_branding),
            )
            check(
                "suspender: lista vacia -> 422 uniforme",
                r.status_code == 422 and r.json().get("ok") is False,
                str(r.json()),
            )

            r = cliente.post(
                "/v1/cuentas/suspender",
                json={"usuarios": ["gamma"]},
                headers=_con_bearer(token_normal),
            )
            check(
                "suspender: cuenta no visible para el usuario no se toca",
                r.status_code == 200
                and r.json().get("actualizadas") == 0
                and r.json().get("usuarios") == [],
                str(r.json()),
            )

            # --- Cliente del ejecutable (best-effort, sin red real) -------
            from mwx_app.api_client import MWXClient

            class _SesionFalsa:
                def __init__(self, respuestas=None):
                    self.respuestas = list(respuestas or [])
                    self.llamadas = []

                def request(self, metodo, url, headers=None, json=None, timeout=None):
                    self.llamadas.append(
                        {
                            "metodo": metodo,
                            "url": url,
                            "headers": dict(headers or {}),
                            "json": json,
                        }
                    )
                    return self.respuestas.pop(0)

            class _RespuestaFalsa:
                def __init__(self, estado=200, datos=None):
                    self.status_code = estado
                    self._datos = datos

                def json(self):
                    return self._datos

            sesion = _SesionFalsa(
                [
                    _RespuestaFalsa(
                        200,
                        {"ok": True, "actualizadas": 1, "usuarios": ["beta"]},
                    )
                ]
            )
            resultado = MWXClient("https://api.test", session=sesion).marcar_suspendidas(
                "token", ["@BETA", "beta", ""], motivo="suspendida por X"
            )
            llamada = sesion.llamadas[0] if sesion.llamadas else {}
            check(
                "cliente: POST /v1/cuentas/suspender con usuarios normalizados",
                resultado.get("ok") is True
                and resultado.get("actualizadas") == 1
                and llamada.get("metodo") == "POST"
                and str(llamada.get("url", "")).endswith("/v1/cuentas/suspender")
                and llamada.get("json", {}).get("usuarios") == ["beta"]
                and llamada.get("json", {}).get("motivo") == "suspendida por X"
                and llamada.get("headers", {}).get("Authorization")
                == "Bearer token",
                str(llamada),
            )

            sesion = _SesionFalsa([])
            resultado = MWXClient("https://api.test", session=sesion).marcar_suspendidas(
                "token", ["", "  "]
            )
            check(
                "cliente: sin usuarios no toca la red",
                resultado == {"ok": True, "actualizadas": 0}
                and sesion.llamadas == [],
                str(resultado),
            )

            sesion = _SesionFalsa([_RespuestaFalsa(404, {"ok": False})])
            resultado = MWXClient("https://api.test", session=sesion).marcar_suspendidas(
                "token", ["beta"]
            )
            check(
                "cliente: backend viejo 404 no lanza (ok False)",
                resultado.get("ok") is False
                and resultado.get("actualizadas") == 0
                and bool(resultado.get("error")),
                str(resultado),
            )

            sesion = _SesionFalsa([_RespuestaFalsa(500, {"ok": False})])
            resultado = MWXClient("https://api.test", session=sesion).marcar_suspendidas(
                "token", ["beta"]
            )
            check(
                "cliente: 500 tampoco lanza (best-effort)",
                resultado.get("ok") is False
                and resultado.get("actualizadas") == 0,
                str(resultado),
            )

    finally:
        if branding_previo is None:
            os.environ.pop(_ENV_BRANDING, None)
        else:
            os.environ[_ENV_BRANDING] = branding_previo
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
