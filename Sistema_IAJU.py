"""
Sistema_IAJU.exe - lanzador gráfico (Tkinter) del sistema IAJU.

El mismo ejecutable cumple tres funciones según sus argumentos:

  Sistema_IAJU.exe                       ventana de control (uso normal)
  Sistema_IAJU.exe --servidor MODO ...   servidor Streamlit (lo inicia la ventana,
                                         nunca lo abre la persona usuaria)
  Sistema_IAJU.exe --autoprueba          comprobación sin ventana que usa
                                         Compilar.bat al terminar la compilación

Este archivo no cambia ninguna función del sistema: solo arranca app.py.
No usa internet: el servidor escucha únicamente en 127.0.0.1.
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

NOMBRE = "Sistema IAJU"
TITULO = "Sistema IAJU - Análisis y predicción de tiempos de espera"
HOST = "127.0.0.1"
PUERTOS = range(8501, 8511)
SEGUNDOS_MAXIMOS_ARRANQUE = 120
MODOS = {"institucional": "Institucional", "demostracion": "Demostración"}
CREATE_NO_WINDOW = 0x08000000
MAX_LOG_SERVIDOR = 2 * 1024 * 1024


# ------------------------------------------------------------------ rutas
def carpeta_programa() -> Path:
    """Carpeta con app.py, src/, data/ y models/ (en el .exe: _internal)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def carpeta_datos() -> Path:
    """Datos persistentes: áreas adicionales, modelos institucionales y registros.

    Se guardan fuera de la carpeta del programa para que sobrevivan al
    reemplazo del programa y no requieran permisos de administrador.
    """
    if os.environ.get("IAJU_DATOS_DIR"):
        return Path(os.environ["IAJU_DATOS_DIR"])
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "IAJU_Predictivo"


def carpeta_registros() -> Path:
    ruta = carpeta_datos() / "registros"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def configurar_registro() -> logging.Logger:
    log = logging.getLogger("sistema_iaju")
    if not log.handlers:
        log.setLevel(logging.INFO)
        try:
            manejador = logging.handlers.RotatingFileHandler(
                carpeta_registros() / "arranque.log", maxBytes=1_000_000,
                backupCount=3, encoding="utf-8")
            manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            log.addHandler(manejador)
        except OSError:
            log.addHandler(logging.NullHandler())
    return log


# --------------------------------------------------------------- utilidades
def puerto_libre(puertos=PUERTOS) -> int | None:
    for puerto in puertos:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if os.name != "nt":  # en Windows esta opción permitiría puertos ocupados
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, puerto))
                return puerto
            except OSError:
                continue
    return None


def servidor_responde(puerto: int, tiempo: float = 0.5) -> bool:
    try:
        # Sin proxy: la conexión es local y nunca debe salir del equipo.
        abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with abridor.open(f"http://{HOST}:{puerto}/_stcore/health", timeout=tiempo) as r:
            return r.status == 200
    except Exception:
        return False


def comando_servidor(modo: str, puerto: int) -> list[str]:
    extra = ["--servidor", modo, "--puerto", str(puerto), "--padre", str(os.getpid())]
    if getattr(sys, "frozen", False):
        return [sys.executable, *extra]
    return [sys.executable, str(Path(__file__).resolve()), *extra]


def entorno_servidor(modo: str) -> dict[str, str]:
    entorno = dict(os.environ)
    entorno["IAJU_MODO"] = modo
    entorno["IAJU_DATOS_DIR"] = str(carpeta_datos())
    entorno["PYTHONUTF8"] = "1"
    return entorno


