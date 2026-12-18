"""Pruebas del análisis descriptivo (Etapa 5).

Se usan tablas pequeñas construidas a mano (para verificar cada número) y datos
sintéticos. Los textos "dato-A" y "dato-B" son marcadores neutros: no son nombres
ni teléfonos. Los nombres de responsables de las pruebas son códigos ficticios.
"""
import os
import subprocess
import sys

import numpy as np
import pandas as pd

import config as cfg
from src.analytics import (
    NOTA_ESPERA,
    TODAS_LAS_AREAS,
    TODOS_LOS_TURNOS,
    analizar_asistencia,
    analizar_espera,
    analizar_responsables,
    analizar_todo,
    analizar_turnos,
)
from src.loader import cargar_archivo
from src.synthetic import generar_datos_sinteticos, guardar_csv

FS, FA, ESP = cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION, cfg.COL_ESPERA
SINT, REAL, DESC = cfg.ORIGEN_SINTETICO, cfg.ORIGEN_REAL, cfg.ORIGEN_DESCONOCIDO


def _sinteticos(n=300, semilla=1):
    return generar_datos_sinteticos(n=n, semilla=semilla)


def _fila(tabla, **criterios):
    """Devuelve la única fila de `tabla` que cumple los criterios."""
    mascara = pd.Series(True, index=tabla.index)
    for col, valor in criterios.items():
        mascara &= tabla[col] == valor
    assert mascara.sum() == 1, f"Se esperaba 1 fila para {criterios}, hay {mascara.sum()}"
    return tabla[mascara].iloc[0]


def _espera_df(filas):
    """filas: lista de (area, turno, dias) -> DataFrame con fechas coherentes."""
    base = pd.Timestamp("2026-01-05")
    df = pd.DataFrame(filas, columns=["area", "turno", "dias"])
    df[FS] = base
    df[FA] = base + pd.to_timedelta(df["dias"], unit="D")
    df[ESP] = df["dias"]
    return df.drop(columns="dias")


# ============================================================ asistencia
def test_asistencia_conteos_y_porcentajes_exactos():
    df = pd.DataFrame({"asistencia": ["Asistió"] * 6 + ["No asistió"] * 2 + [None, ""]})
    r = analizar_asistencia(df, SINT)
    assert r.disponible
    assert _fila(r.tabla, asistencia="Asistió")["solicitudes"] == 6
    assert _fila(r.tabla, asistencia="No asistió")["solicitudes"] == 2
    # Porcentajes sobre los 8 registros CON dato, no sobre los 10 totales
    assert _fila(r.tabla, asistencia="Asistió")["porcentaje"] == 75.0
    assert _fila(r.tabla, asistencia="No asistió")["porcentaje"] == 25.0
    assert r.tabla["porcentaje"].sum() == 100.0


def test_asistencia_faltantes_se_muestran_aparte():
    df = pd.DataFrame({"asistencia": ["Asistió", "No asistió", None, "  ", np.nan]})
    r = analizar_asistencia(df, SINT)
    assert r.resumen["n_con_dato"] == 2 and r.resumen["n_sin_dato"] == 3
    assert r.resumen["n_filas"] == 5
    assert "Sin dato de asistencia: 3" in r.texto()


def test_asistencia_valores_no_reconocidos_se_cuentan_aparte():
    df = pd.DataFrame({"asistencia": ["Asistió", "No asistió", "Quizás", None]})
    r = analizar_asistencia(df, SINT)
    assert r.resumen["n_no_reconocidos"] == 1 and r.resumen["n_sin_dato"] == 1
    assert r.resumen["n_con_dato"] == 2
    assert r.tabla["porcentaje"].tolist() == [50.0, 50.0]
    assert (r.resumen["n_con_dato"] + r.resumen["n_sin_dato"]
            + r.resumen["n_no_reconocidos"]) == r.resumen["n_filas"]


def test_asistencia_sobre_sinteticos_coincide_con_pandas():
    df = _sinteticos()
    r = analizar_asistencia(df, SINT)
    esperado = df["asistencia"].value_counts()
    for valor in cfg.ASISTENCIA_VALORES:
        assert _fila(r.tabla, asistencia=valor)["solicitudes"] == esperado[valor]
    assert abs(r.tabla["porcentaje"].sum() - 100) < 1e-9


