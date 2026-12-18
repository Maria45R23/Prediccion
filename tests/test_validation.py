"""Pruebas de validación y carga de archivos (Etapa 3).

Solo se usan datos sintéticos y textos neutros ("dato-A", "dato-B") para
probar que las columnas personales se descartan. No hay nombres ni teléfonos.
"""
import io
import os
import subprocess
import sys

import pandas as pd
import pytest

import config as cfg
from src.loader import cargar_archivo, cargar_sinteticos
from src.synthetic import generar_datos_sinteticos, guardar_csv
from src.validation import (
    COLUMNAS_CONOCIDAS,
    TIPO_HISTORICO,
    TIPO_INVALIDO,
    TIPO_SOLO_IAJU,
    es_columna_personal,
    parsear_fechas,
    validar_dataframe,
)

FS, FA = cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION


def _base(n=200, semilla=1):
    return generar_datos_sinteticos(n=n, semilla=semilla)


def _errores(res):
    return " | ".join(res.errores)


def _escribir_csv(df, ruta, **kw):
    df.to_csv(ruta, index=False, encoding=kw.pop("encoding", "utf-8-sig"),
              date_format="%Y-%m-%d", **kw)
    return ruta


# ======================================================== validación
def test_datos_sinteticos_son_validos():
    res = validar_dataframe(_base())
    assert res.es_valido and res.errores == []
    assert res.tipo == TIPO_HISTORICO
    assert res.n_filas_entrenables == 200
    assert res.apto_entrenamiento


def test_no_modifica_el_dataframe_recibido():
    df = _base()
    copia = df.copy()
    validar_dataframe(df)
    pd.testing.assert_frame_equal(df, copia)


def test_columna_faltante():
    res = validar_dataframe(_base().drop(columns=["turno"]))
    assert not res.es_valido and res.tipo == TIPO_INVALIDO
    assert "turno" in _errores(res)


def test_una_sola_fecha_es_invalido():
    df = _base().drop(columns=[FA, cfg.COL_ESPERA])
    res = validar_dataframe(df)
    assert not res.es_valido
    assert FA in _errores(res)


def test_valor_no_permitido_indica_columna_valor_y_fila():
    df = _base()
    df.loc[0, "turno"] = "Nocturno"
    res = validar_dataframe(df)
    texto = _errores(res)
    assert not res.es_valido
    assert "turno" in texto and "Nocturno" in texto and "fila 2" in texto


def test_sugiere_correccion_por_mayusculas_y_acentos():
    df = _base()
    df.loc[3, "turno"] = "matutino"
    df.loc[4, "asistencia"] = "Asistio"
    texto = _errores(validar_dataframe(df))
    assert "'Matutino'" in texto and "'Asistió'" in texto


def test_valor_vacio_en_area():
    df = _base()
    df.loc[4, "area"] = None
    texto = _errores(validar_dataframe(df))
    assert "area" in texto and "vacío" in texto and "fila 6" in texto


def test_id_repetido():
    df = _base()
    df.loc[1, cfg.COL_ID] = df.loc[0, cfg.COL_ID]
    assert "repetido" in _errores(validar_dataframe(df))


def test_fecha_con_formato_incorrecto():
    df = _base()
    for c in (FS, FA):
        df[c] = df[c].dt.strftime("%Y-%m-%d")
    df.loc[5, FS] = "ayer"
    texto = _errores(validar_dataframe(df))
    assert FS in texto and "ayer" in texto and "AAAA-MM-DD" in texto


def test_fechas_en_texto_dia_mes_anio_son_validas():
    df = _base()
    for c in (FS, FA):
        df[c] = df[c].dt.strftime("%d/%m/%Y")
    assert validar_dataframe(df).es_valido


def test_atencion_anterior_a_solicitud():
    df = _base().drop(columns=[cfg.COL_ESPERA])
    df.loc[0, FA] = df.loc[0, FS] - pd.Timedelta(days=3)
    texto = _errores(validar_dataframe(df))
    assert "anterior" in texto and "fila 2" in texto


def test_anio_fuera_de_rango():
    df = _base().drop(columns=[cfg.COL_ESPERA])
    for c in (FS, FA):
        df[c] = df[c].dt.strftime("%Y-%m-%d")
    df.loc[0, FS] = "1925-01-10"
    df.loc[0, FA] = "1925-01-20"
    assert "fuera del rango" in _errores(validar_dataframe(df))