class InstanciaUnica:
    """Evita abrir dos ventanas de control a la vez."""

    def __init__(self, nombre: str = "Local\\Sistema_IAJU_Lanzador"):
        self.nombre = nombre
        self._manejador = None
        self._archivo = None

    def adquirir(self) -> bool:
        if os.name == "nt":
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            self._manejador = kernel32.CreateMutexW(None, False, self.nombre)
            return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
        import fcntl
        self._archivo = open(carpeta_datos() / "sistema_iaju.lock", "w")
        try:
            fcntl.flock(self._archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


# ------------------------------------------------------- servidor Streamlit
def vigilar_proceso_padre(pid: int) -> None:
    """Si la ventana de control termina (incluso de forma abrupta), el servidor
    también termina; así no quedan servidores huérfanos ocupando el puerto."""
    def esperar() -> None:
        if os.name == "nt":
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.OpenProcess.restype = ctypes.c_void_p
            h = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if h:
                kernel32.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
            os._exit(0)
        while True:
            try:
                os.kill(pid, 0)
            except OSError:
                os._exit(0)
            time.sleep(2)
    threading.Thread(target=esperar, daemon=True).start()


def ejecutar_servidor(modo: str, puerto: int, padre: int | None) -> None:
    ruta_log = carpeta_registros() / "servidor.log"
    if ruta_log.exists() and ruta_log.stat().st_size > MAX_LOG_SERVIDOR:
        ruta_log.replace(ruta_log.with_suffix(".log.1"))
    salida = open(ruta_log, "a", encoding="utf-8", buffering=1)
    # En un .exe sin consola stdout/stderr no existen: se envían al registro.
    sys.stdout = sys.stderr = salida
    print(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} servidor modo={modo} puerto={puerto}")

    os.environ["IAJU_MODO"] = modo
    os.environ.setdefault("IAJU_DATOS_DIR", str(carpeta_datos()))
    if padre:
        vigilar_proceso_padre(padre)

    base = carpeta_programa()
    os.chdir(base)
    from streamlit.web import bootstrap

    opciones = {
        "global_developmentMode": False,
        "server_address": HOST,
        "server_port": puerto,
        "server_headless": True,
        "server_showEmailPrompt": False,
        "server_fileWatcherType": "none",
        "server_runOnSave": False,
        "server_maxUploadSize": 20,
        "browser_gatherUsageStats": False,
        "browser_serverAddress": HOST,
        "browser_serverPort": puerto,
        "client_toolbarMode": "minimal",
        "theme_base": "light",
        "theme_primaryColor": "#1F4E79",
    }
    bootstrap.load_config_options(opciones)
    bootstrap.run(str(base / "app.py"), False, [], opciones)


# ----------------------------------------------------- control del servidor
class ControlServidor:
    def __init__(self, log: logging.Logger):
        self.log = log
        self.proceso: subprocess.Popen | None = None
        self.modo: str | None = None
        self.puerto: int | None = None

    def activo(self) -> bool:
        return self.proceso is not None and self.proceso.poll() is None

    def iniciar(self, modo: str) -> int:
        self.detener()
        puerto = puerto_libre()
        if puerto is None:
            raise RuntimeError("No hay un puerto libre entre 8501 y 8510.")
        banderas = CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proceso = subprocess.Popen(
            comando_servidor(modo, puerto), env=entorno_servidor(modo),
            cwd=str(carpeta_programa()), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=banderas)
        self.modo, self.puerto = modo, puerto
        self.log.info("Servidor iniciado: modo=%s puerto=%s pid=%s", modo, puerto, self.proceso.pid)
        return puerto

    def detener(self) -> None:
        if self.proceso is not None:
            if self.proceso.poll() is None:
                self.proceso.terminate()
                try:
                    self.proceso.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proceso.kill()
                    self.proceso.wait(timeout=5)
            self.log.info("Servidor detenido (modo=%s)", self.modo)
        self.proceso, self.modo, self.puerto = None, None, None

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.puerto}"