def test_asistencia_no_disponible_sin_columna_o_sin_datos():
    sin_columna = analizar_asistencia(pd.DataFrame({"turno": ["Matutino"]}), SINT)
    assert not sin_columna.disponible and "asistencia" in sin_columna.motivo
    todas_vacias = analizar_asistencia(pd.DataFrame({"asistencia": [None, None]}), SINT)
    assert not todas_vacias.disponible and todas_vacias.resumen["n_sin_dato"] == 2
    assert "No disponible" in todas_vacias.texto()
    assert not analizar_asistencia(None, SINT).disponible


# ============================================================ responsables
RESP = ["RESP-ALFA", "RESP-ALFA", "RESP-ALFA", "RESP-BETA", "RESP-BETA", "RESP-GAMA"]


def test_responsables_usa_etiquetas_y_no_nombres():
    df = pd.DataFrame({"responsable": RESP})
    r = analizar_responsables(df, SINT)
    assert r.disponible
    assert r.tabla["responsable"].tolist() == ["Responsable 1", "Responsable 2", "Responsable 3"]
    salida = r.texto() + r.tabla.to_string()
    for nombre in ("ALFA", "BETA", "GAMA", "RESP-"):
        assert nombre not in salida
    assert not any(nombre in str(v) for nombre in ("ALFA", "BETA", "GAMA")
                   for v in r.tabla.to_numpy().ravel())


def test_responsables_conteos_porcentajes_y_orden():
    r = analizar_responsables(pd.DataFrame({"responsable": RESP}), SINT)
    assert r.tabla["solicitudes"].tolist() == [3, 2, 1]
    # Tolerancia: 100/3 no es exacto en punto flotante
    assert np.allclose(r.tabla["porcentaje"], [50.0, 100 / 3, 100 / 6], atol=1e-9)
    assert abs(r.tabla["porcentaje"].sum() - 100) < 1e-9


def test_responsables_faltantes_aparte_y_porcentaje_sobre_registrados():
    df = pd.DataFrame({"responsable": ["RESP-A", "RESP-A", "RESP-B", None, " ", np.nan]})
    r = analizar_responsables(df, SINT)
    assert r.resumen["n_con_dato"] == 3 and r.resumen["n_sin_dato"] == 3
    assert r.tabla["solicitudes"].tolist() == [2, 1]
    assert abs(r.tabla["porcentaje"].iloc[0] - 200 / 3) < 1e-9   # 2 de 3, no 2 de 6
    assert "Sin dato de responsable: 3" in r.texto()


def test_responsables_agrupa_espacios_sobrantes_y_desempata_por_aparicion():
    df = pd.DataFrame({"responsable": [" RESP-X", "RESP-X ", "RESP-Y", "RESP-Z"]})
    r = analizar_responsables(df, SINT)
    assert r.resumen["n_responsables"] == 3            # " RESP-X" y "RESP-X " son el mismo
    assert r.tabla["solicitudes"].tolist() == [2, 1, 1]
    # Los empates conservan el orden de aparición (determinista)
    otra = analizar_responsables(pd.DataFrame({"responsable": ["B", "A", "A", "B", "C"]}), SINT)
    assert otra.tabla["solicitudes"].tolist() == [2, 2, 1]


def test_responsables_sobre_sinteticos_no_filtra_los_codigos():
    df = _sinteticos()
    r = analizar_responsables(df, SINT)
    assert r.tabla["solicitudes"].sum() == len(df)
    assert r.resumen["n_responsables"] == df["responsable"].nunique()
    assert "RESP-" not in r.texto()


def test_responsables_no_disponible():
    assert not analizar_responsables(pd.DataFrame({"turno": ["x"]}), SINT).disponible
    assert not analizar_responsables(pd.DataFrame({"responsable": [None]}), SINT).disponible


# ============================================================ turnos
def test_turnos_conteo_porcentaje_y_diferencia():
    df = pd.DataFrame({"turno": ["Matutino"] * 5 + ["Vespertino"] * 3 + [None, None]})
    r = analizar_turnos(df, SINT)
    assert _fila(r.tabla, turno="Matutino")["solicitudes"] == 5
    assert _fila(r.tabla, turno="Vespertino")["solicitudes"] == 3
    assert _fila(r.tabla, turno="Matutino")["porcentaje"] == 62.5   # 5 de 8
    assert r.resumen["diferencia"] == 2
    assert r.resumen["n_sin_dato"] == 2
    assert "Sin dato de turno: 2" in r.texto()


