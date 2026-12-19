"""
Configuración central del proyecto (IAJU - módulo predictivo).

Este archivo es la ÚNICA fuente de verdad del esquema de datos.
Los datos sintéticos y los datos reales deben cumplirlo.

SUPUESTOS PROVISIONALES (ver SUPUESTOS.md):
  S1. Área y turno se conocen al registrar la solicitud.
  S2. El responsable puede asignarse después: NO es predictor, solo análisis.
  S3. La asistencia se conoce después de la cita: NO es predictor.
  S4. Los valores de turno y asistencia de abajo son provisionales
      hasta confirmar con el IAJU cómo los registran realmente.
"""
import os
from pathlib import Path

# ---------------------------------------------------------------- Rutas
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic"
UPLOADS_DIR = DATA_DIR / "uploads"
MODELS_DIR = BASE_DIR / "models"
# Carpeta donde se ESCRIBEN los datos persistentes (áreas adicionales y modelos
# institucionales). Por defecto es la carpeta del proyecto (comportamiento
# original). El ejecutable Sistema_IAJU.exe la cambia mediante IAJU_DATOS_DIR
# para que esos datos queden fuera de la carpeta del programa.
VARIABLE_ENTORNO_DATOS = "IAJU_DATOS_DIR"
DATOS_DIR = (Path(os.environ[VARIABLE_ENTORNO_DATOS])
             if os.environ.get(VARIABLE_ENTORNO_DATOS) else BASE_DIR)

SYNTHETIC_CSV = SYNTHETIC_DIR / "solicitudes_sinteticas.csv"
MODEL_PATH = MODELS_DIR / "modelo_espera.joblib"
METADATA_PATH = MODELS_DIR / "modelo_espera_meta.json"

# ------------------------------------------------- Nombres de columnas
COL_ID = "id_solicitud"
COL_AREA = "area"
COL_TURNO = "turno"
COL_ASISTENCIA = "asistencia"
COL_RESPONSABLE = "responsable"
COL_FECHA_SOLICITUD = "fecha_solicitud"
COL_FECHA_ATENCION = "fecha_primera_atencion"
COL_ESPERA = "espera_dias"  # se CALCULA: fecha_atencion - fecha_solicitud

# Columnas que debe traer un archivo (la espera NO se exige: se calcula)
COLUMNAS_REQUERIDAS = [
    COL_ID,
    COL_AREA,
    COL_TURNO,
    COL_ASISTENCIA,
    COL_RESPONSABLE,
    COL_FECHA_SOLICITUD,
    COL_FECHA_ATENCION,
]

# Columnas personales: el cargador las descarta al leer y nunca las guarda
COLUMNAS_PERSONALES = ["Nombre", "Teléfono", "Telefono"]

# Nombres originales de las listas del IAJU -> nombre interno
ALIAS_COLUMNAS_IAJU = {
    "Turno": COL_TURNO,
    "Asistencia": COL_ASISTENCIA,
    "Responsable de atención": COL_RESPONSABLE,
    "Responsable de atencion": COL_RESPONSABLE,
}

# Encabezados en español natural que se reconocen (sin importar mayúsculas,
# acentos, espacios ni signos). Solo nombres NO ambiguos: por ejemplo,
# "Fecha de atención" NO se acepta porque no dice si es la PRIMERA atención.
ALIAS_COLUMNAS_NATURALES = {
    COL_ID: ["ID", "ID de solicitud", "ID solicitud", "Folio", "Folio de solicitud",
             "Número de solicitud", "Numero de solicitud", "No. de solicitud",
             "Clave de solicitud"],
    COL_AREA: ["Área", "Área solicitada", "Área de atención", "Servicio",
               "Servicio solicitado"],
    COL_TURNO: ["Turno", "Turno solicitado"],
    COL_ASISTENCIA: ["Asistencia", "¿Asistió?", "Asistió"],
    COL_RESPONSABLE: ["Responsable", "Responsable de atención", "Profesional que atendió",
                      "Especialista"],
    COL_FECHA_SOLICITUD: ["Fecha de solicitud", "Fecha solicitud", "Fecha de la solicitud",
                          "Fecha de registro de la solicitud"],
    COL_FECHA_ATENCION: ["Fecha de primera atención", "Fecha primera atención",
                         "Fecha de la primera atención", "Primera atención",
                         "Fecha de 1a atención"],
    COL_ESPERA: ["Días de espera", "Dias de espera", "Espera (días)", "Espera en días"],
}

