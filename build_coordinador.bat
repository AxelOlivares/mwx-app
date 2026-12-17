@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MWX COORDINADOR - Compilacion

echo ============================================================
echo  MWX COORDINADOR - Compilacion del ejecutable (Windows 10/11 64-bit)
echo ============================================================
echo.

if not exist ".venv-mwx\Scripts\python.exe" (
    echo [1/6] Creando entorno virtual .venv-mwx ...
    python -m venv .venv-mwx
    if errorlevel 1 (
        echo ERROR: no se pudo crear .venv-mwx. Instala Python 3.11 de 64 bits.
        goto :error
    )
) else (
    echo [1/6] Reutilizando el entorno virtual .venv-mwx ...
)

set "VPY=%CD%\.venv-mwx\Scripts\python.exe"

echo [2/6] Actualizando pip ...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto :error

echo [3/6] Instalando dependencias y PyInstaller ...
"%VPY%" -m pip install -r requirements-mwx.txt "pyinstaller==6.11.1" "pillow==10.4.0"
if errorlevel 1 goto :error

echo [4/6] Generando icono y logo ...
"%VPY%" assets\generar_icono.py
if errorlevel 1 goto :error

echo [5/6] Empaquetando con PyInstaller ...
"%VPY%" -m PyInstaller --noconfirm --clean mwx_coordinador.spec
if errorlevel 1 goto :error

echo [6/6] Copiando config.json junto al ejecutable ...
if exist "config.json" (
    copy /y "config.json" "dist\MWX COORDINADOR\config.json" >nul
    echo config.json copiado.
) else (
    > "dist\MWX COORDINADOR\config.json" echo {"api_url": "https://mwx-api-production.up.railway.app"}
    echo config.json creado con la URL por defecto.
)

echo.
echo ============================================================
echo  LISTO: dist\MWX COORDINADOR\MWX COORDINADOR.exe
echo ============================================================
echo  Entrega la carpeta COMPLETA dist\MWX COORDINADOR\ y un config.json
echo  con {"api_url": "https://tu-servidor"} al lado del .exe.
echo  El equipo necesita internet; no requiere Chrome ni la BD.
echo.
pause
exit /b 0

:error
echo.
echo La compilacion fallo. Revisa el mensaje anterior.
echo.
pause
exit /b 1