def test_espera_inconsistente_con_las_fechas():
    df = _base()
    df.loc[0, cfg.COL_ESPERA] = 999
    assert cfg.COL_ESPERA in _errores(validar_dataframe(df))


def test_solicitudes_pendientes_son_advertencia_no_error():
    df = _base()
    df.loc[:9, FA] = pd.NaT
    df.loc[:9, cfg.COL_ESPERA] = None
    df.loc[:9, "asistencia"] = None
    res = validar_dataframe(df)
    assert res.es_valido
    assert res.n_filas_entrenables == 190
    assert any("pendientes" in a for a in res.advertencias)


def test_asistencia_vacia_con_fecha_de_atencion_es_error():
    df = _base()
    df.loc[2, "asistencia"] = None
    assert "asistencia" in _errores(validar_dataframe(df))


def test_pocos_registros_no_son_aptos_para_entrenar():
    res = validar_dataframe(_base(n=30))
    assert res.es_valido and not res.apto_entrenamiento
    assert any("al menos" in a for a in res.advertencias)


def test_solo_columnas_iaju_es_valido_pero_no_apto():
    df = _base()[["turno", "asistencia", "responsable"]]
    res = validar_dataframe(df)
    assert res.es_valido and res.tipo == TIPO_SOLO_IAJU
    assert not res.apto_entrenamiento
    assert any("entrenar" in a for a in res.advertencias)


def test_solo_columnas_iaju_tambien_valida_valores():
    df = _base()[["turno", "asistencia", "responsable"]].copy()
    df.loc[0, "turno"] = "Nocturno"
    assert "turno" in _errores(validar_dataframe(df))


def test_archivo_sin_filas():
    res = validar_dataframe(_base().iloc[0:0])
    assert not res.es_valido and "no contiene filas" in _errores(res)


def test_parsear_fechas_formatos_y_invalidas():
    serie = pd.Series(["2025-03-04", "04/03/2025", None, "x", 45000], dtype=object)
    fechas, invalidas = parsear_fechas(serie)
    assert fechas[0] == pd.Timestamp(2025, 3, 4)
    assert fechas[1] == pd.Timestamp(2025, 3, 4)   # DD/MM/AAAA: 4 de marzo
    assert pd.isna(fechas[2]) and not invalidas[2]  # vacío no es inválido
    assert invalidas.tolist() == [False, False, False, True, True]


def test_es_columna_personal():
    for nombre in ("Nombre", "Teléfono", "Telefono", "TELÉFONO", "Nombre completo"):
        assert es_columna_personal(nombre)
    for nombre in ("Turno", "Asistencia", "Responsable de atención", "area"):
        assert not es_columna_personal(nombre)


# ============================================================ carga
def test_sinteticos_son_compatibles_con_el_cargador(tmp_path):
    df = _base()
    ruta = guardar_csv(df, tmp_path / "sint.csv")
    res = cargar_archivo(ruta, origen_datos=cfg.ORIGEN_SINTETICO)
    assert res.valido and res.apto_entrenamiento
    assert res.validacion.tipo == TIPO_HISTORICO
    assert res.origen == cfg.ORIGEN_SINTETICO
    assert cfg.AVISO_SINTETICO in res.informe()
    pd.testing.assert_frame_equal(df, res.df, check_dtype=False)


def test_cargar_sinteticos_sin_archivo(tmp_path):
    res = cargar_sinteticos(tmp_path / "no_existe.csv")
    assert not res.valido and "python -m src.synthetic" in _errores(res.validacion)


def test_descarta_columnas_personales_y_reconoce_nombres_del_iaju(tmp_path):
    base = _base(n=20)
    df = pd.DataFrame({
        "Nombre": "dato-A",
        "Teléfono": "dato-B",
        "Turno": base["turno"],
        "Asistencia": base["asistencia"],
        "Responsable de atención": base["responsable"],
    })
    res = cargar_archivo(_escribir_csv(df, tmp_path / "iaju.csv"))
    assert res.valido and res.validacion.tipo == TIPO_SOLO_IAJU
    assert set(res.df.columns) == {"turno", "asistencia", "responsable"}
    contenido = res.df.astype(str).to_numpy().ravel().tolist()
    assert not any("dato-A" in v or "dato-B" in v for v in contenido)
    cambios = " ".join(res.cambios)
    assert "Nombre" in cambios and "Teléfono" in cambios
    assert "'Responsable de atención' → 'responsable'" in cambios


