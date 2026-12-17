# -*- coding: utf-8 -*-
"""Tests de la app MWX COORDINADOR en la pestana de releases del panel.

Sin red y SIN tocar `data/` ni la BD real: `core.app_releases` se reemplaza
por fakes y la pestana se ejecuta con `AppTest`.
"""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from web.operaciones import mwx_app  # noqa: E402

_INEXISTENTE = object()
_CONTENIDO_ZIP = b"PK\x03\x04contenido-coordinador"
_META = {
    "disponible": True,
    "version": "coordinador-9.9.9",
    "obligatorio": False,
    "notas": "prueba de coordinador",
    "sha256": "c" * 64,
    "tamano": 4096,
    "filename": "MWX-COORDINADOR-9.9.9.zip",
    "fecha": "2026-12-14T10:00:00",
}


@contextmanager
def _fakes_coordinador(con_release=True, publicadas=None):
    """Reemplaza `core.app_releases` por fakes y restaura al salir."""
    import core.app_releases as releases

    nombres = (
        "ultimo_release",
        "listar_releases",
        "leer_release",
        "version_actual",
        "empaquetar_dist",
        "publicar_release",
    )
    originales = {nombre: getattr(releases, nombre, _INEXISTENTE) for nombre in nombres}

    def _ultimo(plataforma=""):
        if con_release and plataforma == "coordinador":
            return dict(_META)
        return {"disponible": False}

    def _listar(limite=5, plataforma=""):
        if con_release and plataforma == "coordinador":
            return [dict(_META)]
        return []

    def _leer(version=""):
        if con_release:
            return dict(_META, contenido=_CONTENIDO_ZIP)
        return {"disponible": False, "contenido": b""}

    def _version_actual(app="mwx_app"):
        if app == "coordinador":
            return "9.9.9" if con_release else "1.0.0"
        if app == "branding":
            return "1.0.10"
        return "1.1.8"

    def _publicar(
        datos,
        version_release,
        obligatorio=True,
        notas="",
        filename="",
        app="mwx_app",
    ):
        if publicadas is not None:
            publicadas.append(
                {
                    "version": version_release,
                    "obligatorio": obligatorio,
                    "notas": notas,
                    "filename": filename,
                    "app": app,
                    "tamano": len(datos),
                }
            )
        version_guardada = (
            f"coordinador-{version_release}"
            if app == "coordinador" and not version_release.startswith("coordinador-")
            else version_release
        )
        return {
            "ok": True,
            "version": version_guardada,
            "sha256": "d" * 64,
            "tamano": len(datos),
        }

    releases.ultimo_release = _ultimo
    releases.listar_releases = _listar
    releases.leer_release = _leer
    releases.version_actual = _version_actual
    releases.empaquetar_dist = lambda *args, **kwargs: {
        "ok": False,
        "error": "no deberia llamarse",
    }
    releases.publicar_release = _publicar
    mwx_app._limpiar_cache_releases()
    try:
        yield releases
    finally:
        for nombre, original in originales.items():
            if original is _INEXISTENTE:
                try:
                    delattr(releases, nombre)
                except AttributeError:
                    pass
            else:
                setattr(releases, nombre, original)
        mwx_app._limpiar_cache_releases()


@contextmanager
def _uploader_fake(nombre, contenido=_CONTENIDO_ZIP):
    """Sustituye `st.file_uploader` por un ZIP fake."""
    import streamlit as st

    original = st.file_uploader

    class _Subido:
        name = nombre

        def getvalue(self):
            return contenido

    st.file_uploader = lambda *args, **kwargs: _Subido()
    try:
        yield
    finally:
        st.file_uploader = original


def _app_tab_coordinador():
    """Render de la pestana (sin dist local) con los fakes ya instalados."""
    import tempfile

    from web.operaciones import mwx_app as pagina

    carpeta = tempfile.mkdtemp(prefix="mwx_release_coord_web_")
    pagina.resolver_ruta = lambda relativa: os.path.join(carpeta, "no_existe")
    pagina._limpiar_cache_releases()
    pagina._tab_ejecutable()


def _app_tab_coordinador_dist_local():
    """Render con `dist/MWX COORDINADOR` local (carpeta temporal)."""
    import os
    import tempfile
    from pathlib import Path

    from web.operaciones import mwx_app as pagina

    raiz = Path(tempfile.mkdtemp(prefix="mwx_dist_coord_"))
    (raiz / "dist" / "MWX COORDINADOR").mkdir(parents=True)
    (raiz / "dist" / "MWX COORDINADOR" / "MWX COORDINADOR.exe").write_bytes(
        b"exe-fake"
    )
    pagina.resolver_ruta = lambda relativa: os.path.join(
        str(raiz), str(relativa).replace("/", os.sep)
    )
    pagina._limpiar_cache_releases()
    pagina._tab_ejecutable()