def test_turnos_desglose_por_area():
    df = pd.DataFrame({
        "area": ["Nutrición"] * 3 + ["Psicología"] * 2 + [None],
        "turno": ["Matutino", "Matutino", "Vespertino", "Vespertino", "Vespertino", "Matutino"],
    })
    r = analizar_turnos(df, SINT)
    assert r.desglose is not None
    nut = _fila(r.desglose, area="Nutrición")
    assert (nut["Matutino"], nut["Vespertino"], nut["total"]) == (2, 1, 3)
    assert abs(nut["% Matutino"] - 200 / 3) < 1e-9
    assert list(r.desglose["area"]) == ["Nutrición", "Psicología"]   # sin áreas vacías inventadas
    assert r.resumen["n_sin_area_o_turno_en_desglose"] == 1           # la fila sin área


def test_turnos_sin_columna_area_no_tiene_desglose():
    r = analizar_turnos(pd.DataFrame({"turno": ["Matutino", "Vespertino"]}), SINT)
    assert r.disponible and r.desglose is None


def test_turnos_no_disponible_sin_columna():
    r = analizar_turnos(pd.DataFrame({"area": ["Nutrición"]}), SINT)
    assert not r.disponible and "turno" in r.motivo


# ============================================================ espera
def test_espera_estadisticos_exactos_por_area_y_turno():
    df = _espera_df([("Nutrición", "Matutino", 2), ("Nutrición", "Matutino", 4),
                     ("Nutrición", "Matutino", 6), ("Nutrición", "Vespertino", 10),
                     ("Psicología", "Matutino", 20), ("Psicología", "Matutino", 30)])
    r = analizar_espera(df, SINT)
    assert r.disponible
    f = _fila(r.tabla, area="Nutrición", turno="Matutino")
    assert (f["n"], f["promedio"], f["mediana"], f["minimo"], f["maximo"]) == (3, 4.0, 4.0, 2, 6)
    f = _fila(r.tabla, area="Psicología", turno="Matutino")
    assert (f["n"], f["promedio"], f["mediana"], f["minimo"], f["maximo"]) == (2, 25.0, 25.0, 20, 30)
    # Totales por área, por turno y general
    f = _fila(r.tabla, area="Nutrición", turno=TODOS_LOS_TURNOS)
    assert (f["n"], f["promedio"], f["mediana"], f["minimo"], f["maximo"]) == (4, 5.5, 5.0, 2, 10)
    f = _fila(r.tabla, area=TODAS_LAS_AREAS, turno="Matutino")
    assert (f["n"], f["promedio"], f["minimo"], f["maximo"]) == (5, 12.4, 2, 30)
    f = _fila(r.tabla, area=TODAS_LAS_AREAS, turno=TODOS_LOS_TURNOS)
    assert (f["n"], f["mediana"], f["minimo"], f["maximo"]) == (6, 8.0, 2, 30)


def test_espera_no_incluye_combinaciones_sin_casos():
    df = _espera_df([("Nutrición", "Matutino", 3)] * 2)
    r = analizar_espera(df, SINT)
    assert not ((r.tabla["area"] == "Fisioterapia").any() or (r.tabla["turno"] == "Vespertino").any())


def test_espera_excluye_pendientes_y_los_cuenta_sin_inventar():
    df = _espera_df([("Nutrición", "Matutino", 4)] * 4)
    df.loc[0, FA] = pd.NaT          # pendiente: sin fecha de atención
    df.loc[0, ESP] = np.nan
    df.loc[1, FS] = pd.NaT          # sin fecha de solicitud
    r = analizar_espera(df, SINT)
    assert r.resumen["n_incluidas"] == 2
    assert r.resumen["n_sin_fecha_atencion"] == 1 and r.resumen["n_sin_fecha_solicitud"] == 1
    assert _fila(r.tabla, area=TODAS_LAS_AREAS, turno=TODOS_LOS_TURNOS)["n"] == 2
    suma = sum(r.resumen[k] for k in ("n_incluidas", "n_sin_fecha_solicitud", "n_sin_fecha_atencion",
                                      "n_sin_area_o_turno", "n_espera_invalida"))
    assert suma == r.resumen["n_filas"]   # cada solicitud se cuenta una sola vez


def test_espera_excluye_espera_negativa_y_area_o_turno_invalidos():
    df = _espera_df([("Nutrición", "Matutino", 4)] * 4)
    df.loc[0, ESP] = -3
    df.loc[1, "turno"] = "Nocturno"
    r = analizar_espera(df, SINT)
    assert r.resumen["n_espera_invalida"] == 1 and r.resumen["n_sin_area_o_turno"] == 1
    assert r.resumen["n_incluidas"] == 2


