@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title IAJU - Iniciar
set "PUERTO=8501"
set "URL=http://127.0.0.1:%PUERTO%"
set "MODO=institucional"
if /i "%~1"=="demo" set "MODO=demostracion"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] El sistema no esta instalado. Ejecute primero Instalar.bat.
  pause
  exit /b 1
)

rem --- Evitar instancias duplicadas: busca un servidor escuchando en 127.0.0.1:8501
netstat -ano | findstr /r /c:"127\.0\.0\.1:%PUERTO%  *0\.0\.0\.0:0 " >nul
if errorlevel 1 goto :arrancar
set "MODO_ACTUAL=desconocido"
if exist "estado\modo_actual.txt" set /p MODO_ACTUAL=<"estado\modo_actual.txt"
if /i not "%MODO_ACTUAL%"=="%MODO%" (
  echo Ya hay una ventana del sistema abierta en modo %MODO_ACTUAL%.
  echo Para cambiar de modo, cierrela primero con Cerrar.bat.
  pause
  exit /b 1
)
echo El sistema ya esta abierto; se mostrara de nuevo en el navegador.
start "" "%URL%"
exit /b 0

:arrancar
if not exist "estado" mkdir "estado"
>"estado\modo_actual.txt" echo %MODO%
set "IAJU_MODO=%MODO%"
echo Iniciando el sistema en modo %MODO%...
start "IAJU - servidor, no cierre esta ventana" /min "venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port %PUERTO% --server.headless true

where curl >nul 2>&1
if errorlevel 1 (
  timeout /t 10 /nobreak >nul
  goto :abrir
)
set /a INTENTOS=0
:esperar
timeout /t 1 /nobreak >nul
curl -s -f -o nul "%URL%/_stcore/health" >nul 2>&1
if not errorlevel 1 goto :abrir
set /a INTENTOS+=1
if %INTENTOS% lss 60 goto :esperar
echo [ERROR] El sistema no respondio en 60 segundos.
echo Revise la ventana minimizada "IAJU - servidor" para ver el mensaje de error.
pause
exit /b 1

:abrir
start "" "%URL%"
echo Sistema abierto en %URL%
echo Para cerrarlo use Cerrar.bat.
timeout /t 5 >nul
exit /b 0
