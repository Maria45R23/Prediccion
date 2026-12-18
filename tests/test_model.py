"""Pruebas del predictor de tiempo de espera (Etapa 4).

Todo se hace con datos SINTÉTICOS. Cuando una prueba usa origen "real" es solo
para comprobar que el código acepta esa declaración; los datos siguen siendo
ficticios y no representan al IAJU.
"""
import json
import os
import subprocess
import sys

import joblib
import numpy as np
import pandas as pd

import config as cfg
from src.loader import cargar_archivo
from src.model import (
    FEATURES,
    METODO_BASE,
    METODO_MODELO,
    ErrorModelo,
    ModeloEspera,
    ajustar_modelo_ml,
    calcular_medianas_area,
    cargar_modelo,
    elegir_metodo,
    entrenar,
    entrenar_con_dataframe,
    guardar_modelo,
    preparar_datos,
    separar_temporal,
    _verificar_sin_fuga,
)
from src.synthetic import generar_datos_sinteticos, guardar_csv

FS, FA, ESP = cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION, cfg.COL_ESPERA
COMBOS = [(a, t) for a in cfg.AREAS for t in cfg.TURNOS]
_CACHE = {}


def _df(n=600, semilla=1):
    return generar_datos_sinteticos(n=n, semilla=semilla)


def _resultado():
    """Entrena una sola vez con datos sintéticos (para acelerar las pruebas)."""
    if "r" not in _CACHE:
        _CACHE["r"] = entrenar_con_dataframe(_df(), cfg.ORIGEN_SINTETICO)
    return _CACHE["r"]


def _error(funcion, *args, **kwargs) -> str:
    """Devuelve el mensaje de ErrorModelo; falla si no se lanza."""
    try:
        funcion(*args, **kwargs)
    except ErrorModelo as e:
        return str(e)
    raise AssertionError("Se esperaba ErrorModelo y no se lanzó.")


def _con_espera(df, dias):
    """Reemplaza la espera y recalcula la fecha de atención (coherente)."""
    df = df.copy()
    df[ESP] = np.asarray(dias)
    df[FA] = df[FS] + pd.to_timedelta(df[ESP], unit="D")
    return df


# ====================================================== entrenamiento
def test_entrenamiento_correcto():
    r = _resultado()
    m = r.metricas
    assert m["metodo_elegido"] in (METODO_BASE, METODO_MODELO)
    assert m["mae_baseline"] >= 0 and m["mae_modelo"] >= 0
    assert m["n_entrenamiento"] > 0 and m["n_prueba"] > 0
    d = preparar_datos(_df())
    assert m["n_entrenamiento"] + m["n_prueba"] + m["n_purgadas"] == len(d)
    assert r.modelo.origen == cfg.ORIGEN_SINTETICO
    assert r.modelo.features == ["area", "turno"]


def test_entrenamiento_es_reproducible():
    otra = entrenar_con_dataframe(_df(), cfg.ORIGEN_SINTETICO)
    assert otra.metricas == _resultado().metricas
    for a, t in COMBOS:
        assert otra.modelo.predecir(a, t).dias_exactos == _resultado().modelo.predecir(a, t).dias_exactos


def test_entrenar_desde_el_cargador_y_guardar(tmp_path):
    ruta_csv = guardar_csv(_df(), tmp_path / "s.csv")
    carga = cargar_archivo(ruta_csv, origen_datos=cfg.ORIGEN_SINTETICO)
    ruta_modelo = tmp_path / "modelos" / "m.joblib"
    r = entrenar(carga, guardar=True, ruta_modelo=ruta_modelo)
    assert ruta_modelo.is_file()
    assert (tmp_path / "modelos" / "m_meta.json").is_file()
    assert r.modelo.origen == cfg.ORIGEN_SINTETICO


# ====================================================== origen
def test_rechaza_origen_desconocido_en_entrenar_con_dataframe():
    assert "DESCONOCIDO" in _error(entrenar_con_dataframe, _df(), cfg.ORIGEN_DESCONOCIDO)


def test_rechaza_origen_invalido():
    assert "no válido" in _error(entrenar_con_dataframe, _df(), "otro")


