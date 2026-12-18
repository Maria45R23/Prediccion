"""
Verificación de la instalación (la ejecuta Instalar.bat).

Uso:  python -m src.verificar_instalacion
Comprueba la versión de Python, las librerías, que el sistema pueda leer los
datos de demostración y que la carpeta `models` permita escribir. No modifica
ningún modelo ni dato y no se conecta a internet.
"""
from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402

LIBRERIAS = ["pandas", "numpy", "sklearn", "joblib", "streamlit", "matplotlib", "openpyxl"]


def _versiones_requeridas() -> dict[str, str]:
    requeridas = {}
    for linea in (cfg.BASE_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "==" in linea:
            nombre, version = linea.split("==")
            requeridas[nombre.strip().lower()] = version.strip()
    return requeridas


def verificar() -> list[str]:
    """Devuelve la lista de problemas (vacía si todo está bien)."""
    problemas = []
    if not ((3, 11) <= sys.version_info[:2] <= (3, 15)):
        problemas.append(f"Python {sys.version.split()[0]} no es compatible; use 3.11 a 3.15.")
    requeridas = _versiones_requeridas()
    for lib in LIBRERIAS:
        try:
            modulo = importlib.import_module(lib)
        except ImportError:
            problemas.append(f"Falta la librería {lib}. Ejecute de nuevo Instalar.bat.")
            continue
        nombre = "scikit-learn" if lib == "sklearn" else lib
        esperada = requeridas.get(nombre)
        if esperada and getattr(modulo, "__version__", esperada) != esperada:
            problemas.append(f"{nombre} {modulo.__version__} instalado; se esperaba {esperada}.")
    try:
        from src.loader import cargar_sinteticos
        from src.model import cargar_modelo
        if not cargar_sinteticos().valido:
            problemas.append("No se pudo leer el archivo de demostración.")
        cargar_modelo(cfg.MODEL_PATH)
    except Exception as e:  # se informa el tipo de error, sin datos
        problemas.append(f"No se pudieron cargar los módulos del sistema ({type(e).__name__}: {e}).")
    try:
        cfg.MODELS_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cfg.MODELS_DIR, delete=True):
            pass
    except OSError:
        problemas.append(f"No hay permiso de escritura en {cfg.MODELS_DIR}; no se podrán guardar "
                         "modelos institucionales. Instale el sistema en una carpeta de su usuario.")
    return problemas


def main() -> None:
    problemas = verificar()
    if problemas:
        print("Se encontraron problemas:")
        for p in problemas:
            print(f"  [ERROR] {p}")
        sys.exit(1)
    print(f"  [OK] Python {sys.version.split()[0]} y librerías correctas.")
    print("  [OK] Datos y modelo de demostración disponibles.")
    print("  [OK] La carpeta models permite guardar modelos.")


if __name__ == "__main__":
    main()