# ---------------------------------------------------------------- ventana
def ejecutar_ventana(log: logging.Logger) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    instancia = InstanciaUnica()
    if not instancia.adquirir():
        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showinfo(NOMBRE, "El Sistema IAJU ya está abierto.\n"
                            "Busque su ventana en la barra de tareas.")
        raiz.destroy()
        log.info("Se intentó abrir una segunda ventana: bloqueado")
        return

    control = ControlServidor(log)
    raiz = tk.Tk()
    raiz.title(TITULO)
    raiz.resizable(False, False)

    estilo = ttk.Style(raiz)
    if "vista" in estilo.theme_names():
        estilo.theme_use("vista")
    estilo.configure("Titulo.TLabel", font=("Segoe UI", 14, "bold"), foreground="#1F4E79")
    estilo.configure("Sub.TLabel", font=("Segoe UI", 9), foreground="#555555")
    estilo.configure("Estado.TLabel", font=("Segoe UI", 10, "bold"))
    estilo.configure("Boton.TButton", font=("Segoe UI", 10), padding=(10, 8))

    marco = ttk.Frame(raiz, padding=20)
    marco.grid(sticky="nsew")
    ttk.Label(marco, text="Sistema IAJU", style="Titulo.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(marco, text="Análisis y predicción de tiempos de espera\n"
              "Instituto Aguascalentense de la Juventud", style="Sub.TLabel").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(0, 14))

    estado = tk.StringVar(value="Servidor detenido")
    ttk.Label(marco, textvariable=estado, style="Estado.TLabel", wraplength=420).grid(
        row=2, column=0, columnspan=2, sticky="w", pady=(0, 12))

    botones: dict[str, ttk.Button] = {}
    arranque = {"inicio": 0.0, "abrir": False}

    def poner_ocupado(ocupado: bool) -> None:
        for clave in ("institucional", "demostracion"):
            botones[clave].state(["disabled"] if ocupado else ["!disabled"])
        botones["detener"].state(["!disabled"] if (control.activo() or ocupado) else ["disabled"])

    def revisar_arranque() -> None:
        if not control.activo():
            estado.set("No se pudo iniciar el servidor.")
            poner_ocupado(False)
            log.error("El servidor terminó durante el arranque (ver servidor.log)")
            messagebox.showerror(NOMBRE, "No se pudo iniciar el sistema.\n\nRevise el registro en:\n"
                                 f"{carpeta_registros()}")
            return
        if servidor_responde(control.puerto):
            estado.set(f"En ejecución - modo {MODOS[control.modo]}\n{control.url}")
            poner_ocupado(False)
            log.info("Servidor listo en %s (%.1f s)", control.url, time.time() - arranque["inicio"])
            webbrowser.open(control.url)
            return
        if time.time() - arranque["inicio"] > SEGUNDOS_MAXIMOS_ARRANQUE:
            control.detener()
            estado.set("El servidor no respondió a tiempo.")
            poner_ocupado(False)
            log.error("El servidor no respondió en %s s", SEGUNDOS_MAXIMOS_ARRANQUE)
            messagebox.showerror(NOMBRE, "El sistema tardó demasiado en iniciar.\n\n"
                                 f"Revise el registro en:\n{carpeta_registros()}")
            return
        raiz.after(500, revisar_arranque)

    def abrir(modo: str) -> None:
        if control.activo() and control.modo == modo and servidor_responde(control.puerto):
            webbrowser.open(control.url)
            return
        try:
            estado.set(f"Iniciando modo {MODOS[modo]}... (puede tardar hasta un minuto)")
            poner_ocupado(True)
            raiz.update_idletasks()
            control.iniciar(modo)
            arranque["inicio"] = time.time()
            raiz.after(800, revisar_arranque)
        except Exception as e:
            log.error("Error al iniciar el servidor: %s\n%s", e, traceback.format_exc())
            estado.set("No se pudo iniciar el servidor.")
            poner_ocupado(False)
            messagebox.showerror(NOMBRE, f"No se pudo iniciar el sistema.\n{e}\n\n"
                                 f"Registro: {carpeta_registros()}")

    def detener() -> None:
        control.detener()
        estado.set("Servidor detenido")
        poner_ocupado(False)

    def cerrar() -> None:
        try:
            control.detener()
        finally:
            log.info("Sistema cerrado")
            raiz.destroy()

    botones["institucional"] = ttk.Button(marco, text="Abrir modo institucional", style="Boton.TButton",
                                          command=lambda: abrir("institucional"))
    botones["demostracion"] = ttk.Button(marco, text="Abrir modo demostración", style="Boton.TButton",
                                         command=lambda: abrir("demostracion"))
    botones["detener"] = ttk.Button(marco, text="Detener servidor", style="Boton.TButton", command=detener)
    botones["cerrar"] = ttk.Button(marco, text="Cerrar sistema", style="Boton.TButton", command=cerrar)
    botones["institucional"].grid(row=3, column=0, sticky="ew", padx=(0, 6), pady=4)
    botones["demostracion"].grid(row=3, column=1, sticky="ew", padx=(6, 0), pady=4)
    botones["detener"].grid(row=4, column=0, sticky="ew", padx=(0, 6), pady=4)
    botones["cerrar"].grid(row=4, column=1, sticky="ew", padx=(6, 0), pady=4)
    marco.columnconfigure((0, 1), weight=1, minsize=210)

    ttk.Label(marco, text="El modo demostración usa datos ficticios (sintéticos).\n"
              f"Datos guardados en: {carpeta_datos()}", style="Sub.TLabel", wraplength=430).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=(14, 0))

    poner_ocupado(False)
    raiz.protocol("WM_DELETE_WINDOW", cerrar)
    log.info("Ventana de control abierta (programa: %s)", carpeta_programa())
    raiz.mainloop()
    control.detener()