def test_rechaza_archivo_cargado_sin_declarar_origen(tmp_path):
    ruta_csv = guardar_csv(_df(), tmp_path / "s.csv")
    carga = cargar_archivo(ruta_csv)  # origen por defecto: desconocido
    ruta_modelo = tmp_path / "m.joblib"
    assert "DESCONOCIDO" in _error(entrenar, carga, ruta_modelo=ruta_modelo)
    assert not ruta_modelo.exists()  # no se guardó nada


def test_acepta_origen_real_declarado_explicitamente():
    # Datos ficticios usados solo para probar que la declaración "real" se acepta
    r = entrenar_con_dataframe(_df(), cfg.ORIGEN_REAL)
    assert r.modelo.origen == cfg.ORIGEN_REAL
    informe = r.informe()
    assert "Origen de los datos: REAL" in informe
    assert cfg.AVISO_SINTETICO not in informe       # no se etiqueta como ficticio
    assert cfg.AVISO_NO_VALIDADO in informe         # pero tampoco como validado


# ====================================================== otros rechazos
def test_rechaza_archivo_sin_fechas(tmp_path):
    df = _df(n=200)[["turno", "asistencia", "responsable"]]
    df.to_csv(tmp_path / "iaju.csv", index=False, encoding="utf-8-sig")
    carga = cargar_archivo(tmp_path / "iaju.csv", origen_datos=cfg.ORIGEN_SINTETICO)
    assert "sin fechas" in _error(entrenar, carga, guardar=False)


