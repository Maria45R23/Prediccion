"""
Capa de servicios para la interfaz (IAJU - módulo predictivo, Etapa 6).

Este módulo conecta la interfaz Streamlit (`app.py`) con los módulos existentes
(`loader`, `validation`, `analytics`, `model`) SIN duplicar su lógica:

- La carga y validación siguen en `src/loader.py` y `src/validation.py`.
- Los cálculos descriptivos siguen en `src/analytics.py`.
- El entrenamiento, la evaluación y la predicción siguen en `src/model.py`.

Aquí solo se decide QUÉ se puede hacer con un archivo cargado, se aplican
filtros sobre una COPIA de los datos y se administra el modelo predictivo que
se usa en la interfaz. No importa Streamlit, por lo que se puede probar con
pytest directamente.

Reglas que este módulo respeta
------------------------------
- Ningún archivo cargado se escribe en disco: se lee desde memoria.
- Nunca se asume que un archivo sea real: el origen por defecto es DESCONOCIDO.
- Solo se entrena con origen REAL o SINTÉTICO declarado y con un histórico
  completo (con fechas) y suficientes registros.
- El modelo distribuido (`models/modelo_espera.joblib`) solo se reescribe con
  el archivo sintético incluido y por acción explícita. Un modelo entrenado con
  un archivo cargado vive únicamente en la sesión (memoria).
- No se permite cargar archivos de modelo (joblib) desde la interfaz.
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.analytics import (  # noqa: E402
    InformeAnalisis,
    analizar_asistencia,
    analizar_espera,
    analizar_responsables,
    analizar_todo,
    analizar_turnos,
)
from src.loader import ETIQUETA_ORIGEN, ResultadoCarga, cargar_archivo, cargar_sinteticos  # noqa: E402
from src.model import (  # noqa: E402
    METODO_BASE,
    METODO_MEDIANA_AT,
    METODO_MODELO,
    NOMBRE_CORTO_METODO,
    ORIGENES_ENTRENABLES,
    ErrorModelo,
    ModeloEspera,
    ResultadoEntrenamiento,
    cargar_modelo,
    entrenar,
    evaluar_criterios_institucionales,
    guardar_modelo,
)
from src.validation import DESCRIPCION_TIPO, TIPO_HISTORICO  # noqa: E402

# ------------------------------------------------------------ Constantes
FUENTE_SINTETICA_INCLUIDA = "sintetico_incluido"
FUENTE_ARCHIVO_CARGADO = "archivo_cargado"

ETIQUETA_ORIGEN_CORTA = {
    cfg.ORIGEN_REAL: "Real",
    cfg.ORIGEN_SINTETICO: "Sintético (ficticio)",
    cfg.ORIGEN_DESCONOCIDO: "Desconocido",
}

MODELO_DISTRIBUIDO = "distribuido"
MODELO_SESION = "sesion"

AVISO_MODELO_SESION = (
    "Este modelo se entrenó en esta sesión y solo existe en memoria: se pierde al "
    "cerrar o recargar la aplicación y no reemplaza al modelo distribuido."
)
AVISO_MODELO_SINTETICO_CON_DATOS_NO_SINTETICOS = (
    "El modelo predictivo se entrenó con datos SINTÉTICOS (ficticios). NO se "
    "entrenó con el archivo que está analizando; sus estimaciones no describen "
    "ese archivo ni al IAJU."
)


MENSAJE_SIN_PERMISO = (
    "No se pudo escribir en la carpeta del programa ({ruta}). Instale el sistema en "
    "una carpeta de su usuario (por ejemplo, Documentos) o pida a soporte técnico "
    "permiso de escritura. No se modificó ningún modelo."
)


def modo_actual() -> str:
    """Modo de uso: lo define la variable de entorno IAJU_MODO (la pone Iniciar.bat).
    Cualquier valor distinto de 'demostracion' se trata como institucional."""
    valor = os.environ.get(cfg.VARIABLE_ENTORNO_MODO, cfg.MODO_POR_DEFECTO).strip().lower()
    return cfg.MODO_DEMOSTRACION if valor in ("demostracion", "demo") else cfg.MODO_INSTITUCIONAL


def es_demostracion() -> bool:
    return modo_actual() == cfg.MODO_DEMOSTRACION


def etiqueta_origen(origen: str) -> str:
    return ETIQUETA_ORIGEN_CORTA.get(origen, str(origen))


# ------------------------------------------------------------ Carga
@dataclass
class DatosCargados:
    """Un archivo cargado en la interfaz y de dónde proviene."""

    carga: ResultadoCarga
    fuente: str                     # FUENTE_SINTETICA_INCLUIDA o FUENTE_ARCHIVO_CARGADO

    @property
    def origen(self) -> str:
        return self.carga.origen

    @property
    def es_sintetico_incluido(self) -> bool:
        return self.fuente == FUENTE_SINTETICA_INCLUIDA and self.origen == cfg.ORIGEN_SINTETICO


def cargar_sintetico_incluido(ruta: Path | None = None) -> DatosCargados:
    """Carga el CSV sintético distribuido con el proyecto (origen: sintético)."""
    ruta = Path(ruta) if ruta else cfg.SYNTHETIC_CSV
    return DatosCargados(carga=cargar_sinteticos(ruta), fuente=FUENTE_SINTETICA_INCLUIDA)


def cargar_subida(archivo, nombre_archivo: str | None = None,
                  origen: str = cfg.ORIGEN_DESCONOCIDO) -> DatosCargados:
    """Carga un archivo subido (objeto en memoria). No se guarda en disco.

    `archivo` puede ser el objeto de `st.file_uploader` o cualquier objeto
    binario con `read()`. El origen por defecto es DESCONOCIDO.
    """
    carga = cargar_archivo(archivo, nombre_archivo=nombre_archivo, origen_datos=origen)
    return DatosCargados(carga=carga, fuente=FUENTE_ARCHIVO_CARGADO)


# ------------------------------------------------------------ Disponibilidad
def motivo_no_entrenable(carga: ResultadoCarga | None) -> str:
    """'' si el archivo permite entrenar; si no, el motivo en texto.

    Aplica las mismas condiciones previas que `src.model.entrenar`, que de todas
    formas las vuelve a comprobar al entrenar.
    """
    if carga is None:
        return "No hay datos cargados."
    if carga.origen not in ORIGENES_ENTRENABLES:
        return ("El origen de los datos es DESCONOCIDO. Para entrenar, declare de "
                "forma explícita si son reales o sintéticos al cargar el archivo.")
    if not carga.valido:
        return "El archivo no es válido; corrija los errores de validación."
    if carga.validacion.tipo != TIPO_HISTORICO:
        return ("El archivo no trae fechas de solicitud y de primera atención: no se "
                "puede calcular la espera ni entrenar. No se inventan fechas.")
    if not carga.apto_entrenamiento:
        return (f"Solo {carga.validacion.n_filas_entrenables} solicitudes tienen ambas "
                f"fechas; se necesitan al menos {cfg.MIN_FILAS_ENTRENAMIENTO}.")
    return ""


@dataclass
class Disponibilidad:
    """Qué se puede hacer con un archivo cargado."""

    valido: bool
    tipo: str
    descripcion_tipo: str
    n_filas: int
    n_filas_con_ambas_fechas: int
    analisis: dict[str, tuple[bool, str]] = field(default_factory=dict)
    entrenable: bool = False
    motivo_entrenamiento: str = ""


def disponibilidad(carga: ResultadoCarga, informe: InformeAnalisis | None = None) -> Disponibilidad:
    """Resume qué análisis están disponibles y si se puede entrenar."""
    informe = informe or analizar_todo(carga)
    motivo = motivo_no_entrenable(carga)
    return Disponibilidad(
        valido=carga.valido,
        tipo=carga.validacion.tipo,
        descripcion_tipo=DESCRIPCION_TIPO[carga.validacion.tipo],
        n_filas=carga.validacion.n_filas if carga.valido else 0,
        n_filas_con_ambas_fechas=(carga.validacion.n_filas_entrenables
                                  if carga.validacion.tipo == TIPO_HISTORICO else 0),
        analisis={a.nombre: (a.disponible, a.motivo) for a in informe.analisis()},
        entrenable=not motivo,
        motivo_entrenamiento=motivo,
    )


# ------------------------------------------------------------ Filtros
@dataclass
class InfoFiltro:
    activo: bool
    n_total: int
    n_filtradas: int
    descripcion: str


def opciones_filtro(carga: ResultadoCarga) -> dict[str, list[str]]:
    """Filtros que tienen sentido para el archivo: solo columnas presentes."""
    if not carga.valido:
        return {}
    opciones = {}
    if cfg.COL_AREA in carga.df.columns:
        opciones[cfg.COL_AREA] = list(cfg.AREAS)
    if cfg.COL_TURNO in carga.df.columns:
        opciones[cfg.COL_TURNO] = list(cfg.TURNOS)
    return opciones


def filtrar_solicitudes(df: pd.DataFrame, areas=None, turnos=None) -> tuple[pd.DataFrame, InfoFiltro]:
    """Devuelve una COPIA filtrada por área y turno; el original no cambia.

    Un filtro se considera activo solo si se eligió un subconjunto propio de los
    valores permitidos. Con un filtro activo, las solicitudes sin ese dato no se
    pueden asignar a ningún grupo y quedan fuera (se informa en la descripción).
    """
    mascara = pd.Series(True, index=df.index)
    partes = []
    for col, elegidos, permitidos, nombre in (
        (cfg.COL_AREA, areas, cfg.AREAS, "Área"),
        (cfg.COL_TURNO, turnos, cfg.TURNOS, "Turno"),
    ):
        if elegidos is None or col not in df.columns:
            continue
        elegidos = [v for v in permitidos if v in set(elegidos)]
        if len(elegidos) == len(permitidos):
            continue
        mascara &= df[col].isin(elegidos)
        partes.append(f"{nombre}: {', '.join(elegidos) if elegidos else 'ninguno'}")
    filtrado = df.loc[mascara].copy()
    activo = bool(partes)
    descripcion = ("Sin filtros: se analizan todas las solicitudes." if not activo else
                   "Filtro aplicado (" + "; ".join(partes) + f"): {len(filtrado)} de "
                   f"{len(df)} solicitudes. Los porcentajes se calculan dentro del "
                   "subconjunto filtrado.")
    return filtrado, InfoFiltro(activo=activo, n_total=len(df), n_filtradas=len(filtrado),
                                descripcion=descripcion)


def analizar_con_filtros(carga: ResultadoCarga, areas=None, turnos=None
                         ) -> tuple[InformeAnalisis, InfoFiltro]:
    """Ejecuta los análisis de `src.analytics` sobre la selección indicada."""
    if not carga.valido:
        informe = analizar_todo(carga)
        return informe, InfoFiltro(False, 0, 0, "El archivo no es válido.")
    df, info = filtrar_solicitudes(carga.df, areas, turnos)
    if not info.activo:
        return analizar_todo(carga), info
    origen = carga.origen
    informe = InformeAnalisis(
        nombre_archivo=carga.nombre_archivo, origen=origen,
        tipo_archivo=carga.validacion.tipo, n_filas=len(df), valido=True,
        asistencia=analizar_asistencia(df, origen),
        responsables=analizar_responsables(df, origen),
        turnos=analizar_turnos(df, origen),
        espera=analizar_espera(df, origen),
        errores=[],
    )
    return informe, info


def grupos_con_pocos_casos(informe: InformeAnalisis) -> list[str]:
    """Grupos de la tabla de espera marcados con 'pocos casos'."""
    tabla = informe.espera.tabla
    if not informe.espera.disponible or tabla is None or "observacion" not in tabla:
        return []
    marcados = tabla[tabla["observacion"] != ""]
    return [f"{a} / {t} (n={n})" for a, t, n in
            zip(marcados[cfg.COL_AREA], marcados[cfg.COL_TURNO], marcados["n"])]


# ------------------------------------------------------------ Modelo
@dataclass
class EstadoModelo:
    """Estado del modelo distribuido con el proyecto."""

    disponible: bool
    ruta: Path
    modelo: ModeloEspera | None = None
    error: str = ""


def estado_modelo_distribuido(ruta: Path | None = None) -> EstadoModelo:
    """Intenta cargar el modelo distribuido. Nunca lanza errores."""
    ruta = Path(ruta) if ruta else cfg.MODEL_PATH
    try:
        return EstadoModelo(disponible=True, ruta=ruta, modelo=cargar_modelo(ruta))
    except ErrorModelo as e:
        return EstadoModelo(disponible=False, ruta=ruta, error=str(e))
    except Exception as e:  # cualquier problema inesperado: se informa, no se oculta
        return EstadoModelo(disponible=False, ruta=ruta,
                            error=f"No se pudo cargar el modelo ({type(e).__name__}).")


def entrenar_en_sesion(datos: DatosCargados, meses_recientes: int | None = None
                       ) -> ResultadoEntrenamiento:
    """Entrena con los datos cargados SIN guardar nada en disco.

    Lanza ErrorModelo (mensaje para mostrar) si los datos no son adecuados.
    """
    motivo = motivo_no_entrenable(datos.carga)
    if motivo:
        raise ErrorModelo(motivo)
    return entrenar(datos.carga, guardar=False, meses_recientes=meses_recientes)


# ------------------------------------------------------------ Modelo institucional
@dataclass
class EstadoInstitucional:
    """Estado del modelo institucional (entrenado con datos reales)."""

    existe: bool
    utilizable: bool
    modelo: ModeloEspera | None = None
    motivos: list[str] = field(default_factory=list)


def estado_modelo_institucional(ruta: Path | None = None, hoy: datetime | None = None
                                ) -> EstadoInstitucional:
    """Carga el modelo institucional y revisa los criterios. Nunca lanza errores.
    Un modelo que no cumple los criterios NO se usa para predecir."""
    ruta = Path(ruta) if ruta else cfg.MODEL_PATH_INSTITUCIONAL
    if not ruta.is_file():
        return EstadoInstitucional(False, False, motivos=[
            "Todavía no hay un modelo institucional. Cargue un histórico REAL con fechas, "
            "entrénelo y guárdelo en «Entrenamiento y evaluación»."])
    try:
        modelo = cargar_modelo(ruta)
    except ErrorModelo as e:
        return EstadoInstitucional(True, False, motivos=[str(e)])
    except Exception as e:
        return EstadoInstitucional(True, False, motivos=[
            f"No se pudo cargar el modelo institucional ({type(e).__name__})."])
    motivos = evaluar_criterios_institucionales(modelo, hoy)
    return EstadoInstitucional(True, not motivos, modelo, motivos)


def _respaldar(ruta_modelo: Path) -> Path | None:
    """Copia el modelo institucional actual (y sus metadatos) a respaldos/."""
    if not ruta_modelo.is_file():
        return None
    cfg.RESPALDOS_DIR.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = cfg.RESPALDOS_DIR / f"modelo_espera_{marca}.joblib"
    shutil.copy2(ruta_modelo, destino)
    meta = ruta_modelo.with_name(ruta_modelo.stem + "_meta.json")
    if meta.is_file():
        shutil.copy2(meta, destino.with_name(destino.stem + "_meta.json"))
    respaldos = sorted(cfg.RESPALDOS_DIR.glob("modelo_espera_*.joblib"))
    for viejo in respaldos[:-cfg.MAX_RESPALDOS]:
        viejo.unlink(missing_ok=True)
        viejo.with_name(viejo.stem + "_meta.json").unlink(missing_ok=True)
    return destino


def guardar_modelo_institucional(resultado: ResultadoEntrenamiento, ruta: Path | None = None,
                                 hoy: datetime | None = None) -> tuple[Path, Path | None]:
    """Guarda un modelo REAL que cumple los criterios, respaldando el anterior.

    Devuelve (ruta del modelo, ruta del respaldo o None). Lanza ErrorModelo con un
    mensaje claro si no cumple los criterios o si no hay permiso de escritura.
    """
    ruta = Path(ruta) if ruta else cfg.MODEL_PATH_INSTITUCIONAL
    motivos = evaluar_criterios_institucionales(resultado.modelo, hoy)
    if motivos:
        raise ErrorModelo("El modelo no cumple los criterios para uso institucional: "
                          + " ".join(motivos))
    try:
        respaldo = _respaldar(ruta)
        guardar_modelo(resultado.modelo, ruta)
    except OSError as e:
        raise ErrorModelo(MENSAJE_SIN_PERMISO.format(ruta=ruta.parent)) from e
    return ruta, respaldo


def listar_respaldos() -> list[Path]:
    if not cfg.RESPALDOS_DIR.is_dir():
        return []
    return sorted(cfg.RESPALDOS_DIR.glob("modelo_espera_*.joblib"), reverse=True)


def regenerar_modelo_distribuido(ruta_csv: Path | None = None, ruta_modelo: Path | None = None
                                 ) -> ResultadoEntrenamiento:
    """Reentrena el modelo distribuido con el CSV SINTÉTICO incluido y lo guarda.

    Es el mismo procedimiento que `python -m src.model entrenar --origen sintetico`.
    Nunca usa archivos cargados por la persona usuaria.
    """
    ruta_modelo = Path(ruta_modelo) if ruta_modelo else cfg.MODEL_PATH
    datos = cargar_sintetico_incluido(ruta_csv)
    if not datos.carga.valido:
        raise ErrorModelo("No se pudo cargar el archivo sintético incluido: "
                          + "; ".join(datos.carga.validacion.errores))
    try:
        return entrenar(datos.carga, guardar=True, ruta_modelo=ruta_modelo)
    except OSError as e:
        raise ErrorModelo(MENSAJE_SIN_PERMISO.format(ruta=ruta_modelo.parent)) from e


def avisos_origenes(origen_datos: str | None, origen_modelo: str, tipo_modelo: str) -> list[str]:
    """Advertencias para distinguir el origen de los datos del origen del modelo."""
    avisos = []
    if tipo_modelo == MODELO_SESION:
        avisos.append(AVISO_MODELO_SESION)
    if (tipo_modelo == MODELO_DISTRIBUIDO and origen_modelo == cfg.ORIGEN_SINTETICO
            and origen_datos is not None and origen_datos != cfg.ORIGEN_SINTETICO):
        avisos.append(AVISO_MODELO_SINTETICO_CON_DATOS_NO_SINTETICOS)
    return avisos


def tabla_metricas(metricas: dict) -> pd.DataFrame:
    """Tabla legible que compara los métodos en la validación temporal."""
    if not metricas:
        return pd.DataFrame(columns=["Método", "MAE (días)", "Elegido"])
    elegido = metricas.get("metodo_elegido")
    filas = [(METODO_BASE, metricas.get("mae_baseline"))]
    if metricas.get("mae_mediana_area_turno") is not None:   # modelos anteriores no lo tienen
        filas.append((METODO_MEDIANA_AT, metricas.get("mae_mediana_area_turno")))
    filas.append((METODO_MODELO, metricas.get("mae_modelo")))
    return pd.DataFrame({
        "Método": [NOMBRE_CORTO_METODO[m] for m, _ in filas],
        "MAE (días)": [v for _, v in filas],
        "Elegido": ["Sí" if m == elegido else "No" for m, _ in filas],
    })


__all__ = [
    "ETIQUETA_ORIGEN", "FUENTE_SINTETICA_INCLUIDA", "FUENTE_ARCHIVO_CARGADO",
    "MODELO_DISTRIBUIDO", "MODELO_SESION", "DatosCargados", "Disponibilidad",
    "EstadoModelo", "InfoFiltro", "analizar_con_filtros", "avisos_origenes",
    "cargar_sintetico_incluido", "cargar_subida", "disponibilidad", "entrenar_en_sesion",
    "estado_modelo_distribuido", "etiqueta_origen", "filtrar_solicitudes",
    "grupos_con_pocos_casos", "motivo_no_entrenable", "opciones_filtro",
    "regenerar_modelo_distribuido", "tabla_metricas", "modo_actual", "es_demostracion",
    "EstadoInstitucional", "estado_modelo_institucional", "guardar_modelo_institucional",
    "listar_respaldos",
]
