"""Pruebas de la versión de entrega (compatibilidad de archivos, modelo, modos,
privacidad, exportación y plantilla). Todos los datos son SINTÉTICOS; los datos
"personales" son marcadores ficticios."""
import io
import shutil
from datetime import datetime, timedelta

import pandas as pd
import pytest
from openpyxl import load_workbook

import config as cfg
from src import exportar as ex
from src import servicios as sv
from src.loader import cargar_archivo
from src.model import (METODO_BASE, METODO_MEDIANA_AT, METODO_MODELO, ErrorModelo,
                       elegir_metodo, entrenar_con_dataframe, evaluar_criterios_institucionales,
                       resumen_pendientes)
from src.plantilla import EJEMPLO, crear_plantilla
from src.synthetic import generar_datos_sinteticos
from utilidades_prueba import (MARCADORES_PERSONALES, archivo, contiene_marcador, csv_bytes,
                               df_con_datos_personales, xlsx_bytes)

NATURALES = {"id_solicitud": "Folio", "area": "Área solicitada", "turno": "Turno",
             "asistencia": "¿Asistió?", "responsable": "Responsable de atención",
             "fecha_solicitud": "Fecha de solicitud",
             "fecha_primera_atencion": "Fecha de primera atención", "espera_dias": "Días de espera"}


def _reciente(n=400, semilla=3, pendientes=0):
    """Datos ficticios cuyo último año termina cerca de hoy (para los criterios)."""
    inicio = (datetime.now() - timedelta(days=330)).strftime("%Y-%m-%d")
    return generar_datos_sinteticos(n=n, semilla=semilla, fecha_inicio=inicio, dias_periodo=220,
                                    n_pendientes=pendientes)


def _cargar(df, nombre="a.csv", origen=cfg.ORIGEN_REAL, contenido=None):
    if contenido is None:
        contenido = xlsx_bytes(df) if nombre.endswith(".xlsx") else csv_bytes(df)
    return cargar_archivo(archivo(contenido, nombre), origen_datos=origen)


def _errores(r):
    return " ".join(r.validacion.errores)


# ================================================================ archivos reales
@pytest.mark.parametrize("nombre", ["n.xlsx", "n.csv"])
def test_encabezados_en_espanol_natural(nombre):
    r = _cargar(generar_datos_sinteticos(n=150).rename(columns=NATURALES), nombre)
    assert r.valido and r.validacion.tipo == "historico_completo", _errores(r)
    assert r.apto_entrenamiento


def test_encabezado_ambiguo_no_se_adivina():
    df = generar_datos_sinteticos(n=150).rename(columns={"fecha_primera_atencion": "Fecha de atención"})
    r = _cargar(df)
    assert not r.valido and "fecha_primera_atencion" in _errores(r)


def test_normaliza_espacios_mayusculas_acentos_y_sinonimos_e_informa():
    df = generar_datos_sinteticos(n=150).astype({"asistencia": object})
    df.loc[0, "area"] = "  nutricion "
    df.loc[1, "turno"] = "MATUTINO"
    df.loc[2, "turno"] = "Tarde"
    df.loc[3, "asistencia"] = "si"
    df.loc[4, "responsable"] = "  Responsable   X "
    r = _cargar(df)
    assert r.valido, _errores(r)
    assert r.df.loc[0, "area"] == "Nutrición" and r.df.loc[1, "turno"] == "Matutino"
    assert r.df.loc[2, "turno"] == "Vespertino" and r.df.loc[3, "asistencia"] == "Asistió"
    assert r.df.loc[4, "responsable"] == "Responsable X"
    cambios = " ".join(r.cambios)
    assert "'Tarde' → 'Vespertino'" in cambios and "espacios sobrantes" in cambios


def test_valor_ambiguo_no_se_corrige():
    df = generar_datos_sinteticos(n=150)
    df.loc[0, "area"] = "Nutri"
    r = _cargar(df)
    assert not r.valido and "'Nutri'" in _errores(r)


