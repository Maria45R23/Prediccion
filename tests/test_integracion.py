"""Pruebas de integración (Etapa 7): carga -> validación -> análisis -> predicción.

Se prueban los módulos tal como los usa la interfaz (`src/servicios.py`), sin
Streamlit. Todos los datos son SINTÉTICOS; cuando se declara origen "real" es
solo para comprobar el comportamiento del código.
"""
import json

import joblib
import pandas as pd
import pytest

import config as cfg
from src import graficas as gr
from src import servicios as sv
from src.analytics import TODAS_LAS_AREAS, TODOS_LOS_TURNOS
from src.model import METODO_MEDIANA_AT, ErrorModelo, METODO_MODELO
from utilidades_prueba import (
    archivo,
    contiene_marcador,
    csv_bytes,
    df_con_datos_personales,
    df_sintetico,
    df_solo_iaju,
    xlsx_bytes,
)

COMBOS = [(a, t) for a in cfg.AREAS for t in cfg.TURNOS]


def _textos_de_carga(datos: sv.DatosCargados) -> str:
    c = datos.carga
    return "\n".join([c.informe(), *c.validacion.errores, *c.validacion.advertencias,
                      *c.cambios])


# ------------------------------------------------------------ Carga y validación
def test_archivo_sintetico_incluido_es_valido_y_todo_disponible():
    datos = sv.cargar_sintetico_incluido()
    assert datos.carga.valido and datos.es_sintetico_incluido
    assert datos.origen == cfg.ORIGEN_SINTETICO
    assert len(datos.carga.df) == 1060          # 1,000 atendidas + 60 pendientes
    disp = sv.disponibilidad(datos.carga)
    assert all(ok for ok, _ in disp.analisis.values())
    assert disp.entrenable and disp.motivo_entrenamiento == ""


def test_csv_valido_subido_en_memoria():
    datos = sv.cargar_subida(archivo(csv_bytes(df_sintetico()), "s.csv"),
                             origen=cfg.ORIGEN_SINTETICO)
    assert datos.carga.valido
    assert datos.fuente == sv.FUENTE_ARCHIVO_CARGADO
    assert not datos.es_sintetico_incluido
    assert cfg.COL_ESPERA in datos.carga.df.columns


def test_xlsx_valido_subido_en_memoria():
    datos = sv.cargar_subida(archivo(xlsx_bytes(df_sintetico()), "s.xlsx"),
                             origen=cfg.ORIGEN_SINTETICO)
    assert datos.carga.valido, datos.carga.validacion.errores
    assert sv.disponibilidad(datos.carga).entrenable


