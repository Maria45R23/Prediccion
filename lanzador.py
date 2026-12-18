"""
Lanzador del sistema como programa de Windows (IAJU.exe).

- IAJU.exe            -> modo institucional
- IAJU.exe --demo     -> modo demostración (datos ficticios)

Arranca Streamlit en 127.0.0.1:8501 sin telemetría ni pregunta de correo,
abre el navegador cuando el sistema responde y evita abrir una segunda copia.
Para cerrar el sistema basta con cerrar la ventana negra (consola).
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

# Librerías que usa app.py: se importan aquí para que PyInstaller las incluya.
import joblib  # noqa: F401
import matplotlib  # noqa: F401
import matplotlib.backends.backend_agg  # noqa: F401
import matplotlib.backends.backend_pdf  # noqa: F401
import numpy  # noqa: F401
import openpyxl  # noqa: F401
import pandas  # noqa: F401
import sklearn.ensemble  # noqa: F401
import sklearn.metrics  # noqa: F401
import sklearn.pipeline  # noqa: F401
import sklearn.preprocessing  # noqa: F401



def _para_empaquetado() -> None:  # nunca se ejecuta: sólo indica a PyInstaller
    import config  # noqa: F401
    from src import (analytics, areas, exportar, graficas, loader, model,  # noqa: F401
                     plantilla, servicios, synthetic, validation)


HOST, PUERTO = "127.0.0.1", 8501
URL = f"http://{HOST}:{PUERTO}"


def carpeta_programa() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def sistema_responde(tiempo: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/_stcore/health", timeout=tiempo) as r:
            return r.status == 200
    except Exception:
        return False


def puerto_ocupado() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((HOST, PUERTO)) == 0


def avisar(mensaje: str) -> None:
    print("\n" + mensaje)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, mensaje, "IAJU - Tiempos de espera", 0x30)
            return
        except Exception:
            pass
    input("Presione Enter para salir...")


def abrir_navegador_cuando_responda() -> None:
    for _ in range(120):
        if sistema_responde():
            if not os.environ.get("IAJU_SIN_NAVEGADOR"):
                webbrowser.open(URL)
            print(f"\nSistema abierto en {URL}")
            print("Para cerrar el sistema, cierre esta ventana.\n")
            return
        time.sleep(0.5)
    print("\n[ERROR] El sistema no respondió en 60 segundos.")


def main() -> None:
    demo = any(a.lower() in ("--demo", "demo", "--demostracion") for a in sys.argv[1:])
    os.environ["IAJU_MODO"] = "demostracion" if demo else "institucional"

    if sistema_responde():
        print("El sistema ya está abierto; se muestra de nuevo en el navegador.")
        if not os.environ.get("IAJU_SIN_NAVEGADOR"):
            webbrowser.open(URL)
        time.sleep(2)
        return
    if puerto_ocupado():
        avisar(f"El puerto {PUERTO} está ocupado por otro programa. Ciérrelo e intente de nuevo.")
        sys.exit(1)

    base = carpeta_programa()
    os.chdir(base)
    print("IAJU - Análisis y predicción de tiempos de espera")
    print("Modo:", "DEMOSTRACIÓN (datos ficticios)" if demo else "INSTITUCIONAL")
    print("Iniciando... no cierre esta ventana mientras use el sistema.")

    from streamlit.web import bootstrap
    opciones = {
        "global_developmentMode": False,
        "server_address": HOST,
        "server_port": PUERTO,
        "server_headless": True,
        "server_showEmailPrompt": False,
        "server_fileWatcherType": "none",
        "server_maxUploadSize": 20,
        "browser_gatherUsageStats": False,
        "browser_serverAddress": HOST,
        "client_toolbarMode": "minimal",
        "theme_base": "light",
        "theme_primaryColor": "#1F4E79",
    }
    bootstrap.load_config_options(opciones)
    threading.Thread(target=abrir_navegador_cuando_responda, daemon=True).start()
    bootstrap.run(str(base / "app.py"), False, [], opciones)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:  # se muestra el tipo de error, nunca datos
        avisar(f"No se pudo iniciar el sistema ({type(e).__name__}: {e}).")
        sys.exit(1)
