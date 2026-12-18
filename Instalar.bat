@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title IAJU - Instalacion
echo ============================================================
echo  IAJU - Analisis y prediccion de tiempos de espera
echo  Instalacion: solo es necesaria una vez
echo ============================================================
echo.

rem --- 1. Buscar Python 3.11 a 3.15 de 64 bits
set "PY="
for %%V in (3.13 3.12 3.14 3.11 3.15) do (
  if not defined PY (
    py -%%V -c "import sys; sys.exit(0 if sys.maxsize > 2**32 else 1)" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,15) and sys.maxsize > 2**32 else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [ERROR] No se encontro Python 3.11 a 3.15 de 64 bits.
  echo Instale Python 3.13 desde python.org y marque la casilla "Add python.exe to PATH".
  echo Consulte MANUAL_INSTALACION.md.
  goto :error
)
echo Python encontrado:
%PY% --version

rem --- 2. Entorno virtual propio del sistema
if exist "venv\Scripts\python.exe" goto :dependencias
echo.
echo Creando el entorno virtual...
%PY% -m venv venv
if errorlevel 1 (
  echo [ERROR] No se pudo crear el entorno virtual en esta carpeta.
  echo Verifique que tenga permiso de escritura; instale en Documentos.
  goto :error
)

:dependencias
set "VPY=venv\Scripts\python.exe"
echo.
if exist "paquetes\*.whl" goto :sin_internet
echo Instalando dependencias desde internet. Puede tardar varios minutos...
"%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo [ERROR] No se pudieron descargar las dependencias.
  echo Si este equipo no tiene internet, siga la instalacion sin internet del manual.
  goto :error
)
goto :verificar

:sin_internet
echo Instalando dependencias desde la carpeta "paquetes", sin internet...
"%VPY%" -m pip install --disable-pip-version-check --no-index --find-links paquetes -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Faltan paquetes en la carpeta "paquetes" para esta version de Python.
  goto :error
)

:verificar
echo.
echo Verificando la instalacion...
"%VPY%" -m src.verificar_instalacion
if errorlevel 1 goto :error
echo.
echo ============================================================
echo  Instalacion terminada. Para abrir el sistema use Iniciar.bat
echo ============================================================
pause
exit /b 0

:error
echo.
echo La instalacion NO se completo. Revise el mensaje anterior.
pause
exit /b 1