# -------------------------------------------------------------- autoprueba
RECURSOS = ["app.py", "config.py", "src/model.py", "src/areas.py",
            "models/modelo_espera.joblib", "data/synthetic/solicitudes_sinteticas.csv",
            "plantillas/plantilla_solicitudes_IAJU.xlsx"]


def autoprueba(log: logging.Logger) -> int:
    """Comprueba el paquete sin intervención: imports, recursos, escritura de
    datos y arranque real del servidor en modo demostración."""
    resultado = []
    try:
        import tkinter
        raiz = tkinter.Tk()
        raiz.withdraw()
        raiz.destroy()
        resultado.append("tkinter OK")
        base = carpeta_programa()
        faltan = [r for r in RECURSOS if not (base / r).exists()]
        if faltan:
            raise FileNotFoundError(f"Faltan recursos: {faltan}")
        resultado.append("recursos OK")
        prueba = carpeta_datos() / "configuracion" / ".prueba_escritura"
        prueba.parent.mkdir(parents=True, exist_ok=True)
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
        resultado.append("carpeta de datos OK")
        control = ControlServidor(log)
        puerto = control.iniciar("demostracion")
        inicio = time.time()
        while time.time() - inicio < SEGUNDOS_MAXIMOS_ARRANQUE and control.activo():
            if servidor_responde(puerto):
                break
            time.sleep(1)
        listo = servidor_responde(puerto)
        if listo:
            abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with abridor.open(f"http://{HOST}:{puerto}/", timeout=5) as r:
                listo = r.status == 200
        control.detener()
        if not listo:
            raise RuntimeError("El servidor no respondió (ver servidor.log)")
        resultado.append(f"servidor OK ({time.time() - inicio:.0f} s)")
        log.info("AUTOPRUEBA CORRECTA: %s", "; ".join(resultado))
        return 0
    except Exception as e:
        log.error("AUTOPRUEBA FALLIDA: %s | %s\n%s", "; ".join(resultado), e, traceback.format_exc())
        return 1


# ------------------------------------------------------------ empaquetado
def _para_empaquetado() -> None:  # nunca se ejecuta: indica a PyInstaller qué incluir
    import tkinter.messagebox  # noqa: F401
    import tkinter.ttk  # noqa: F401

    import joblib  # noqa: F401
    import matplotlib.backends.backend_agg  # noqa: F401
    import matplotlib.backends.backend_pdf  # noqa: F401
    import openpyxl  # noqa: F401
    import sklearn.ensemble  # noqa: F401
    import sklearn.metrics  # noqa: F401
    import sklearn.pipeline  # noqa: F401
    import sklearn.preprocessing  # noqa: F401
    import streamlit.web.bootstrap  # noqa: F401

    import config  # noqa: F401
    from src import (analytics, areas, exportar, graficas, loader, model,  # noqa: F401
                     plantilla, servicios, synthetic, validation)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--servidor", choices=list(MODOS))
    p.add_argument("--puerto", type=int, default=8501)
    p.add_argument("--padre", type=int)
    p.add_argument("--autoprueba", action="store_true")
    args, _ = p.parse_known_args(argv)

    log = configurar_registro()
    try:
        if args.servidor:
            ejecutar_servidor(args.servidor, args.puerto, args.padre)
            return 0
        if args.autoprueba:
            return autoprueba(log)
        ejecutar_ventana(log)
        return 0
    except Exception as e:
        log.error("Error de arranque: %s\n%s", e, traceback.format_exc())
        if not args.servidor and not args.autoprueba:
            try:
                from tkinter import Tk, messagebox
                r = Tk()
                r.withdraw()
                messagebox.showerror(NOMBRE, f"No se pudo abrir el sistema.\n{type(e).__name__}: {e}\n\n"
                                     f"Registro: {carpeta_registros()}")
                r.destroy()
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