def test_archivo_subido_no_se_guarda_en_disco(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    antes = set(cfg.UPLOADS_DIR.glob("*")) if cfg.UPLOADS_DIR.exists() else set()
    sv.cargar_subida(archivo(csv_bytes(df_con_datos_personales()), "real.csv"),
                     origen=cfg.ORIGEN_REAL)
    despues = set(cfg.UPLOADS_DIR.glob("*")) if cfg.UPLOADS_DIR.exists() else set()
    assert antes == despues
    assert list(tmp_path.iterdir()) == []


def test_archivo_vacio():
    datos = sv.cargar_subida(archivo(b"", "vacio.csv"))
    assert not datos.carga.valido
    assert "vacío" in " ".join(datos.carga.validacion.errores)
    disp = sv.disponibilidad(datos.carga)
    assert not any(ok for ok, _ in disp.analisis.values()) and not disp.entrenable


def test_archivo_solo_encabezados():
    encabezado = ",".join(cfg.COLUMNAS_REQUERIDAS).encode()
    datos = sv.cargar_subida(archivo(encabezado, "encabezado.csv"))
    assert not datos.carga.valido


@pytest.mark.parametrize("nombre,contenido", [
    ("datos.txt", b"hola"),
    ("datos.pdf", b"%PDF-1.4"),
    ("danado.xlsx", b"esto no es un excel"),
    ("viejo.xls", b"\xd0\xcf\x11\xe0"),
])
def test_archivo_incorrecto(nombre, contenido):
    datos = sv.cargar_subida(archivo(contenido, nombre))
    assert not datos.carga.valido
    assert datos.carga.validacion.errores
    assert sv.motivo_no_entrenable(datos.carga)


def test_columnas_faltantes():
    df = df_sintetico().drop(columns=[cfg.COL_AREA, cfg.COL_ID])
    datos = sv.cargar_subida(archivo(csv_bytes(df), "faltan.csv"), origen=cfg.ORIGEN_SINTETICO)
    assert not datos.carga.valido
    assert "Faltan columnas" in " ".join(datos.carga.validacion.errores)


def test_fechas_invalidas():
    df = df_sintetico().astype({cfg.COL_FECHA_SOLICITUD: str})
    df.loc[3, cfg.COL_FECHA_SOLICITUD] = "31-31-2025"
    datos = sv.cargar_subida(archivo(csv_bytes(df), "fechas.csv"), origen=cfg.ORIGEN_SINTETICO)
    assert not datos.carga.valido
    assert "formato incorrecto" in " ".join(datos.carga.validacion.errores)


def test_registros_duplicados():
    df = df_sintetico()
    df = pd.concat([df, df.iloc[[0, 1]]], ignore_index=True)
    datos = sv.cargar_subida(archivo(csv_bytes(df), "dup.csv"), origen=cfg.ORIGEN_SINTETICO)
    assert not datos.carga.valido
    assert "ID repetido" in " ".join(datos.carga.validacion.errores)


# ------------------------------------------------------------ Privacidad
def test_datos_personales_se_descartan_y_no_aparecen_en_ninguna_salida():
    datos = sv.cargar_subida(archivo(csv_bytes(df_con_datos_personales()), "p.csv"),
                             origen=cfg.ORIGEN_REAL)
    assert datos.carga.valido
    assert "Nombre" not in datos.carga.df.columns
    assert "Teléfono" not in datos.carga.df.columns
    informe, _ = sv.analizar_con_filtros(datos.carga)
    textos = [_textos_de_carga(datos), informe.texto()]
    for a in informe.analisis():
        for t in (a.tabla, a.desglose):
            if t is not None:
                textos.append(t.to_csv())
    assert not any(contiene_marcador(t) for t in textos)


def test_mensajes_de_error_no_exponen_datos_personales():
    df = df_con_datos_personales()
    df.loc[0, cfg.COL_AREA] = "Area inexistente"
    df.loc[1, cfg.COL_RESPONSABLE] = ""
    datos = sv.cargar_subida(archivo(csv_bytes(df), "p.csv"), origen=cfg.ORIGEN_REAL)
    assert not datos.carga.valido
    assert not contiene_marcador(_textos_de_carga(datos))


def test_anonimizacion_de_responsables():
    datos = sv.cargar_subida(archivo(csv_bytes(df_con_datos_personales()), "p.csv"),
                             origen=cfg.ORIGEN_SINTETICO)
    r = sv.analizar_con_filtros(datos.carga)[0].responsables
    assert r.disponible
    assert list(r.tabla[cfg.COL_RESPONSABLE]) == [f"Responsable {i}" for i in range(1, 5)]
    assert r.tabla["porcentaje"].sum() == pytest.approx(100)


# ------------------------------------------------------------ Archivos sin fechas
def test_archivo_sin_fechas_permite_analisis_pero_no_entrenar():
    datos = sv.cargar_subida(archivo(xlsx_bytes(df_solo_iaju()), "lista.xlsx"),
                             origen=cfg.ORIGEN_REAL)
    assert datos.carga.valido
    disp = sv.disponibilidad(datos.carga)
    assert disp.analisis["Asistencia"][0]
    assert disp.analisis["Responsables"][0]
    assert disp.analisis["Turnos"][0]
    assert not disp.analisis["Tiempos de espera"][0]
    assert not disp.entrenable and "fechas" in disp.motivo_entrenamiento
    with pytest.raises(ErrorModelo):
        sv.entrenar_en_sesion(datos)
    assert not contiene_marcador(_textos_de_carga(datos))


def test_datos_insuficientes_para_entrenar():
    datos = sv.cargar_subida(archivo(csv_bytes(df_sintetico(n=50)), "poco.csv"),
                             origen=cfg.ORIGEN_SINTETICO)
    assert datos.carga.valido
    motivo = sv.motivo_no_entrenable(datos.carga)
    assert str(cfg.MIN_FILAS_ENTRENAMIENTO) in motivo
    with pytest.raises(ErrorModelo):
        sv.entrenar_en_sesion(datos)


def test_origen_desconocido_permite_analizar_pero_no_entrenar():
    datos = sv.cargar_subida(archivo(csv_bytes(df_sintetico()), "s.csv"))
    assert datos.origen == cfg.ORIGEN_DESCONOCIDO
    assert datos.carga.valido
    informe, _ = sv.analizar_con_filtros(datos.carga)
    assert informe.asistencia.disponible
    assert "DESCONOCIDO" in sv.motivo_no_entrenable(datos.carga)
    with pytest.raises(ErrorModelo, match="DESCONOCIDO"):
        sv.entrenar_en_sesion(datos)


# ------------------------------------------------------------ Análisis y filtros
def test_filtros_no_modifican_los_datos_y_los_porcentajes_son_del_subconjunto():
    carga = sv.cargar_sintetico_incluido().carga
    original = carga.df.copy()
    informe, info = sv.analizar_con_filtros(carga, areas=["Nutrición"], turnos=["Vespertino"])
    pd.testing.assert_frame_equal(carga.df, original)
    esperado = ((original[cfg.COL_AREA] == "Nutrición")
                & (original[cfg.COL_TURNO] == "Vespertino")).sum()
    assert info.activo and info.n_filtradas == esperado and info.n_total == 1060
    con_asistencia = ((original[cfg.COL_AREA] == "Nutrición")
                      & (original[cfg.COL_TURNO] == "Vespertino")
                      & original[cfg.COL_ASISTENCIA].notna()).sum()
    assert informe.asistencia.resumen["n_con_dato"] == con_asistencia
    assert informe.asistencia.tabla["porcentaje"].sum() == pytest.approx(100)
    t = informe.turnos.tabla.set_index(cfg.COL_TURNO)
    assert t.loc["Vespertino", "solicitudes"] == esperado
    assert t.loc["Matutino", "solicitudes"] == 0


def test_filtro_con_todas_las_opciones_equivale_a_sin_filtro():
    carga = sv.cargar_sintetico_incluido().carga
    _, info = sv.analizar_con_filtros(carga, areas=list(cfg.AREAS), turnos=list(cfg.TURNOS))
    assert not info.activo and info.n_filtradas == 1060


def test_analisis_sin_registros_disponibles_no_falla():
    carga = sv.cargar_sintetico_incluido().carga
    informe, info = sv.analizar_con_filtros(carga, areas=[], turnos=None)
    assert info.activo and info.n_filtradas == 0
    for a in informe.analisis():
        assert not a.disponible and a.motivo
    assert sv.grupos_con_pocos_casos(informe) == []
    assert gr.grafica_espera(informe.espera.tabla) is None
    assert gr.grafica_categorias(informe.asistencia.tabla, cfg.COL_ASISTENCIA, "x") is None


def test_espera_resultados_generales_y_tamano_de_muestra():
    carga = sv.cargar_sintetico_incluido().carga
    informe, _ = sv.analizar_con_filtros(carga)
    t = informe.espera.tabla
    general = t[(t[cfg.COL_AREA] == TODAS_LAS_AREAS) & (t[cfg.COL_TURNO] == TODOS_LOS_TURNOS)].iloc[0]
    esperas = carga.df[cfg.COL_ESPERA].dropna()   # las pendientes no tienen espera
    assert general["n"] == len(esperas)
    assert general["promedio"] == pytest.approx(esperas.mean())
    assert general["mediana"] == pytest.approx(esperas.median())
    assert general["minimo"] == esperas.min() and general["maximo"] == esperas.max()


def test_grupos_con_pocos_casos_se_informan():
    df = df_sintetico(n=300)
    df = pd.concat([df[df[cfg.COL_AREA] != "Nutrición"],
                    df[df[cfg.COL_AREA] == "Nutrición"].head(4)], ignore_index=True)
    datos = sv.cargar_subida(archivo(csv_bytes(df), "pocos.csv"), origen=cfg.ORIGEN_SINTETICO)
    informe, _ = sv.analizar_con_filtros(datos.carga)
    pocos = sv.grupos_con_pocos_casos(informe)
    assert any(p.startswith("Nutrición") for p in pocos)


def test_graficas_se_generan_con_datos_validos():
    informe, _ = sv.analizar_con_filtros(sv.cargar_sintetico_incluido().carga)
    figuras = [
        gr.grafica_categorias(informe.asistencia.tabla, cfg.COL_ASISTENCIA, "A", gr.COLORES_ASISTENCIA),
        gr.grafica_categorias(informe.responsables.tabla, cfg.COL_RESPONSABLE, "R"),
        gr.grafica_categorias(informe.turnos.tabla, cfg.COL_TURNO, "T", gr.COLORES_TURNO),
        gr.grafica_turnos_por_area(informe.turnos.desglose),
        gr.grafica_espera(informe.espera.tabla, "mediana"),
        gr.grafica_espera(informe.espera.tabla, "promedio"),
        gr.grafica_mae({"mae_baseline": 4.53, "mae_modelo": 4.2191}),
    ]
    assert all(f is not None for f in figuras)
    for f in figuras:
        gr.cerrar(f)
    assert gr.grafica_mae({}) is None


# ------------------------------------------------------------ Modelo y predicción
def test_modelo_distribuido_se_carga_y_coincide_con_sus_metadatos():
    estado = sv.estado_modelo_distribuido()
    assert estado.disponible, estado.error
    meta = json.loads(cfg.METADATA_PATH.read_text(encoding="utf-8"))
    m = estado.modelo
    assert m.origen == meta["origen_de_los_datos"] == cfg.ORIGEN_SINTETICO
    assert m.metodo == meta["metodo_elegido"] == METODO_MEDIANA_AT
    assert m.features == meta["variables_predictoras"] == [cfg.COL_AREA, cfg.COL_TURNO]
    assert m.metricas == meta["metricas_evaluacion_temporal"]


@pytest.mark.parametrize("area,turno", COMBOS)
def test_prediccion_seis_combinaciones(area, turno):
    m = sv.estado_modelo_distribuido().modelo
    p = m.predecir(area, turno)
    assert isinstance(p.dias_estimados, int) and p.dias_estimados >= 0
    assert p.rango_min <= p.dias_estimados <= p.rango_max
    assert p.origen == cfg.ORIGEN_SINTETICO
    assert cfg.AVISO_SINTETICO in p.avisos


def test_ejemplo_de_referencia_nutricion_matutino():
    p = sv.estado_modelo_distribuido().modelo.predecir("Nutrición", "Matutino")
    assert (p.dias_estimados, p.rango_min, p.rango_max) == (7, 5, 13)


def test_modelo_inexistente(tmp_path):
    estado = sv.estado_modelo_distribuido(tmp_path / "no_existe.joblib")
    assert not estado.disponible and estado.modelo is None
    assert "entren" in estado.error.lower()


@pytest.mark.parametrize("contenido", [
    {"version": 999, "features": ["area", "turno"], "origen": "sintetico"},
    {"version": 1, "features": ["area", "turno", "responsable"], "origen": "sintetico"},
    {"version": 1, "features": ["area", "turno"], "origen": "desconocido"},
    ["no", "es", "un", "diccionario"],
])
def test_modelo_incompatible(tmp_path, contenido):
    ruta = tmp_path / "incompatible.joblib"
    joblib.dump(contenido, ruta)
    estado = sv.estado_modelo_distribuido(ruta)
    assert not estado.disponible and estado.error


def test_modelo_danado(tmp_path):
    ruta = tmp_path / "danado.joblib"
    ruta.write_bytes(b"no es un modelo")
    estado = sv.estado_modelo_distribuido(ruta)
    assert not estado.disponible and "vuelva a entrenarlo" in estado.error


def test_regenerar_modelo_reproduce_las_metricas_registradas(tmp_path):
    ruta = tmp_path / "m.joblib"
    resultado = sv.regenerar_modelo_distribuido(ruta_modelo=ruta)
    meta = json.loads(cfg.METADATA_PATH.read_text(encoding="utf-8"))
    for clave in ("mae_baseline", "mae_modelo", "metodo_elegido", "cobertura_rango_prueba",
                  "n_entrenamiento", "n_prueba", "n_purgadas", "fecha_corte"):
        assert resultado.metricas[clave] == meta["metricas_evaluacion_temporal"][clave]
    assert sv.estado_modelo_distribuido(ruta).disponible


def test_entrenar_en_sesion_no_sobrescribe_el_modelo_distribuido(tmp_path):
    marca = cfg.MODEL_PATH.stat().st_mtime_ns
    meta = cfg.METADATA_PATH.read_bytes()
    datos = sv.cargar_subida(archivo(csv_bytes(df_con_datos_personales(n=500)), "real.csv"),
                             origen=cfg.ORIGEN_REAL)
    resultado = sv.entrenar_en_sesion(datos)
    assert resultado.modelo.origen == cfg.ORIGEN_REAL
    assert resultado.modelo.features == [cfg.COL_AREA, cfg.COL_TURNO]
    assert cfg.MODEL_PATH.stat().st_mtime_ns == marca
    assert cfg.METADATA_PATH.read_bytes() == meta
    assert resultado.metricas["metodo_elegido"] in (METODO_MODELO, "baseline_mediana_por_area")


# ------------------------------------------------------------ Separación de orígenes
def test_separacion_origen_modelo_y_origen_datos():
    aviso = sv.AVISO_MODELO_SINTETICO_CON_DATOS_NO_SINTETICOS
    assert aviso in sv.avisos_origenes(cfg.ORIGEN_REAL, cfg.ORIGEN_SINTETICO, sv.MODELO_DISTRIBUIDO)
    assert aviso in sv.avisos_origenes(cfg.ORIGEN_DESCONOCIDO, cfg.ORIGEN_SINTETICO,
                                       sv.MODELO_DISTRIBUIDO)
    assert sv.avisos_origenes(cfg.ORIGEN_SINTETICO, cfg.ORIGEN_SINTETICO,
                              sv.MODELO_DISTRIBUIDO) == []
    sesion = sv.avisos_origenes(cfg.ORIGEN_REAL, cfg.ORIGEN_REAL, sv.MODELO_SESION)
    assert sv.AVISO_MODELO_SESION in sesion and aviso not in sesion


def test_tabla_metricas_compara_baseline_y_gradient_boosting():
    m = sv.estado_modelo_distribuido().modelo.metricas
    t = sv.tabla_metricas(m)
    # Ahora se comparan tres métodos (se agregó la mediana por área y turno)
    assert list(t["MAE (días)"]) == [m["mae_baseline"], m["mae_mediana_area_turno"], m["mae_modelo"]]
    assert list(t["Elegido"]) == ["No", "Sí", "No"]
    assert sv.tabla_metricas({}).empty
