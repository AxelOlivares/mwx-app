# -*- coding: utf-8 -*-
"""Tests de la paridad de flota local del ejecutable MWX APP.

Sin Chrome, sin red y sin tocar `data/` real (SQLite temporales y fakes):

  (1) `core.app_admin`: normalizacion de `secciones`/`proxies_pais`, defaults
      y guardado/lectura de la config (7 campos nuevos).
  (2) `core.database`: migracion idempotente de `app_config` (SQLite) con las
      columnas nuevas.
  (3) `api.main`: `_campana_payload` (con y sin atributos nuevos),
      `_secciones_flota_payload`, `_proxies_pais_payload` y `_cuenta_payload`
      (incluye `seccion`).
  (4) `mwx_app.runner.config_efectiva`: campos nuevos, ajustes locales que NO
      pisan seccion/proxies, normalizacion de basura y defaults de payload
      viejo.
  (5) `mwx_app.runner.ejecutar_campana`: kwargs pasados solo si el ejecutor
      los soporta (compatibilidad con firmas viejas), y `diagnostico_cuentas`
      en modo seccion y modo historico.
  (6) `mwx_app.store`: `sincronizar_perfil` normaliza y guarda `seccion`.
  (7) AppTest de la pestana Campana del panel web con los widgets nuevos.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_TMP_IMPORT = Path(tempfile.mkdtemp(prefix="mwx_local_parity_import_"))
os.environ.setdefault(
    "DATABASE_URL", f"sqlite:///{(_TMP_IMPORT / 'bootstrap.db').as_posix()}"
)

import atexit  # noqa: E402

atexit.register(shutil.rmtree, _TMP_IMPORT, True)


# ---------------------------------------------------------------------------
# Utilidades de BD temporal
# ---------------------------------------------------------------------------


@contextmanager
def _bd_temporal(prefix: str = "mwx_parity_db_"):
    """SQLite temporal con sesiones commit/rollback (sin tocar `data/`)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import core.models  # noqa: F401
    from core.database import Base

    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    engine = create_engine(
        f"sqlite:///{(tmp / 'app.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Fabrica = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def _sesion():
        db = Fabrica()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    try:
        yield _sesion, Fabrica, tmp
    finally:
        engine.dispose()
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# (1) core.app_admin: helpers + config
# ---------------------------------------------------------------------------


def _probar_admin_helpers(check) -> None:
    from core import app_admin

    n = app_admin.normalizar_secciones_flota
    check(
        "admin: secciones acepta lista con alias y devuelve orden canonico",
        n(["jus", "Libertad", "CI", "ci", "JUS", "basura", ""])
        == ["CI", "LIB", "JUS"],
        str(n(["jus", "Libertad", "CI", "ci", "JUS", "basura", ""])),
    )
    check(
        "admin: secciones acepta JSON string con alias",
        n('["JUS", "justicia", "IP"]') == ["IP", "JUS"],
    )
    check(
        "admin: secciones acepta texto separado",
        n("Justicia, libertad; CI | institucion privada")
        == ["CI", "IP", "LIB", "JUS"],
        str(n("Justicia, libertad; CI | institucion privada")),
    )
    check(
        "admin: secciones normaliza mayusculas/espacios y alias",
        n("  jUs ") == ["JUS"]
        and n("Ciudadanía") == ["CI"]
        and n("Centro-Izquierda") == []
        and n("CD") == [],
        str((n("  jUs "), n("Ciudadanía"), n("CD"))),
    )
    check(
        "admin: secciones acepta dict y set",
        n({"jus": 1, "CI": True}) == ["CI", "JUS"]
        and n({"LIB", "JUS"}) == ["LIB", "JUS"],
        str((n({"jus": 1, "CI": True}), n({"LIB", "JUS"}))),
    )
    check(
        "admin: secciones descarta basura y tipos raros",
        n(None) == []
        and n("") == []
        and n("[JUS") == []
        and n("foo bar") == []
        and n(123) == []
        and n([]) == [],
    )
    p = app_admin.normalizar_proxies_pais
    check(
        "admin: proxies_pais normaliza y default mexico",
        p("Mexico") == "mexico"
        and p("  USA ") == "usa"
        and p("") == "mexico"
        and p(None) == "mexico"
        and len(p("x" * 40)) == 20,
        str((p("Mexico"), p("  USA "), p(None), len(p("x" * 40)))),
    )

    defaults = {
        "secciones": [],
        "usar_proxy": False,
        "proxies_pais": "mexico",
        "capturar_url": True,
        "dar_like": False,
        "permitir_pausadas": False,
        "esperar_captcha_seg": 0,
    }
    check(
        "admin: CONFIG_DEFECTO trae los 7 campos de flota local",
        all(app_admin.CONFIG_DEFECTO.get(k) == v for k, v in defaults.items()),
        str({k: app_admin.CONFIG_DEFECTO.get(k) for k in defaults}),
    )
    check(
        "admin: __all__ exporta helpers nuevos",
        {
            "normalizar_secciones_flota",
            "normalizar_proxies_pais",
            "SECCIONES_FLOTA_VALIDAS",
        }
        <= set(app_admin.__all__),
    )

    with _bd_temporal() as (sesion, Fabrica, _tmp):
        original = app_admin.obtener_sesion
        app_admin.obtener_sesion = sesion
        try:
            from core.models import AppConfig, AppUsuario

            db = Fabrica()
            try:
                usuario = AppUsuario(
                    username="flota", password_hash="hash-fake", activo=True
                )
                db.add(usuario)
                db.commit()
                uid = int(usuario.id)
            finally:
                db.close()

            inicial = app_admin.obtener_config_app(uid)
            check(
                "admin config: defaults de flota sin fila",
                all(inicial.get(k) == v for k, v in defaults.items()),
                str({k: inicial.get(k) for k in defaults}),
            )

            guardado = app_admin.guardar_config_app(
                uid,
                {
                    "hashtags": "mexico",
                    "secciones": ["jus", "Libertad", "JUS", "CD"],
                    "usar_proxy": True,
                    "proxies_pais": "  USA ",
                    "capturar_url": False,
                    "dar_like": "si",
                    "permitir_pausadas": 1,
                    "esperar_captcha_seg": 30,
                },
            )
            conf = guardado.get("config") or {}
            check(
                "admin config: guardar normaliza los 7 campos",
                guardado.get("ok") is True
                and conf.get("secciones") == ["LIB", "JUS"]
                and conf.get("usar_proxy") is True
                and conf.get("proxies_pais") == "usa"
                and conf.get("capturar_url") is False
                and conf.get("dar_like") is True
                and conf.get("permitir_pausadas") is True
                and conf.get("esperar_captcha_seg") == 30,
                str(guardado.get("error") or conf),
            )
            leida = app_admin.obtener_config_app(uid)
            check(
                "admin config: leer devuelve los 7 campos guardados",
                leida.get("secciones") == ["LIB", "JUS"]
                and leida.get("usar_proxy") is True
                and leida.get("proxies_pais") == "usa"
                and leida.get("capturar_url") is False
                and leida.get("dar_like") is True
                and leida.get("permitir_pausadas") is True
                and leida.get("esperar_captcha_seg") == 30,
                str({k: leida.get(k) for k in defaults}),
            )
            db = Fabrica()
            try:
                fila = (
                    db.query(AppConfig)
                    .filter(AppConfig.usuario_id == uid)
                    .one()
                )
                check(
                    "admin config: secciones se persiste como JSON canonico",
                    json.loads(fila.secciones) == ["LIB", "JUS"],
                    str(fila.secciones),
                )
            finally:
                db.close()

            parcial = app_admin.guardar_config_app(
                uid, {"hashtags": "solo viejo"}
            )
            leida_parcial = app_admin.obtener_config_app(uid)
            check(
                "admin config: payload SIN las 7 claves nuevas conserva lo guardado",
                parcial.get("ok") is True
                and parcial["config"].get("secciones") == ["LIB", "JUS"]
                and parcial["config"].get("usar_proxy") is True
                and parcial["config"].get("proxies_pais") == "usa"
                and parcial["config"].get("capturar_url") is False
                and parcial["config"].get("dar_like") is True
                and parcial["config"].get("permitir_pausadas") is True
                and parcial["config"].get("esperar_captcha_seg") == 30
                and leida_parcial.get("secciones") == ["LIB", "JUS"]
                and leida_parcial.get("usar_proxy") is True
                and leida_parcial.get("proxies_pais") == "usa"
                and leida_parcial.get("esperar_captcha_seg") == 30,
                str(parcial.get("error") or leida_parcial),
            )

            db = Fabrica()
            try:
                usuario2 = AppUsuario(
                    username="flota_nueva", password_hash="hash-fake", activo=True
                )
                db.add(usuario2)
                db.commit()
                uid2 = int(usuario2.id)
            finally:
                db.close()
            nueva = app_admin.guardar_config_app(uid2, {"hashtags": "x"})
            check(
                "admin config: fila NUEVA sin las 7 claves usa defaults",
                nueva.get("ok") is True
                and nueva["config"].get("secciones") == []
                and nueva["config"].get("usar_proxy") is False
                and nueva["config"].get("proxies_pais") == "mexico"
                and nueva["config"].get("capturar_url") is True
                and nueva["config"].get("dar_like") is False
                and nueva["config"].get("permitir_pausadas") is False
                and nueva["config"].get("esperar_captcha_seg") == 0,
                str(nueva.get("error") or nueva.get("config")),
            )

            topes = app_admin.guardar_config_app(
                uid,
                {"secciones": "basura", "proxies_pais": "", "esperar_captcha_seg": 9999},
            )
            check(
                "admin config: acota esperar_captcha_seg y limpia basura",
                topes.get("ok") is True
                and topes["config"].get("secciones") == []
                and topes["config"].get("proxies_pais") == "mexico"
                and topes["config"].get("esperar_captcha_seg") == 900,
                str(topes.get("config")),
            )
            check(
                "admin config: usuario inexistente no guarda",
                app_admin.guardar_config_app(999999, {"secciones": ["JUS"]}).get("ok")
                is False,
            )
        finally:
            app_admin.obtener_sesion = original


# ---------------------------------------------------------------------------
# (2) core.database: migracion app_config
# ---------------------------------------------------------------------------


def _probar_migracion(check) -> None:
    import core.database as cdb
    from sqlalchemy import create_engine, text

    nuevas = (
        "secciones",
        "usar_proxy",
        "proxies_pais",
        "capturar_url",
        "dar_like",
        "permitir_pausadas",
        "esperar_captcha_seg",
    )
    check(
        "migracion app_config: APP_CONFIG_COLUMNAS_NUEVAS incluye las 7 columnas",
        all(
            any(nombre == col for nombre, _ in cdb.APP_CONFIG_COLUMNAS_NUEVAS)
            for col in nuevas
        )
        and all(
            definicion
            for _, definicion in cdb.APP_CONFIG_COLUMNAS_NUEVAS
        ),
    )
    tmp = Path(tempfile.mkdtemp(prefix="mwx_parity_migra_"))
    try:
        engine = create_engine("sqlite:///" + (tmp / "vieja.db").as_posix())
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE app_config ("
                    "id INTEGER PRIMARY KEY, usuario_id INTEGER, hashtags TEXT, "
                    "contexto TEXT, narrativa TEXT, urls TEXT, texto_base TEXT, "
                    "acciones_por_cuenta INTEGER, pausa_seg INTEGER, "
                    "duracion_min INTEGER, limite_dia INTEGER, imagenes TEXT, "
                    "permitir_ajustes BOOLEAN, actualizado DATETIME)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO app_config (id, usuario_id, hashtags, imagenes) "
                    "VALUES (1, 1, '[]', '[]')"
                )
            )
            primera = cdb._migrar_app_config_sqlite(conn)
            segunda = cdb._migrar_app_config_sqlite(conn)
            columnas = [
                fila[1]
                for fila in conn.execute(text("PRAGMA table_info(app_config)"))
            ]
            fila = conn.execute(
                text(
                    "SELECT secciones, usar_proxy, proxies_pais, capturar_url, "
                    "dar_like, permitir_pausadas, esperar_captcha_seg "
                    "FROM app_config WHERE id=1"
                )
            ).first()
        check(
            "migracion app_config: agrega las 7 columnas y es idempotente",
            primera is True
            and segunda is False
            and all(col in columnas for col in nuevas),
            str(columnas),
        )
        check(
            "migracion app_config: defaults en filas existentes",
            fila is not None
            and fila[0] == "[]"
            and int(fila[1]) == 0
            and fila[2] == "mexico"
            and int(fila[3]) == 1
            and int(fila[4]) == 0
            and int(fila[5]) == 0
            and int(fila[6]) == 0,
            str(tuple(fila) if fila else None),
        )
        engine.dispose()

        # Wrapper global (rama SQLite) usando engine temporal monkeypatcheado.
        engine2 = create_engine("sqlite:///" + (tmp / "vieja2.db").as_posix())
        with engine2.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE app_config ("
                    "id INTEGER PRIMARY KEY, usuario_id INTEGER, hashtags TEXT)"
                )
            )
        engine_previo = cdb.engine
        es_sqlite_previo = cdb._ES_SQLITE
        cdb.engine = engine2
        cdb._ES_SQLITE = True
        try:
            cdb._migrar_columnas_app_config()
            cdb._migrar_columnas_app_config()
            with engine2.connect() as conn:
                columnas2 = [
                    fila[1]
                    for fila in conn.execute(text("PRAGMA table_info(app_config)"))
                ]
        finally:
            cdb.engine = engine_previo
            cdb._ES_SQLITE = es_sqlite_previo
            engine2.dispose()
        check(
            "migracion app_config: _migrar_columnas_app_config aplica 2 veces sin fallar",
            all(col in columnas2 for col in nuevas),
            str(columnas2),
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# (3) api.main: payloads
# ---------------------------------------------------------------------------


def _config_falsa(**extra):
    datos = {
        "hashtags": "[]",
        "contexto": "",
        "narrativa": "",
        "urls": "[]",
        "texto_base": "",
        "acciones_por_cuenta": 10,
        "pausa_seg": 2,
        "duracion_min": 60,
        "limite_dia": 49,
        "imagenes": "[]",
        "permitir_ajustes": False,
    }
    datos.update(extra)
    return SimpleNamespace(**datos)


def _probar_api_payloads(check) -> None:
    import api.main as api_main

    defaults = {
        "secciones": [],
        "usar_proxy": False,
        "proxies_pais": "mexico",
        "capturar_url": True,
        "dar_like": False,
        "permitir_pausadas": False,
        "esperar_captcha_seg": 0,
    }
    payload_none = api_main._campana_payload(None)
    check(
        "api: _campana_payload(None) incluye defaults de flota local",
        all(payload_none.get(k) == v for k, v in defaults.items()),
        str({k: payload_none.get(k) for k in defaults}),
    )
    payload_viejo = api_main._campana_payload(_config_falsa())
    check(
        "api: _campana_payload sin atributos nuevos -> defaults",
        all(payload_viejo.get(k) == v for k, v in defaults.items()),
        str({k: payload_viejo.get(k) for k in defaults}),
    )
    payload = api_main._campana_payload(
        _config_falsa(
            hashtags='["#Uno"]',
            urls="[]",
            secciones='["jus", "Libertad", "JUS", "CI"]',
            usar_proxy=True,
            proxies_pais="  USA ",
            capturar_url=False,
            dar_like=True,
            permitir_pausadas=True,
            esperar_captcha_seg="45",
        )
    )
    check(
        "api: _campana_payload lee y normaliza los 7 campos nuevos",
        payload.get("secciones") == ["CI", "LIB", "JUS"]
        and payload.get("usar_proxy") is True
        and payload.get("proxies_pais") == "usa"
        and payload.get("capturar_url") is False
        and payload.get("dar_like") is True
        and payload.get("permitir_pausadas") is True
        and payload.get("esperar_captcha_seg") == 45,
        str({k: payload.get(k) for k in defaults}),
    )
    payload_basura = api_main._campana_payload(
        _config_falsa(
            secciones="[mal",
            proxies_pais="",
            capturar_url=None,
            esperar_captcha_seg="basura",
        )
    )
    check(
        "api: _campana_payload tolera basura y None",
        payload_basura.get("secciones") == []
        and payload_basura.get("proxies_pais") == "mexico"
        and payload_basura.get("capturar_url") is True
        and payload_basura.get("esperar_captcha_seg") == 0,
        str({k: payload_basura.get(k) for k in defaults}),
    )

    sf = api_main._secciones_flota_payload
    check(
        "api: _secciones_flota_payload canonicaliza alias y ordena",
        sf('["jus", "Libertad", "CI", "JUS", "basura"]') == ["CI", "LIB", "JUS"]
        and sf(["JUS", "JUS"]) == ["JUS"]
        and sf({"jus": 1, "CI": True}) == ["CI", "JUS"]
        and sf(None) == []
        and sf("[mal") == []
        and sf(123) == [],
        str((sf('["jus", "Libertad", "CI"]'), sf(None), sf(123))),
    )
    pp = api_main._proxies_pais_payload
    check(
        "api: _proxies_pais_payload normaliza y default mexico",
        pp("Mexico") == "mexico"
        and pp("  Canada ") == "canada"
        and pp("") == "mexico"
        and pp(None) == "mexico"
        and len(pp("z" * 40)) == 20,
        str((pp("Mexico"), pp(None), len(pp("z" * 40)))),
    )

    from core.models import Cuenta

    cuenta = Cuenta(
        usuario="cu_parity",
        plataforma="twitter",
        seccion="JUS",
        tier_calidad="tier1",
        auth_token="tok",
    )
    payload_cuenta = api_main._cuenta_payload(cuenta, False)
    payload_cuenta_pw = api_main._cuenta_payload(cuenta, True)
    check(
        "api: _cuenta_payload incluye seccion y respeta incluir_password",
        payload_cuenta.get("seccion") == "JUS"
        and "password" not in payload_cuenta
        and "password" in payload_cuenta_pw,
        str(sorted(payload_cuenta)),
    )


# ---------------------------------------------------------------------------
# (4) mwx_app.runner: config_efectiva
# ---------------------------------------------------------------------------


def _probar_runner_config(check) -> None:
    from mwx_app import runner

    check(
        "runner: _normalizar_secciones_flota alias/dict/JSON/orden",
        runner._normalizar_secciones_flota(["jus", "Libertad", "CI"])
        == ["CI", "LIB", "JUS"]
        and runner._normalizar_secciones_flota('["JUS","justicia"]') == ["JUS"]
        and runner._normalizar_secciones_flota({"JUS": 1, "LIB": 2})
        == ["LIB", "JUS"]
        and runner._normalizar_secciones_flota("Justicia; libertad")
        == ["LIB", "JUS"]
        and runner._normalizar_secciones_flota("basura") == []
        and runner._normalizar_secciones_flota(None) == [],
        str(runner._normalizar_secciones_flota(["jus", "Libertad", "CI"])),
    )
    check(
        "runner: _normalizar_pais_proxies default mexico y acota",
        runner._normalizar_pais_proxies("Mexico") == "mexico"
        and runner._normalizar_pais_proxies("  Canada ") == "canada"
        and runner._normalizar_pais_proxies("") == "mexico"
        and runner._normalizar_pais_proxies(None) == "mexico"
        and len(runner._normalizar_pais_proxies("x" * 40)) == 20,
    )

    def _firma_nueva(usuarios=None, secciones=None, usar_proxy=False):
        return None

    def _firma_vieja(usuarios=None, hashtags=None):
        return None

    def _firma_kwargs(usuarios=None, **kwargs):
        return None

    check(
        "runner: _acepta_kwargs detecta firma nueva, vieja y **kwargs",
        runner._acepta_kwargs(_firma_nueva, ["secciones"]) is True
        and runner._acepta_kwargs(_firma_nueva, ["usar_proxy"]) is True
        and runner._acepta_kwargs(_firma_vieja, ["secciones"]) is False
        and runner._acepta_kwargs(_firma_kwargs, ["secciones"]) is True
        and runner._acepta_kwargs(_firma_kwargs, ["usar_proxy", "no_existe"]) is True
        and runner._acepta_kwargs(None, ["secciones"]) is False,
    )

    campana = {
        "secciones": ["jus", "Ciudadanía"],
        "usar_proxy": True,
        "proxies_pais": " USA ",
        "capturar_url": False,
        "dar_like": True,
        "permitir_pausadas": True,
        "esperar_captcha_seg": 60,
        "permitir_ajustes": False,
        "acciones_por_cuenta": 10,
    }
    cfg = runner.config_efectiva(
        {"campana": campana},
        {"acciones_por_cuenta": 3, "secciones": ["CI"], "esperar_captcha_seg": 10},
    )
    check(
        "runner cfg: 7 campos nuevos del panel (ajustes ignorados sin permiso)",
        cfg.get("secciones") == ["CI", "JUS"]
        and cfg.get("usar_proxy") is True
        and cfg.get("proxies_pais") == "usa"
        and cfg.get("capturar_url") is False
        and cfg.get("dar_like") is True
        and cfg.get("permitir_pausadas") is True
        and cfg.get("esperar_captcha_seg") == 60
        and cfg.get("acciones_por_cuenta") == 10,
        ascii({k: cfg.get(k) for k in (
            "secciones", "usar_proxy", "proxies_pais", "capturar_url",
            "dar_like", "permitir_pausadas", "esperar_captcha_seg",
        )}),
    )

    campana_perm = dict(campana, permitir_ajustes=True)
    cfg_perm = runner.config_efectiva(
        {"campana": campana_perm},
        {
            "acciones_por_cuenta": 4,
            "secciones": ["CI"],
            "usar_proxy": False,
            "proxies_pais": "canada",
            "capturar_url": True,
            "dar_like": False,
            "permitir_pausadas": False,
            "esperar_captcha_seg": 30,
        },
    )
    check(
        "runner cfg: ajustes locales NO cambian secciones ni proxies",
        cfg_perm.get("secciones") == ["CI", "JUS"]
        and cfg_perm.get("usar_proxy") is True
        and cfg_perm.get("proxies_pais") == "usa"
        and cfg_perm.get("capturar_url") is False
        and cfg_perm.get("dar_like") is True
        and cfg_perm.get("permitir_pausadas") is True
        and cfg_perm.get("esperar_captcha_seg") == 30
        and cfg_perm.get("acciones_por_cuenta") == 4,
        ascii({k: cfg_perm.get(k) for k in (
            "secciones", "usar_proxy", "proxies_pais", "esperar_captcha_seg",
        )}),
    )

    cfg_viejo = runner.config_efectiva({"campana": {}}, None)
    check(
        "runner cfg: payload viejo conserva defaults historicos",
        cfg_viejo.get("secciones") == []
        and cfg_viejo.get("usar_proxy") is False
        and cfg_viejo.get("proxies_pais") == "mexico"
        and cfg_viejo.get("capturar_url") is True
        and cfg_viejo.get("dar_like") is False
        and cfg_viejo.get("permitir_pausadas") is False
        and cfg_viejo.get("esperar_captcha_seg") == 0,
        ascii({k: cfg_viejo.get(k) for k in (
            "secciones", "usar_proxy", "proxies_pais", "capturar_url",
            "dar_like", "permitir_pausadas", "esperar_captcha_seg",
        )}),
    )
    cfg_basura = runner.config_efectiva(
        {
            "campana": {
                "secciones": "CD centro-derecha basura",
                "usar_proxy": "no",
                "proxies_pais": "",
                "capturar_url": "0",
                "dar_like": "basura",
                "permitir_pausadas": 0,
                "esperar_captcha_seg": "9999",
            }
        },
        None,
    )
    check(
        "runner cfg: normaliza basura y acota esperar_captcha_seg",
        cfg_basura.get("secciones") == []
        and cfg_basura.get("usar_proxy") is False
        and cfg_basura.get("proxies_pais") == "mexico"
        and cfg_basura.get("capturar_url") is False
        and cfg_basura.get("dar_like") is False
        and cfg_basura.get("permitir_pausadas") is False
        and cfg_basura.get("esperar_captcha_seg") == 900,
        ascii(cfg_basura)[:240],
    )


# ---------------------------------------------------------------------------
# (5) mwx_app.runner: ejecutar_campana + diagnostico_cuentas
# ---------------------------------------------------------------------------


def _probar_runner_ejecucion(check) -> None:
    from mwx_app import runner

    tmp = Path(tempfile.mkdtemp(prefix="mwx_parity_run_"))
    previos = (
        runner.ejecutar_campana_local,
        runner._carpeta_imagenes,
        runner._evento_async,
        runner.configurar_token,
    )
    capturado: dict = {}

    def ejecutor_nuevo(
        usuarios=None,
        urls=None,
        hashtags=None,
        texto_base=None,
        contexto=None,
        narrativa=None,
        imagenes=None,
        probabilidad_imagen=100,
        acciones_por_cuenta=10,
        duracion_min=60,
        limite_dia=49,
        cancelar=None,
        callback=None,
        pausa_entre_acciones_seg=2,
        capturar_url=True,
        navegadores=1,
        sin_imagenes=True,
        conteo_por_rol=None,
        imagenes_por_cuenta=None,
        secciones=None,
        usar_proxy=False,
        proxies_pais="mexico",
        dar_like=False,
        permitir_pausadas=False,
        esperar_captcha_seg=0,
    ):
        capturado.clear()
        capturado.update(
            {
                "usuarios": usuarios,
                "urls": urls,
                "hashtags": hashtags,
                "texto_base": texto_base,
                "contexto": contexto,
                "narrativa": narrativa,
                "imagenes": imagenes,
                "probabilidad_imagen": probabilidad_imagen,
                "acciones_por_cuenta": acciones_por_cuenta,
                "duracion_min": duracion_min,
                "limite_dia": limite_dia,
                "cancelar": cancelar,
                "callback": callback,
                "pausa_entre_acciones_seg": pausa_entre_acciones_seg,
                "capturar_url": capturar_url,
                "navegadores": navegadores,
                "sin_imagenes": sin_imagenes,
                "conteo_por_rol": conteo_por_rol,
                "imagenes_por_cuenta": imagenes_por_cuenta,
                "secciones": secciones,
                "usar_proxy": usar_proxy,
                "proxies_pais": proxies_pais,
                "dar_like": dar_like,
                "permitir_pausadas": permitir_pausadas,
                "esperar_captcha_seg": esperar_captcha_seg,
            }
        )
        return {
            "ok": True,
            "exitosas": 1,
            "fallidas": 0,
            "omitidas": 0,
            "planificadas": 1,
            "hechas": 1,
            "cancelada": False,
            "navegadores_usados": 1,
        }

    perfil = {
        "campana": {
            "hashtags": ["#Uno"],
            "urls": ["https://x.com/a/status/1"],
            "contexto": "tema",
            "secciones": ["JUS"],
            "usar_proxy": True,
            "proxies_pais": "canada",
            "capturar_url": False,
            "dar_like": True,
            "permitir_pausadas": True,
            "esperar_captcha_seg": 90,
            "reparto_modo": "numero",
            "conteo_por_rol": {"cita": 1, "comentario": 1},
            "imagenes_por_cuenta": 2,
            "probabilidad_imagen": 50,
            "permitir_ajustes": False,
        },
        "cuentas": [],
    }
    try:
        runner.ejecutar_campana_local = ejecutor_nuevo
        runner._carpeta_imagenes = lambda: tmp
        runner._evento_async = lambda *args, **kwargs: None
        runner.configurar_token = lambda *args, **kwargs: {}
        resumen = runner.ejecutar_campana(
            perfil,
            "token-sesion",
            "",
            usuarios=["u1", "u2"],
            cliente=None,
        )
        check(
            "runner ejecutar: pasa los kwargs de flota local al ejecutor nuevo",
            resumen.get("ok") is True
            and capturado.get("secciones") == ["JUS"]
            and capturado.get("usar_proxy") is True
            and capturado.get("proxies_pais") == "canada"
            and capturado.get("capturar_url") is False
            and capturado.get("dar_like") is True
            and capturado.get("permitir_pausadas") is True
            and capturado.get("esperar_captcha_seg") == 90,
            ascii({k: capturado.get(k) for k in (
                "secciones", "usar_proxy", "proxies_pais", "capturar_url",
                "dar_like", "permitir_pausadas", "esperar_captcha_seg",
            )}),
        )
        check(
            "runner ejecutar: conserva reparto, imagenes y usuarios",
            capturado.get("usuarios") == ["u1", "u2"]
            and capturado.get("conteo_por_rol") == {"cita": 1, "comentario": 1}
            and capturado.get("acciones_por_cuenta") == 2
            and capturado.get("imagenes_por_cuenta") == 2
            and capturado.get("probabilidad_imagen") == 50,
            ascii(capturado)[:260],
        )

        perfil_vacio = {"campana": {"hashtags": ["#Uno"]}, "cuentas": []}
        resumen_vacio = runner.ejecutar_campana(
            perfil_vacio, "token", "", usuarios=["u1"], cliente=None
        )
        check(
            "runner ejecutar: sin secciones pasa secciones=None y defaults",
            resumen_vacio.get("ok") is True
            and capturado.get("secciones") is None
            and capturado.get("usar_proxy") is False
            and capturado.get("proxies_pais") == "mexico"
            and capturado.get("capturar_url") is True
            and capturado.get("dar_like") is False
            and capturado.get("permitir_pausadas") is False
            and capturado.get("esperar_captcha_seg") == 0,
            ascii(capturado)[:260],
        )

        def ejecutor_viejo(
            usuarios=None,
            urls=None,
            hashtags=None,
            texto_base=None,
            contexto=None,
            narrativa=None,
            imagenes=None,
            probabilidad_imagen=100,
            acciones_por_cuenta=10,
            duracion_min=60,
            limite_dia=49,
            cancelar=None,
            callback=None,
            pausa_entre_acciones_seg=2,
            capturar_url=True,
            navegadores=1,
            sin_imagenes=True,
            conteo_por_rol=None,
            imagenes_por_cuenta=None,
        ):
            capturado.clear()
            capturado.update(
                {
                    "usuarios": usuarios,
                    "capturar_url": capturar_url,
                    "navegadores": navegadores,
                    "conteo_por_rol": conteo_por_rol,
                    "imagenes_por_cuenta": imagenes_por_cuenta,
                }
            )
            return {"ok": True, "exitosas": 0, "fallidas": 0, "eventos": []}

        runner.ejecutar_campana_local = ejecutor_viejo
        capturado.clear()
        resumen_viejo = runner.ejecutar_campana(
            perfil, "token", "", usuarios=["u1"], cliente=None
        )
        check(
            "runner ejecutar: firma vieja + secciones NO ejecuta y devuelve error claro",
            resumen_viejo.get("ok") is False
            and resumen_viejo.get("error")
            == "El motor de la campaña no soporta la activación por secciones; actualiza el motor."
            and resumen_viejo.get("exitosas") == 0
            and resumen_viejo.get("fallidas") == 0
            and resumen_viejo.get("omitidas") == 0
            and resumen_viejo.get("planificadas") == 0
            and resumen_viejo.get("hechas") == 0
            and resumen_viejo.get("cancelada") is False
            and resumen_viejo.get("eventos") == []
            and not capturado,
            ascii(resumen_viejo)[:300] + " capturado=" + ascii(capturado),
        )
        perfil_sin_secciones = json.loads(json.dumps(perfil))
        perfil_sin_secciones["campana"]["secciones"] = []
        resumen_viejo_ok = runner.ejecutar_campana(
            perfil_sin_secciones, "token", "", usuarios=["u1"], cliente=None
        )
        check(
            "runner ejecutar: firma vieja SIN secciones corre con defaults historicos",
            resumen_viejo_ok.get("ok") is True
            and capturado.get("usuarios") == ["u1"]
            and "secciones" not in capturado
            and "usar_proxy" not in capturado
            and "esperar_captcha_seg" not in capturado,
            ascii(capturado)[:240] + " err=" + str(resumen_viejo_ok.get("error")),
        )

        def ejecutor_kwargs(usuarios=None, **kwargs):
            capturado.clear()
            capturado.update({"usuarios": usuarios, **kwargs})
            return {"ok": True, "exitosas": 1, "fallidas": 0, "eventos": []}

        runner.ejecutar_campana_local = ejecutor_kwargs
        resumen_kwargs = runner.ejecutar_campana(
            perfil, "token", "", usuarios=["u1"], cliente=None
        )
        check(
            "runner ejecutar: firma con **kwargs recibe las opciones de flota",
            resumen_kwargs.get("ok") is True
            and capturado.get("secciones") == ["JUS"]
            and capturado.get("usar_proxy") is True
            and capturado.get("proxies_pais") == "canada"
            and capturado.get("dar_like") is True
            and capturado.get("permitir_pausadas") is True
            and capturado.get("esperar_captcha_seg") == 90,
            ascii(capturado)[:300],
        )
    finally:
        (
            runner.ejecutar_campana_local,
            runner._carpeta_imagenes,
            runner._evento_async,
            runner.configurar_token,
        ) = previos
        shutil.rmtree(tmp, ignore_errors=True)

    cuentas = [
        {"usuario": "j_t1", "auth_token": "tok", "tier_calidad": "tier1", "seccion": "JUS"},
        {"usuario": "j_t2", "auth_token": "tok", "tier_calidad": "tier2", "seccion": "Justicia"},
        {"usuario": "j_t3", "auth_token": "tok", "tier_calidad": "tier3", "seccion": "JUS"},
        {"usuario": "j_sin", "auth_token": "tok", "tier_calidad": "", "seccion": "jus"},
        {"usuario": "otra", "auth_token": "tok", "tier_calidad": "tier1", "seccion": "CI"},
        {
            "usuario": "j_pausada",
            "auth_token": "tok",
            "tier_calidad": "tier1",
            "seccion": "JUS",
            "pausada_activacion": True,
        },
        {
            "usuario": "j_sin_sesion",
            "auth_token": "",
            "cookies_json": [],
            "tier_calidad": "tier1",
            "seccion": "JUS",
        },
    ]
    perfil_diag = {
        "campana": {
            "urls": ["https://x.com/a/status/1"],
            "hashtags": ["#mexico"],
            "secciones": ["JUS"],
            "conteo_por_rol": {"cita": 1, "comentario": 1},
        },
        "cuentas": cuentas,
    }
    diag = runner.diagnostico_cuentas(perfil_diag)
    check(
        "diagnostico seccion: filtra por JUS y respeta tier 1/2/sin tier",
        diag["total"] == 7
        and diag["usadas"] == 3
        and diag["seccion"] == ["otra"]
        and diag["pausadas"] == ["j_pausada"]
        and diag["sin_sesion"] == ["j_sin_sesion"]
        and diag["tier"] == ["j_t3"]
        and diag["secciones"] == ["JUS"]
        and diag["roles"] == ["cita", "comentario"]
        and diag["conteo_por_rol"] == {"cita": 1, "comentario": 1},
        ascii(diag)[:360],
    )
    check(
        "diagnostico seccion: por_tier cuenta TODAS las cuentas del payload",
        diag["por_tier"] == {"t1": 4, "t2": 1, "t3": 1, "sin": 1},
        ascii(diag.get("por_tier")),
    )

    perfil_rt = json.loads(json.dumps(perfil_diag))
    perfil_rt["campana"]["conteo_por_rol"] = {
        "cita": 1,
        "rt": 1,
        "like": 1,
        "comentario": 1,
    }
    diag_rt = runner.diagnostico_cuentas(perfil_rt)
    check(
        "diagnostico seccion: Tier 3 permitido con rt/like del plan",
        diag_rt["usadas"] == 4
        and diag_rt["tier"] == []
        and set(diag_rt["roles"])
        == {"cita", "rt", "like", "comentario"},
        ascii(diag_rt)[:320],
    )
    diag_rt_pausadas = runner.diagnostico_cuentas(perfil_rt, permitir_pausadas=True)
    check(
        "diagnostico seccion: permitir_pausadas suma la pausada",
        diag_rt_pausadas["usadas"] == 5
        and diag_rt_pausadas["pausadas"] == [],
        ascii(diag_rt_pausadas)[:260],
    )

    perfil_solo_posts = {
        "campana": {
            "hashtags": ["#mexico"],
            "secciones": ["JUS"],
            "conteo_por_rol": {},
        },
        "cuentas": cuentas,
    }
    diag_posts = runner.diagnostico_cuentas(perfil_solo_posts)
    check(
        "diagnostico seccion: Tier 2 no puede posts; Tier 3 sin rol queda en tier",
        diag_posts["roles"] == ["hashtags"]
        and diag_posts["seccion"] == ["otra"]
        and sorted(diag_posts["tier"]) == ["j_t2", "j_t3"]
        and diag_posts["usadas"] == 2,
        ascii(diag_posts)[:320],
    )

    perfil_hist = {
        "campana": {
            "urls": ["https://x.com/a/status/1"],
            "hashtags": ["#mexico"],
            "conteo_por_rol": {"cita": 1, "comentario": 1},
        },
        "cuentas": cuentas,
    }
    diag_hist = runner.diagnostico_cuentas(perfil_hist)
    check(
        "diagnostico historico: usa SOLO el conteo efectivo como el motor",
        diag_hist["secciones"] == []
        and diag_hist["seccion"] == []
        and diag_hist["roles"] == ["cita", "comentario"]
        and diag_hist["usadas"] == 4
        and diag_hist["tier"] == ["j_t3"],
        ascii(diag_hist)[:340],
    )

    perfil_t2_solo_posts = {
        "campana": {
            "urls": ["https://x.com/a/status/1"],
            "hashtags": ["#mexico"],
            "secciones": ["JUS"],
            "reparto_modo": "numero",
            "conteo_por_rol": {"hashtags": 1},
        },
        "cuentas": cuentas,
    }
    diag_t2 = runner.diagnostico_cuentas(perfil_t2_solo_posts)
    check(
        "diagnostico seccion: conteo SOLO posts (aunque haya URLs) no usa Tier 2/3",
        diag_t2["roles"] == ["hashtags"]
        and sorted(diag_t2["tier"]) == ["j_t2", "j_t3"]
        and diag_t2["usadas"] == 2
        and diag_t2["conteo_por_rol"] == {"hashtags": 1},
        ascii(diag_t2)[:320],
    )

    perfil_pct_cero = {
        "campana": {
            "urls": ["https://x.com/a/status/1"],
            "hashtags": ["#mexico"],
            "secciones": ["JUS"],
            "reparto_modo": "porcentaje",
            "acciones_por_cuenta": 5,
            "conteo_por_rol": {"hashtags": 94, "rt": 3, "like": 3},
        },
        "cuentas": cuentas,
    }
    diag_pct_cero = runner.diagnostico_cuentas(perfil_pct_cero)
    check(
        "diagnostico porcentaje: rol que redondea a 0 se descarta (Tier 3 omitida)",
        diag_pct_cero["conteo_por_rol"] == {"hashtags": 5}
        and diag_pct_cero["roles"] == ["hashtags"]
        and sorted(diag_pct_cero["tier"]) == ["j_t2", "j_t3"]
        and diag_pct_cero["usadas"] == 2,
        ascii(diag_pct_cero)[:320],
    )

    perfil_pct = {
        "campana": {
            "urls": ["https://x.com/a/status/1"],
            "hashtags": ["#mexico"],
            "secciones": ["JUS"],
            "reparto_modo": "porcentaje",
            "acciones_por_cuenta": 10,
            "conteo_por_rol": {"hashtags": 50, "cita": 30, "rt": 20},
        },
        "cuentas": cuentas,
    }
    diag_pct = runner.diagnostico_cuentas(perfil_pct)
    check(
        "diagnostico porcentaje: conteo efectivo redondeado y roles solo los pedidos",
        diag_pct["conteo_por_rol"] == {"hashtags": 5, "cita": 3, "rt": 2}
        and diag_pct["roles"] == ["hashtags", "cita", "rt"]
        and diag_pct["usadas"] == 4
        and diag_pct["tier"] == [],
        ascii(diag_pct)[:320],
    )

    perfil_pausadas_cfg = json.loads(json.dumps(perfil_diag))
    perfil_pausadas_cfg["campana"]["permitir_pausadas"] = True
    diag_pausadas_cfg = runner.diagnostico_cuentas(perfil_pausadas_cfg)
    check(
        "diagnostico: permitir_pausadas=True de la config cuenta las pausadas",
        diag_pausadas_cfg["usadas"] == diag["usadas"] + 1
        and diag_pausadas_cfg["pausadas"] == [],
        ascii(diag_pausadas_cfg)[:260],
    )
    diag_vacio = runner.diagnostico_cuentas(None)
    check(
        "diagnostico: payload None incluye claves nuevas en ceros",
        diag_vacio.get("seccion") == []
        and diag_vacio.get("secciones") == []
        and diag_vacio.get("conteo_por_rol") == {}
        and diag_vacio.get("usadas") == 0,
        ascii(diag_vacio)[:240],
    )


# ---------------------------------------------------------------------------
# (6) mwx_app.store: seccion normalizada
# ---------------------------------------------------------------------------


def _probar_store(check) -> None:
    from mwx_app import store

    check(
        "store: _normalizar_seccion usa alias canonicos",
        store._normalizar_seccion("Ciudadanía") == "CI"
        and store._normalizar_seccion("justicia") == "JUS"
        and store._normalizar_seccion("CD") == ""
        and store._normalizar_seccion(None) == "",
        str(
            (
                store._normalizar_seccion("Ciudadanía"),
                store._normalizar_seccion("justicia"),
                store._normalizar_seccion("CD"),
            )
        ),
    )
    with _bd_temporal() as (sesion, Fabrica, _tmp):
        from core.models import Cuenta

        db = Fabrica()
        try:
            db.add(Cuenta(usuario="u_old", plataforma="twitter", seccion="CD"))
            db.commit()
        finally:
            db.close()

        perfil = {
            "cuentas": [
                {"usuario": "u1", "seccion": "Ciudadanía", "auth_token": "t1"},
                {"usuario": "u2", "seccion": "justicia", "auth_token": "t2"},
                {"usuario": "u3", "seccion": "CD", "auth_token": "t3"},
                {"usuario": "u_old", "auth_token": "t4"},
            ]
        }
        asignados = store.sincronizar_perfil(perfil, session_factory=sesion)
        db = Fabrica()
        try:
            por_usuario = {
                c.usuario: c for c in db.query(Cuenta).all()
            }
            check(
                "store: sincronizar_perfil guarda seccion normalizada",
                asignados == ["u1", "u2", "u3", "u_old"]
                and por_usuario["u1"].seccion == "CI"
                and por_usuario["u2"].seccion == "JUS"
                and por_usuario["u3"].seccion == ""
                and por_usuario["u_old"].seccion == "CD",
                str({k: v.seccion for k, v in por_usuario.items()}),
            )
        finally:
            db.close()


# ---------------------------------------------------------------------------
# (7) AppTest: pestana Campana con widgets nuevos
# ---------------------------------------------------------------------------


def _app_mwx_admin():
    """Script de AppTest: render completo como admin."""
    from web.operaciones import mwx_app

    mwx_app.render({"rol": "admin", "username": "admin"})


def _probar_apptest(check) -> None:
    from streamlit.testing.v1 import AppTest

    from core.app_auth import hash_password
    from core.models import AppUsuario

    from web.operaciones import mwx_app

    with _bd_temporal(prefix="mwx_parity_web_") as (sesion, Fabrica, tmp):
        original_sesion = mwx_app.obtener_sesion
        original_resolver = mwx_app.resolver_ruta
        mwx_app.obtener_sesion = sesion
        mwx_app.resolver_ruta = lambda relativa: str(
            (tmp / str(relativa).replace("\\", "/")).resolve()
        )
        mwx_app.limpiar_cache_app()
        try:
            db = Fabrica()
            try:
                usuario = AppUsuario(
                    username="ana.admin",
                    password_hash=hash_password("clave-segura"),
                    nombre="Ana Admin",
                    activo=True,
                )
                db.add(usuario)
                db.commit()
                uid = int(usuario.id)
            finally:
                db.close()

            res = mwx_app.guardar_config_app(
                uid,
                {
                    "hashtags": "mexico futbol",
                    "contexto": "tema",
                    "urls": "https://x.com/a/status/1",
                    "acciones_por_cuenta": 7,
                    "navegadores": 2,
                    "imagenes": [],
                    "permitir_ajustes": True,
                    "secciones": ["JUS"],
                    "usar_proxy": True,
                    "proxies_pais": "canada",
                    "capturar_url": False,
                    "dar_like": True,
                    "permitir_pausadas": True,
                    "esperar_captcha_seg": 45,
                },
            )
            check(
                "web config: guardar/leer los 7 campos de flota local",
                res.get("ok") is True
                and mwx_app.obtener_config_app(uid).get("secciones") == ["JUS"]
                and mwx_app.obtener_config_app(uid).get("usar_proxy") is True
                and mwx_app.obtener_config_app(uid).get("proxies_pais") == "canada"
                and mwx_app.obtener_config_app(uid).get("capturar_url") is False
                and mwx_app.obtener_config_app(uid).get("dar_like") is True
                and mwx_app.obtener_config_app(uid).get("permitir_pausadas") is True
                and mwx_app.obtener_config_app(uid).get("esperar_captcha_seg") == 45,
                str(res.get("error") or mwx_app.obtener_config_app(uid)),
            )
            res_parcial = mwx_app.guardar_config_app(
                uid, {"hashtags": "solo viejo"}
            )
            leida_parcial = mwx_app.obtener_config_app(uid)
            check(
                "web config: payload SIN las 7 claves nuevas conserva lo guardado",
                res_parcial.get("ok") is True
                and res_parcial["config"].get("secciones") == ["JUS"]
                and res_parcial["config"].get("usar_proxy") is True
                and res_parcial["config"].get("proxies_pais") == "canada"
                and res_parcial["config"].get("capturar_url") is False
                and res_parcial["config"].get("dar_like") is True
                and res_parcial["config"].get("permitir_pausadas") is True
                and res_parcial["config"].get("esperar_captcha_seg") == 45
                and leida_parcial.get("secciones") == ["JUS"]
                and leida_parcial.get("usar_proxy") is True
                and leida_parcial.get("esperar_captcha_seg") == 45,
                str(res_parcial.get("error") or leida_parcial),
            )
            mwx_app.limpiar_cache_app()

            try:
                at = AppTest.from_function(_app_mwx_admin, default_timeout=90)
                at.run()
                error = str(at.exception[0].value)[:300] if at.exception else ""
            except Exception as exc:  # pragma: no cover
                at = None
                error = f"{type(exc).__name__}: {exc}"

            check(
                "apptest: pestana Campana renderiza sin excepciones",
                at is not None and not error,
                error,
            )
            if at is None or error:
                return

            claves_multi = {w.key for w in at.multiselect}
            claves_check = {w.key for w in at.checkbox}
            claves_texto = {w.key for w in at.text_input}
            claves_num = {w.key for w in at.number_input}
            claves_botones = {w.key for w in at.button}
            keys_multi = f"mwx_cfg_{uid}_secciones"
            keys_proxy = f"mwx_cfg_{uid}_usar_proxy"
            keys_pais = f"mwx_cfg_{uid}_proxies_pais"
            keys_captcha = f"mwx_cfg_{uid}_esperar_captcha"
            keys_capturar = f"mwx_cfg_{uid}_capturar_url"
            keys_like = f"mwx_cfg_{uid}_dar_like"
            keys_pausadas = f"mwx_cfg_{uid}_permitir_pausadas"
            keys_guardar = f"mwx_cfg_{uid}_guardar"
            check(
                "apptest: widgets de flota local presentes en Campana",
                keys_multi in claves_multi
                and keys_proxy in claves_check
                and keys_pais in claves_texto
                and keys_captcha in claves_num
                and keys_capturar in claves_check
                and keys_like in claves_check
                and keys_pausadas in claves_check
                and keys_guardar in claves_botones,
                str(
                    sorted(
                        claves_multi | claves_check | claves_texto | claves_num
                    )
                ),
            )
            check(
                "apptest: widgets parten de la config guardada",
                list(at.multiselect(key=keys_multi).value) == ["JUS"]
                and at.checkbox(key=keys_proxy).value is True
                and at.text_input(key=keys_pais).value == "canada"
                and int(at.number_input(key=keys_captcha).value) == 45
                and at.checkbox(key=keys_capturar).value is False
                and at.checkbox(key=keys_like).value is True
                and at.checkbox(key=keys_pausadas).value is True,
                str(
                    (
                        list(at.multiselect(key=keys_multi).value),
                        at.checkbox(key=keys_proxy).value,
                        at.text_input(key=keys_pais).value,
                        at.number_input(key=keys_captcha).value,
                    )
                ),
            )

            try:
                at.multiselect(key=keys_multi).set_value(["LIB", "JUS"]).run()
                at.number_input(key=keys_captcha).set_value(0).run()
                at.checkbox(key=keys_like).set_value(False).run()
                at.button(key=keys_guardar).click().run()
                error_guardar = (
                    str(at.exception[0].value)[:200] if at.exception else ""
                )
            except Exception as exc:  # pragma: no cover
                error_guardar = f"{type(exc).__name__}: {exc}"
            leida = mwx_app.obtener_config_app(uid)
            check(
                "apptest: guardar persiste secciones y opciones avanzadas",
                not error_guardar
                and leida.get("secciones") == ["LIB", "JUS"]
                and leida.get("esperar_captcha_seg") == 0
                and leida.get("dar_like") is False,
                error_guardar or str(leida.get("secciones")),
            )

            db = Fabrica()
            try:
                usuario_nuevo = AppUsuario(
                    username="nuevo.viejo",
                    password_hash=hash_password("clave-segura"),
                    nombre="Nuevo",
                    activo=True,
                )
                db.add(usuario_nuevo)
                db.commit()
                uid_nuevo = int(usuario_nuevo.id)
            finally:
                db.close()
            res_nueva = mwx_app.guardar_config_app(
                uid_nuevo, {"hashtags": "x"}
            )
            check(
                "web config: fila NUEVA sin las 7 claves usa defaults",
                res_nueva.get("ok") is True
                and res_nueva["config"].get("secciones") == []
                and res_nueva["config"].get("usar_proxy") is False
                and res_nueva["config"].get("proxies_pais") == "mexico"
                and res_nueva["config"].get("capturar_url") is True
                and res_nueva["config"].get("dar_like") is False
                and res_nueva["config"].get("permitir_pausadas") is False
                and res_nueva["config"].get("esperar_captcha_seg") == 0,
                str(res_nueva.get("error") or res_nueva.get("config")),
            )
        finally:
            mwx_app.obtener_sesion = original_sesion
            mwx_app.resolver_ruta = original_resolver
            mwx_app.limpiar_cache_app()


def run(check) -> None:
    _probar_admin_helpers(check)
    _probar_migracion(check)
    _probar_api_payloads(check)
    _probar_runner_config(check)
    _probar_runner_ejecucion(check)
    _probar_store(check)
    _probar_apptest(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