def test_rechaza_archivo_invalido(tmp_path):
    df = _df(n=200)
    df.loc[0, "turno"] = "Nocturno"
    df.to_csv(tmp_path / "mal.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    carga = cargar_archivo(tmp_path / "mal.csv", origen_datos=cfg.ORIGEN_SINTETICO)
    assert "no es válido" in _error(entrenar, carga, guardar=False)


def test_rechaza_pocos_registros(tmp_path):
    ruta_csv = guardar_csv(_df(n=60), tmp_path / "poco.csv")
    carga = cargar_archivo(ruta_csv, origen_datos=cfg.ORIGEN_SINTETICO)
    assert "al menos" in _error(entrenar, carga, guardar=False)


def test_rechaza_si_falta_un_area():
    df = _df(n=800)
    sin_psicologia = df[df[cfg.COL_AREA] != "Psicología"]
    assert "Psicología" in _error(entrenar_con_dataframe, sin_psicologia, cfg.ORIGEN_SINTETICO)


# ====================================================== ausencia de fuga
def test_los_predictores_son_solo_area_y_turno():
    assert FEATURES == ["area", "turno"]
    assert not set(FEATURES) & set(cfg.COLUMNAS_PROHIBIDAS_COMO_PREDICTORAS)
    assert "id_solicitud" not in FEATURES and "responsable" not in FEATURES
    d = preparar_datos(_df())
    modelo_ml = ajustar_modelo_ml(separar_temporal(d)[0])
    assert list(modelo_ml.feature_names_in_) == ["area", "turno"]


def test_variables_prohibidas_son_rechazadas():
    for prohibida in cfg.COLUMNAS_PROHIBIDAS_COMO_PREDICTORAS:
        assert "Fuga" in _error(_verificar_sin_fuga, ["area", prohibida])


def test_preparar_datos_descarta_columnas_no_necesarias():
    df = _df()
    df["campo_personal"] = "dato-X"  # simula una columna que nunca debe usarse
    d = preparar_datos(df)
    assert set(d.columns) == {"area", "turno", FS, FA, ESP}


def test_separacion_temporal_sin_fuga():
    d = preparar_datos(_df())
    entrenamiento, prueba, corte, n_purgadas = separar_temporal(d)
    # 1) todo el entrenamiento es anterior a la prueba
    assert entrenamiento[FS].max() < prueba[FS].min()
    # 2) PURGA: nada del entrenamiento se atiende en o después del corte
    assert entrenamiento[FA].max() < corte
    assert prueba[FS].min() >= corte
    # 3) hubo solicitudes excluidas por la purga y la cuenta cuadra
    assert n_purgadas > 0
    assert len(entrenamiento) + len(prueba) + n_purgadas == len(d)
    # 4) sin filas repetidas entre entrenamiento y prueba
    assert not set(entrenamiento.index) & set(prueba.index)
    # 5) la prueba es aproximadamente el 20 % más reciente
    assert abs(len(prueba) / len(d) - cfg.TEST_FRACTION) < 0.05


def test_resultados_no_dependen_de_responsable_asistencia_id_ni_extras():
    base = _df()
    rng = np.random.default_rng(0)
    alterado = base.copy()
    alterado["responsable"] = rng.permutation(alterado["responsable"].to_numpy())
    alterado["asistencia"] = rng.permutation(alterado["asistencia"].to_numpy())
    alterado["id_solicitud"] = alterado["id_solicitud"].iloc[::-1].to_numpy()
    alterado["campo_personal"] = "dato-X"
    r1 = _resultado()
    r2 = entrenar_con_dataframe(alterado, cfg.ORIGEN_SINTETICO)
    assert r1.metricas == r2.metricas
    for a, t in COMBOS:
        assert r1.modelo.predecir(a, t).dias_exactos == r2.modelo.predecir(a, t).dias_exactos


# ====================================================== modelo vs baseline
def test_baseline_se_calcula_con_la_mediana_por_area_del_entrenamiento():
    d = preparar_datos(_df())
    entrenamiento, prueba, _, _ = separar_temporal(d)
    medianas = calcular_medianas_area(entrenamiento)
    esperado = float(np.mean(np.abs(prueba[ESP] - prueba["area"].map(medianas))))
    assert _resultado().metricas["mae_baseline"] == round(esperado, 4)


def test_elegir_metodo_automatico():
    assert elegir_metodo(5.0, 4.0) == METODO_MODELO
    assert elegir_metodo(4.0, 5.0) == METODO_BASE
    assert elegir_metodo(4.0, 4.0) == METODO_BASE   # empate: se usa la base


def test_metodo_elegido_es_el_de_menor_mae():
    m = _resultado().metricas
    esperado = METODO_MODELO if m["mae_modelo"] < m["mae_baseline"] else METODO_BASE
    assert m["metodo_elegido"] == esperado
    assert _resultado().modelo.metodo == esperado
    # La mejora se calcula con los MAE sin redondear; las métricas se guardan redondeadas
    assert abs(m["mejora_del_modelo_vs_base_dias"] - (m["mae_baseline"] - m["mae_modelo"])) < 2e-4


def test_usa_la_base_cuando_el_modelo_no_la_supera():
    # La espera depende solo del área: la base acierta exacto (MAE 0) y no se puede superar
    df = _df()
    dias = df["area"].map({"Nutrición": 7, "Fisioterapia": 14, "Psicología": 21})
    r = entrenar_con_dataframe(_con_espera(df, dias), cfg.ORIGEN_SINTETICO)
    assert r.metricas["mae_baseline"] == 0
    assert r.metricas["metodo_elegido"] == METODO_BASE
    assert r.modelo.modelo_ml is None
    assert r.modelo.predecir("Psicología", "Matutino").dias_estimados == 21


def test_usa_el_modelo_cuando_supera_a_la_base():
    # La espera depende solo del turno (con ruido, como en datos reales): la base
    # por área falla y el modelo acierta. Se usa ruido porque con datos exactos y
    # sin ninguna variación el Gradient Boosting de error absoluto no aprende, y en
    # ese caso la selección automática correctamente se queda con la base.
    df = _df()
    ruido = np.random.default_rng(7).lognormal(0, 0.1, len(df))
    dias = np.maximum(1, np.round(np.where(df["turno"] == "Matutino", 5, 40) * ruido))
    r = entrenar_con_dataframe(_con_espera(df, dias), cfg.ORIGEN_SINTETICO)
    assert r.metricas["mae_modelo"] < r.metricas["mae_baseline"]
    assert r.metricas["metodo_elegido"] == METODO_MODELO
    assert r.modelo.modelo_ml is not None
    assert r.modelo.predecir("Nutrición", "Vespertino").dias_estimados > \
        r.modelo.predecir("Nutrición", "Matutino").dias_estimados


# ====================================================== predicción
def test_prediccion_con_todas_las_areas_y_turnos_permitidos():
    modelo = _resultado().modelo
    for area, turno in COMBOS:
        p = modelo.predecir(area, turno)
        assert (p.area, p.turno) == (area, turno)
        assert isinstance(p.dias_estimados, int) and p.dias_estimados >= 0
        assert p.rango_min <= p.dias_estimados <= p.rango_max
        assert "Estimación de espera" in p.texto()


def test_prediccion_rechaza_valores_invalidos():
    modelo = _resultado().modelo
    invalidos = [("Cardiología", "Matutino"), ("Nutrición", "Nocturno"),
                 ("", "Matutino"), ("Nutrición", ""), (None, "Matutino"),
                 ("Nutrición", None), (7, "Matutino"), ("nutrición", "Matutino"),
                 ("Nutrición", "matutino")]
    for area, turno in invalidos:
        _error(modelo.predecir, area, turno)


def test_mensaje_de_error_sugiere_la_correccion():
    texto = _error(_resultado().modelo.predecir, "Nutricion", "Matutino")
    assert "'area'" in texto and "Valores permitidos" in texto and "'Nutrición'" in texto


# ====================================================== rango orientativo
def test_rango_corresponde_a_los_percentiles_de_las_esperas():
    modelo = _resultado().modelo
    d = preparar_datos(_df())
    for (a, t), g in d.groupby(["area", "turno"]):
        p10, p90 = np.percentile(g[ESP], [10, 90])
        guardado = modelo.rangos_area_turno[f"{a}|{t}"]
        assert guardado["min"] == int(max(0, np.floor(p10)))
        assert guardado["max"] == int(np.ceil(p90))
        assert guardado["n"] == len(g)
    for a, g in d.groupby("area"):
        p10, p90 = np.percentile(g[ESP], [10, 90])
        assert modelo.rangos_area[a]["min"] == int(max(0, np.floor(p10)))
        assert modelo.rangos_area[a]["max"] == int(np.ceil(p90))


def test_rango_es_mas_amplio_donde_hay_mas_espera():
    modelo = _resultado().modelo
    ancho = lambda a: (lambda p: p.rango_max - p.rango_min)(modelo.predecir(a, "Matutino"))
    assert ancho("Psicología") > ancho("Nutrición")


def test_rango_usa_el_area_si_el_grupo_tiene_pocos_casos():
    m = ModeloEspera(
        metodo=METODO_MODELO, origen=cfg.ORIGEN_SINTETICO, medianas_area={},
        rangos_area={"Nutrición": {"min": 1, "max": 9, "n": 80}},
        rangos_area_turno={"Nutrición|Matutino": {"min": 3, "max": 4, "n": 3}},
    )
    assert m._rango("Nutrición", "Matutino") == {"min": 1, "max": 9, "n": 80}
    m.rangos_area_turno["Nutrición|Matutino"]["n"] = 50
    assert m._rango("Nutrición", "Matutino")["min"] == 3


def test_cobertura_del_rango_en_la_prueba_esta_registrada():
    c = _resultado().metricas["cobertura_rango_prueba"]
    assert 0.5 <= c <= 1.0   # rango nominal del 80 %; solo se verifica que sea razonable


# ====================================================== guardar y cargar
def test_guardar_y_cargar_modelo(tmp_path):
    original = _resultado().modelo
    ruta_modelo, ruta_meta = guardar_modelo(original, tmp_path / "m.joblib")
    assert ruta_modelo.is_file() and ruta_meta.is_file()
    assert isinstance(joblib.load(ruta_modelo), dict)   # sin clases propias en el archivo

    cargado = cargar_modelo(ruta_modelo)
    assert (cargado.metodo, cargado.origen) == (original.metodo, original.origen)
    assert cargado.metricas == original.metricas
    for area, turno in COMBOS:
        a, b = original.predecir(area, turno), cargado.predecir(area, turno)
        assert (a.dias_exactos, a.rango_min, a.rango_max) == (b.dias_exactos, b.rango_min, b.rango_max)


def test_metadatos_legibles_y_con_aviso_de_datos_ficticios(tmp_path):
    _, ruta_meta = guardar_modelo(_resultado().modelo, tmp_path / "m.joblib")
    meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
    assert meta["origen_de_los_datos"] == cfg.ORIGEN_SINTETICO
    assert meta["variables_predictoras"] == ["area", "turno"]
    assert cfg.AVISO_SINTETICO in meta["avisos"] and cfg.AVISO_NO_VALIDADO in meta["avisos"]
    assert "mae_baseline" in meta["metricas_evaluacion_temporal"]


def test_cargar_modelo_inexistente_o_danado(tmp_path):
    assert "entrenar" in _error(cargar_modelo, tmp_path / "no_existe.joblib")
    roto = tmp_path / "roto.joblib"
    roto.write_bytes(b"esto no es un modelo")
    _error(cargar_modelo, roto)
    ajeno = tmp_path / "ajeno.joblib"
    joblib.dump({"version": 999}, ajeno)
    assert "formato desconocido" in _error(cargar_modelo, ajeno)


def test_cargar_modelo_con_variables_distintas_a_la_configuracion(tmp_path):
    artefacto = _resultado().modelo.a_diccionario()
    artefacto["features"] = ["area"]
    ruta = tmp_path / "otras.joblib"
    joblib.dump(artefacto, ruta)
    assert "otras variables" in _error(cargar_modelo, ruta)


# ====================================================== avisos de datos ficticios
def test_avisos_de_datos_sinteticos_en_prediccion_e_informe():
    r = _resultado()
    p = r.modelo.predecir("Fisioterapia", "Vespertino")
    assert cfg.AVISO_SINTETICO in p.avisos and cfg.AVISO_NO_VALIDADO in p.avisos
    assert cfg.AVISO_SINTETICO in p.texto_completo()
    informe = r.informe()
    assert "SINTÉTICO" in informe and cfg.AVISO_SINTETICO in informe
    assert "NO son resultados del IAJU" in informe


# ====================================================== línea de comandos
def _cli(*argumentos):
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "src.model", *argumentos],
                       cwd=cfg.BASE_DIR, env=entorno, capture_output=True,
                       text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def test_cli_entrenar_sin_origen_se_rechaza(tmp_path):
    codigo, _, err = _cli("entrenar", "--modelo", str(tmp_path / "m.joblib"))
    assert codigo == 1 and "DESCONOCIDO" in err
    assert not (tmp_path / "m.joblib").exists()


