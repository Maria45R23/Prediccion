@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
rem Ejecutelo en un equipo CON internet y Python 3.13 de 64 bits.
rem Descarga los paquetes para Windows 64 bits y Python 3.13 en la carpeta "paquetes".
rem Despues copie toda la carpeta del sistema al equipo sin internet y ejecute Instalar.bat.
py -3.13 -m pip download -r requirements.txt -d paquetes --only-binary=:all: --platform win_amd64 --python-version 3.13
if errorlevel 1 (
  echo [ERROR] No se pudieron descargar los paquetes.
  pause
  exit /b 1
)
echo Paquetes descargados en la carpeta "paquetes".
pause