def test_fila_de_titulo_y_filas_vacias_en_excel_con_filas_reales_en_mensajes():
    df = generar_datos_sinteticos(n=150)
    df = pd.concat([df.iloc[:3], pd.DataFrame([{c: None for c in df.columns}]), df.iloc[3:]],
                   ignore_index=True)
    df.loc[5, "turno"] = "Nocturno"             # fila 5 de datos tras la vacía
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as w:
        df.to_excel(w, index=False, startrow=2)
        w.sheets["Sheet1"].cell(row=1, column=1, value="REPORTE DE SOLICITUDES")
    r = _cargar(None, "t.xlsx", contenido=buffer.getvalue())
    cambios = " ".join(r.cambios)
    assert "fila 3" in cambios and "1 fila(s) completamente vacía" in cambios
    # Encabezado en la fila 3 del Excel: el dato con índice 5 está en la fila 9
    assert "Nocturno" in _errores(r) and "fila 9" in _errores(r)


def test_csv_con_tabuladores_titulo_y_windows_1252():
    df = generar_datos_sinteticos(n=150)
    df.loc[0, "responsable"] = "Lic. Pérez – Nutrición"
    texto = "Reporte mensual\n" + df.to_csv(index=False, sep="\t", date_format="%Y-%m-%d")
    r = _cargar(None, "w.csv", contenido=texto.encode("cp1252"))
    assert r.valido, _errores(r)
    assert r.df.loc[0, "responsable"] == "Lic. Pérez – Nutrición"
    cambios = " ".join(r.cambios)
    assert "Windows-1252" in cambios and "tabuladores" in cambios


@pytest.mark.parametrize("valor,valido", [
    ("15-03-2025", True), ("2025/03/15", True), ("15.03.2025", True),
    ("15/03/2025 10:30", True), ("2025-03-15T08:00:00", True),
    ("15/03/25", False), ("3/15/2025", False), ("marzo 15", False),
])
def test_formatos_de_fecha(valor, valido):
    df = generar_datos_sinteticos(n=150, fecha_inicio="2025-01-01").astype({"fecha_solicitud": object})
    df.loc[0, "fecha_primera_atencion"] = pd.Timestamp("2025-04-01")
    df.loc[0, "espera_dias"] = 17
    df.loc[0, "fecha_solicitud"] = valor
    r = _cargar(df.drop(columns=["espera_dias"]))
    assert r.valido is valido, _errores(r)


def test_pendiente_sin_responsable_es_valido_pero_atendida_sin_responsable_no():
    df = generar_datos_sinteticos(n=150, n_pendientes=10)
    assert _cargar(df).valido
    df.loc[0, "responsable"] = None               # solicitud ya atendida
    r = _cargar(df)
    assert not r.valido and "responsable" in _errores(r)


# ================================================================ privacidad
def test_mensajes_ocultan_posibles_datos_personales():
    df = generar_datos_sinteticos(n=150).astype({"id_solicitud": str})
    df.loc[0, "area"] = "María López Hernández"
    df.loc[1, "id_solicitud"] = df.loc[2, "id_solicitud"] = "PEXJ990101HASRRN09"
    texto = _errores(_cargar(df))
    assert "López" not in texto and "PEXJ990101" not in texto
    assert "oculto por privacidad" in texto and "fila 2" in texto


def test_columnas_personales_ampliadas_se_descartan():
    df = generar_datos_sinteticos(n=150)
    df["CURP"] = "PEXJ990101HASRRN09"
    df["Correo electrónico"] = "persona@ejemplo.com"
    df["Domicilio"] = "Calle Ficticia 1"
    r = _cargar(df)
    assert r.valido
    assert not {"CURP", "Correo electrónico", "Domicilio"} & set(r.df.columns)
    assert sum("personal descartada" in c for c in r.cambios) == 3


def test_error_de_lectura_no_incluye_contenido():
    r = _cargar(None, "x.xlsx", contenido=b"PERSONA_FICTICIA_ZZQX no es excel")
    assert not r.valido and not contiene_marcador(_errores(r))


# ================================================================ plantilla
def test_plantilla_vacia_y_llena():
    contenido = crear_plantilla()
    libro = load_workbook(io.BytesIO(contenido))
    assert libro.sheetnames[0] == "Solicitudes"
    r = _cargar(None, "p.xlsx", contenido=contenido)
    assert not r.valido and "no contiene filas" in _errores(r)
    hoja = libro["Solicitudes"]
    for fila in EJEMPLO:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    r = _cargar(None, "p.xlsx", contenido=salida.getvalue())
    assert r.valido and r.validacion.tipo == "historico_completo", _errores(r)


