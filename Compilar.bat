@echo off
rem ======================================================================
rem  Compilar.bat - genera la aplicacion portable Sistema_IAJU para Windows
rem  Resultado: dist\Sistema_IAJU\Sistema_IAJU.exe  y  entrega\Sistema_IAJU.zip
rem  Requiere (solo en la computadora que compila): Python 3.13 o 3.14 de
rem  python.org con "tcl/tk and IDLE" e internet para descargar paquetes.
rem ======================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title Compilar Sistema IAJU
set "VENV=%~dp0.venv_compilacion"
set "VPY=%VENV%\Scripts\python.exe"
set "PYINSTALLER_VERSION=6.22.3"

echo.
echo [1/8] Buscando Python...
set "PY="
py -3.14 -c "import sys" >nul 2>&1 && set "PY=py -3.14"
if not defined PY py -3.13 -c "import sys" >nul 2>&1 && set "PY=py -3.13"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,13),(3,14)) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo [ERROR] No se encontro Python 3.13 o 3.14. Instalelo desde python.org.
  goto :fallo
)
%PY% --version

echo [2/8] Verificando Tkinter...
%PY% -c "import tkinter, tkinter.ttk, tkinter.messagebox; tkinter.Tcl()" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Este Python no tiene Tkinter. Reinstale Python marcando "tcl/tk and IDLE".
  goto :fallo
)

echo [3/8] Preparando entorno de compilacion (.venv_compilacion)...
if not exist "%VPY%" (
  %PY% -m venv "%VENV%"
  if errorlevel 1 goto :fallo
)
"%VPY%" -m pip install --upgrade pip >nul 2>&1
set "ORIGEN="
if exist "paquetes\" set "ORIGEN=--find-links paquetes"
"%VPY%" -m pip install %ORIGEN% -r requirements-dev.txt pyinstaller==%PYINSTALLER_VERSION%
if errorlevel 1 (
  echo [ERROR] No se pudieron instalar los paquetes. Revise la conexion a internet.
  goto :fallo
)

echo [4/8] Ejecutando pruebas automatizadas...
"%VPY%" -m pytest -q
if errorlevel 1 (
  echo [ERROR] Fallaron pruebas automatizadas. No se compila.
  goto :fallo
)

echo [5/8] Compilando con PyInstaller (varios minutos)...
if exist "build" rmdir /s /q "build"
if exist "dist\Sistema_IAJU" rmdir /s /q "dist\Sistema_IAJU"
"%VPY%" -m PyInstaller --noconfirm --clean Sistema_IAJU.spec
if errorlevel 1 goto :fallo
if not exist "dist\Sistema_IAJU\Sistema_IAJU.exe" (
  echo [ERROR] No se genero Sistema_IAJU.exe
  goto :fallo
)

echo [6/8] Copiando documentos de entrega...
copy /y "LEEME_USB.txt" "dist\Sistema_IAJU\LEEME.txt" >nul
copy /y "MANUAL_USUARIO.md" "dist\Sistema_IAJU\MANUAL_USUARIO.md" >nul
if not exist "dist\Sistema_IAJU\LEEME.txt" goto :fallo

echo [7/8] Autoprueba del ejecutable (sin ventana, hasta 2 minutos)...
set "IAJU_DATOS_DIR=%TEMP%\IAJU_autoprueba"
if exist "%IAJU_DATOS_DIR%" rmdir /s /q "%IAJU_DATOS_DIR%"
start "" /wait "dist\Sistema_IAJU\Sistema_IAJU.exe" --autoprueba
set "RESULTADO=%errorlevel%"
type "%IAJU_DATOS_DIR%\registros\arranque.log" 2>nul | findstr /c:"AUTOPRUEBA"
if not "%RESULTADO%"=="0" (
  echo [ERROR] La autoprueba fallo. Registros en: %IAJU_DATOS_DIR%\registros
  goto :fallo
)
set "IAJU_DATOS_DIR="

echo [8/8] Creando ZIP para USB...
if not exist "entrega" mkdir "entrega"
if exist "entrega\Sistema_IAJU.zip" del /q "entrega\Sistema_IAJU.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path 'dist\Sistema_IAJU' -DestinationPath 'entrega\Sistema_IAJU.zip' -Force"
if errorlevel 1 goto :fallo

echo.
echo ======================================================================
echo  LISTO
echo  Programa:  %~dp0dist\Sistema_IAJU\Sistema_IAJU.exe
echo  Para USB:  %~dp0entrega\Sistema_IAJU.zip
echo ======================================================================
if not defined IAJU_SIN_PAUSA pause
exit /b 0

:fallo
echo.
echo [ERROR] La compilacion no termino. Revise los mensajes anteriores.
if not defined IAJU_SIN_PAUSA pause
exit /b 1
