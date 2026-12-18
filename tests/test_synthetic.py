"""Pruebas mínimas del generador de datos sintéticos."""
import pandas as pd
import pytest

import config as cfg
from src.synthetic import generar_datos_sinteticos, guardar_csv


def test_columnas_y_cantidad():
    df = generar_datos_sinteticos(n=200, semilla=1)
    assert len(df) == 200
    assert set(cfg.COLUMNAS_REQUERIDAS + [cfg.COL_ESPERA]) == set(df.columns)


def test_sin_datos_personales():
    df = generar_datos_sinteticos(n=50, semilla=1)
    assert not set(cfg.COLUMNAS_PERSONALES) & set(df.columns)


def test_valores_permitidos():
    df = generar_datos_sinteticos(n=500, semilla=2)
    assert df[cfg.COL_AREA].isin(cfg.AREAS).all()
    assert df[cfg.COL_TURNO].isin(cfg.TURNOS).all()
    assert df[cfg.COL_ASISTENCIA].isin(cfg.ASISTENCIA_VALORES).all()
    assert set(df[cfg.COL_AREA]) == set(cfg.AREAS)


def test_espera_es_diferencia_de_fechas():
    df = generar_datos_sinteticos(n=300, semilla=3)
    dif = (df[cfg.COL_FECHA_ATENCION] - df[cfg.COL_FECHA_SOLICITUD]).dt.days
    assert (dif == df[cfg.COL_ESPERA]).all()
    assert (df[cfg.COL_ESPERA] >= 0).all()


def test_misma_semilla_mismos_datos():
    a = generar_datos_sinteticos(n=100, semilla=42)
    b = generar_datos_sinteticos(n=100, semilla=42)
    pd.testing.assert_frame_equal(a, b)


def test_semilla_distinta_datos_distintos():
    a = generar_datos_sinteticos(n=100, semilla=1)
    b = generar_datos_sinteticos(n=100, semilla=2)
    assert not a.equals(b)


def test_n_invalido():
    with pytest.raises(ValueError):
        generar_datos_sinteticos(n=0)


def test_guardar_y_leer_csv(tmp_path):
    df = generar_datos_sinteticos(n=60, semilla=5)
    ruta = guardar_csv(df, tmp_path / "prueba.csv")
    leido = pd.read_csv(
        ruta, encoding="utf-8-sig",
        parse_dates=[cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION],
    )
    pd.testing.assert_frame_equal(df, leido, check_dtype=False)
