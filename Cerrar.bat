@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title IAJU - Cerrar
set "PUERTO=8501"
set "ENCONTRADO="
rem Solo se cierra el proceso de Python que escucha en 127.0.0.1:8501
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:"127\.0\.0\.1:%PUERTO%  *0\.0\.0\.0:0 "') do (
  tasklist /FI "PID eq %%P" | find /i "python" >nul && (
    taskkill /PID %%P /F >nul 2>&1
    set "ENCONTRADO=1"
  )
)
if exist "estado\modo_actual.txt" del /q "estado\modo_actual.txt" >nul 2>&1
if defined ENCONTRADO (
  echo El sistema se cerro correctamente.
) else (
  echo El sistema no estaba abierto.
)
timeout /t 4 >nul
exit /b 0