def _correr(script):
    from streamlit.testing.v1 import AppTest

    mwx_app._limpiar_cache_releases()
    at = None
    error = ""
    try:
        at = AppTest.from_function(script, default_timeout=60)
        at.run()
    except Exception as e:  # pragma: no cover
        error = f"{type(e).__name__}: {e}"
    finally:
        mwx_app._limpiar_cache_releases()
    if error:
        return None, error
    if at.exception:
        return None, str(at.exception[0].value)[:300]
    return at, ""


def _error_de(at) -> str:
    try:
        return str(at.exception[0].value)[:300] if at.exception else ""
    except Exception as e:  # pragma: no cover
        return f"{type(e).__name__}: {e}"


def _elegir_coordinador(at):
    at = at.radio(key="mwx_release_app").set_value("coordinador").run()
    return at, _error_de(at)


def _probar_constantes(check) -> None:
    check(
        "releases coordinador: aparece en APLICACIONES_RELEASE con su etiqueta",
        mwx_app.APLICACIONES_RELEASE.get("coordinador") == "MWX COORDINADOR"
        and mwx_app._etiqueta_app("coordinador") == "MWX COORDINADOR",
        str(mwx_app.APLICACIONES_RELEASE),
    )
    check(
        "releases coordinador: URL publica de descarga",
        mwx_app.URL_DESCARGA_COORDINADOR.endswith("?app=coordinador")
        and "mwx-api-production.up.railway.app" in mwx_app.URL_DESCARGA_COORDINADOR,
        mwx_app.URL_DESCARGA_COORDINADOR,
    )
    meta = mwx_app.APPS_SIN_AUTOACTUALIZADOR.get("coordinador") or {}
    check(
        "releases coordinador: metadatos de build/dist/prefijo",
        meta.get("nombre") == "MWX COORDINADOR"
        and meta.get("carpeta") == "dist/MWX COORDINADOR"
        and meta.get("prefijo") == "coordinador-"
        and meta.get("zip") == "MWX-COORDINADOR"
        and meta.get("build") == "build_coordinador.bat"
        and ("?app=coordinador" in str(meta.get("url") or "")),
        str(meta),
    )
    check(
        "releases coordinador: branding y coordinador comparten seccion generica",
        set(mwx_app.APPS_SIN_AUTOACTUALIZADOR.keys())
        == {"branding", "coordinador"}
        and callable(mwx_app._seccion_ejecutable_sin_autoactualizador)
        and callable(mwx_app._seccion_ejecutable_branding),
    )


def _probar_render_con_release(check) -> None:
    with _fakes_coordinador(con_release=True):
        at, error = _correr(_app_tab_coordinador)
        if at is not None and not error:
            at, error = _elegir_coordinador(at)
    check(
        "releases coordinador: con release renderiza sin excepciones",
        at is not None and not error,
        error,
    )
    if at is None or error:
        return
    metricas = {str(m.label): str(m.value) for m in at.metric}
    check(
        "releases coordinador: muestra version, tamano y obligatoriedad",
        metricas.get("Versión") == "coordinador-9.9.9"
        and metricas.get("Tamaño") == "0.0 MB"
        and metricas.get("Obligatoria") == "No",
        str(metricas),
    )
    leido = (
        at.session_state["release_leido"]
        if "release_leido" in at.session_state
        else "coordinador-9.9.9"
    )
    check(
        "releases coordinador: boton de descarga con su etiqueta",
        len(at.get("download_button")) == 1
        and "MWX COORDINADOR" in str(at.get("download_button")[0].label),
        str([str(d.label) for d in at.get("download_button")]),
    )
    codigos = [str(c.value) for c in at.get("code")]
    check(
        "releases coordinador: URL publica ?app=coordinador visible",
        any("app=coordinador" in c for c in codigos),
        str(codigos),
    )
    filas = [str(tabla.value) for tabla in at.dataframe]
    check(
        "releases coordinador: tabla lista su release y plataforma",
        any("coordinador-9.9.9" in f for f in filas)
        and any("MWX COORDINADOR" in f for f in filas),
        str(filas),
    )