# ================================================================ modelo
def test_elegir_metodo_tres_opciones_y_empates():
    assert elegir_metodo(5.0, 4.0, 4.5) == METODO_MODELO
    assert elegir_metodo(5.0, 4.0, 4.0) == METODO_MEDIANA_AT     # empate: el más simple
    assert elegir_metodo(4.0, 4.0, 4.0) == METODO_BASE
    assert elegir_metodo(5.0, 4.5, 4.2) == METODO_MEDIANA_AT


def test_mediana_area_turno_predice_la_mediana_del_grupo():
    d = generar_datos_sinteticos(n=800)
    r = entrenar_con_dataframe(d, cfg.ORIGEN_SINTETICO)
    m = r.modelo
    m.metodo = METODO_MEDIANA_AT
    esperado = d[(d.area == "Psicología") & (d.turno == "Vespertino")].espera_dias.median()
    assert m.predecir("Psicología", "Vespertino").dias_exactos == pytest.approx(esperado)
    assert "mae_mediana_area_turno" in r.metricas


def test_periodo_reciente_y_resumen_de_pendientes():
    d = generar_datos_sinteticos(n=1000, n_pendientes=40)
    todo = entrenar_con_dataframe(d, cfg.ORIGEN_SINTETICO)
    reciente = entrenar_con_dataframe(d, cfg.ORIGEN_SINTETICO, meses_recientes=12)
    assert reciente.metricas["n_total"] < todo.metricas["n_total"]
    assert reciente.metricas["periodo_meses"] == 12 and todo.metricas["periodo_meses"] is None
    assert todo.metricas["n_pendientes"] == 40
    assert todo.metricas["pendientes_mediana_dias"] >= 0
    assert resumen_pendientes(d.drop(columns=["fecha_solicitud"]))["n_pendientes"] == 0


def test_criterios_institucionales():
    real = entrenar_con_dataframe(_reciente(), cfg.ORIGEN_REAL).modelo
    assert evaluar_criterios_institucionales(real) == []
    sint = entrenar_con_dataframe(_reciente(), cfg.ORIGEN_SINTETICO).modelo
    assert any("REALES" in m for m in evaluar_criterios_institucionales(sint))
    futuro = datetime.now() + timedelta(days=800)
    assert any("hace" in m for m in evaluar_criterios_institucionales(real, futuro))
    real.metricas["cobertura_rango_prueba"] = 0.3
    assert any("rango" in m for m in evaluar_criterios_institucionales(real))


def test_datos_sinteticos_con_pendientes_conservan_las_atendidas():
    sin = generar_datos_sinteticos(n=300)
    con = generar_datos_sinteticos(n=300, n_pendientes=20)
    assert len(con) == 320
    pd.testing.assert_frame_equal(con.iloc[:300].astype({"espera_dias": "int64"}), sin, check_dtype=False)
    pend = con.iloc[300:]
    assert pend.fecha_primera_atencion.isna().all() and pend.asistencia.isna().all()
    assert pend.responsable.isna().any()
    incluido = pd.read_csv(cfg.SYNTHETIC_CSV)
    assert incluido.fecha_primera_atencion.isna().sum() == 60


# ================================================================ modos y modelo institucional
@pytest.fixture
def rutas_institucionales(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "MODEL_PATH_INSTITUCIONAL", tmp_path / "inst" / "modelo_espera.joblib")
    monkeypatch.setattr(cfg, "RESPALDOS_DIR", tmp_path / "inst" / "respaldos")
    return tmp_path / "inst"


def test_modo_por_defecto_es_institucional(monkeypatch):
    monkeypatch.delenv(cfg.VARIABLE_ENTORNO_MODO, raising=False)
    assert sv.modo_actual() == cfg.MODO_INSTITUCIONAL
    monkeypatch.setenv(cfg.VARIABLE_ENTORNO_MODO, "demostracion")
    assert sv.es_demostracion()
    monkeypatch.setenv(cfg.VARIABLE_ENTORNO_MODO, "otra_cosa")
    assert sv.modo_actual() == cfg.MODO_INSTITUCIONAL


def test_sin_modelo_institucional_la_prediccion_esta_desactivada(rutas_institucionales):
    estado = sv.estado_modelo_institucional()
    assert not estado.existe and not estado.utilizable and estado.motivos


