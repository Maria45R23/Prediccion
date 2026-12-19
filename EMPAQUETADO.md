# Empaquetado portable para Windows (Sistema_IAJU.exe)

## Compilar (solo en la computadora del desarrollador)
1. Tener Python 3.13 o 3.14 de python.org, instalado con **tcl/tk and IDLE**.
2. Doble clic en **`Compilar.bat`**. Hace todo sin intervención:
   1. busca Python y comprueba Tkinter;
   2. crea `.venv_compilacion` e instala `requirements-dev.txt` + PyInstaller 6.22.3;
   3. ejecuta las pruebas automatizadas (si alguna falla, no compila);
   4. compila `Sistema_IAJU.spec` (modo carpeta/onedir, sin consola);
   5. copia `LEEME.txt` y `MANUAL_USUARIO.md` junto al ejecutable;
   6. ejecuta `Sistema_IAJU.exe --autoprueba` (Tkinter, recursos, carpeta de datos y
      arranque real del servidor en modo demostración);
   7. crea `entrega\Sistema_IAJU.zip`, listo para copiar a la USB.

Resultado: `dist\Sistema_IAJU\Sistema_IAJU.exe` y `entrega\Sistema_IAJU.zip`.
Las instrucciones para el personal están en `LEEME_USB.txt` (va dentro del ZIP como `LEEME.txt`).

## Cómo funciona
- `Sistema_IAJU.py` es el único archivo nuevo de código. Abre la ventana de control
  (Tkinter) y arranca el servidor Streamlit como **otro proceso del mismo .exe**
  (`--servidor`), sin consola, en `127.0.0.1` (puertos 8501–8510, el primero libre).
- Instancia única: mutex de Windows `Local\Sistema_IAJU_Lanzador`.
- Si la ventana se cierra de forma inesperada, el servidor detecta que su proceso
  padre terminó y se cierra solo (no quedan servidores ocupando el puerto).
- Datos persistentes en `%LOCALAPPDATA%\IAJU_Predictivo` mediante la variable
  `IAJU_DATOS_DIR` (único cambio en `config.py`; sin la variable, las rutas
  son las originales y el proyecto funciona igual que antes):
  - `configuracion\areas_institucional.json`, `configuracion\areas_demostracion.json`
  - `models\institucional\` (modelo institucional y respaldos)
  - `registros\arranque.log` y `registros\servidor.log` (con rotación de tamaño)
- El modelo y los datos sintéticos van dentro de `_internal` (solo lectura en uso
  normal). Nada institucional se empaqueta.

## Sobre `ModuleNotFoundError: No module named 'menu'`
Ese error indica que el script principal importaba un módulo propio (`menu`) que
PyInstaller no incluyó. Aquí no existe ningún módulo `menu`: toda la ventana está
dentro de `Sistema_IAJU.py`, Tkinter se declara explícitamente en `hiddenimports`
y la autoprueba importa `tkinter`, `tkinter.ttk` y `tkinter.messagebox` desde el
ejecutable compilado antes de generar el ZIP.

## Diagnóstico
- La compilación se detiene con `[ERROR]` en el paso que falló.
- Si la autoprueba falla, el registro queda en `%TEMP%\IAJU_autoprueba\registros`.
- En las computadoras del IAJU: `%LOCALAPPDATA%\IAJU_Predictivo\registros`.