def _probar_sin_release(check) -> None:
    with _fakes_coordinador(con_release=False):
        at, error = _correr(_app_tab_coordinador)
        if at is not None and not error:
            at, error = _elegir_coordinador(at)
    check(
        "releases coordinador: sin release renderiza sin excepciones",
        at is not None and not error,
        error,
    )
    if at is None or error:
        return
    infos = [str(i.value) for i in at.info]
    check(
        "releases coordinador: instrucciones con build_coordinador.bat",
        any("build_coordinador.bat" in i and "MWX COORDINADOR" in i for i in infos),
        str(infos),
    )
    claves = {b.key for b in at.button}
    check(
        "releases coordinador: boton de publicar con key propia y sin descarga",
        "mwx_release_publicar_coordinador" in claves
        and len(at.get("download_button")) == 0,
        str(sorted(k for k in claves if k)),
    )


def _probar_dist_local(check) -> None:
    with _fakes_coordinador(con_release=False):
        at, error = _correr(_app_tab_coordinador_dist_local)
        if at is not None and not error:
            at, error = _elegir_coordinador(at)
    check(
        "releases coordinador: con dist local renderiza sin excepciones",
        at is not None and not error,
        error,
    )
    if at is None or error:
        return
    claves = {b.key for b in at.button}
    check(
        "releases coordinador: aparece el boton de empaquetar dist",
        "mwx_btn_empaquetar_coordinador" in claves
        and any("Empaquetar dist/MWX COORDINADOR" in str(b.label) for b in at.button),
        str(sorted(k for k in claves if k)),
    )
    check(
        "releases coordinador: empaquetar NO se ejecuta al renderizar",
        not any("ZIP generado" in str(s.value) for s in at.success)
        and not any("no deberia llamarse" in str(e.value) for e in at.error),
    )


def _probar_publicar(check) -> None:
    publicadas = []
    with _fakes_coordinador(con_release=True, publicadas=publicadas):
        with _uploader_fake("MWX-COORDINADOR-9.9.9.zip"):
            at, error = _correr(_app_tab_coordinador)
            if at is not None and not error:
                at, error = _elegir_coordinador(at)
            if at is not None and not error and not at.exception:
                try:
                    at = (
                        at.text_input(key="mwx_release_version_coordinador")
                        .set_value("1.0.1")
                        .run()
                    )
                    error = _error_de(at)
                except Exception as e:  # pragma: no cover
                    error = f"{type(e).__name__}: {e}"
            if at is not None and not error:
                try:
                    at = at.button(key="mwx_release_publicar_coordinador").click().run()
                    error = _error_de(at)
                except Exception as e:  # pragma: no cover
                    error = f"{type(e).__name__}: {e}"
    check(
        "releases coordinador: publicar renderiza sin excepciones",
        at is not None and not error,
        error,
    )
    check(
        "releases coordinador: publicar llama publicar_release con app=coordinador",
        len(publicadas) == 1
        and publicadas[0]["app"] == "coordinador"
        and publicadas[0]["version"] == "1.0.1"
        and publicadas[0]["filename"] == "MWX-COORDINADOR-9.9.9.zip"
        and publicadas[0]["obligatorio"] is False
        and publicadas[0]["tamano"] == len(_CONTENIDO_ZIP),
        str(publicadas),
    )
    check(
        "releases coordinador: confirma el release publicado",
        at is not None
        and any("Release de MWX COORDINADOR publicado" in str(s.value) for s in at.success),
        str([str(s.value) for s in at.success]) if at is not None else "sin app",
    )


def _probar_publicar_sin_zip(check) -> None:
    publicadas = []
    with _fakes_coordinador(con_release=True, publicadas=publicadas):
        at, error = _correr(_app_tab_coordinador)
        if at is not None and not error:
            at, error = _elegir_coordinador(at)
        if at is not None and not error:
            try:
                at = at.button(key="mwx_release_publicar_coordinador").click().run()
                error = _error_de(at)
            except Exception as e:  # pragma: no cover
                error = f"{type(e).__name__}: {e}"
    check(
        "releases coordinador: publicar sin ZIP avisa y no publica",
        at is not None
        and not error
        and any("Adjunta un ZIP de MWX COORDINADOR" in str(w.value) for w in at.warning)
        and publicadas == [],
        error or str([str(w.value) for w in at.warning]) if at is not None else error,
    )


def run(check) -> None:
    _probar_constantes(check)
    _probar_render_con_release(check)
    _probar_sin_release(check)
    _probar_dist_local(check)
    _probar_publicar(check)
    _probar_publicar_sin_zip(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
