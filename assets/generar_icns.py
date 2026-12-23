# -*- coding: utf-8 -*-
"""Genera los iconos ``.icns`` de macOS de las 3 apps Tkinter.

Uso:
    python assets/generar_icns.py            # crea solo los .icns que falten
    python assets/generar_icns.py --forzar   # regenera los 3

Produce en esta carpeta:
    mwx_app.icns
    mwx_branding.icns
    mwx_coordinador.icns

Se derivan de ``assets/mwx_logo.png`` (1024 x 1024 RGBA). Si el logo no existe,
se intenta generar con ``assets/generar_icono.py``. Requiere Pillow (solo para
compilar; los ``.icns`` generados quedan en el repo).
"""
from __future__ import annotations

import sys
from pathlib import Path

DIRECTORIO = Path(__file__).resolve().parent
NOMBRES = ("mwx_app.icns", "mwx_branding.icns", "mwx_coordinador.icns")


def generar(destino=None, logo=None, forzar: bool = False) -> list:
    """Genera los ``.icns`` que falten (o todos con ``forzar=True``).

    Devuelve la lista de rutas generadas en esta llamada. Nunca lanza si
    Pillow no esta instalado (el llamador puede revisar la lista vacia).
    """
    from PIL import Image

    carpeta = Path(destino) if destino else DIRECTORIO
    carpeta.mkdir(parents=True, exist_ok=True)
    origen = Path(logo) if logo else DIRECTORIO / "mwx_logo.png"
    if not origen.is_file():
        generador = DIRECTORIO / "generar_icono.py"
        if generador.is_file():
            import importlib.util

            spec = importlib.util.spec_from_file_location("generar_icono", generador)
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)
            modulo.main()

    imagen = Image.open(origen).convert("RGBA")
    if imagen.size != (1024, 1024):
        imagen = imagen.resize((1024, 1024), Image.LANCZOS)

    generados = []
    for nombre in NOMBRES:
        ruta = carpeta / nombre
        if ruta.is_file() and not forzar:
            continue
        imagen.save(ruta, format="ICNS")
        generados.append(ruta)
    return generados


def main(argv=None) -> int:
    argumentos = list(sys.argv[1:] if argv is None else argv)
    forzar = "--forzar" in argumentos or "-f" in argumentos
    try:
        generados = generar(forzar=forzar)
    except ImportError:
        print(
            "Falta Pillow. Instala con: pip install pillow==10.4.0",
            file=sys.stderr,
        )
        return 1
    if not generados:
        print("Los .icns ya existen (usa --forzar para regenerarlos).")
        return 0
    for ruta in generados:
        print(f"Generado: {ruta.relative_to(DIRECTORIO.parent) if DIRECTORIO in ruta.parents else ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
