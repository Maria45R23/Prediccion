"""Pruebas de la interfaz Streamlit con `streamlit.testing.v1.AppTest` (Etapa 7).

AppTest ejecuta `app.py` sin abrir un navegador. Todos los datos son SINTÉTICOS.
Las pruebas que necesitan un modelo ausente, incompatible o regenerado cambian
`config.MODEL_PATH` a una carpeta temporal para no tocar el modelo distribuido.
"""
from pathlib import Path

import joblib
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import config as cfg
from src import servicios as sv
from utilidades_prueba import (
    contiene_marcador,
    csv_bytes,
    df_con_datos_personales,
    df_sintetico,
    df_solo_iaju,
    xlsx_bytes,
)

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SECCIONES = ["Inicio", "Carga y validación de datos", "Análisis descriptivo",
             "Predicción de tiempos de espera", "Entrenamiento y evaluación"]
TIEMPO = 120


@pytest.fixture(autouse=True)
def _modo_demostracion(monkeypatch):
    # Estas pruebas (Etapa 7) se escribieron para el comportamiento con datos
    # sintéticos, que ahora corresponde al MODO DEMOSTRACIÓN. El modo
    # institucional (predeterminado) se prueba en tests/test_modos.py.
    monkeypatch.setenv(cfg.VARIABLE_ENTORNO_MODO, cfg.MODO_DEMOSTRACION)


@pytest.fixture(autouse=True)
def _limpiar_cache():
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def _app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=TIEMPO).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _ir(at: AppTest, seccion: str) -> AppTest:
    at.sidebar.radio(key="seccion").set_value(seccion).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _texto(at: AppTest) -> str:
    """Todo el texto visible: mensajes, métricas y tablas."""
    partes = []
    for grupo in (at.title, at.header, at.subheader, at.markdown, at.caption, at.info,
                  at.warning, at.error, at.success):
        partes += [str(e.value) for e in grupo]
    partes += [f"{m.label} {m.value}" for m in at.metric]
    partes += [e.value.to_csv() for e in at.dataframe]
    return "\n".join(partes)


def _subir(at: AppTest, nombre: str, contenido: bytes, origen: str) -> AppTest:
    _ir(at, "Carga y validación de datos")
    at.radio(key="fuente").set_value("Subir archivo CSV o XLSX").run()
    at.file_uploader(key="archivo_subido").set_value((nombre, contenido, "application/octet-stream")).run()
    at.selectbox(key="origen_subida").set_value(origen).run()
    at.button(key="btn_cargar_archivo").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _predecir(at: AppTest, area: str, turno: str) -> dict:
    at.selectbox(key="pred_area").set_value(area)
    at.selectbox(key="pred_turno").set_value(turno)
    _boton_formulario(at).click().run()
    assert not at.exception, [e.value for e in at.exception]
    return {m.label: m.value for m in at.metric}


def _boton_formulario(at: AppTest):
    botones = [b for b in at.button if b.label == "Generar predicción"]
    assert botones, "No se encontró el botón de predicción"
    return botones[0]


# ------------------------------------------------------------ Arranque
def test_la_aplicacion_inicia_y_muestra_todas_las_secciones():
    at = _app()
    assert at.title[0].value.startswith("Análisis y predicción")
    for s in SECCIONES:
        _ir(at, s)


def test_inicio_muestra_aviso_sintetico_y_estado_del_modelo():
    at = _app()
    texto = _texto(at)
    # Streamlit muestra el emoji inicial del aviso como icono, no como texto
    assert any(cfg.AVISO_SINTETICO.endswith(w.value) for w in at.warning)
    assert "disponible" in texto
    assert "aprobación institucional" in texto


# ------------------------------------------------------------ Carga desde la UI
def test_carga_csv_valido_desde_la_interfaz():
    at = _subir(_app(), "s.csv", csv_bytes(df_sintetico()), cfg.ORIGEN_SINTETICO)
    assert any("VÁLIDO" in s.value for s in at.success)
    assert at.session_state["datos"].fuente == sv.FUENTE_ARCHIVO_CARGADO


def test_carga_xlsx_valido_desde_la_interfaz():
    at = _subir(_app(), "s.xlsx", xlsx_bytes(df_sintetico()), cfg.ORIGEN_SINTETICO)
    assert any("VÁLIDO" in s.value for s in at.success)


def test_archivo_vacio_e_incorrecto_muestran_error_sin_fallar():
    at = _subir(_app(), "vacio.csv", b"", cfg.ORIGEN_DESCONOCIDO)
    assert any("NO es válido" in e.value for e in at.error)
    at = _subir(at, "danado.xlsx", b"no es un libro de Excel", cfg.ORIGEN_DESCONOCIDO)
    assert any("NO es válido" in e.value for e in at.error)
    for s in SECCIONES:
        _ir(at, s)


def test_archivo_con_datos_personales_no_los_muestra_en_ninguna_seccion():
    at = _subir(_app(), "real.csv", csv_bytes(df_con_datos_personales()), cfg.ORIGEN_REAL)
    for s in SECCIONES:
        _ir(at, s)
        assert not contiene_marcador(_texto(at)), f"Dato personal visible en {s}"
    _ir(at, "Análisis descriptivo")
    responsables = [d.value for d in at.dataframe if "Responsable" in d.value.columns]
    assert responsables
    assert all(v.startswith("Responsable ") for v in responsables[0]["Responsable"])