def test_modelo_sintetico_no_puede_ser_institucional(rutas_institucionales):
    cfg.MODEL_PATH_INSTITUCIONAL.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(cfg.MODEL_PATH, cfg.MODEL_PATH_INSTITUCIONAL)   # modelo sintético copiado
    estado = sv.estado_modelo_institucional()
    assert estado.existe and not estado.utilizable
    resultado = entrenar_con_dataframe(_reciente(), cfg.ORIGEN_SINTETICO)
    with pytest.raises(ErrorModelo, match="REALES"):
        sv.guardar_modelo_institucional(resultado)


def test_guardar_modelo_institucional_con_respaldo_y_metadatos(rutas_institucionales):
    r1 = entrenar_con_dataframe(_reciente(semilla=1), cfg.ORIGEN_REAL)
    ruta, respaldo = sv.guardar_modelo_institucional(r1)
    assert ruta.is_file() and respaldo is None
    assert ruta.with_name("modelo_espera_meta.json").is_file()
    r2 = entrenar_con_dataframe(_reciente(semilla=2), cfg.ORIGEN_REAL)
    _, respaldo = sv.guardar_modelo_institucional(r2)
    assert respaldo is not None and respaldo.is_file()
    assert respaldo.with_name(respaldo.stem + "_meta.json").is_file()
    estado = sv.estado_modelo_institucional()
    assert estado.utilizable and estado.modelo.origen == cfg.ORIGEN_REAL
    assert estado.modelo.fecha_entrenamiento


def test_errores_de_permiso_se_informan_claramente(rutas_institucionales, monkeypatch):
    def sin_permiso(*a, **k):
        raise PermissionError("acceso denegado")
    monkeypatch.setattr(sv, "guardar_modelo", sin_permiso)
    with pytest.raises(ErrorModelo, match="No se pudo escribir"):
        sv.guardar_modelo_institucional(entrenar_con_dataframe(_reciente(), cfg.ORIGEN_REAL))
    monkeypatch.setattr("src.model.joblib.dump", sin_permiso)
    with pytest.raises(ErrorModelo, match="No se pudo escribir"):
        sv.regenerar_modelo_distribuido(ruta_modelo=rutas_institucionales / "demo.joblib")


# ================================================================ exportación
def test_exportacion_excel_y_pdf_anonimizada():
    datos = sv.cargar_subida(archivo(csv_bytes(df_con_datos_personales(n=300)), "p.csv"),
                             origen=cfg.ORIGEN_REAL)
    informe, info = sv.analizar_con_filtros(datos.carga)
    contenido = ex.exportar_excel(informe, info.descripcion)
    libro = load_workbook(io.BytesIO(contenido))
    assert {"Información", "Asistencia", "Responsables", "Turnos", "Tiempos de espera"} <= set(libro.sheetnames)
    texto = " ".join(str(c.value) for h in libro.worksheets for fila in h.iter_rows() for c in fila)
    assert not any(m in texto for m in MARCADORES_PERSONALES)
    assert "p.csv" not in texto and "Responsable 1" in texto
    pdf = ex.exportar_pdf(informe, info.descripcion)
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000


def test_exportacion_con_datos_sinteticos_lleva_aviso():
    informe, info = sv.analizar_con_filtros(sv.cargar_sintetico_incluido().carga)
    libro = load_workbook(io.BytesIO(ex.exportar_excel(informe, info.descripcion)))
    assert "DATOS FICTICIOS" in " ".join(str(c.value) for c in libro["Información"]["B"])


# ================================================================ configuración local
def test_configuracion_local_sin_telemetria_ni_pregunta_de_correo():
    texto = (cfg.BASE_DIR / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    for linea in ('gatherUsageStats = false', 'showEmailPrompt = false', 'headless = true',
                  'address = "127.0.0.1"'):
        assert linea in texto


def test_archivos_bat_existen_y_usan_127_0_0_1():
    for nombre in ("Instalar.bat", "Iniciar.bat", "Cerrar.bat", "Iniciar_Demostracion.bat"):
        ruta = cfg.BASE_DIR / nombre
        assert ruta.is_file(), nombre
        contenido = ruta.read_bytes()
        assert b"\r\n" in contenido, f"{nombre} debe usar fin de línea de Windows (CRLF)"
    assert b"127.0.0.1" in (cfg.BASE_DIR / "Iniciar.bat").read_bytes()