def test_espera_deja_claro_que_no_representa_a_quienes_siguen_esperando():
    r = analizar_espera(_espera_df([("Nutrición", "Matutino", 4)] * 3), SINT)
    assert r.advertencia_principal == NOTA_ESPERA
    assert "ÚNICAMENTE" in NOTA_ESPERA and "NO representan a las personas que siguen" in NOTA_ESPERA
    assert "fechas válidas" in NOTA_ESPERA and "atención registrada" in NOTA_ESPERA
    texto = r.texto()
    assert NOTA_ESPERA in texto
    assert texto.index(NOTA_ESPERA) < texto.index("Nutrición")   # aparece ANTES de los datos


def test_espera_marca_grupos_con_pocos_casos():
    df = _espera_df([("Nutrición", "Matutino", 4)] * 12 + [("Psicología", "Matutino", 9)] * 3)
    r = analizar_espera(df, SINT)
    assert "pocos casos" in _fila(r.tabla, area="Psicología", turno="Matutino")["observacion"]
    assert _fila(r.tabla, area="Nutrición", turno="Matutino")["observacion"] == ""


def test_espera_no_disponible_si_no_hay_fechas():
    df = _sinteticos(n=50)[["turno", "asistencia", "responsable"]]
    r = analizar_espera(df, SINT)
    assert not r.disponible
    assert "fechas" in r.motivo and "No se inventan" in r.motivo
    assert not analizar_espera(None, SINT).disponible


def test_espera_no_disponible_si_falta_la_columna_de_espera():
    df = _sinteticos(n=50).drop(columns=[ESP])
    r = analizar_espera(df, SINT)
    assert not r.disponible and ESP in r.motivo and "cargar_archivo" in r.motivo


def test_espera_no_disponible_si_nadie_tiene_atencion_registrada():
    df = _espera_df([("Nutrición", "Matutino", 4)] * 3)
    df[FA] = pd.NaT
    df[ESP] = np.nan
    r = analizar_espera(df, SINT)
    assert not r.disponible and r.resumen["n_sin_fecha_atencion"] == 3
    assert NOTA_ESPERA in r.texto()


def test_espera_sobre_sinteticos_coincide_con_pandas():
    df = _sinteticos()
    r = analizar_espera(df, SINT)
    g = df[(df["area"] == "Psicología") & (df["turno"] == "Vespertino")][ESP]
    f = _fila(r.tabla, area="Psicología", turno="Vespertino")
    assert (f["n"], f["minimo"], f["maximo"]) == (len(g), g.min(), g.max())
    assert abs(f["promedio"] - g.mean()) < 1e-9 and f["mediana"] == g.median()
    assert _fila(r.tabla, area=TODAS_LAS_AREAS, turno=TODOS_LOS_TURNOS)["n"] == len(df)


# ============================================================ origen
def test_origen_sintetico_se_distingue_en_cada_analisis():
    df = _sinteticos(n=60)
    for analisis in (analizar_asistencia, analizar_responsables, analizar_turnos, analizar_espera):
        r = analisis(df, SINT)
        assert r.origen == SINT and "SINTÉTICO" in r.texto()


def test_origen_por_defecto_es_desconocido_y_real_solo_si_se_declara():
    df = _sinteticos(n=60)
    assert analizar_asistencia(df).origen == DESC
    assert "ORIGEN DESCONOCIDO" in analizar_asistencia(df).texto()
    assert "REAL" in analizar_asistencia(df, REAL).texto()
    assert "SINTÉTICO" not in analizar_asistencia(df, REAL).texto()


def test_origen_invalido_se_rechaza():
    for analisis in (analizar_asistencia, analizar_responsables, analizar_turnos, analizar_espera):
        try:
            analisis(_sinteticos(n=20), "otro")
        except ValueError:
            continue
        raise AssertionError("Se esperaba ValueError")


# ============================================================ informe completo
def test_analizar_todo_con_sinteticos(tmp_path):
    ruta = guardar_csv(_sinteticos(n=200), tmp_path / "s.csv")
    carga = cargar_archivo(ruta, origen_datos=SINT)
    informe = analizar_todo(carga)
    assert informe.valido and informe.n_filas == 200
    assert all(a.disponible for a in informe.analisis())
    texto = informe.texto()
    assert cfg.AVISO_SINTETICO in texto and "SINTÉTICO" in texto and NOTA_ESPERA in texto
    for seccion in ("ASISTENCIA", "RESPONSABLES", "TURNOS", "TIEMPOS DE ESPERA"):
        assert f"== {seccion}" in texto