def test_archivo_sin_fechas_analiza_pero_no_permite_entrenar():
    at = _subir(_app(), "lista.xlsx", xlsx_bytes(df_solo_iaju()), cfg.ORIGEN_REAL)
    _ir(at, "Análisis descriptivo")
    assert any("no se puede calcular el tiempo de espera" in i.value for i in at.info)
    _ir(at, "Entrenamiento y evaluación")
    assert at.button(key="btn_entrenar").disabled
    assert any("No se puede entrenar" in w.value for w in at.warning)


def test_origen_desconocido_no_permite_entrenar():
    at = _subir(_app(), "s.csv", csv_bytes(df_sintetico()), cfg.ORIGEN_DESCONOCIDO)
    _ir(at, "Entrenamiento y evaluación")
    assert at.button(key="btn_entrenar").disabled
    assert any("DESCONOCIDO" in w.value for w in at.warning)


def test_datos_insuficientes_no_permiten_entrenar():
    at = _subir(_app(), "poco.csv", csv_bytes(df_sintetico(n=40)), cfg.ORIGEN_SINTETICO)
    _ir(at, "Entrenamiento y evaluación")
    assert at.button(key="btn_entrenar").disabled


# ------------------------------------------------------------ Análisis
def test_analisis_con_filtros_y_sin_registros():
    at = _ir(_app(), "Análisis descriptivo")
    assert len(at.tabs) == 4
    at.multiselect(key="filtro_area").set_value(["Psicología"]).run()
    assert any("Filtro aplicado" in i.value for i in at.info)
    at.multiselect(key="filtro_area").set_value([]).run()
    assert not at.exception
    assert any("Ninguna solicitud" in w.value for w in at.warning)


# ------------------------------------------------------------ Predicción
@pytest.mark.parametrize("area,turno", [(a, t) for a in cfg.AREAS for t in cfg.TURNOS])
def test_prediccion_desde_la_interfaz(area, turno):
    at = _ir(_app(), "Predicción de tiempos de espera")
    metricas = _predecir(at, area, turno)
    esperado = sv.estado_modelo_distribuido().modelo.predecir(area, turno)
    assert metricas["Días estimados de espera"] == f"{esperado.dias_estimados} días"
    assert metricas["Rango orientativo"] == f"{esperado.rango_min} a {esperado.rango_max} días"


def test_prediccion_distingue_origen_del_modelo_y_de_los_datos():
    at = _subir(_app(), "real.csv", csv_bytes(df_con_datos_personales()), cfg.ORIGEN_REAL)
    _ir(at, "Predicción de tiempos de espera")
    _predecir(at, "Psicología", "Vespertino")
    avisos = [w.value for w in at.warning]
    assert sv.AVISO_MODELO_SINTETICO_CON_DATOS_NO_SINTETICOS in avisos
    texto = _texto(at)
    assert "Datos de entrenamiento del modelo: **Sintético (ficticio)**" in texto
    assert "Datos analizados actualmente: **Real**" in texto


def test_modelo_inexistente_se_informa_y_se_puede_regenerar(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "MODEL_PATH", tmp_path / "modelo_espera.joblib")
    at = _ir(_app(), "Predicción de tiempos de espera")
    assert any("No hay un modelo predictivo disponible" in e.value for e in at.error)
    at.button(key="btn_regenerar_pred").click().run()
    assert not at.exception
    assert (tmp_path / "modelo_espera.joblib").is_file()
    assert (tmp_path / "modelo_espera_meta.json").is_file()
    assert any("regenerado" in s.value for s in at.success)
    metricas = _predecir(at, "Nutrición", "Matutino")
    assert metricas["Días estimados de espera"] == "7 días"


def test_modelo_incompatible_se_informa_sin_fallar(tmp_path, monkeypatch):
    ruta = tmp_path / "modelo_espera.joblib"
    joblib.dump({"version": 1, "features": ["area", "turno", "asistencia"],
                 "origen": "sintetico"}, ruta)
    monkeypatch.setattr(cfg, "MODEL_PATH", ruta)
    at = _app()
    assert any("no está disponible" in e.value for e in at.error)
    _ir(at, "Entrenamiento y evaluación")
    assert at.button(key="btn_regenerar_entr")


# ------------------------------------------------------------ Entrenamiento
def test_entrenamiento_en_sesion_no_toca_el_modelo_distribuido():
    marca = cfg.MODEL_PATH.stat().st_mtime_ns
    at = _ir(_app(), "Entrenamiento y evaluación")
    assert at.session_state["modelo_sesion"] is None   # no se entrena solo
    at.button(key="btn_entrenar").click().run()
    assert not at.exception
    assert at.session_state["modelo_sesion"] is not None
    assert any("Entrenamiento completado" in s.value for s in at.success)
    assert cfg.MODEL_PATH.stat().st_mtime_ns == marca
    _ir(at, "Predicción de tiempos de espera")
    at.radio(key="modelo_elegido").set_value(sv.MODELO_SESION).run()
    _predecir(at, "Fisioterapia", "Matutino")
    assert sv.AVISO_MODELO_SESION in [w.value for w in at.warning]


def test_reejecuciones_no_entrenan_automaticamente():
    marca = cfg.MODEL_PATH.stat().st_mtime_ns
    at = _app()
    for s in SECCIONES * 2:
        _ir(at, s)
    assert at.session_state["modelo_sesion"] is None
    assert cfg.MODEL_PATH.stat().st_mtime_ns == marca
