"""Interfaz en MODO INSTITUCIONAL y novedades de la interfaz (AppTest).
Todos los datos son sintéticos; el origen "real" se declara solo para probar."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import config as cfg
from src.synthetic import generar_datos_sinteticos
from utilidades_prueba import contiene_marcador, csv_bytes, df_con_datos_personales

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SECCIONES = ["Inicio", "Carga y validación de datos", "Análisis descriptivo",
             "Predicción de tiempos de espera", "Entrenamiento y evaluación"]


@pytest.fixture(autouse=True)
def _entorno(tmp_path, monkeypatch):
    monkeypatch.setenv(cfg.VARIABLE_ENTORNO_MODO, cfg.MODO_INSTITUCIONAL)
    monkeypatch.setattr(cfg, "MODEL_PATH_INSTITUCIONAL", tmp_path / "inst" / "modelo_espera.joblib")
    monkeypatch.setattr(cfg, "RESPALDOS_DIR", tmp_path / "inst" / "respaldos")
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def _app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _ir(at, seccion):
    at.sidebar.radio(key="seccion").set_value(seccion).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _texto(at) -> str:
    partes = []
    for grupo in (at.title, at.header, at.subheader, at.markdown, at.caption, at.info,
                  at.warning, at.error, at.success):
        partes += [str(e.value) for e in grupo]
    partes += [f"{m.label} {m.value}" for m in at.metric]
    partes += [e.value.to_csv() for e in at.dataframe]
    return "\n".join(partes)


def _subir(at, contenido, origen, nombre="real.csv"):
    _ir(at, "Carga y validación de datos")
    at.file_uploader(key="archivo_subido").set_value((nombre, contenido, "text/csv")).run()
    at.selectbox(key="origen_subida").set_value(origen).run()
    at.button(key="btn_cargar_archivo").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _reales():
    inicio = (datetime.now() - timedelta(days=330)).strftime("%Y-%m-%d")
    return generar_datos_sinteticos(n=500, semilla=8, fecha_inicio=inicio, dias_periodo=220,
                                    n_pendientes=15)


def test_institucional_no_carga_nada_sintetico_y_desactiva_la_prediccion():
    at = _app()
    assert at.session_state["datos"] is None
    texto = _texto(at)
    assert "MODO INSTITUCIONAL" in texto and "DATOS FICTICIOS" not in texto
    _ir(at, "Carga y validación de datos")
    assert at.radio(key="fuente").options == ["Subir archivo CSV o XLSX"]
    _ir(at, "Predicción de tiempos de espera")
    assert any("desactivada" in e.value for e in at.error)
    assert not [b for b in at.button if b.label == "Generar predicción"]
    for s in SECCIONES:
        _ir(at, s)


def test_recargar_la_pagina_no_vuelve_a_datos_sinteticos():
    at = _subir(_app(), csv_bytes(_reales()), cfg.ORIGEN_REAL)
    assert at.session_state["datos"] is not None
    nueva = _app()                     # una sesión nueva equivale a recargar la página
    assert nueva.session_state["datos"] is None
    _ir(nueva, "Análisis descriptivo")
    assert any("No hay datos cargados" in i.value for i in nueva.info)


def test_entrenar_guardar_y_predecir_con_modelo_real():
    at = _subir(_app(), csv_bytes(_reales()), cfg.ORIGEN_REAL)
    _ir(at, "Entrenamiento y evaluación")
    at.button(key="btn_entrenar").click().run()
    assert any("cumple los criterios" in s.value for s in at.success)
    at.checkbox(key="confirmar_guardar_inst").check().run()
    at.button(key="btn_guardar_inst").click().run()
    assert not at.exception
    assert cfg.MODEL_PATH_INSTITUCIONAL.is_file()
    assert any("Modelo institucional guardado" in s.value for s in at.success)
    _ir(at, "Predicción de tiempos de espera")
    [b for b in at.button if b.label == "Generar predicción"][0].click().run()
    etiquetas = {m.label: m.value for m in at.metric}
    assert "Días estimados de espera" in etiquetas
    assert "Datos de entrenamiento del modelo: **Real**" in _texto(at)


def test_modelo_con_datos_sinteticos_no_se_puede_guardar_como_institucional():
    at = _subir(_app(), csv_bytes(_reales()), cfg.ORIGEN_SINTETICO, "s.csv")
    _ir(at, "Entrenamiento y evaluación")
    at.button(key="btn_entrenar").click().run()
    assert any("NO puede guardarse" in w.value for w in at.warning)
    assert not [b for b in at.button if b.key == "btn_guardar_inst"]


def test_opciones_avanzadas_muestran_comparacion_y_periodo():
    at = _subir(_app(), csv_bytes(_reales()), cfg.ORIGEN_REAL)
    _ir(at, "Entrenamiento y evaluación")
    assert not [s for s in at.selectbox if s.key == "periodo_meses"]
    at.sidebar.toggle(key="avanzado").set_value(True).run()
    at.selectbox(key="periodo_meses").set_value(12).run()
    at.button(key="btn_entrenar").click().run()
    tablas = [d.value for d in at.dataframe if "MAE (días)" in d.value.columns]
    assert tablas and len(tablas[0]) == 3


def test_exportacion_desde_la_interfaz_sin_datos_personales():
    at = _subir(_app(), csv_bytes(df_con_datos_personales(n=300)), cfg.ORIGEN_REAL)
    _ir(at, "Análisis descriptivo")
    at.button(key="btn_preparar_exportes").click().run()
    assert not at.exception
    firma, excel, pdf = at.session_state["exportes"]
    assert excel[:2] == b"PK" and pdf.startswith(b"%PDF")
    assert not contiene_marcador(_texto(at))


def test_correcciones_automaticas_se_muestran_al_cargar():
    df = _reales()
    df.loc[0, "turno"] = " tarde "
    at = _subir(_app(), csv_bytes(df), cfg.ORIGEN_REAL)
    assert any("VÁLIDO" in s.value for s in at.success)
    assert "'tarde' → 'Vespertino'" in _texto(at)
