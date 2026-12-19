# -*- mode: python ; coding: utf-8 -*-
# PyInstaller (modo carpeta / onedir) para Sistema_IAJU.exe, sin consola.
# Uso: Compilar.bat   (o:  pyinstaller --noconfirm --clean Sistema_IAJU.spec)
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

datas, binaries, hiddenimports = [], [], []

# Streamlit necesita sus archivos estáticos (interfaz web) y sus metadatos.
d, b, h = collect_all("streamlit")
datas += d; binaries += b; hiddenimports += h
for paquete in ("streamlit", "pandas", "numpy", "scikit-learn", "scipy", "joblib",
                "matplotlib", "openpyxl", "altair", "pyarrow", "pydeck", "tornado",
                "uvicorn", "starlette"):
    try:
        datas += copy_metadata(paquete)
    except Exception:
        pass

# Tkinter explícito: la ventana de control depende de él.
hiddenimports += ["tkinter", "tkinter.ttk", "tkinter.messagebox", "_tkinter"]
# Partes de scikit-learn que se cargan de forma dinámica al leer el modelo.
hiddenimports += collect_submodules("sklearn.ensemble")
hiddenimports += ["sklearn.utils._typedefs", "sklearn.utils._heap",
                  "sklearn.utils._sorting", "sklearn.utils._vector_sentinel",
                  "sklearn.neighbors._partition_nodes", "sklearn.tree._utils",
                  "matplotlib.backends.backend_agg", "matplotlib.backends.backend_pdf"]

# Recursos del sistema: Streamlit ejecuta app.py desde el código fuente.
# Solo se incluyen el modelo y los datos SINTÉTICOS de demostración; los datos
# institucionales nunca se empaquetan (se guardan en %LOCALAPPDATA%).
datas += [
    ("app.py", "."),
    ("config.py", "."),
    ("src/*.py", "src"),
    ("models/modelo_espera.joblib", "models"),
    ("models/modelo_espera_meta.json", "models"),
    ("data/synthetic/*.csv", "data/synthetic"),
    ("plantillas/plantilla_solicitudes_IAJU.xlsx", "plantillas"),
    (".streamlit/config.toml", ".streamlit"),
]

a = Analysis(
    ["Sistema_IAJU.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "IPython", "notebook", "PyQt5", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Sistema_IAJU",
    console=False,          # sin ventana negra
    disable_windowed_traceback=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="Sistema_IAJU")