def test_analizar_todo_historico_con_pendientes(tmp_path):
    df = _sinteticos(n=200)
    df.loc[:19, FA] = pd.NaT
    df.loc[:19, ESP] = np.nan
    df.loc[:19, "asistencia"] = None
    df.to_csv(tmp_path / "h.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    informe = analizar_todo(cargar_archivo(tmp_path / "h.csv", origen_datos=SINT))
    assert informe.valido
    assert informe.asistencia.resumen["n_sin_dato"] == 20           # pendientes, aparte
    assert informe.asistencia.resumen["n_con_dato"] == 180
    assert informe.espera.resumen["n_sin_fecha_atencion"] == 20
    assert informe.espera.resumen["n_incluidas"] == 180
    assert informe.turnos.resumen["n_con_dato"] == 200              # el turno sí está en las 200


def test_analizar_todo_solo_columnas_iaju_descarta_datos_personales(tmp_path):
    base = _sinteticos(n=50)
    df = pd.DataFrame({"Nombre": "dato-A", "Teléfono": "dato-B", "Turno": base["turno"],
                       "Asistencia": base["asistencia"],
                       "Responsable de atención": base["responsable"]})
    df.to_csv(tmp_path / "iaju.csv", index=False, encoding="utf-8-sig")
    informe = analizar_todo(cargar_archivo(tmp_path / "iaju.csv", origen_datos=SINT))
    assert informe.valido
    assert informe.asistencia.disponible and informe.responsables.disponible
    assert informe.turnos.disponible and informe.turnos.desglose is None   # sin área
    assert not informe.espera.disponible and "fechas" in informe.espera.motivo
    texto = informe.texto()
    assert "dato-A" not in texto and "dato-B" not in texto and "RESP-" not in texto
    assert "No disponible" in texto


def test_analizar_todo_con_archivo_invalido_no_analiza_nada(tmp_path):
    df = _sinteticos(n=100)
    df.loc[0, "turno"] = "Nocturno"
    df.to_csv(tmp_path / "mal.csv", index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    carga = cargar_archivo(tmp_path / "mal.csv", origen_datos=SINT)
    informe = analizar_todo(carga)
    assert not informe.valido and informe.n_filas == 0
    assert not any(a.disponible for a in informe.analisis())
    assert "no es válido" in informe.texto() and "Nocturno" in informe.texto()


def test_analizar_todo_con_archivo_ilegible(tmp_path):
    informe = analizar_todo(cargar_archivo(tmp_path / "no_existe.csv"))
    assert not informe.valido and not any(a.disponible for a in informe.analisis())
    assert informe.origen == DESC


# ============================================================ sin efectos secundarios
def test_los_analisis_no_modifican_el_dataframe():
    df = _sinteticos()
    copia = df.copy(deep=True)
    for analisis in (analizar_asistencia, analizar_responsables, analizar_turnos, analizar_espera):
        analisis(df, SINT)
    pd.testing.assert_frame_equal(df, copia)


def test_analizar_todo_no_modifica_el_archivo_original(tmp_path):
    ruta = guardar_csv(_sinteticos(n=100), tmp_path / "o.csv")
    antes = ruta.read_bytes()
    analizar_todo(cargar_archivo(ruta, origen_datos=SINT)).texto()
    assert ruta.read_bytes() == antes


# ============================================================ línea de comandos
def _cli(*argumentos):
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "src.analytics", *argumentos], cwd=cfg.BASE_DIR,
                       env=entorno, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def test_cli_con_origen_sintetico(tmp_path):
    ruta = guardar_csv(_sinteticos(n=120), tmp_path / "s.csv")
    codigo, salida = _cli("--archivo", str(ruta), "--origen", "sintetico")
    assert codigo == 0 and "DATOS FICTICIOS" in salida and "Responsable 1" in salida
    assert "NO representan a las personas que siguen esperando" in salida


def test_cli_sin_origen_es_desconocido(tmp_path):
    ruta = guardar_csv(_sinteticos(n=120), tmp_path / "s.csv")
    codigo, salida = _cli("--archivo", str(ruta))
    assert codigo == 0 and "ORIGEN DESCONOCIDO" in salida and "DATOS FICTICIOS" not in salida


def test_cli_con_archivo_invalido_termina_con_error(tmp_path):
    (tmp_path / "vacio.csv").write_bytes(b"")
    codigo, salida = _cli("--archivo", str(tmp_path / "vacio.csv"), "--origen", "sintetico")
    assert codigo == 1 and "no es válido" in salida
