"""Pruebas del empaquetado (Sistema_IAJU.py, Sistema_IAJU.spec y config.py).

No abren ventanas ni compilan: comprueban las partes del lanzador que
pueden verificarse en cualquier sistema operativo.
"""
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import Sistema_IAJU as lanzador

RAIZ = Path(__file__).resolve().parent.parent


def _rutas_config(entorno_extra: dict) -> dict:
    entorno = {k: v for k, v in os.environ.items() if k != "IAJU_DATOS_DIR"}
    entorno.update(entorno_extra)
    codigo = ("import json, config as c; print(json.dumps({k: str(getattr(c, k)) for k in "
              "['BASE_DIR','CONFIG_DIR','INSTITUCIONAL_DIR','MODEL_PATH','SYNTHETIC_CSV']}))")
    salida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=entorno,
                            capture_output=True, text=True, check=True).stdout
    return json.loads(salida)


def test_config_sin_variable_conserva_rutas_originales():
    r = _rutas_config({})
    base = Path(r["BASE_DIR"])
    assert Path(r["CONFIG_DIR"]) == base / "configuracion"
    assert Path(r["INSTITUCIONAL_DIR"]) == base / "models" / "institucional"


def test_config_con_variable_separa_datos_institucionales(tmp_path):
    r = _rutas_config({"IAJU_DATOS_DIR": str(tmp_path)})
    base = Path(r["BASE_DIR"])
    assert Path(r["CONFIG_DIR"]) == tmp_path / "configuracion"
    assert Path(r["INSTITUCIONAL_DIR"]) == tmp_path / "models" / "institucional"
    # Los recursos sintéticos siguen dentro de la carpeta del programa
    assert Path(r["MODEL_PATH"]).parent == base / "models"
    assert Path(r["SYNTHETIC_CSV"]).is_relative_to(base / "data" / "synthetic")


def test_carpeta_datos_respeta_variable(monkeypatch, tmp_path):
    monkeypatch.setenv("IAJU_DATOS_DIR", str(tmp_path))
    assert lanzador.carpeta_datos() == tmp_path
    assert lanzador.carpeta_registros() == tmp_path / "registros"
    assert (tmp_path / "registros").is_dir()


def test_carpeta_datos_por_defecto_en_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("IAJU_DATOS_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert lanzador.carpeta_datos() == tmp_path / "IAJU_Predictivo"


def test_entorno_y_comando_del_servidor(monkeypatch, tmp_path):
    monkeypatch.setenv("IAJU_DATOS_DIR", str(tmp_path))
    entorno = lanzador.entorno_servidor("demostracion")
    assert entorno["IAJU_MODO"] == "demostracion"
    assert entorno["IAJU_DATOS_DIR"] == str(tmp_path)
    cmd = lanzador.comando_servidor("institucional", 8503)
    assert cmd[cmd.index("--servidor") + 1] == "institucional"
    assert cmd[cmd.index("--puerto") + 1] == "8503"
    assert cmd[cmd.index("--padre") + 1] == str(os.getpid())


def test_puerto_libre_omite_puertos_ocupados():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as ocupado:
        ocupado.bind((lanzador.HOST, 0))
        ocupado.listen(1)
        p = ocupado.getsockname()[1]
        assert lanzador.puerto_libre([p]) is None
        libre = lanzador.puerto_libre([p, p + 1, p + 2])
        assert libre is not None and libre != p


def test_spec_sin_consola_y_sin_datos_institucionales():
    spec = (RAIZ / "Sistema_IAJU.spec").read_text(encoding="utf-8")
    assert "console=False" in spec
    assert 'name="Sistema_IAJU"' in spec
    assert "tkinter" in spec
    assert "models/institucional" not in spec
    assert '("configuracion' not in spec
    assert "data/uploads" not in spec


def test_recursos_de_autoprueba_existen():
    for recurso in lanzador.RECURSOS:
        assert (RAIZ / recurso).exists(), recurso