def test_solo_iaju_no_inventa_fechas_ni_espera(tmp_path):
    df = _base(n=20)[["turno", "asistencia", "responsable"]]
    res = cargar_archivo(_escribir_csv(df, tmp_path / "iaju.csv"))
    assert res.valido
    assert FS not in res.df.columns and FA not in res.df.columns
    assert cfg.COL_ESPERA not in res.df.columns


def test_calcula_espera_sin_inventar_para_pendientes(tmp_path):
    df = _base().drop(columns=[cfg.COL_ESPERA])
    df.loc[:4, FA] = pd.NaT
    df.loc[:4, "asistencia"] = None
    res = cargar_archivo(_escribir_csv(df, tmp_path / "h.csv"))
    assert res.valido
    assert res.df[cfg.COL_ESPERA].notna().sum() == 195
    assert res.df.loc[:4, cfg.COL_ESPERA].isna().all()
    assert res.df.loc[:4, FA].isna().all()
    assert any("Se calculó" in c for c in res.cambios)


def test_no_modifica_el_archivo_original(tmp_path):
    ruta = _escribir_csv(_base(), tmp_path / "orig.csv")
    antes = ruta.read_bytes()
    cargar_archivo(ruta)
    assert ruta.read_bytes() == antes


def test_csv_latin1_con_punto_y_coma(tmp_path):
    ruta = tmp_path / "excel_es.csv"
    _base().to_csv(ruta, index=False, sep=";", encoding="latin-1",
                   date_format="%Y-%m-%d")
    res = cargar_archivo(ruta)
    assert res.valido, res.validacion.resumen()
    assert "latin-1" in " ".join(res.cambios)


def test_csv_con_error_explica_que_corregir(tmp_path):
    df = _base()
    df.loc[0, "turno"] = "Nocturno"
    res = cargar_archivo(_escribir_csv(df, tmp_path / "mal.csv"))
    assert not res.valido and res.df is not None
    assert "turno" in _errores(res.validacion) and "Nocturno" in _errores(res.validacion)


def test_excel_xlsx(tmp_path):
    pytest.importorskip("openpyxl")
    base = _base(n=50)
    df = base.copy()
    df.insert(0, "Nombre", "dato-A")
    ruta = tmp_path / "datos.xlsx"
    with pd.ExcelWriter(ruta) as w:
        df.to_excel(w, sheet_name="Hoja1", index=False)
        pd.DataFrame({"x": [1]}).to_excel(w, sheet_name="Otra", index=False)
    res = cargar_archivo(ruta)
    assert res.valido, res.validacion.resumen()
    assert "Nombre" not in res.df.columns
    assert any("2 hojas" in c for c in res.cambios)
    pd.testing.assert_frame_equal(base, res.df, check_dtype=False)


def test_objeto_de_archivo_en_memoria(tmp_path):
    ruta = _escribir_csv(_base(n=20), tmp_path / "a.csv")
    res = cargar_archivo(io.BytesIO(ruta.read_bytes()), nombre_archivo="subido.csv")
    assert res.valido and res.nombre_archivo == "subido.csv"


def test_formatos_no_soportados(tmp_path):
    for nombre, esperado in (("datos.txt", "no soportado"), ("viejo.xls", ".xlsx")):
        ruta = tmp_path / nombre
        ruta.write_bytes(b"x")
        res = cargar_archivo(ruta)
        assert not res.valido and res.df is None
        assert esperado in _errores(res.validacion)


def test_archivo_inexistente_y_vacio(tmp_path):
    res = cargar_archivo(tmp_path / "nada.csv")
    assert "No se encontró" in _errores(res.validacion)
    vacio = tmp_path / "vacio.csv"
    vacio.write_bytes(b"")
    assert "vacío" in _errores(cargar_archivo(vacio).validacion)


