# -*- coding: utf-8 -*-
"""MWX BRANDING: la app ya NO expone "Tipo" (solo Sección).

Cubre:
  - helpers de seccion (normalizacion, etiqueta y carpetas CI/IP/LIB/JUS);
  - plan sin ``tipo`` en disco y planes viejos con ``tipo`` que se descartan;
  - ``_CLAVES_PUBLICAS_PLAN`` sin ``tipo``;
  - smoke de Tk (si hay display): filtro/columna Sección, detalle de solo
    lectura, generacion sin ``tipo_por_usuario`` y fotos por seccion.

Sin red, sin Chrome y sin datos reales. Uso:
    .venv/Scripts/python.exe tests/test_branding_sin_tipo.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_CLAVES_ENV = (
    "MWX_BRANDING_DATA_DIR",
    "MWX_DATA_DIR",
    "DATABASE_URL",
    "SECRET_KEY",
    "OPENAI_API_KEY",
)


def _entorno(tmp: Path) -> dict:
    previos = {clave: os.environ.get(clave) for clave in _CLAVES_ENV}
    os.environ["MWX_BRANDING_DATA_DIR"] = str(tmp)
    os.environ["MWX_DATA_DIR"] = str(tmp)
    os.environ["DATABASE_URL"] = f"sqlite:///{(tmp / 'test.db').as_posix()}"
    os.environ.setdefault("SECRET_KEY", "mwx-branding-sin-tipo")
    os.environ.setdefault("OPENAI_API_KEY", "sk-test-sin-tipo")
    return previos


def _restaurar(previos: dict) -> None:
    for clave, valor in previos.items():
        if valor is None:
            os.environ.pop(clave, None)
        else:
            os.environ[clave] = valor


def _cuentas_fake() -> dict:
    return {
        "token": "token-fake",
        "usuario": {"username": "demo", "nombre": "Demo"},
        "campana": {},
        "cuentas": [
            {
                "usuario": "u_ci",
                "seccion": "CI",
                "nombre_mostrado": "",
                "handle_actual": "",
                "auth_token": "token-ci",
                "activa": True,
            },
            {
                "usuario": "u_ip",
                "seccion": "IP",
                "nombre_mostrado": "",
                "handle_actual": "",
                "auth_token": "token-ip",
                "activa": True,
            },
            {
                "usuario": "u_lib",
                "seccion": "LIB",
                "nombre_mostrado": "",
                "handle_actual": "",
                "auth_token": "token-lib",
                "activa": True,
            },
            {
                "usuario": "u_jus",
                "seccion": "JUS",
                "nombre_mostrado": "",
                "handle_actual": "",
                "auth_token": "token-jus",
                "activa": True,
            },
            {
                "usuario": "u_sin",
                "seccion": "",
                "nombre_mostrado": "",
                "handle_actual": "",
                "auth_token": "token-sin",
                "activa": True,
            },
        ],
    }


def _foto(carpeta: Path, nombre: str) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    ruta.write_bytes(b"imagen-falsa")
    return ruta


def _smoke_tk(check, branding_app, plan_mod) -> None:
    try:
        import tkinter as tk
    except Exception as error:
        print(f"  SKIP Tk: tkinter no disponible ({error})", flush=True)
        check("app: smoke Tk (omitido sin tkinter)", True)
        return

    try:
        raiz = tk.Tk()
        raiz.withdraw()
    except tk.TclError as error:
        print(f"  SKIP Tk: no hay display ({error})", flush=True)
        check("app: smoke Tk (omitido sin display)", True)
        return

    app = None
    try:
        app = branding_app.BrandingApp(raiz, auto_reconectar=False)
        datos = _cuentas_fake()
        app._aplicar_sesion(
            {
                "url": branding_app.URL_API_DEFECTO,
                "respuesta": datos,
                "perfil": datos,
            }
        )
        raiz.update_idletasks()

        valores = list(app._combo_filtro_seccion.cget("values"))
        check(
            "sección: combo con Todas + 4 secciones + Sin sección",
            valores
            == [
                "Todas",
                "CI — Ciudadanía",
                "IP — Institución Privada",
                "LIB — Libertad",
                "JUS — Justicia",
                "Sin sección",
            ],
            valores,
        )
        check(
            "sección: la UI no tiene widget ni columna Tipo",
            not hasattr(app, "_var_tipo")
            and not hasattr(app, "_combo_tipo")
            and not hasattr(app, "_var_filtro_tipo")
            and "tipo" not in tuple(app._arbol["columns"])
            and "Tipo"
            not in [
                str(app._arbol.heading(columna).get("text", ""))
                for columna in app._arbol["columns"]
            ],
        )

        esperados = {
            "CI — Ciudadanía": ["u_ci"],
            "IP — Institución Privada": ["u_ip"],
            "LIB — Libertad": ["u_lib"],
            "JUS — Justicia": ["u_jus"],
            "Sin sección": ["u_sin"],
        }
        filtros_ok = True
        for etiqueta, usuarios in esperados.items():
            app._var_filtro_seccion.set(etiqueta)
            app._refrescar_tabla()
            obtenidos = [fila["usuario"] for fila in app._filtrados]
            if obtenidos != usuarios:
                filtros_ok = False
                print(
                    f"    filtro {etiqueta}: {obtenidos} != {usuarios}",
                    flush=True,
                )
        check("sección: el filtro separa CI/IP/LIB/JUS y Sin sección", filtros_ok)

        app._var_filtro_seccion.set("Todas")
        app._refrescar_tabla()
        check(
            "sección: filtro Todas muestra las 5 cuentas",
            len(app._filtrados) == 5,
            len(app._filtrados),
        )

        app._cargar_detalle("u_jus")
        check(
            "detalle: muestra la sección de la cuenta (solo lectura)",
            "JUS — Justicia" in app._lbl_detalle_seccion.cget("text")
            and not hasattr(app, "_var_tipo"),
            app._lbl_detalle_seccion.cget("text"),
        )

        app._cargar_detalle("u_ci")
        app._var_nombre.set("Nombre CI")
        app._marcar_detalle_sucio()
        app._guardar_detalle_actual()
        entrada_guardada = app.plan.get("u_ci") or {}
        texto_plan = ""
        try:
            texto_plan = plan_mod.ruta_plan().read_text(encoding="utf-8")
        except OSError:
            texto_plan = ""
        check(
            "detalle: guardar NO persiste tipo en el plan",
            "tipo" not in entrada_guardada and '"tipo"' not in texto_plan,
            sorted(entrada_guardada),
        )

        capturado = {}

        def _falso_generar(cuentas, **kwargs):
            capturado["kwargs"] = dict(kwargs)
            return {
                "ok": True,
                "origen": "local",
                "plan": {
                    cuenta["usuario"]: {
                        "tipo": "justicia",
                        "nombre": f"Nombre {cuenta['usuario']}",
                        "handle": f"handle_{cuenta['usuario']}"[:15],
                        "bio": "Bio de prueba.",
                        "ubicacion": "México",
                        "origen_ia": False,
                    }
                    for cuenta in cuentas
                },
            }

        import cuentas.branding as branding_backend

        original = branding_backend.generar_branding_por_cuenta
        branding_backend.generar_branding_por_cuenta = _falso_generar
        try:
            app._worker_generar([dict(app.cuentas[0])], "contexto", False)
            evento, resultado = app._cola.get(timeout=3)
        finally:
            branding_backend.generar_branding_por_cuenta = original
        check(
            "generación: llama sin tipo_por_usuario (deduce de la sección)",
            evento == "generacion_ok"
            and "tipo_por_usuario" not in capturado.get("kwargs", {})
            and capturado.get("kwargs", {}).get("contexto") == "contexto",
            capturado.get("kwargs"),
        )
        app._aplicar_generacion(resultado)
        check(
            "generación: el plan aplicado descarta el tipo del backend",
            "tipo" not in (app.plan.get("u_ci") or {}),
            sorted(app.plan.get("u_ci") or {}),
        )

        base_fotos = Path(tempfile.mkdtemp(prefix="mwx_fotos_seccion_"))
        try:
            _foto(base_fotos / "CI", "ci.png")
            _foto(base_fotos / "institucional", "ip.png")
            _foto(base_fotos / "LIB", "lib.png")
            _foto(base_fotos / "justicia", "jus.png")
            with mock.patch.object(
                branding_app.filedialog,
                "askdirectory",
                return_value=str(base_fotos),
            ):
                app._cargar_fotos_por_seccion()
            asignadas = {
                usuario: Path(ruta).parent.name
                for usuario, ruta in app.fotos.items()
            }
            check(
                "fotos: carpeta por sección asigna CI/IP/LIB/JUS",
                asignadas.get("u_ci") == "CI"
                and asignadas.get("u_ip") == "institucional"
                and asignadas.get("u_lib") == "LIB"
                and asignadas.get("u_jus") == "justicia",
                asignadas,
            )
            check(
                "fotos: cuenta sin sección queda fuera (se reporta)",
                "u_sin" not in app.fotos
                and "sección" in app._lbl_estado.cget("text").lower()
                and "tipo" not in app._lbl_estado.cget("text").lower(),
                app._lbl_estado.cget("text"),
            )
        finally:
            shutil.rmtree(base_fotos, ignore_errors=True)

        app._restaurar_ia()
    except Exception as error:
        check(
            "app: smoke de sección sin excepciones",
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


def run(check) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="mwx_branding_sin_tipo_"))
    previos = _entorno(tmp)
    constantes_base = {}
    try:
        # `mwx_branding.config` parcha `mwx_app.config` al importarse. Este
        # test restaura el modulo base al terminar para no contaminar a
        # `test_mwx_app.py` (que espera los nombres de MWX APP).
        from mwx_app import config as base_config

        constantes_base = {
            "APP_NOMBRE": base_config.APP_NOMBRE,
            "ARCHIVO_SESION": base_config.ARCHIVO_SESION,
            "ARCHIVO_RECORDAR": base_config.ARCHIVO_RECORDAR,
            "ARCHIVO_MAQUINA": base_config.ARCHIVO_MAQUINA,
        }

        from mwx_branding import app as branding_app
        from mwx_branding import plan as plan_mod

        check(
            "app: sin constantes/helpers visibles de Tipo",
            not hasattr(branding_app, "TIPOS_BRANDING")
            and not hasattr(branding_app, "TIPOS_LABEL_A_CODIGO")
            and not hasattr(branding_app, "_normalizar_tipo")
            and not hasattr(branding_app, "_tipo_desde_cuenta"),
        )
        check(
            "plan: _CLAVES_PUBLICAS_PLAN sin tipo",
            "tipo" not in branding_app._CLAVES_PUBLICAS_PLAN,
            branding_app._CLAVES_PUBLICAS_PLAN,
        )

        check(
            "sección: normaliza códigos, nombres e institucional",
            branding_app._normalizar_seccion("JUS") == "JUS"
            and branding_app._normalizar_seccion("justicia") == "JUS"
            and branding_app._normalizar_seccion("Ciudadanía") == "CI"
            and branding_app._normalizar_seccion("institucional") == "IP"
            and branding_app._normalizar_seccion("") == "",
        )
        check(
            "sección: etiqueta legible y Sin sección",
            branding_app._etiqueta_seccion("JUS") == "JUS — Justicia"
            and branding_app._etiqueta_seccion("LIB") == "LIB — Libertad"
            and branding_app._etiqueta_seccion("") == "Sin sección",
        )
        check(
            "sección: alias de carpetas (ciudadania/institucional/justicia)",
            branding_app._codigo_carpeta_seccion("Ciudadanía") == "CI"
            and branding_app._codigo_carpeta_seccion("institucional") == "IP"
            and branding_app._codigo_carpeta_seccion("LIB") == "LIB"
            and branding_app._codigo_carpeta_seccion("justicia") == "JUS",
        )

        guardado = plan_mod.guardar_plan(
            {
                "u1": {
                    "tipo": "justicia",
                    "nombre": "Nombre Uno",
                    "handle": "handle_uno",
                    "bio": "Bio uno.",
                    "ubicacion": "México",
                }
            }
        )
        texto = ""
        try:
            texto = plan_mod.ruta_plan().read_text(encoding="utf-8")
        except OSError:
            texto = ""
        cargado = plan_mod.cargar_plan()
        entrada = (cargado.get("plan") or {}).get("u1") or {}
        check(
            "plan: guardar_plan NO escribe tipo",
            guardado and '"tipo"' not in texto and "tipo" not in entrada,
            sorted(entrada),
        )

        ruta_vieja = plan_mod.ruta_plan()
        ruta_vieja.parent.mkdir(parents=True, exist_ok=True)
        ruta_vieja.write_text(
            json.dumps(
                {
                    "plan": {
                        "u2": {
                            "tipo": "libertad",
                            "nombre": "Plan Viejo",
                            "handle": "viejo",
                            "bio": "Bio vieja.",
                            "ubicacion": "México",
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        cargado_viejo = (plan_mod.cargar_plan().get("plan") or {}).get("u2") or {}
        check(
            "plan: al cargar un plan viejo con tipo se descarta",
            cargado_viejo.get("nombre") == "Plan Viejo"
            and "tipo" not in cargado_viejo,
            sorted(cargado_viejo),
        )

        _smoke_tk(check, branding_app, plan_mod)
    finally:
        if constantes_base:
            try:
                from mwx_app import config as base_config

                for clave, valor in constantes_base.items():
                    setattr(base_config, clave, valor)
            except Exception:
                pass
        _restaurar(previos)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
