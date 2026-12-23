#!/usr/bin/env bash
# Compila las apps Tkinter de MWX para macOS (Apple Silicon o Intel) como .app + ZIP.
#
# Uso (en un Mac):
#   bash build_mwx_mac.sh                 # las 3 apps: MWX APP, MWX BRANDING y MWX COORDINADOR
#   bash build_mwx_mac.sh all
#   bash build_mwx_mac.sh mwx_app         # solo MWX APP
#   bash build_mwx_mac.sh mwx_branding    # solo MWX BRANDING
#   bash build_mwx_mac.sh mwx_coordinador # solo MWX COORDINADOR
#
# La version se lee de <app>/__init__.py (no se hardcodea). Cada ZIP incluye
# <App>.app + config.json + su LEEME_MAC*.txt. NO incluye cuentas, cookies,
# BD, .env ni secretos: solo el codigo, los iconos y config.json.
set -euo pipefail

cd "$(dirname "$0")"

ENTORNO=".venv-mwx-mac"
URL_API_DEFECTO="https://mwx-api-production.up.railway.app"

if [ "$(uname -s)" != "Darwin" ]; then
    echo "ERROR: este script empaqueta las apps MWX para macOS (requiere macOS y ditto)."
    exit 1
fi

APP_ARGS="${1:-all}"
case "$APP_ARGS" in
    all|todas|ALL) APPS="mwx_app mwx_branding mwx_coordinador" ;;
    mwx_app|app|APP) APPS="mwx_app" ;;
    mwx_branding|branding|BRANDING) APPS="mwx_branding" ;;
    mwx_coordinador|coordinador|COORDINADOR) APPS="mwx_coordinador" ;;
    *)
        echo "ERROR: app desconocida '$APP_ARGS'. Usa: all | mwx_app | mwx_branding | mwx_coordinador"
        exit 1
        ;;
esac

PY=""
if command -v python3.11 >/dev/null 2>&1; then
    PY="python3.11"
elif command -v python3 >/dev/null 2>&1; then
    PY="python3"
else
    echo "ERROR: no se encontro python3.11 ni python3. Instala Python 3.11 desde https://www.python.org/downloads/"
    exit 1
fi

leer_version() {
    "$PY" - "$1" <<'PY'
import re
import sys
from pathlib import Path

texto = Path(sys.argv[1], "__init__.py").read_text(encoding="utf-8")
encontrado = re.search(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", texto, re.M)
print(encontrado.group(1) if encontrado else "0.0.0")
PY
}

info_app() {
    case "$1" in
        mwx_app)
            NOMBRE="MWX APP"
            SPEC="mwx_app.spec"
            APP_FILE="MWX APP.app"
            PREFIJO="MWX-APP"
            LEEME="LEEME_MAC.txt"
            ;;
        mwx_branding)
            NOMBRE="MWX BRANDING"
            SPEC="mwx_branding.spec"
            APP_FILE="MWX BRANDING.app"
            PREFIJO="MWX-BRANDING"
            LEEME="LEEME_MAC_BRANDING.txt"
            ;;
        mwx_coordinador)
            NOMBRE="MWX COORDINADOR"
            SPEC="mwx_coordinador.spec"
            APP_FILE="MWX COORDINADOR.app"
            PREFIJO="MWX-COORDINADOR"
            LEEME="LEEME_MAC_COORDINADOR.txt"
            ;;
    esac
}

if [ ! -x "$ENTORNO/bin/python" ]; then
    echo "[1/4] Creando entorno virtual limpio $ENTORNO ..."
    "$PY" -m venv "$ENTORNO"
else
    echo "[1/4] Reutilizando el entorno virtual $ENTORNO ..."
fi
VPY="$ENTORNO/bin/python"

echo "[2/4] Actualizando pip e instalando dependencias (requirements-mwx + PyInstaller + Pillow) ..."
"$VPY" -m pip install --upgrade pip
"$VPY" -m pip install -r requirements-mwx.txt "pyinstaller==6.11.1" "pillow==10.4.0"

echo "[3/4] Generando iconos ..."
if [ ! -f assets/mwx_logo.png ] || [ ! -f assets/mwx_app.ico ]; then
    "$VPY" assets/generar_icono.py
fi
if [ ! -f assets/mwx_app.icns ] || [ ! -f assets/mwx_branding.icns ] || [ ! -f assets/mwx_coordinador.icns ]; then
    "$VPY" assets/generar_icns.py
fi

ARQ="$(uname -m)"
TMP_BASE="${TMPDIR:-/tmp}"

echo "[4/4] Empaquetando: $APPS ..."
for APP in $APPS; do
    info_app "$APP"
    VERSION="$(leer_version "$APP")"
    echo "============================================================"
    echo " $NOMBRE $VERSION para macOS ($ARQ, Python: $PY)"
    echo "============================================================"

    "$VPY" -m PyInstaller --noconfirm --clean "$SPEC"

    if [ ! -d "dist/$APP_FILE" ]; then
        echo "ERROR: PyInstaller no genero dist/$APP_FILE"
        exit 1
    fi

    CARPETA="dist/${PREFIJO}-mac-${ARQ}-${VERSION}"
    SALIDA="dist/${PREFIJO}-mac-${ARQ}-${VERSION}.zip"
    SELFTEST_OUT="dist/selftest-${APP}-mac-${ARQ}-${VERSION}.json"
    SELFTEST_DIR="$(mktemp -d "${TMP_BASE}/mwx_selftest_${APP}.XXXXXX")"
    rm -f "$SALIDA"
    echo "[selftest] Verificando dist/$APP_FILE ..."
    if ! "dist/$APP_FILE/Contents/MacOS/$NOMBRE" --selftest --selftest-out "$SELFTEST_OUT" --data-dir "$SELFTEST_DIR/data"; then
        rm -rf "$SELFTEST_DIR"
        rm -f "$SALIDA"
        echo "ERROR: el selftest devolvio error; NO se genera $SALIDA (revisa $SELFTEST_OUT)"
        exit 1
    fi
    "$VPY" - "$SELFTEST_OUT" <<'PY'
import json
import sys

datos = json.load(open(sys.argv[1], encoding="utf-8"))
if not datos.get("ok"):
    raise SystemExit("selftest fallo: " + str(datos.get("error") or datos))
print("Selftest OK:", datos.get("version"))
PY
    rm -rf "$SELFTEST_DIR"

    rm -rf "$CARPETA"
    mkdir -p "$CARPETA"
    cp -R "dist/$APP_FILE" "$CARPETA/"
    if [ -f config.json ]; then
        cp config.json "$CARPETA/"
    else
        printf '{"api_url": "%s"}\n' "$URL_API_DEFECTO" > "$CARPETA/config.json"
    fi
    if [ -f "$LEEME" ]; then
        cp "$LEEME" "$CARPETA/"
    else
        echo "AVISO: no se encontro $LEEME"
    fi
    ditto -c -k --sequesterRsrc --keepParent "$CARPETA" "$SALIDA"

    echo ""
    echo "LISTO: $SALIDA"
    echo "Contenido: $APP_FILE + config.json + $LEEME"
done

echo ""
echo "La app NO esta firmada: el primer arranque requiere clic derecho > Abrir."