def test_csv_solo_con_encabezados(tmp_path):
    ruta = _escribir_csv(_base().iloc[0:0], tmp_path / "enc.csv")
    res = cargar_archivo(ruta)
    assert not res.valido and "no contiene filas" in _errores(res.validacion)


def test_origen_de_datos_invalido():
    with pytest.raises(ValueError):
        cargar_archivo("x.csv", origen_datos="otro")


# ================================ Corrección 1: origen de los datos
def _ejecutar_cli(*argumentos):
    """Ejecuta `python -m src.loader ...` y devuelve (código, salida)."""
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run(
        [sys.executable, "-m", "src.loader", *argumentos],
        cwd=cfg.BASE_DIR, env=entorno, capture_output=True,
        text=True, encoding="utf-8",
    )
    return r.returncode, r.stdout


def test_origen_por_defecto_es_desconocido_y_no_real(tmp_path):
    ruta = _escribir_csv(_base(n=30), tmp_path / "sin_origen.csv")
    res = cargar_archivo(ruta)
    assert res.origen == cfg.ORIGEN_DESCONOCIDO
    assert res.origen != cfg.ORIGEN_REAL
    informe = res.informe()
    assert "Origen de los datos: DESCONOCIDO" in informe
    assert "Origen de los datos: REAL" not in informe


def test_origen_real_solo_si_se_declara_explicitamente(tmp_path):
    ruta = _escribir_csv(_base(n=30), tmp_path / "declarado.csv")
    res = cargar_archivo(ruta, origen_datos=cfg.ORIGEN_REAL)
    assert res.origen == cfg.ORIGEN_REAL
    assert "Origen de los datos: REAL" in res.informe()


def test_origen_sintetico_conserva_su_funcionamiento(tmp_path):
    ruta = guardar_csv(_base(n=30), tmp_path / "s.csv")
    res = cargar_archivo(ruta, origen_datos=cfg.ORIGEN_SINTETICO)
    assert res.valido and res.origen == cfg.ORIGEN_SINTETICO
    assert cfg.AVISO_SINTETICO in res.informe()


def test_origen_desconocido_tambien_se_acepta_de_forma_explicita(tmp_path):
    ruta = _escribir_csv(_base(n=30), tmp_path / "d.csv")
    res = cargar_archivo(ruta, origen_datos=cfg.ORIGEN_DESCONOCIDO)
    assert res.valido and res.origen == cfg.ORIGEN_DESCONOCIDO


def test_error_de_lectura_tambien_lleva_origen_desconocido(tmp_path):
    res = cargar_archivo(tmp_path / "no_existe.csv")
    assert not res.valido and res.origen == cfg.ORIGEN_DESCONOCIDO


def test_cli_sin_origen_muestra_desconocido(tmp_path):
    ruta = _escribir_csv(_base(n=30), tmp_path / "cli.csv")
    codigo, salida = _ejecutar_cli(str(ruta))
    assert codigo == 0
    assert "Origen de los datos: DESCONOCIDO" in salida
    assert "Origen de los datos: REAL" not in salida


def test_cli_con_origen_sintetico_sigue_funcionando(tmp_path):
    ruta = guardar_csv(_base(n=30), tmp_path / "cli_s.csv")
    codigo, salida = _ejecutar_cli(str(ruta), "--origen", "sintetico")
    assert codigo == 0
    assert "SINTÉTICO" in salida and "DATOS FICTICIOS" in salida


def test_cli_origen_real_solo_con_la_opcion_explicita(tmp_path):
    ruta = _escribir_csv(_base(n=30), tmp_path / "cli_r.csv")
    codigo, salida = _ejecutar_cli(str(ruta), "--origen", "real")
    assert codigo == 0 and "Origen de los datos: REAL" in salida


# ================================ Corrección 2: columnas desconocidas
def _con_columna_extra(df, nombre="campo_extra", valor="dato-C"):
    df = df.copy()
    df.insert(1, nombre, valor)
    return df


def _no_contiene(df, texto):
    return not any(texto in v for v in df.astype(str).to_numpy().ravel().tolist())