def test_cli_entrenar_y_predecir(tmp_path):
    ruta_csv = guardar_csv(_df(), tmp_path / "s.csv")
    ruta_modelo = tmp_path / "m.joblib"
    codigo, salida, _ = _cli("entrenar", "--archivo", str(ruta_csv), "--origen",
                             "sintetico", "--modelo", str(ruta_modelo))
    assert codigo == 0 and "SINTÉTICO" in salida and "MAE" in salida
    assert ruta_modelo.is_file()

    codigo, salida, _ = _cli("predecir", "--area", "Psicología", "--turno", "Matutino",
                             "--modelo", str(ruta_modelo))
    assert codigo == 0 and "Estimación de espera" in salida and "DATOS FICTICIOS" in salida


def test_cli_predecir_rechaza_valores_invalidos_y_modelo_ausente(tmp_path):
    codigo, _, err = _cli("predecir", "--area", "Cardiología", "--turno", "Matutino",
                          "--modelo", str(tmp_path / "no_existe.joblib"))
    assert codigo == 1 and "ERROR" in err
    ruta_modelo = tmp_path / "m.joblib"
    guardar_modelo(_resultado().modelo, ruta_modelo)
    codigo, _, err = _cli("predecir", "--area", "Cardiología", "--turno", "Matutino",
                          "--modelo", str(ruta_modelo))
    assert codigo == 1 and "Valor no permitido" in err
