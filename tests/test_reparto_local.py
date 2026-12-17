# -*- coding: utf-8 -*-
"""Tests del reparto de acciones por cuenta (numero / porcentaje / imagenes).

Sin Chrome, sin red y sin BD real:
  - `activaciones.local._construir_plan` con `conteo_por_rol` +
    `imagenes_por_cuenta` (marcas exactas de posts con imagen);
  - `_ejecutar_accion_local` respeta la marca (y el historico sin marca);
  - `mwx_app.runner.config_efectiva` convierte numeros/porcentajes y pasa
    `conteo_por_rol`, `imagenes_por_cuenta` y `probabilidad_imagen` al motor;
  - migracion SQLite de las columnas nuevas de `app_config`.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


class _BotFake:
    def __init__(self):
        self.llamadas = []
        self.ultima_url_publicada = ""
        self.ultimo_error = ""

    def publicar_tweet(self, texto, imagen_path=None, buscar_url=True, **kwargs):
        self.llamadas.append(
            {"texto": texto, "imagen_path": imagen_path, "buscar_url": buscar_url}
        )
        return True

    def cerrar(self):
        pass


def _probar_plan(check) -> None:
    from activaciones import local as local_mod

    selected = [
        {"usuario": "cuenta_a", "tier_calidad": "tier1"},
        {"usuario": "cuenta_b", "tier_calidad": "tier1"},
    ]
    urls = ["https://x.com/ancla/status/1"]
    base = dict(
        selected=selected,
        roles=["hashtags", "cita"],
        acciones_por_cuenta=3,
        usados={},
        limite=49,
        urls=urls,
        conteo_por_rol={"hashtags": 2, "cita": 1},
    )
    res = local_mod._construir_plan(**base, imagenes_por_cuenta=1)
    acciones = res["plan"]
    por_usuario = {}
    for accion in acciones:
        por_usuario.setdefault(accion["usuario"], []).append(accion)
    check(
        "plan reparto: 2 posts + 1 cita por cuenta",
        len(acciones) == 6
        and all(
            [a["rol"] for a in lista].count("hashtags") == 2
            and [a["rol"] for a in lista].count("cita") == 1
            for lista in por_usuario.values()
        ),
        str({u: [a["rol"] for a in l] for u, l in por_usuario.items()}),
    )
    marcas_ok = True
    for lista in por_usuario.values():
        hashtags = [a for a in lista if a["rol"] == "hashtags"]
        marcas = [a.get("imagen_marca") for a in hashtags]
        citas = [a for a in lista if a["rol"] == "cita"]
        if sorted(marcas, key=str) != [False, True]:
            marcas_ok = False
        if any("imagen_marca" in a for a in citas):
            marcas_ok = False
    check(
        "plan reparto: imagenes_por_cuenta=1 marca 1 post con imagen por cuenta",
        marcas_ok,
        str([(a["usuario"], a["rol"], a.get("imagen_marca")) for a in acciones]),
    )

    res_cero = local_mod._construir_plan(**base, imagenes_por_cuenta=0)
    marcas_cero = [
        a.get("imagen_marca")
        for a in res_cero["plan"]
        if a["rol"] == "hashtags"
    ]
    check(
        "plan reparto: imagenes_por_cuenta=0 deja todos los posts sin imagen",
        marcas_cero == [False, False, False, False],
        str(marcas_cero),
    )
    res_muchas = local_mod._construir_plan(**base, imagenes_por_cuenta=5)
    marcas_muchas = [
        a.get("imagen_marca")
        for a in res_muchas["plan"]
        if a["rol"] == "hashtags"
    ]
    check(
        "plan reparto: imagenes_por_cuenta mayor a los posts marca todos",
        marcas_muchas == [True, True, True, True],
        str(marcas_muchas),
    )
    res_hist = local_mod._construir_plan(**base)
    check(
        "plan reparto: sin imagenes_por_cuenta no agrega marcas (historico)",
        all("imagen_marca" not in a for a in res_hist["plan"]),
    )
    res_modo = local_mod._construir_plan(
        selected=selected,
        roles=["hashtags", "cita"],
        acciones_por_cuenta=10,
        usados={},
        limite=49,
        urls=urls,
        conteo_por_rol={"hashtags": 5, "cita": 1},
        imagenes_por_cuenta=2,
    )
    for lista in res_modo["por_cuenta"].values():
        hashtags = [a for a in lista if a["rol"] == "hashtags"]
        if [a["rol"] for a in lista].count("hashtags") != 5:
            marcas_ok = False
        if sum(1 for a in hashtags if a.get("imagen_marca") is True) != 2:
            marcas_ok = False
    check(
        "plan reparto: 5 posts con 2 imagenes exactas por cuenta",
        marcas_ok,
    )


def _probar_accion(check) -> None:
    from activaciones import local as local_mod

    imagenes = ["img1.png", "img2.png"]

    def _correr(accion, probabilidad):
        bot = _BotFake()
        ok, _url, _detalle = local_mod._ejecutar_accion_local(
            bot,
            accion,
            "cuenta_a",
            "hashtags",
            [],
            False,
            False,
            imagenes,
            probabilidad,
        )
        return bot, ok

    bot, ok = _correr({"texto": "hola", "imagen_marca": True}, 0)
    check(
        "accion: marca True usa imagen aunque la probabilidad sea 0",
        ok and bot.llamadas and bot.llamadas[0]["imagen_path"] in imagenes,
        str(bot.llamadas),
    )
    bot, ok = _correr({"texto": "hola", "imagen_marca": False}, 100)
    check(
        "accion: marca False no sube imagen aunque la probabilidad sea 100",
        ok and bot.llamadas and bot.llamadas[0]["imagen_path"] is None,
        str(bot.llamadas),
    )
    bot, ok = _correr({"texto": "hola"}, 100)
    check(
        "accion: sin marca y probabilidad 100 usa imagen (historico)",
        ok and bot.llamadas and bot.llamadas[0]["imagen_path"] in imagenes,
        str(bot.llamadas),
    )
    bot, ok = _correr({"texto": "hola"}, 0)
    check(
        "accion: sin marca y probabilidad 0 no usa imagen (historico)",
        ok and bot.llamadas and bot.llamadas[0]["imagen_path"] is None,
        str(bot.llamadas),
    )
    accion = {"texto": "hola", "imagen_marca": True}
    bot1 = _BotFake()
    local_mod._ejecutar_accion_local(
        bot1, accion, "cuenta_a", "hashtags", [], False, False, imagenes, 0
    )
    bot2 = _BotFake()
    local_mod._ejecutar_accion_local(
        bot2, accion, "cuenta_a", "hashtags", [], False, False, imagenes, 0
    )
    check(
        "accion: la marca True se conserva en un reintento",
        accion.get("imagen_marca") is True
        and bot1.llamadas[0]["imagen_path"] in imagenes
        and bot2.llamadas[0]["imagen_path"] in imagenes,
        str((accion, bot1.llamadas, bot2.llamadas)),
    )


def _probar_runner(check) -> None:
    from mwx_app import runner

    cfg = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 2, "cita": 1, "rt": 1},
            }
        },
        None,
    )
    check(
        "runner: modo numero usa las cantidades del panel",
        cfg.get("reparto_modo") == "numero"
        and cfg.get("conteo_por_rol") == {"hashtags": 2, "cita": 1, "rt": 1}
        and cfg.get("acciones_por_cuenta") == 4,
        str(cfg),
    )
    cfg_tope = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 40, "cita": 40},
            }
        },
        None,
    )
    check(
        "runner: modo numero recorta la suma a 49 respetando proporciones",
        sum(cfg_tope["conteo_por_rol"].values()) == 49
        and set(cfg_tope["conteo_por_rol"]) == {"hashtags", "cita"}
        and cfg_tope["acciones_por_cuenta"] == 49,
        str(cfg_tope["conteo_por_rol"]),
    )
    cfg_pct = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "porcentaje",
                "conteo_por_rol": {"hashtags": 60, "cita": 40},
                "acciones_por_cuenta": 10,
            }
        },
        None,
    )
    check(
        "runner: modo porcentaje reparte el total por cuenta",
        cfg_pct.get("conteo_por_rol") == {"hashtags": 6, "cita": 4}
        and cfg_pct.get("acciones_por_cuenta") == 10,
        str(cfg_pct.get("conteo_por_rol")),
    )
    cfg_mix = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "porcentaje",
                "conteo_por_rol": {"hashtags": 1, "cita": 3},
                "acciones_por_cuenta": 10,
            }
        },
        None,
    )
    check(
        "runner: porcentajes que no suman 100 se normalizan",
        sum(cfg_mix["conteo_por_rol"].values()) == 10
        and cfg_mix["conteo_por_rol"] == {"hashtags": 3, "cita": 7},
        str(cfg_mix.get("conteo_por_rol")),
    )
    cfg_sin = runner.config_efectiva({"campana": {}}, None)
    check(
        "runner: sin reparto conserva el comportamiento historico",
        cfg_sin.get("reparto_modo") == "numero"
        and cfg_sin.get("conteo_por_rol") == {}
        and cfg_sin.get("imagenes_por_cuenta") == -1
        and cfg_sin.get("probabilidad_imagen") == 100
        and cfg_sin.get("acciones_por_cuenta") == 10,
        str(cfg_sin),
    )
    cfg_img = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 2},
                "imagenes_por_cuenta": 1,
                "probabilidad_imagen": 35,
            }
        },
        None,
    )
    check(
        "runner: modo numero lee posts con imagen y probabilidad",
        cfg_img.get("imagenes_por_cuenta") == 1
        and cfg_img.get("probabilidad_imagen") == 35,
        str((cfg_img.get("imagenes_por_cuenta"), cfg_img.get("probabilidad_imagen"))),
    )
    cfg_img_pct = runner.config_efectiva(
        {
            "campana": {
                "reparto_modo": "porcentaje",
                "conteo_por_rol": {"hashtags": 100},
                "imagenes_por_cuenta": 2,
                "probabilidad_imagen": 40,
                "acciones_por_cuenta": 5,
            }
        },
        None,
    )
    check(
        "runner: en porcentaje se usa probabilidad y no la cantidad exacta",
        cfg_img_pct.get("imagenes_por_cuenta") == -1
        and cfg_img_pct.get("probabilidad_imagen") == 40
        and cfg_img_pct.get("conteo_por_rol") == {"hashtags": 5},
        str(cfg_img_pct),
    )
    cfg_ajuste = runner.config_efectiva(
        {
            "campana": {
                "permitir_ajustes": True,
                "reparto_modo": "porcentaje",
                "conteo_por_rol": {"hashtags": 50, "cita": 50},
                "acciones_por_cuenta": 10,
            }
        },
        {"acciones_por_cuenta": 6},
    )
    check(
        "runner: ajuste local de total escala el reparto porcentual",
        cfg_ajuste.get("conteo_por_rol") == {"hashtags": 3, "cita": 3}
        and cfg_ajuste.get("acciones_por_cuenta") == 6,
        str(cfg_ajuste.get("conteo_por_rol")),
    )

    # ejecutar_campana pasa los kwargs nuevos al motor
    capturado: dict = {}

    def ejecutor_falso(**kwargs):
        capturado.clear()
        capturado.update(kwargs)
        return {
            "ok": True,
            "exitosas": 1,
            "fallidas": 0,
            "omitidas": 0,
            "planificadas": 1,
            "hechas": 1,
            "cancelada": False,
            "eventos": [],
            "navegadores_usados": 1,
        }

    previos = {
        "ejecutar_campana_local": runner.ejecutar_campana_local,
        "_evento_async": runner._evento_async,
        "flush_reportes_pendientes": runner.flush_reportes_pendientes,
        "_encolar_reporte_campana": runner._encolar_reporte_campana,
        "_descargar_imagenes": runner._descargar_imagenes,
        "configurar_token": runner.configurar_token,
    }
    runner.ejecutar_campana_local = ejecutor_falso
    runner._evento_async = lambda *a, **k: None
    runner.flush_reportes_pendientes = lambda *a, **k: None
    runner._encolar_reporte_campana = lambda *a, **k: None
    runner._descargar_imagenes = lambda *a, **k: []
    runner.configurar_token = lambda *a, **k: {}
    try:
        perfil = {
            "campana": {
                "reparto_modo": "numero",
                "conteo_por_rol": {"hashtags": 2, "cita": 1},
                "imagenes_por_cuenta": 1,
                "probabilidad_imagen": 25,
                "acciones_por_cuenta": 10,
                "hashtags": ["#uno"],
                "urls": ["https://x.com/a/status/1"],
                "permitir_ajustes": False,
            }
        }
        runner.ejecutar_campana(
            perfil,
            "token",
            "https://api.test",
            cancelar=threading.Event(),
            cliente=object(),
            usuarios=["u1"],
        )
        check(
            "runner: ejecutar_campana pasa conteo, imagenes y probabilidad",
            capturado.get("conteo_por_rol") == {"hashtags": 2, "cita": 1}
            and capturado.get("imagenes_por_cuenta") == 1
            and capturado.get("probabilidad_imagen") == 25
            and capturado.get("acciones_por_cuenta") == 3,
            str(
                {
                    k: capturado.get(k)
                    for k in (
                        "conteo_por_rol",
                        "imagenes_por_cuenta",
                        "probabilidad_imagen",
                        "acciones_por_cuenta",
                    )
                }
            ),
        )
        perfil_pct = {
            "campana": {
                "reparto_modo": "porcentaje",
                "conteo_por_rol": {"hashtags": 50, "cita": 50},
                "imagenes_por_cuenta": 2,
                "probabilidad_imagen": 40,
                "acciones_por_cuenta": 10,
                "hashtags": ["#uno"],
                "urls": ["https://x.com/a/status/1"],
            }
        }
        runner.ejecutar_campana(
            perfil_pct,
            "token",
            "https://api.test",
            cancelar=threading.Event(),
            cliente=object(),
            usuarios=["u1"],
        )
        check(
            "runner: en porcentaje pasa imagenes_por_cuenta=None y probabilidad",
            capturado.get("conteo_por_rol") == {"hashtags": 5, "cita": 5}
            and capturado.get("imagenes_por_cuenta") is None
            and capturado.get("probabilidad_imagen") == 40,
            str(
                {
                    k: capturado.get(k)
                    for k in (
                        "conteo_por_rol",
                        "imagenes_por_cuenta",
                        "probabilidad_imagen",
                    )
                }
            ),
        )
        runner.ejecutar_campana(
            {"campana": {"hashtags": ["#uno"], "permitir_ajustes": False}},
            "token",
            "https://api.test",
            cancelar=threading.Event(),
            cliente=object(),
            usuarios=["u1"],
        )
        check(
            "runner: sin reparto pasa conteo=None (comportamiento clasico)",
            capturado.get("conteo_por_rol") is None
            and capturado.get("imagenes_por_cuenta") is None
            and capturado.get("probabilidad_imagen") == 100,
            str(
                {
                    k: capturado.get(k)
                    for k in (
                        "conteo_por_rol",
                        "imagenes_por_cuenta",
                        "probabilidad_imagen",
                    )
                }
            ),
        )
    finally:
        for nombre, valor in previos.items():
            setattr(runner, nombre, valor)


def _probar_migracion(check) -> None:
    import core.database as cdb
    from sqlalchemy import create_engine, text

    tmp = Path(tempfile.mkdtemp(prefix="reparto_migra_"))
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
                    "SELECT reparto_modo, conteo_por_rol, imagenes_por_cuenta, "
                    "probabilidad_imagen FROM app_config WHERE id=1"
                )
            ).first()
        check(
            "migracion app_config: agrega las 4 columnas del reparto",
            primera is True
            and segunda is False
            and all(
                columna in columnas
                for columna in (
                    "reparto_modo",
                    "conteo_por_rol",
                    "imagenes_por_cuenta",
                    "probabilidad_imagen",
                )
            ),
            str(columnas),
        )
        check(
            "migracion app_config: defaults en filas existentes",
            fila is not None
            and fila[0] == "numero"
            and fila[1] == "{}"
            and int(fila[2]) == -1
            and int(fila[3]) == 100,
            str(tuple(fila) if fila else None),
        )
        engine.dispose()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run(check) -> None:
    _probar_plan(check)
    _probar_accion(check)
    _probar_runner(check)
    _probar_migracion(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
