"""Áreas configurables: alta, persistencia, separación por modo e integración con
validación, filtros, análisis, reportes, plantilla, entrenamiento y predicción.
Todos los datos son SINTÉTICOS."""
import io
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

import config as cfg
from src import areas as ar
from src import exportar as ex
from src import servicios as sv
from src.model import ErrorModelo, entrenar_con_dataframe
from src.plantilla import crear_plantilla
from src.synthetic import generar_datos_sinteticos
from utilidades_prueba import archivo, csv_bytes

APP = str(Path(__file__).resolve().parent.parent / "app.py")
INST, DEMO = cfg.MODO_INSTITUCIONAL, cfg.MODO_DEMOSTRACION


def _con_area_nueva(n_nueva: int, area="Odontología", n=500, semilla=4):
    """Histórico reciente: las primeras n_nueva solicitudes pasan al área nueva."""
    inicio = (datetime.now() - timedelta(days=330)).strftime("%Y-%m-%d")
    d = generar_datos_sinteticos(n=n, semilla=semilla, fecha_inicio=inicio, dias_periodo=220)
    idx = np.random.default_rng(1).choice(d.index, size=n_nueva, replace=False)
    d.loc[idx, "area"] = area
    d.loc[idx, "espera_dias"] = 30
    d.loc[idx, "fecha_primera_atencion"] = d.loc[idx, "fecha_solicitud"] + pd.Timedelta(days=30)
    return d


# ---------------------------------------------------------------- alta y persistencia
def test_areas_iniciales_se_conservan():
    assert ar.aplicar(INST) == ""
    assert cfg.AREAS == ["Nutrición", "Fisioterapia", "Psicología"]


def test_agregar_area_persiste_y_se_aplica():
    assert ar.agregar("  Odontología  ", INST) == "Odontología"
    assert cfg.AREAS[-1] == "Odontología"
    datos = json.loads(ar.ruta_archivo(INST).read_text(encoding="utf-8"))
    assert datos == {"areas_adicionales": ["Odontología"]}
    cfg.AREAS[:] = list(cfg.AREAS_BASE)           # simula reiniciar el sistema
    ar.aplicar(INST)
    assert "Odontología" in cfg.AREAS


@pytest.mark.parametrize("nombre,motivo", [
    ("", "Escriba"), ("   ", "Escriba"), ("nutricion", "ya existe"), ("PSICOLOGÍA", "ya existe"),
    ("Área 51", "solo letras"), ("<script>", "solo letras"), ("ab", "entre"),
    ("Todas las áreas", "reservado"),
])
def test_nombres_invalidos_o_duplicados(nombre, motivo):
    with pytest.raises(ar.ErrorAreas, match=motivo):
        ar.agregar(nombre, INST)
    assert not ar.ruta_archivo(INST).exists()


def test_duplicado_de_area_agregada():
    ar.agregar("Odontología", INST)
    with pytest.raises(ar.ErrorAreas, match="ya existe"):
        ar.agregar("odontologia", INST)


def test_separacion_entre_modos():
    ar.agregar("Trabajo Social", DEMO)
    ar.aplicar(INST)
    assert "Trabajo Social" not in cfg.AREAS
    ar.aplicar(DEMO)
    assert "Trabajo Social" in cfg.AREAS


def test_archivo_danado_usa_areas_iniciales():
    ruta = ar.ruta_archivo(INST)
    ruta.parent.mkdir(parents=True)
    ruta.write_text("{no es json", encoding="utf-8")
    assert "dañado" in ar.aplicar(INST)
    assert cfg.AREAS == list(cfg.AREAS_BASE)
    with pytest.raises(ar.ErrorAreas, match="dañado"):
        ar.agregar("Odontología", INST)


def test_sin_permiso_de_escritura(monkeypatch):
    def falla(*a, **k):
        raise PermissionError("denegado")
    monkeypatch.setattr(Path, "write_text", falla)
    with pytest.raises(ar.ErrorAreas, match="No se pudo guardar"):
        ar.agregar("Odontología", INST)


def test_turnos_no_cambian():
    ar.agregar("Odontología", INST)
    assert cfg.TURNOS == ["Matutino", "Vespertino"]


