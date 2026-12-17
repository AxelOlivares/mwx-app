# -*- coding: utf-8 -*-
"""Reportes de campaña del ejecutable MWX APP (sin red y sin BD real).

Cubre:
  - El payload que arma `mwx_app.runner` (solo éxitos, contadores y campos).
  - La cola local de reportes: guarda antes de enviar, reintenta si falla y
    limpia el pendiente cuando el servidor confirma.
  - El contrato del cliente (`registrar_campana` -> POST /v1/campana).
  - Que el API y la página de Reportes expongan el reporte de campaña.
"""
from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def run(check) -> None:
    from mwx_app import runner

    tmp = Path(tempfile.mkdtemp(prefix="mwx_reporte_campana_"))
    ruta_original = runner.ruta_datos
    machine_original = runner.machine_id
    try:
        runner.ruta_datos = lambda nombre: tmp / nombre
        runner.machine_id = lambda: "maquina-test"
        resumen = {
            "exitosas": 2,
            "fallidas": 1,
            "omitidas": 0,
            "planificadas": 3,
            "hechas": 3,
            "navegadores_usados": 2,
            "por_rol": {"cita": 1, "hashtags": 1},
            "eventos_reporte": [
                {
                    "usuario": "cuenta_a",
                    "rol": "post",
                    "ok": True,
                    "url": "https://x.com/cuenta_a/status/1",
                    "detalle": "ok",
                    "hora": "2026-12-11T10:00:00",
                },
                {
                    "usuario": "cuenta_b",
                    "rol": "cita",
                    "ok": True,
                    "url": "https://x.com/cuenta_b/status/2",
                    "detalle": "ok",
                    "hora": "2026-12-11T10:01:00",
                },
                {
                    "usuario": "cuenta_c",
                    "rol": "post",
                    "ok": False,
                    "url": "",
                    "detalle": "fallo",
                    "hora": "2026-12-11T10:02:00",
                },
            ],
        }
        payload = runner._payload_reporte_campana(
            "camp-1",
            resumen,
            datetime(2026, 12, 11, 10, 0),
            datetime(2026, 12, 11, 10, 30),
        )
        check(
            "campana reporte: incluye solo éxitos y conserva el link",
            len(payload["acciones"]) == 2
            and {a["cuenta"] for a in payload["acciones"]}
            == {"cuenta_a", "cuenta_b"}
            and payload["acciones"][0]["url"].endswith("/1"),
        )
        check(
            "campana reporte: incluye contadores y maquina",
            payload["resumen"]["exitosas"] == 2
            and payload["resumen"]["fallidas"] == 1
            and payload["machine_id"] == "maquina-test"
            and payload["campana_id"] == "camp-1",
        )

        class _ClienteFalla:
            def registrar_campana(self, _token, _payload):
                raise RuntimeError("sin red")

        class _ClienteOk:
            def __init__(self):
                self.llamadas = []

            def registrar_campana(self, _token, payload):
                self.llamadas.append(payload)
                return {"ok": True}

        runner._guardar_reportes_pendientes([payload])
        runner._enviar_reportes_pendientes(_ClienteFalla(), "tok")
        pendientes = runner._leer_reportes_pendientes()
        check(
            "campana reporte: si falla el envío queda pendiente",
            len(pendientes) == 1
            and pendientes[0]["campana_id"] == "camp-1",
        )

        cliente_ok = _ClienteOk()
        runner._enviar_reportes_pendientes(cliente_ok, "tok")
        check(
            "campana reporte: el reintento envía y limpia el pendiente",
            len(cliente_ok.llamadas) == 1
            and runner._leer_reportes_pendientes() == [],
        )

        flush_original = runner.flush_reportes_pendientes
        try:
            runner.flush_reportes_pendientes = lambda *a, **k: None
            runner._encolar_reporte_campana(_ClienteFalla(), "tok", payload)
            runner._encolar_reporte_campana(_ClienteFalla(), "tok", payload)
        finally:
            runner.flush_reportes_pendientes = flush_original
        pendientes = runner._leer_reportes_pendientes()
        check(
            "campana reporte: no duplica pendientes de la misma campaña",
            len(pendientes) == 1,
        )
        runner._guardar_reportes_pendientes([])
    finally:
        runner.ruta_datos = ruta_original
        runner.machine_id = machine_original

    from mwx_app.api_client import MWXClient

    check(
        "campana api client: existe registrar_campana hacia /v1/campana",
        hasattr(MWXClient, "registrar_campana")
        and "/v1/campana" in (
            RAIZ / "mwx_app" / "api_client.py"
        ).read_text(encoding="utf-8"),
    )

    fuente_api = (RAIZ / "api" / "main.py").read_text(encoding="utf-8")
    check(
        "campana API: endpoint /v1/campana y tablas nuevas",
        '@app.post("/v1/campana")' in fuente_api
        and "AppCampana(" in fuente_api
        and "AppCampanaAccion(" in fuente_api
        and "RegistroAccion(" in fuente_api,
    )
    fuente_reportes = (RAIZ / "web" / "operaciones" / "reportes.py").read_text(
        encoding="utf-8"
    )
    check(
        "campana Reportes: sección de campañas del ejecutable",
        "_render_campanas_mwx_app()" in fuente_reportes
        and "Campañas del ejecutable (MWX APP)" in fuente_reportes
        and "AppCampanaAccion" in fuente_reportes,
    )

    from api.schemas import CampanaRequest

    datos = CampanaRequest.model_validate(
        {
            "campana_id": "x",
            "resumen": {"exitosas": 1},
            "acciones": [
                {
                    "cuenta": "a",
                    "rol": "post",
                    "ok": True,
                    "url": "https://x.com/a/status/1",
                }
            ],
            "extra_ignorado": "ok",
        }
    )
    check(
        "campana API schema: parsea resumen/acciones e ignora extras",
        datos.campana_id == "x"
        and datos.resumen.get("exitosas") == 1
        and len(datos.acciones) == 1
        and datos.acciones[0].cuenta == "a",
    )
