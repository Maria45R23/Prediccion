# Manual de instalación (Windows)

Sistema de análisis y predicción de tiempos de espera · IAJU
Prototipo de estadías profesionales. Funciona solo en el equipo donde se instala y no envía información a internet.

## 1. Requisitos

- Windows 10 u 11 de 64 bits.
- Python 3.13 de 64 bits. También funcionan las versiones 3.11 a 3.15, pero el sistema se probó con 3.13.
- Unos 700 MB libres en disco.
- Internet solo durante la instalación, salvo que use la instalación sin internet (sección 4).

## 2. Instalar Python (una sola vez)

1. Descargue Python 3.13 para Windows de 64 bits desde https://www.python.org/downloads/windows/
2. Ejecute el instalador y **marque la casilla «Add python.exe to PATH»**.
3. Pulse «Install Now».

No es necesario desactivar el antivirus ni ninguna protección de Windows.

## 3. Instalar el sistema (con internet)

1. Descomprima `iaju_predictivo_entrega.zip` en una carpeta de su usuario, por ejemplo `Documentos\iaju_predictivo`.
   **No lo instale en «Archivos de programa»**: el sistema necesita guardar ahí los modelos.
2. Abra la carpeta y haga doble clic en **`Instalar.bat`**.
3. Espere a que termine. La descarga puede tardar varios minutos. Al final debe aparecer:
   ```
   [OK] Python ... y librerías correctas.
   [OK] Datos y modelo de demostración disponibles.
   [OK] La carpeta models permite guardar modelos.
   Instalación terminada.
   ```

Si Windows muestra «Windows protegió su PC», pulse **Más información → Ejecutar de todas formas**. Esto ocurre porque los archivos .bat no tienen firma digital. Si su institución lo prohíbe, pida apoyo a soporte técnico.

## 4. Instalación sin internet

En un equipo **con** internet y con Python 3.13:

1. Descomprima el sistema y ejecute **`Preparar_paquetes_sin_internet.bat`**. Se crea la carpeta `paquetes`, de unos 140 MB.
2. Copie a una memoria USB la carpeta completa del sistema (incluida `paquetes`) y el instalador de Python 3.13.

En el equipo **sin** internet:

3. Instale Python 3.13 (sección 2).
4. Copie la carpeta a `Documentos` y ejecute **`Instalar.bat`**. Al encontrar la carpeta `paquetes`, instala todo sin conectarse a internet.

Los paquetes de la carpeta `paquetes` son para Python 3.13 de 64 bits. Si el equipo tiene otra versión de Python, prepárelos con esa misma versión: cambie `3.13` en el archivo `.bat`.

## 5. Uso diario

| Archivo | Para qué sirve |
|---|---|
| `Iniciar.bat` | Abre el sistema en **modo institucional** (datos reales) en el navegador. |
| `Iniciar_Demostracion.bat` | Abre el sistema en **modo demostración** (datos ficticios, para capacitación). |
| `Cerrar.bat` | Cierra el sistema. |

- El sistema se abre en `http://127.0.0.1:8501`. Solo es accesible desde ese equipo.
- Si ya está abierto, `Iniciar.bat` solo vuelve a mostrar el navegador; no abre una segunda copia.
- Para cambiar de modo, use primero `Cerrar.bat`.
- Al iniciar, aparece minimizada una ventana llamada «IAJU - servidor». No la cierre mientras use el sistema.

## 6. Verificar la instalación en Windows (lista de comprobación)

Los archivos .bat no pudieron probarse en Windows durante el desarrollo (se trabajó en Linux). Compruebe lo siguiente:

1. `Instalar.bat` termina con los tres mensajes `[OK]`.
2. `Iniciar.bat` abre el navegador en `http://127.0.0.1:8501` sin pedir correo ni otros datos.
3. La pantalla muestra «MODO INSTITUCIONAL» y «Ninguno cargado».
4. Ejecute `Iniciar.bat` otra vez: no debe abrirse una segunda ventana del servidor.
5. `Cerrar.bat` muestra «El sistema se cerró correctamente», y la página deja de responder.
6. `Iniciar_Demostracion.bat` muestra «MODO DEMOSTRACIÓN» y los datos ficticios.
7. Opcional (para personal técnico): con el entorno activado (`venv\Scripts\activate.bat`) ejecute
   `python -m pip install -r requirements-dev.txt` y luego `python -m pytest -q`. Resultado esperado: **261 pruebas aprobadas**.

## 7. Problemas frecuentes

| Problema | Solución |
|---|---|
| «No se encontró Python 3.11 a 3.15 de 64 bits» | Instale Python 3.13 marcando «Add python.exe to PATH» y vuelva a ejecutar `Instalar.bat`. |
| «No se pudieron descargar las dependencias» | Verifique la conexión a internet o use la instalación sin internet. |
| «No hay permiso de escritura» | Mueva la carpeta a `Documentos` y repita la instalación. |
| «El sistema no está instalado» | Ejecute primero `Instalar.bat`. |
| «El sistema no respondió en 60 segundos» | Abra la ventana minimizada «IAJU - servidor» y lea el error. Puede que otro programa use el puerto 8501. |
| «Ya hay una ventana del sistema abierta en modo …» | Use `Cerrar.bat` y vuelva a iniciar en el modo deseado. |
| El navegador muestra «No se puede acceder» | Ejecute `Iniciar.bat` de nuevo. |
| Error al cargar el modelo tras actualizar librerías | Reinstale con `Instalar.bat`. En modo institucional, vuelva a entrenar y guardar el modelo con el histórico real; en modo demostración, use «Regenerar modelo de demostración». |

## 8. Desinstalar

Cierre el sistema con `Cerrar.bat` y borre la carpeta. El sistema no deja archivos en otras ubicaciones; solo Streamlit puede crear una carpeta `.streamlit` en su perfil de usuario.

## 9. Versión portable sin Python (Sistema_IAJU.exe)

Para entregar el sistema a computadoras sin Python, el desarrollador ejecuta
`Compilar.bat` (detalles en `EMPAQUETADO.md`) y entrega `entrega\Sistema_IAJU.zip`
por USB siguiendo `LEEME_USB.txt`. Las secciones 2 a 6 de este manual solo aplican
a la instalación con Python.