# ---------------------------------------------------------------- integración
def test_validacion_filtros_analisis_y_reportes_con_area_nueva():
    ar.agregar("Odontología", INST)
    d = _con_area_nueva(40)
    d.loc[d.index[0], "area"] = " odontologia "          # se normaliza
    datos = sv.cargar_subida(archivo(csv_bytes(d), "a.csv"), origen=cfg.ORIGEN_REAL)
    assert datos.carga.valido, datos.carga.validacion.errores
    assert "Odontología" in sv.opciones_filtro(datos.carga)[cfg.COL_AREA]
    informe, info = sv.analizar_con_filtros(datos.carga, areas=["Odontología"])
    assert datos.carga.df.loc[0, "area"] == "Odontología"
    assert info.n_filtradas == (datos.carga.df["area"] == "Odontología").sum() == 41
    assert "Odontología" in set(informe.espera.tabla[cfg.COL_AREA])
    completo, _ = sv.analizar_con_filtros(datos.carga)
    assert "Odontología" in set(completo.turnos.desglose[cfg.COL_AREA])
    libro = load_workbook(io.BytesIO(ex.exportar_excel(completo)))
    texto = " ".join(str(c.value) for h in libro.worksheets for f in h.iter_rows() for c in f)
    assert "Odontología" in texto
    assert ex.exportar_pdf(completo).startswith(b"%PDF")


def test_area_no_configurada_sigue_siendo_error():
    d = _con_area_nueva(40)
    datos = sv.cargar_subida(archivo(csv_bytes(d), "a.csv"), origen=cfg.ORIGEN_REAL)
    assert not datos.carga.valido and "Odontología" in " ".join(datos.carga.validacion.errores)


def test_plantilla_incluye_area_nueva():
    ar.agregar("Odontología", INST)
    libro = load_workbook(io.BytesIO(crear_plantilla()))
    assert libro.sheetnames[0] == "Solicitudes"
    assert [c.value for c in libro["Listas"]["A"]] == cfg.AREAS
    assert "Odontología" in " ".join(str(c.value) for c in libro["Instrucciones"]["A"])


def test_entrenamiento_incluye_area_con_datos_suficientes():
    ar.agregar("Odontología", INST)
    r = entrenar_con_dataframe(_con_area_nueva(80), cfg.ORIGEN_REAL)
    assert "Odontología" in r.modelo.areas_disponibles
    assert r.metricas["areas_excluidas"] == []
    p = r.modelo.predecir("Odontología", "Matutino")
    assert p.dias_estimados == 30


def test_area_sin_datos_suficientes_no_tiene_prediccion():
    ar.agregar("Odontología", INST)
    ar.agregar("Trabajo Social", INST)                    # sin ningún dato
    r = entrenar_con_dataframe(_con_area_nueva(5), cfg.ORIGEN_REAL)
    assert set(r.metricas["areas_excluidas"]) == {"Odontología", "Trabajo Social"}
    assert r.modelo.areas_disponibles == list(cfg.AREAS_BASE)
    with pytest.raises(ErrorModelo, match="No hay datos históricos suficientes"):
        r.modelo.predecir("Odontología", "Matutino")


def test_modelo_de_demostracion_no_predice_areas_nuevas():
    ar.agregar("Odontología", DEMO)
    m = sv.estado_modelo_distribuido().modelo
    assert m.areas_disponibles == list(cfg.AREAS_BASE)
    with pytest.raises(ErrorModelo):
        m.predecir("Odontología", "Vespertino")


# ---------------------------------------------------------------- interfaz
@pytest.fixture
def app_institucional(tmp_path, monkeypatch):
    monkeypatch.setenv(cfg.VARIABLE_ENTORNO_MODO, INST)
    monkeypatch.setattr(cfg, "MODEL_PATH_INSTITUCIONAL", tmp_path / "inst" / "modelo_espera.joblib")
    monkeypatch.setattr(cfg, "RESPALDOS_DIR", tmp_path / "inst" / "respaldos")
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.radio(key="seccion").set_value("Configuración de áreas").run()
    return at


def test_interfaz_agregar_area_requiere_confirmacion(app_institucional):
    at = app_institucional
    assert at.button(key="btn_agregar_area").disabled
    at.text_input(key="nueva_area").input("Odontología").run()
    at.checkbox(key="confirmar_area").check().run()
    at.button(key="btn_agregar_area").click().run()
    assert not at.exception
    assert any("agregada" in s.value for s in at.success)
    assert "Odontología" in list(at.dataframe[0].value["Área"])
    at.text_input(key="nueva_area").input("odontologia").run()
    at.button(key="btn_agregar_area").click().run()
    assert any("ya existe" in e.value for e in at.error)


def test_interfaz_prediccion_solo_areas_con_datos(app_institucional):
    at = app_institucional
    at.text_input(key="nueva_area").input("Odontología").run()
    at.checkbox(key="confirmar_area").check().run()
    at.button(key="btn_agregar_area").click().run()
    resultado = entrenar_con_dataframe(_con_area_nueva(5), cfg.ORIGEN_REAL)
    sv.guardar_modelo_institucional(resultado)
    at.sidebar.radio(key="seccion").set_value("Predicción de tiempos de espera").run()
    assert not at.exception
    assert at.selectbox(key="pred_area").options == list(cfg.AREAS_BASE)
    assert any("Odontología" in c.value for c in at.caption)
