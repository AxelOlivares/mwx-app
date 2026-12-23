"""Checks de los builds macOS (Apple Silicon) de MWX APP, BRANDING y COORDINADOR.

Sin red, sin Chrome ni PyInstaller real: los .spec se ejecutan con stubs de
PyInstaller para verificar iconos, BUNDLE, identifiers y version dinamica;
tambien se revisan el script local, el workflow de GitHub Actions, DATA_DIR
en macOS de los 3 main.py/config.py, --version, y que `ctypes.windll` solo se
use bajo guard de Windows.

Uso:
    .venv/Scripts/python.exe tests/test_macos_builds.py
    .venv/Scripts/python.exe tests/run_tests.py
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

APPS = {
    "mwx_app": {
        "nombre": "MWX APP",
        "archivo": "MWX APP.app",
        "bundle": "com.mwxapp.mwxapp",
        "icns": "mwx_app.icns",
        "ico": "mwx_app.ico",
        "leeme": "LEEME_MAC.txt",
        "prefijo": "MWX-APP",
        "data": ".mwx_app",
        "env": "MWX_DATA_DIR",
    },
    "mwx_branding": {
        "nombre": "MWX BRANDING",
        "archivo": "MWX BRANDING.app",
        "bundle": "com.mwxapp.branding",
        "icns": "mwx_branding.icns",
        "ico": "mwx_app.ico",
        "leeme": "LEEME_MAC_BRANDING.txt",
        "prefijo": "MWX-BRANDING",
        "data": ".mwx_branding",
        "env": "MWX_BRANDING_DATA_DIR",
    },
    "mwx_coordinador": {
        "nombre": "MWX COORDINADOR",
        "archivo": "MWX COORDINADOR.app",
        "bundle": "com.mwxapp.coordinador",
        "icns": "mwx_coordinador.icns",
        "ico": "mwx_app.ico",
        "leeme": "LEEME_MAC_COORDINADOR.txt",
        "prefijo": "MWX-COORDINADOR",
        "data": ".mwx_coordinador",
        "env": "MWX_COORDINADOR_DATA_DIR",
    },
}


def _version_paquete(app: str) -> str:
    modulo = __import__(app)
    return str(modulo.__version__)


def _ejecutar_spec(nombre_spec: str, plataforma: str, raiz=None) -> dict:
    """Ejecuta un .spec con PyInstaller simulado y devuelve las llamadas."""
    base = Path(raiz) if raiz else RAIZ
    ruta_spec = RAIZ / nombre_spec
    codigo = ruta_spec.read_text(encoding="utf-8")
    llamadas = {"Analysis": [], "PYZ": [], "EXE": [], "COLLECT": [], "BUNDLE": []}

    class _Analysis:
        def __init__(self, *args, **kwargs):
            llamadas["Analysis"].append({"args": args, "kwargs": kwargs})
            self.pure = []
            self.scripts = []
            self.binaries = []
            self.datas = list(kwargs.get("datas") or [])

    def _registrar(nombre):
        def _fn(*args, **kwargs):
            llamadas[nombre].append({"args": args, "kwargs": kwargs})
            return (nombre, args, kwargs)

        return _fn

    pyinstaller = types.ModuleType("PyInstaller")
    utils = types.ModuleType("PyInstaller.utils")
    hooks = types.ModuleType("PyInstaller.utils.hooks")
    hooks.collect_submodules = lambda _nombre: []
    entorno = {
        "SPECPATH": str(base),
        "__file__": str(ruta_spec),
        "Analysis": _Analysis,
        "PYZ": _registrar("PYZ"),
        "EXE": _registrar("EXE"),
        "COLLECT": _registrar("COLLECT"),
        "BUNDLE": _registrar("BUNDLE"),
    }
    with mock.patch.dict(
        sys.modules,
        {
            "PyInstaller": pyinstaller,
            "PyInstaller.utils": utils,
            "PyInstaller.utils.hooks": hooks,
        },
    ), mock.patch.object(sys, "platform", plataforma):
        exec(compile(codigo, str(ruta_spec), "exec"), entorno)
    return llamadas


def test_specs_darwin(check) -> None:
    for app, cfg in APPS.items():
        version = _version_paquete(app)
        texto_spec = (RAIZ / f"{app}.spec").read_text(encoding="utf-8")
        check(
            f"{app}.spec: lee __version__ de {app}/__init__.py (no hardcodea)",
            "__version__" in texto_spec
            and "__init__.py" in texto_spec
            and f'"{version}"' not in texto_spec
            and f"'{version}'" not in texto_spec,
        )
        llamadas = _ejecutar_spec(f"{app}.spec", "darwin")
        bundle = llamadas["BUNDLE"][0]["kwargs"] if llamadas["BUNDLE"] else {}
        plist = bundle.get("info_plist") or {}
        check(
            f"{app}.spec darwin: BUNDLE {cfg['archivo']}",
            bundle.get("name") == cfg["archivo"],
            f"(name={bundle.get('name')})",
        )
        check(
            f"{app}.spec darwin: bundle_identifier {cfg['bundle']}",
            bundle.get("bundle_identifier") == cfg["bundle"],
            f"(id={bundle.get('bundle_identifier')})",
        )
        check(
            f"{app}.spec darwin: version dinamica en Info.plist ({version})",
            plist.get("CFBundleShortVersionString") == version
            and plist.get("CFBundleVersion") == version,
            f"(plist={plist.get('CFBundleShortVersionString')}/{plist.get('CFBundleVersion')})",
        )
        check(
            f"{app}.spec darwin: CFBundleName/DisplayName y NSHighResolutionCapable",
            plist.get("CFBundleName") == cfg["nombre"]
            and plist.get("CFBundleDisplayName") == cfg["nombre"]
            and plist.get("NSHighResolutionCapable") is True,
        )
        check(
            f"{app}.spec darwin: LSMinimumSystemVersion macOS 14",
            str(plist.get("LSMinimumSystemVersion", "")).startswith("14"),
            f"(min={plist.get('LSMinimumSystemVersion')})",
        )
        esperado_icns = str(RAIZ / "assets" / cfg["icns"])
        check(
            f"{app}.spec darwin: icono .icns propio",
            bundle.get("icon") == esperado_icns
            and llamadas["EXE"][0]["kwargs"].get("icon") == esperado_icns,
            f"(icon={bundle.get('icon')})",
        )
        check(
            f"{app}.spec darwin: datas incluye el .icns",
            (esperado_icns, "assets")
            in (llamadas["Analysis"][0]["kwargs"].get("datas") or []),
        )
        check(
            f"{app}.spec darwin: no rompe EXE/COLLECT",
            llamadas["EXE"][0]["kwargs"].get("name") == cfg["nombre"]
            and llamadas["EXE"][0]["kwargs"].get("console") is False
            and llamadas["COLLECT"][0]["kwargs"].get("name") == cfg["nombre"],
        )

        # Version verdaderamente dinamica: con otro __init__.py cambia el plist.
        with tempfile.TemporaryDirectory(prefix="spec_mac_") as tmp:
            raiz_tmp = Path(tmp)
            (raiz_tmp / app).mkdir(parents=True, exist_ok=True)
            (raiz_tmp / app / "__init__.py").write_text(
                '__version__ = "9.8.7"\n', encoding="utf-8"
            )
            otra = _ejecutar_spec(f"{app}.spec", "darwin", raiz=raiz_tmp)
            plist_otro = (otra["BUNDLE"][0]["kwargs"].get("info_plist") or {})
            check(
                f"{app}.spec: la version del BUNDLE sigue al __init__.py (9.8.7)",
                plist_otro.get("CFBundleShortVersionString") == "9.8.7"
                and plist_otro.get("CFBundleVersion") == "9.8.7",
                str(plist_otro.get("CFBundleShortVersionString")),
            )

        # Windows intacto: sin BUNDLE, icono .ico, EXE+COLLECT con el mismo nombre.
        win = _ejecutar_spec(f"{app}.spec", "win32")
        esperado_ico = str(RAIZ / "assets" / cfg["ico"])
        check(
            f"{app}.spec Windows: sin BUNDLE",
            not win["BUNDLE"],
        )
        check(
            f"{app}.spec Windows: EXE/COLLECT con .ico",
            win["EXE"][0]["kwargs"].get("icon") == esperado_ico
            and win["EXE"][0]["kwargs"].get("name") == cfg["nombre"]
            and win["EXE"][0]["kwargs"].get("console") is False
            and win["COLLECT"][0]["kwargs"].get("name") == cfg["nombre"],
        )


def test_iconos(check) -> None:
    for app, cfg in APPS.items():
        ruta = RAIZ / "assets" / cfg["icns"]
        check(
            f"iconos: assets/{cfg['icns']} existe y es ICNS",
            ruta.is_file() and ruta.read_bytes()[:4] == b"icns" and ruta.stat().st_size > 1000,
            f"({ruta.stat().st_size if ruta.is_file() else 0} bytes)",
        )
    generador = RAIZ / "assets" / "generar_icns.py"
    check("iconos: assets/generar_icns.py existe", generador.is_file())
    texto = generador.read_text(encoding="utf-8") if generador.is_file() else ""
    check(
        "iconos: generar_icns.py usa Pillow Image.save(format='ICNS')",
        "format=\"ICNS\"" in texto or "format='ICNS'" in texto,
    )
    try:
        import importlib.util

        spec_mod = importlib.util.spec_from_file_location("generar_icns_test", generador)
        modulo = importlib.util.module_from_spec(spec_mod)
        spec_mod.loader.exec_module(modulo)
    except Exception as error:  # pragma: no cover - sin Pillow
        check(f"iconos: generar_icns importa ({type(error).__name__})", False)
        return
    with tempfile.TemporaryDirectory(prefix="icns_test_") as tmp:
        generados = modulo.generar(destino=Path(tmp), forzar=True)
        nombres = sorted(p.name for p in generados)
        check(
            "iconos: generar() produce los 3 .icns validos",
            nombres == sorted(cfg["icns"] for cfg in APPS.values())
            and all(Path(p).read_bytes()[:4] == b"icns" for p in generados),
            str(nombres),
        )


def test_build_script_y_leemes(check) -> None:
    script = (RAIZ / "build_mwx_mac.sh").read_text(encoding="utf-8")
    versiones = [_version_paquete(app) for app in APPS]
    check("build_mwx_mac.sh: usa LF (sin CRLF)", "\r\n" not in script)
    check(
        "build_mwx_mac.sh: incluye los 3 .spec",
        all(f"{app}.spec" in script for app in APPS),
    )
    check(
        "build_mwx_mac.sh: incluye los 3 .app",
        all(cfg["archivo"] in script for cfg in APPS.values()),
    )
    check(
        "build_mwx_mac.sh: incluye los 3 LEEME_MAC",
        all(cfg["leeme"] in script for cfg in APPS.values()),
    )
    check(
        "build_mwx_mac.sh: genera los 3 ZIP con version dinamica",
        all(f'PREFIJO="{cfg["prefijo"]}"' in script for cfg in APPS.values())
        and '${PREFIJO}-mac-${ARQ}-${VERSION}.zip' in script
        and "__init__.py" in script
        and "__version__" in script,
    )
    check(
        "build_mwx_mac.sh: sin versiones hardcodeadas",
        all(version not in script for version in versiones),
        f"(versiones={versiones})",
    )
    check(
        "build_mwx_mac.sh: iconos .icns via generar_icns.py",
        "generar_icns.py" in script and "mwx_branding.icns" in script,
    )
    check(
        "build_mwx_mac.sh: selftest del bundle con --selftest-out",
        "--selftest" in script and "--selftest-out" in script,
    )
    check(
        "build_mwx_mac.sh: selftest fallido aborta sin generar ZIP",
        "AVISO: el selftest" not in script
        and 'if ! "dist/$APP_FILE/Contents/MacOS/$NOMBRE" --selftest' in script
        and 'echo "ERROR: el selftest devolvio error; NO se genera $SALIDA' in script
        and 'rm -f "$SALIDA"' in script
        and "exit 1" in script,
    )
    check("build_mwx_mac.sh: empaqueta con ditto", "ditto -c -k" in script)

    for app, cfg in APPS.items():
        ruta = RAIZ / cfg["leeme"]
        texto = ruta.read_text(encoding="utf-8") if ruta.is_file() else ""
        check(f"{cfg['leeme']}: existe", ruta.is_file())
        check(
            f"{cfg['leeme']}: requisitos macOS 14+ Apple Silicon",
            "macOS 14" in texto and "Apple Silicon" in texto and "arm64" in texto,
        )
        check(
            f"{cfg['leeme']}: primer arranque (clic derecho > Abrir) y no firmada",
            "clic derecho" in texto and "Abrir" in texto and "firmada" in texto,
        )
        check(
            f"{cfg['leeme']}: config.json y carpeta de datos {cfg['data']}",
            "config.json" in texto and cfg["data"] in texto,
        )
        check(
            f"{cfg['leeme']}: sin cuentas/secretos en el ZIP",
            "NO incluye cuentas" in texto,
        )
        if app != "mwx_coordinador":
            check(f"{cfg['leeme']}: menciona Google Chrome", "Chrome" in texto)


def test_workflow(check) -> None:
    ruta = RAIZ / ".github" / "workflows" / "build-mwx-macos.yml"
    texto = ruta.read_text(encoding="utf-8") if ruta.is_file() else ""
    versiones = [_version_paquete(app) for app in APPS]
    check("workflow macos: existe", ruta.is_file())
    check(
        "workflow macos: cubre los 3 .spec",
        all(f"{app}.spec" in texto for app in APPS),
    )
    check(
        "workflow macos: nombres de las 3 apps",
        all(cfg["nombre"] in texto for cfg in APPS.values()),
    )
    check(
        "workflow macos: runner arm64 (xcode-27) y workflow_dispatch/macos-build*",
        ("xcode-27" in texto or "macos-26" in texto)
        and "arm64" in texto
        and "workflow_dispatch" in texto
        and "macos-build*" in texto,
    )
    check(
        "workflow macos: solo Apple Silicon (sin job Intel que compita por runner)",
        "macos-15-intel" not in texto and "macos-26-intel" not in texto,
    )
    check(
        "workflow macos: version dinamica desde __init__.py (sin hardcodear)",
        "__version__" in texto
        and "__init__.py" in texto
        and all(version not in texto for version in versiones),
        f"(versiones={versiones})",
    )
    check(
        "workflow macos: Python 3.11 + requirements-mwx + PyInstaller 6.11.1 + Pillow 10.4.0",
        "python-version: \"3.11\"" in texto
        and "requirements-mwx.txt" in texto
        and "pyinstaller==6.11.1" in texto
        and "pillow==10.4.0" in texto,
    )
    check(
        "workflow macos: genera iconos con assets/generar_icns.py",
        "generar_icns.py" in texto,
    )
    check(
        "workflow macos: selftest del bundle (--selftest --selftest-out)",
        "--selftest" in texto and "--selftest-out" in texto,
    )
    check(
        "workflow macos: empaqueta con ditto y sube artifacts",
        "ditto -c -k --sequesterRsrc --keepParent" in texto
        and "actions/upload-artifact@v4" in texto
        and "actions/download-artifact@v4" in texto,
    )
    check(
        "workflow macos: release por app/version con softprops",
        "softprops/action-gh-release@v2" in texto
        and "tag_name" in texto
        and "macos-{info['app']}-{version}" in texto,
    )
    check(
        "workflow macos: matriz dinamica con fromJson",
        "fromJson(needs.preparar.outputs.build)" in texto
        and "fromJson(needs.preparar.outputs.releases)" in texto,
    )
    check(
        "workflow macos: los 3 LEEME_MAC viajan en el ZIP",
        all(cfg["leeme"] in texto for cfg in APPS.values()),
    )
    check(
        "workflow macos: release exige el ZIP arm64 exacto de app/version",
        'ARM64_ZIP="dist/${PREFIJO}-mac-arm64-${VERSION}.zip"' in texto
        and 'test -s "$ARM64_ZIP"' in texto
        and 'ARM64_SELFTEST="dist/selftest-${APP}-mac-arm64-${VERSION}.json"'
        in texto
        and 'test -s "$ARM64_SELFTEST"' in texto
        and "no se publica ${PREFIJO} ${VERSION}" in texto,
    )
    check(
        "workflow macos: release valida selftest arm64 ok antes de publicar",
        'python3 - "$ARM64_SELFTEST"' in texto
        and 'if not datos.get("ok"):' in texto
        and "selftest arm64 no OK" in texto
        and texto.index("Verificar ZIPs") < texto.index("Crear o actualizar release"),
    )
    check(
        "workflow macos: release exige APP/PREFIJO/VERSION de la matriz",
        "APP: ${{ matrix.app }}" in texto
        and "PREFIJO: ${{ matrix.prefijo }}" in texto
        and "VERSION: ${{ matrix.version }}" in texto,
    )
    yaml_ok = True
    yaml_error = ""
    try:
        import yaml
    except Exception:
        yaml = None
    if yaml is None:
        yaml_ok = texto.count("jobs:") == 1 and "release:" in texto
    else:
        try:
            documento = yaml.safe_load(texto)
            jobs = documento.get("jobs") if isinstance(documento, dict) else None
            yaml_ok = (
                isinstance(jobs, dict)
                and "preparar" in jobs
                and "build" in jobs
                and "release" in jobs
                and isinstance(
                    (jobs.get("release") or {}).get("steps"), list
                )
            )
        except Exception as error:
            yaml_ok = False
            yaml_error = f"{type(error).__name__}: {error}"
    check("workflow macos: YAML valido con jobs preparar/build/release", yaml_ok, yaml_error)


def _limpiar_env_datos():
    return mock.patch.dict(
        os.environ,
        {
            "MWX_DATA_DIR": "",
            "MWX_BRANDING_DATA_DIR": "",
            "MWX_COORDINADOR_DATA_DIR": "",
            "LOCALAPPDATA": "",
            "APPDATA": "",
        },
        clear=False,
    )


def test_data_dir_darwin(check) -> None:
    import core.config as core_config
    import mwx_app.config as app_config
    import mwx_app.main as app_main
    import mwx_branding.main as brand_main
    import mwx_coordinador.main as coord_main

    # Importar config de branding/coordinador parcha constantes de mwx_app.config
    # (por diseno, para aislar sus archivos); se restauran para no afectar al
    # resto de la suite.
    _guardados = {
        nombre: getattr(app_config, nombre)
        for nombre in (
            "APP_NOMBRE",
            "ARCHIVO_SESION",
            "ARCHIVO_RECORDAR",
            "ARCHIVO_MAQUINA",
        )
    }
    try:
        import mwx_branding.config as brand_config
        import mwx_coordinador.config as coord_config
    finally:
        for nombre, valor in _guardados.items():
            setattr(app_config, nombre, valor)

    with tempfile.TemporaryDirectory(prefix="mac_data_") as tmp:
        home = Path(tmp)
        with _limpiar_env_datos(), mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(Path, "home", return_value=home):
            check(
                "DATA_DIR darwin: mwx_branding.main -> ~/.mwx_branding",
                brand_main._dir_datos() == home / ".mwx_branding",
                str(brand_main._dir_datos()),
            )
            check(
                "DATA_DIR darwin: mwx_coordinador.main -> ~/.mwx_coordinador",
                coord_main._dir_datos() == home / ".mwx_coordinador",
                str(coord_main._dir_datos()),
            )
            check(
                "DATA_DIR darwin: mwx_branding.config -> ~/.mwx_branding",
                brand_config.dir_datos() == home / ".mwx_branding",
                str(brand_config.dir_datos()),
            )
            check(
                "DATA_DIR darwin: mwx_coordinador.config -> ~/.mwx_coordinador",
                coord_config.dir_datos() == home / ".mwx_coordinador",
                str(coord_config.dir_datos()),
            )
            with mock.patch.object(core_config.settings, "data_dir", ""):
                check(
                    "DATA_DIR darwin: mwx_app.config -> ~/.mwx_app",
                    app_config._dir_datos() == home / ".mwx_app",
                    str(app_config._dir_datos()),
                )
            check(
                "DATA_DIR darwin: core.config._resolver_dir_datos -> ~/.mwx_app",
                core_config._resolver_dir_datos() == home / ".mwx_app",
                str(core_config._resolver_dir_datos()),
            )

        # En Windows (sin override) se conserva %LOCALAPPDATA%.
        win_local = home / "win_local"
        with _limpiar_env_datos(), mock.patch.object(sys, "platform", "win32"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(win_local)}), \
                mock.patch.object(Path, "home", return_value=home):
            if os.name == "nt":
                check(
                    "DATA_DIR Windows: mwx_branding.main conserva LOCALAPPDATA",
                    brand_main._dir_datos() == win_local / "MWX Branding",
                    str(brand_main._dir_datos()),
                )
                check(
                    "DATA_DIR Windows: mwx_coordinador.main conserva LOCALAPPDATA",
                    coord_main._dir_datos() == win_local / "MWX Coordinador",
                    str(coord_main._dir_datos()),
                )
                check(
                    "DATA_DIR Windows: core.config conserva LOCALAPPDATA",
                    core_config._resolver_dir_datos() == win_local / "MWX APP",
                    str(core_config._resolver_dir_datos()),
                )

        # _ruta_log de respaldo en macOS (si falla config.ruta_datos).
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(Path, "home", return_value=home), \
                mock.patch.object(app_config, "ruta_datos", side_effect=RuntimeError("x")):
            ruta = Path(app_main._ruta_log())
            check(
                "ruta_log darwin: mwx_app.main cae a ~/.mwx_app/data/logs",
                ruta == home / ".mwx_app" / "data" / "logs" / "mwx_app.log",
                str(ruta),
            )
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(Path, "home", return_value=home), \
                mock.patch.object(brand_config, "ruta_datos", side_effect=RuntimeError("x")):
            ruta = Path(brand_main._ruta_log())
            check(
                "ruta_log darwin: mwx_branding.main cae a ~/.mwx_branding/data/logs",
                ruta == home / ".mwx_branding" / "data" / "logs" / "mwx_branding.log",
                str(ruta),
            )
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(Path, "home", return_value=home), \
                mock.patch.object(coord_config, "ruta_datos", side_effect=RuntimeError("x")):
            ruta = Path(coord_main._ruta_log())
            check(
                "ruta_log darwin: mwx_coordinador.main cae a ~/.mwx_coordinador/data/logs",
                ruta == home / ".mwx_coordinador" / "data" / "logs" / "mwx_coordinador.log",
                str(ruta),
            )


def test_version_y_argumentos(check) -> None:
    import mwx_app.main as app_main
    import mwx_branding.main as brand_main
    import mwx_coordinador.main as coord_main

    modulos = (
        ("mwx_app", "MWX APP", app_main, "MWX_APP_TEST_DIR"),
        ("mwx_branding", "MWX BRANDING", brand_main, "MWX_BRANDING_DATA_DIR"),
        ("mwx_coordinador", "MWX COORDINADOR", coord_main, "MWX_COORDINADOR_DATA_DIR"),
    )
    with tempfile.TemporaryDirectory(prefix="mac_version_") as tmp:
        for app, nombre, modulo, variable in modulos:
            version = _version_paquete(app)
            args = modulo._parsear_argumentos(["--version"])
            check(
                f"{app}: --version parsea",
                args is not None and bool(getattr(args, "version", False)),
            )
            entorno = {variable: str(Path(tmp) / app)}
            if app == "mwx_app":
                entorno["MWX_DATA_DIR"] = str(Path(tmp) / app)
            salida = io.StringIO()
            with mock.patch.dict(os.environ, entorno), contextlib.redirect_stdout(salida):
                codigo = modulo.main(["--version"])
            check(
                f"{app}: --version devuelve 0 e imprime '{nombre} {version}'",
                codigo == 0 and f"{nombre} {version}" in salida.getvalue(),
                f"(codigo={codigo}, salida={salida.getvalue().strip()!r})",
            )
            selftest = modulo._parsear_argumentos(
                ["--selftest", "--selftest-out", "salida.json", "--data-dir", str(Path(tmp) / "data")]
            )
            check(
                f"{app}: --selftest/--selftest-out/--data-dir parsean",
                selftest is not None
                and bool(getattr(selftest, "selftest", False))
                and getattr(selftest, "selftest_out", "") == "salida.json"
                and getattr(selftest, "data_dir", "") == str(Path(tmp) / "data"),
            )


def test_windll_guardado(check) -> None:
    archivos = [
        RAIZ / "mwx_app" / "main.py",
        RAIZ / "mwx_app" / "ui.py",
        RAIZ / "mwx_branding" / "main.py",
        RAIZ / "mwx_branding" / "app.py",
        RAIZ / "mwx_coordinador" / "main.py",
        RAIZ / "mwx_coordinador" / "app.py",
    ]

    def _menciona_platform(test):
        return any(
            isinstance(n, ast.Attribute)
            and n.attr == "platform"
            and isinstance(n.value, ast.Name)
            and n.value.id == "sys"
            for n in ast.walk(test)
        )

    def _menciona_win32(test):
        return any(
            isinstance(n, ast.Constant) and n.value == "win32" for n in ast.walk(test)
        )

    for ruta in archivos:
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        sin_guard = []
        total = 0
        for funcion in ast.walk(arbol):
            if not isinstance(funcion, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for nodo in ast.walk(funcion):
                if not (isinstance(nodo, ast.Attribute) and nodo.attr == "windll"):
                    continue
                total += 1
                linea = getattr(nodo, "lineno", 0)
                guards = [
                    ifn
                    for ifn in ast.walk(funcion)
                    if isinstance(ifn, ast.If)
                    and getattr(ifn, "lineno", 0) <= linea
                    and _menciona_platform(ifn.test)
                    and _menciona_win32(ifn.test)
                ]
                if not guards:
                    sin_guard.append((funcion.name, linea))
        check(
            f"windll guardado: {ruta.name} ({ruta.parent.name}) tiene llamadas y todas bajo win32",
            total > 0 and not sin_guard,
            f"(total={total}, sin_guard={sin_guard})",
        )

    for ruta in (
        RAIZ / "mwx_branding" / "app.py",
        RAIZ / "mwx_coordinador" / "app.py",
    ):
        texto = ruta.read_text(encoding="utf-8")
        check(
            f"{ruta.parent.name}/app.py: _cargar_icono busca assets de macOS (Resources) y cae a PNG",
            "Resources" in texto and "mwx_logo.png" in texto,
        )


def test_helpers_macos(check) -> None:
    from mwx_app import updater

    with mock.patch.object(updater.sys, "platform", "darwin"), \
            mock.patch.object(updater.os, "name", "posix"), \
            mock.patch.object(updater.platform, "machine", return_value="arm64"):
        check(
            "updater: plataforma actual en macOS arm64 es mac-arm64",
            updater._plataforma_actual() == "mac-arm64",
        )
    with mock.patch.object(updater.sys, "platform", "darwin"), \
            mock.patch.object(updater.os, "name", "posix"), \
            mock.patch.object(updater.platform, "machine", return_value="x86_64"):
        check(
            "updater: plataforma actual en macOS x86_64 es mac-intel",
            updater._plataforma_actual() == "mac-intel",
        )
    with mock.patch.object(updater.sys, "frozen", True, create=True), \
            mock.patch.object(updater.sys, "platform", "darwin"), \
            mock.patch.object(updater.os, "name", "posix"), \
            mock.patch.object(updater.platform, "machine", return_value="arm64"):
        check(
            "updater: puede_actualizarse() True en macOS congelado arm64",
            updater.puede_actualizarse() is True,
        )
    driver = (RAIZ / "plataformas" / "chrome_driver.py").read_text(encoding="utf-8")
    check(
        "chrome_driver: respaldo de drivers usa ~/.mwx_app/bin fuera de Windows",
        '".mwx_app"' in driver and 'os.name == "nt"' in driver,
    )

    from plataformas import chrome_driver

    class _PatcherFalso:
        def __init__(self, platform_name="mac-x64", old=False):
            self.platform_name = platform_name
            self.is_old_chromedriver = old

    p_arm = _PatcherFalso()
    with mock.patch.object(chrome_driver.sys, "platform", "darwin"), \
            mock.patch.object(chrome_driver.platform, "machine", return_value="arm64"):
        chrome_driver._ajustar_platform_name_mac(p_arm)
    check(
        "chrome_driver: macOS arm64 usa chromedriver nativo mac-arm64",
        p_arm.platform_name == "mac-arm64",
        p_arm.platform_name,
    )
    p_intel = _PatcherFalso()
    with mock.patch.object(chrome_driver.sys, "platform", "darwin"), \
            mock.patch.object(chrome_driver.platform, "machine", return_value="x86_64"):
        chrome_driver._ajustar_platform_name_mac(p_intel)
    check(
        "chrome_driver: macOS Intel conserva mac-x64",
        p_intel.platform_name == "mac-x64",
        p_intel.platform_name,
    )
    p_win = _PatcherFalso(platform_name="win32")
    with mock.patch.object(chrome_driver.sys, "platform", "win32"), \
            mock.patch.object(chrome_driver.platform, "machine", return_value="AMD64"):
        chrome_driver._ajustar_platform_name_mac(p_win)
    check(
        "chrome_driver: Windows no cambia platform_name",
        p_win.platform_name == "win32",
        p_win.platform_name,
    )
    p_viejo = _PatcherFalso(old=True)
    with mock.patch.object(chrome_driver.sys, "platform", "darwin"), \
            mock.patch.object(chrome_driver.platform, "machine", return_value="arm64"):
        chrome_driver._ajustar_platform_name_mac(p_viejo)
    check(
        "chrome_driver: chromedriver viejo (<=114) no usa mac-arm64",
        p_viejo.platform_name == "mac-x64",
        p_viejo.platform_name,
    )


def test_config_json_por_app(check) -> None:
    """Cada app resuelve SU config.json (macOS ~/.mwx_<app>, Windows .exe)."""
    import core.config as core_config
    import mwx_app.config as app_config
    import mwx_branding.config as brand_config
    import mwx_coordinador.config as coord_config

    modulos = (
        ("mwx_app", app_config, ".mwx_app"),
        ("mwx_branding", brand_config, ".mwx_branding"),
        ("mwx_coordinador", coord_config, ".mwx_coordinador"),
    )
    with tempfile.TemporaryDirectory(prefix="mac_cfg_") as tmp:
        home = Path(tmp)
        entorno = {
            "MWX_API_URL": "",
            "MWX_DATA_DIR": "",
            "MWX_BRANDING_DATA_DIR": "",
            "MWX_COORDINADOR_DATA_DIR": "",
        }
        with mock.patch.dict(os.environ, entorno), mock.patch.object(
            core_config.settings, "mwx_api_url", ""
        ):
            # macOS congelado: ruta propia y lectura/escritura aisladas.
            for nombre, modulo, carpeta in modulos:
                app_dir = home / f"fake_{nombre}" / f"{nombre}.app"
                macos_dir = app_dir / "Contents" / "MacOS"
                macos_dir.mkdir(parents=True, exist_ok=True)
                ejecutable = macos_dir / nombre
                ejecutable.write_text("bin", encoding="utf-8")
                with mock.patch.object(
                    sys, "frozen", True, create=True
                ), mock.patch.object(
                    sys, "platform", "darwin"
                ), mock.patch.object(
                    sys, "executable", str(ejecutable)
                ), mock.patch.object(
                    Path, "home", return_value=home
                ):
                    ruta_esperada = home / carpeta / "config.json"
                    check(
                        f"config macos {nombre}: ruta propia {carpeta}/config.json",
                        modulo.ruta_config() == ruta_esperada,
                        str(modulo.ruta_config()),
                    )
                    guardada = modulo.guardar_api_url(
                        f"https://{nombre}.test/v1"
                    )
                    check(
                        f"config macos {nombre}: guardar escribe SOLO su config.json",
                        guardada == f"https://{nombre}.test"
                        and ruta_esperada.is_file()
                        and json.loads(
                            ruta_esperada.read_text(encoding="utf-8")
                        )["api_url"]
                        == f"https://{nombre}.test",
                        str(guardada),
                    )
                    check(
                        f"config macos {nombre}: api_url lee su config.json",
                        modulo.api_url() == f"https://{nombre}.test",
                        str(modulo.api_url()),
                    )

            # Aislamiento: ~/.mwx_app/config.json NO lo leen las otras apps.
            canary = home / ".mwx_app" / "config.json"
            canary.write_text(
                json.dumps({"api_url": "https://canary-mwx-app.test"}),
                encoding="utf-8",
            )
            for nombre, modulo, carpeta in modulos[1:]:
                ejecutable = (
                    home
                    / f"fake_{nombre}"
                    / f"{nombre}.app"
                    / "Contents"
                    / "MacOS"
                    / nombre
                )
                with mock.patch.object(
                    sys, "frozen", True, create=True
                ), mock.patch.object(
                    sys, "platform", "darwin"
                ), mock.patch.object(
                    sys, "executable", str(ejecutable)
                ), mock.patch.object(
                    Path, "home", return_value=home
                ):
                    (home / carpeta / "config.json").unlink(missing_ok=True)
                    check(
                        f"config macos {nombre}: NO hereda ~/.mwx_app/config.json",
                        modulo.api_url() == "",
                        str(modulo.api_url()),
                    )

            # Busqueda dentro de SU propio .app (Contents/Resources).
            for nombre, modulo, carpeta in modulos[1:]:
                bundle = home / f"bundle_{nombre}" / "Contents"
                resources = bundle / "Resources"
                resources.mkdir(parents=True, exist_ok=True)
                (resources / "config.json").write_text(
                    json.dumps(
                        {"api_url": f"https://bundle-{nombre}.test"}
                    ),
                    encoding="utf-8",
                )
                ejecutable = bundle / "MacOS" / nombre
                ejecutable.parent.mkdir(parents=True, exist_ok=True)
                ejecutable.write_text("bin", encoding="utf-8")
                with mock.patch.object(
                    sys, "frozen", True, create=True
                ), mock.patch.object(
                    sys, "platform", "darwin"
                ), mock.patch.object(
                    sys, "executable", str(ejecutable)
                ), mock.patch.object(
                    Path, "home", return_value=home
                ):
                    (home / carpeta / "config.json").unlink(missing_ok=True)
                    check(
                        f"config macos {nombre}: lee config.json de SU .app",
                        modulo.api_url() == f"https://bundle-{nombre}.test",
                        str(modulo.api_url()),
                    )

            # Windows congelado: config.json junto al .exe (propio de cada app).
            for nombre, modulo, _carpeta in modulos:
                exe_dir = home / f"win_{nombre}"
                exe_dir.mkdir(parents=True, exist_ok=True)
                ejecutable = exe_dir / f"{nombre}.exe"
                ejecutable.write_text("bin", encoding="utf-8")
                with mock.patch.object(
                    sys, "frozen", True, create=True
                ), mock.patch.object(
                    sys, "platform", "win32"
                ), mock.patch.object(
                    sys, "executable", str(ejecutable)
                ):
                    check(
                        f"config Windows {nombre}: config.json junto al .exe",
                        modulo.ruta_config() == exe_dir / "config.json",
                        str(modulo.ruta_config()),
                    )
                    guardada = modulo.guardar_api_url(
                        f"https://win-{nombre}.test"
                    )
                    check(
                        f"config Windows {nombre}: guardar/leer junto al .exe",
                        guardada == f"https://win-{nombre}.test"
                        and (exe_dir / "config.json").is_file()
                        and modulo.api_url() == f"https://win-{nombre}.test",
                        str(guardada),
                    )


def test_versiones_fallback(check) -> None:
    import mwx_app.main as app_main
    import mwx_branding.main as brand_main
    import mwx_coordinador.main as coord_main

    for app, modulo in (
        ("mwx_app", app_main),
        ("mwx_branding", brand_main),
        ("mwx_coordinador", coord_main),
    ):
        version = _version_paquete(app)
        texto = (RAIZ / app / "main.py").read_text(encoding="utf-8")
        check(
            f"{app}: _version() y fallback reflejan la version actual",
            modulo._version() == version and f'"{version}"' in texto,
            f"(version={version}, _version={modulo._version()})",
        )


def run(check) -> None:
    test_specs_darwin(check)
    test_iconos(check)
    test_build_script_y_leemes(check)
    test_workflow(check)
    test_data_dir_darwin(check)
    test_config_json_por_app(check)
    test_version_y_argumentos(check)
    test_versiones_fallback(check)
    test_windll_guardado(check)
    test_helpers_macos(check)


if __name__ == "__main__":
    from run_tests import check, resumen  # noqa: E402

    run(check)
    sys.exit(resumen())
