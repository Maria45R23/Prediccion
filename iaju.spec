# Archivo de PyInstaller para generar IAJU.exe (carpeta dist/IAJU).
# Se usa en GitHub Actions (Windows):  pyinstaller --noconfirm iaju.spec
from PyInstaller.utils.hooks import collect_all, copy_metadata

datas, binaries, hidden = [], [], []
for paquete in ("streamlit",):
    d, b, h = collect_all(paquete)
    datas += d; binaries += b; hidden += h
for paquete in ("streamlit", "pandas", "numpy", "scikit-learn", "joblib",
                "matplotlib", "openpyxl", "altair", "pyarrow"):
    try:
        datas += copy_metadata(paquete)
    except Exception:
        pass

# Archivos del sistema que Streamlit ejecuta o lee desde la carpeta del programa
datas += [
    ("app.py", "."),
    ("config.py", "."),
    ("src", "src"),
    ("models/modelo_espera.joblib", "models"),
    ("models/modelo_espera_meta.json", "models"),
    ("data/synthetic", "data/synthetic"),
    ("plantillas", "plantillas"),
    (".streamlit/config.toml", ".streamlit"),
]
hidden += ["sklearn.ensemble._gb", "sklearn.utils._typedefs",
           "sklearn.neighbors._partition_nodes", "matplotlib.backends.backend_pdf"]

a = Analysis(["lanzador.py"], pathex=["."], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["pytest", "tkinter", "IPython"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="IAJU",
          console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="IAJU")