# Valores equivalentes NO ambiguos que el cargador corrige y anota.
# (Además se corrigen espacios, mayúsculas y acentos.)
SINONIMOS_VALORES = {
    COL_TURNO: {"manana": "Matutino", "turno matutino": "Matutino",
                "tarde": "Vespertino", "turno vespertino": "Vespertino"},
    COL_ASISTENCIA: {"si": "Asistió", "si asistio": "Asistió", "asistio": "Asistió",
                     "no": "No asistió", "no asistio": "No asistió"},
    COL_AREA: {"nutricion": "Nutrición", "fisioterapia": "Fisioterapia",
               "psicologia": "Psicología"},
}

# ------------------------------------------------- Valores permitidos
# Áreas iniciales (no se pueden quitar). Las áreas que agregue el personal
# autorizado se guardan en configuracion/areas_<modo>.json y src/areas.py las
# incorpora a AREAS (la misma lista, modificada en su lugar) al iniciar cada
# ejecución de la interfaz.
AREAS_BASE = ("Nutrición", "Fisioterapia", "Psicología")
AREAS = list(AREAS_BASE)
CONFIG_DIR = DATOS_DIR / "configuracion"
MAX_AREAS_ADICIONALES = 20
TURNOS = ["Matutino", "Vespertino"]            # PROVISIONAL (S4)
ASISTENCIA_VALORES = ["Asistió", "No asistió"]  # PROVISIONAL (S4)

# ------------------------------------------------- Modelo (sin fuga)
# Solo lo que se conoce al registrar la solicitud (S1).
# Las variables derivadas de la fecha de solicitud (mes, día de la semana)
# se decidirán en la Etapa 4; son válidas porque se conocen al solicitar.
FEATURES_CATEGORICAS = [COL_AREA, COL_TURNO]
TARGET = COL_ESPERA

# Nunca pueden usarse como predictoras (S2, S3 y el objetivo)
COLUMNAS_PROHIBIDAS_COMO_PREDICTORAS = [
    COL_ASISTENCIA,
    COL_RESPONSABLE,
    COL_FECHA_ATENCION,
    COL_ESPERA,
]

# Protección: si alguien las mezcla por error, falla al importar
assert not set(FEATURES_CATEGORICAS) & set(COLUMNAS_PROHIBIDAS_COMO_PREDICTORAS), (
    "Fuga de información: una variable prohibida está en los predictores."
)

# ------------------------------------------------- Evaluación
RANDOM_SEED = 42
TEST_FRACTION = 0.2        # división TEMPORAL: el 20 % más reciente
MIN_FILAS_ENTRENAMIENTO = 100  # por debajo, no se entrena con datos reales

# ------------------------------------------------- Origen de los datos
ORIGEN_SINTETICO = "sintetico"
ORIGEN_REAL = "real"
# Valor neutral: ningún archivo se considera real si no se indica explícitamente
ORIGEN_DESCONOCIDO = "desconocido"

# ------------------------------------------------- Modos de uso
# DEMOSTRACIÓN: usa datos y modelo sintéticos (para capacitación y pruebas).
# INSTITUCIONAL: nunca carga datos ni modelos sintéticos; solo predice con un
# modelo entrenado con datos REALES que cumpla CRITERIOS_MODELO_INSTITUCIONAL.
MODO_DEMOSTRACION = "demostracion"
MODO_INSTITUCIONAL = "institucional"
MODO_POR_DEFECTO = MODO_INSTITUCIONAL
VARIABLE_ENTORNO_MODO = "IAJU_MODO"

INSTITUCIONAL_DIR = DATOS_DIR / "models" / "institucional"
MODEL_PATH_INSTITUCIONAL = INSTITUCIONAL_DIR / "modelo_espera.joblib"
RESPALDOS_DIR = INSTITUCIONAL_DIR / "respaldos"
MAX_RESPALDOS = 10

# Criterios mínimos para usar un modelo en modo institucional (PROVISIONALES:
# deben confirmarse con el IAJU; ver SUPUESTOS.md, S18).
CRITERIOS_MODELO_INSTITUCIONAL = {
    "min_solicitudes_con_espera": 100,
    "min_solicitudes_prueba": 30,
    "min_cobertura_rango": 0.60,     # el rango debe contener la espera real en >= 60 %
    "max_dias_desde_ultimos_datos": 365,  # datos más recientes con menos de 1 año
}
PERIODOS_ENTRENAMIENTO_MESES = [None, 24, 12, 6]   # None = todos los datos
PROPORCION_PENDIENTES_ALERTA = 0.10

AVISO_SINTETICO = (
    "⚠️ DATOS FICTICIOS: este resultado proviene de datos sintéticos "
    "generados para probar el sistema. No representa al IAJU."
)
AVISO_NO_VALIDADO = (
    "El modelo no está validado para el IAJU. Debe evaluarse con "
    "información histórica real antes de usarse en decisiones."
)