def test_columna_desconocida_se_descarta_y_se_registra(tmp_path):
    base = _base(n=40)
    ruta = _escribir_csv(_con_columna_extra(base), tmp_path / "extra.csv")
    res = cargar_archivo(ruta)
    assert res.valido
    assert "campo_extra" not in res.df.columns
    assert _no_contiene(res.df, "dato-C")
    assert any("'campo_extra'" in c and "no reconocida" in c for c in res.cambios)
    assert any("campo_extra" in a for a in res.validacion.advertencias)
    pd.testing.assert_frame_equal(base, res.df, check_dtype=False)  # nada más cambió


def test_el_dataframe_solo_contiene_columnas_reconocidas(tmp_path):
    df = _con_columna_extra(_base(n=40), "campo_extra")
    df["otra_cosa"] = "dato-D"
    res = cargar_archivo(_escribir_csv(df, tmp_path / "varias.csv"))
    assert res.valido
    assert set(res.df.columns) <= set(COLUMNAS_CONOCIDAS)
    descartes = " ".join(res.cambios)
    assert "campo_extra" in descartes and "otra_cosa" in descartes


def test_columnas_personales_y_desconocidas_se_descartan_juntas(tmp_path):
    df = _con_columna_extra(_base(n=20)[["turno", "asistencia", "responsable"]])
    df.insert(0, "Nombre", "dato-A")
    res = cargar_archivo(_escribir_csv(df, tmp_path / "mezcla.csv"))
    assert res.valido and res.validacion.tipo == TIPO_SOLO_IAJU
    assert set(res.df.columns) == {"turno", "asistencia", "responsable"}
    cambios = " ".join(res.cambios)
    assert "personal descartada" in cambios and "no reconocida descartada" in cambios


def test_archivo_original_no_se_modifica_al_descartar_columnas(tmp_path):
    ruta = _escribir_csv(_con_columna_extra(_base(n=20)), tmp_path / "orig_extra.csv")
    antes = ruta.read_bytes()
    cargar_archivo(ruta)
    assert ruta.read_bytes() == antes


def test_excel_descarta_columnas_desconocidas(tmp_path):
    pytest.importorskip("openpyxl")
    base = _base(n=30)
    ruta = tmp_path / "extra.xlsx"
    _con_columna_extra(base).to_excel(ruta, index=False)
    res = cargar_archivo(ruta)
    assert res.valido, res.validacion.resumen()
    assert "campo_extra" not in res.df.columns and _no_contiene(res.df, "dato-C")
    assert any("campo_extra" in c for c in res.cambios)
    pd.testing.assert_frame_equal(base, res.df, check_dtype=False)


def test_columna_obligatoria_mal_escrita_se_descarta_y_se_explica(tmp_path):
    df = _base(n=30).rename(columns={FA: "fecha_atencion"})
    res = cargar_archivo(_escribir_csv(df, tmp_path / "typo.csv"))
    assert not res.valido                       # no se adivina ni se completa
    assert FA in _errores(res.validacion)       # el error dice qué falta
    assert "fecha_atencion" not in res.df.columns
    assert any("fecha_atencion" in a for a in res.validacion.advertencias)


def test_archivo_sin_ninguna_columna_reconocida(tmp_path):
    df = pd.DataFrame({"campo_x": ["dato-C"], "campo_y": ["dato-D"]})
    res = cargar_archivo(_escribir_csv(df, tmp_path / "nada.csv"))
    assert not res.valido and res.df is None
    texto = _errores(res.validacion)
    assert "Ninguna columna" in texto and "campo_x" in texto
    assert any("campo_x" in c for c in res.cambios)


def test_nombres_de_columna_del_iaju_siguen_reconocidos(tmp_path):
    base = _base(n=30)
    encabezados = {
        "id_solicitud": "ID Solicitud", "area": "Área", "turno": "Turno",
        "asistencia": "Asistencia", "responsable": "Responsable de atención",
        "fecha_solicitud": "Fecha Solicitud",
        "fecha_primera_atencion": "Fecha Primera Atención",
        "espera_dias": "Espera Dias",
    }
    res = cargar_archivo(_escribir_csv(base.rename(columns=encabezados),
                                       tmp_path / "bonito.csv"))
    assert res.valido, res.validacion.resumen()
    assert not any("descartada" in c for c in res.cambios)
    pd.testing.assert_frame_equal(base, res.df, check_dtype=False)
