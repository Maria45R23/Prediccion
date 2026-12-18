"""
Validación de datos de solicitudes (IAJU - módulo predictivo).

Este módulo NO lee archivos y NO modifica el DataFrame que recibe: solo lo
revisa y devuelve un informe (`ResultadoValidacion`) con errores y
advertencias claros. La lectura de archivos está en `src/loader.py`.

Tipos de archivo que distingue
------------------------------
HISTORICO_COMPLETO   Trae todas las columnas de `config.COLUMNAS_REQUERIDAS`
                     (incluye las dos fechas). Puede servir para entrenar.
SOLO_COLUMNAS_IAJU   Solo trae las columnas originales de las listas del IAJU
                     (turno, asistencia, responsable; área opcional) y NO trae
                     fechas. Sirve para análisis, NO para entrenar, porque sin
                     fechas no existe tiempo de espera. Nunca se inventan.
INVALIDO             Falta algo o hay errores que deben corregirse.

Reglas de validación
--------------------
- Valores permitidos de área, turno y asistencia: los de `config.py`.
- Fechas en texto: AAAA-MM-DD o DD/MM/AAAA (no se adivina el orden día/mes).
  También se aceptan fechas reales de Excel.
- Solicitudes pendientes: una fecha de primera atención VACÍA es una
  advertencia (no un error). No se usan para entrenar ni se les inventa fecha.
  Solo en esas filas se tolera la asistencia vacía.
- Si el archivo trae `espera_dias`, debe coincidir con la diferencia de fechas.
- Los números de fila de los mensajes cuentan el encabezado como fila 1
  (igual que en Excel), siempre que el DataFrame conserve el orden del archivo.
"""
from __future__ import annotations

import contextvars
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Permite ejecutar también como script suelto desde cualquier carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402

# ------------------------------------------------------------ Constantes
TIPO_HISTORICO = "historico_completo"
TIPO_SOLO_IAJU = "solo_columnas_iaju"
TIPO_INVALIDO = "invalido"

DESCRIPCION_TIPO = {
    TIPO_HISTORICO: "Histórico completo (puede servir para entrenar)",
    TIPO_SOLO_IAJU: "Solo columnas originales del IAJU (solo análisis, sin fechas)",
    TIPO_INVALIDO: "Inválido",
}

# Columnas mínimas de las listas originales del IAJU (sin Nombre ni Teléfono)
COLUMNAS_MINIMAS_IAJU = [cfg.COL_TURNO, cfg.COL_ASISTENCIA, cfg.COL_RESPONSABLE]
COLUMNAS_FECHA = [cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION]
COLUMNAS_CONOCIDAS = cfg.COLUMNAS_REQUERIDAS + [cfg.COL_ESPERA]

CATEGORIAS_PERMITIDAS = {
    cfg.COL_AREA: cfg.AREAS,
    cfg.COL_TURNO: cfg.TURNOS,
    cfg.COL_ASISTENCIA: cfg.ASISTENCIA_VALORES,
}

# Formatos NO ambiguos que se aceptan (el día siempre va antes del mes, como en
# México). Un año de 2 dígitos (15/03/26) NO se acepta: no se adivina el siglo.
_FORMATOS_BASE = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
FORMATOS_FECHA = tuple(
    f + h for f in _FORMATOS_BASE for h in ("", " %H:%M", " %H:%M:%S", "T%H:%M:%S")
)
ANIO_MINIMO, ANIO_MAXIMO = 2000, 2100
ESPERA_ALTA_DIAS = 365      # solo genera una advertencia
MAX_FILAS_EN_MENSAJE = 5

# Números de fila del archivo original (los pone el cargador cuando ignora filas
# vacías o de título). Es por hilo/sesión, así que es seguro en Streamlit.
_FILAS_ARCHIVO: contextvars.ContextVar = contextvars.ContextVar("filas_archivo", default=None)


# ------------------------------------------------------------ Resultado
@dataclass
class ResultadoValidacion:
    """Informe de una validación."""

    tipo: str = TIPO_INVALIDO
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    n_filas: int = 0
    # Filas con ambas fechas válidas y espera >= 0 (candidatas a entrenar).
    # Si "atendida" significa además "asistió" se decide en la Etapa 4.
    n_filas_entrenables: int = 0

    @property
    def es_valido(self) -> bool:
        return not self.errores and self.tipo != TIPO_INVALIDO

    @property
    def apto_entrenamiento(self) -> bool:
        """Histórico completo, sin errores y con suficientes filas
        (config.MIN_FILAS_ENTRENAMIENTO, pensado para datos reales)."""
        return (
            self.es_valido
            and self.tipo == TIPO_HISTORICO
            and self.n_filas_entrenables >= cfg.MIN_FILAS_ENTRENAMIENTO
        )

    def resumen(self) -> str:
        lineas = [
            f"Tipo de archivo: {DESCRIPCION_TIPO[self.tipo]}",
            f"Filas leídas: {self.n_filas}",
        ]
        if self.tipo == TIPO_HISTORICO:
            lineas.append(f"Filas con ambas fechas (candidatas a entrenar): "
                          f"{self.n_filas_entrenables}")
        if self.errores:
            lineas.append(f"\nERRORES ({len(self.errores)}) - corrija antes de continuar:")
            lineas += [f"  - {e}" for e in self.errores]
        if self.advertencias:
            lineas.append(f"\nADVERTENCIAS ({len(self.advertencias)}):")
            lineas += [f"  - {a}" for a in self.advertencias]
        lineas.append("\nResultado: " + ("VÁLIDO" if self.es_valido else "NO VÁLIDO"))
        return "\n".join(lineas)


# ------------------------------------------------- Nombres de columnas
def _sin_acentos(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )


def normalizar_nombre_columna(nombre) -> str:
    """'Responsable de atención' -> 'responsable_de_atencion'."""
    texto = _sin_acentos(str(nombre)).strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")


def es_columna_personal(nombre) -> bool:
    """True si la columna es Nombre/Teléfono (o una variante evidente).

    Coincide ignorando mayúsculas y acentos. También detecta nombres que
    contienen 'telefono' o 'celular', y los que empiezan con 'nombre'
    (excepto los que hablan del responsable).
    """
    n = normalizar_nombre_columna(nombre)
    exactos = {normalizar_nombre_columna(c) for c in cfg.COLUMNAS_PERSONALES}
    return (
        n in exactos
        or any(p in n for p in ("telefono", "celular", "curp", "correo", "email",
                                "domicilio", "direccion", "apellido"))
        or (n.startswith("nombre") and "responsable" not in n)
    )


# ------------------------------------------------------------ Utilidades
def _vacio_valor(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _es_vacio(serie: pd.Series) -> pd.Series:
    """True donde la celda está vacía (None, NaN, NaT o solo espacios)."""
    return serie.map(_vacio_valor).astype(bool)


def _formato_filas(mascara) -> str:
    pos = np.flatnonzero(np.asarray(mascara))
    filas = _FILAS_ARCHIVO.get()
    if filas is not None and len(filas) == len(np.asarray(mascara)):
        pos = np.asarray(filas)[pos]          # filas reales del archivo
    else:
        pos = pos + 2                          # +2: encabezado es la fila 1
    visibles = ", ".join(str(p) for p in pos[:MAX_FILAS_EN_MENSAJE])
    if len(pos) > MAX_FILAS_EN_MENSAJE:
        visibles += f" y {len(pos) - MAX_FILAS_EN_MENSAJE} más"
    return ("fila " if len(pos) == 1 else "filas ") + visibles


def texto_seguro(texto: str) -> str:
    """Oculta valores que podrían ser datos personales (nombres, CURP, teléfonos).

    Se muestra el valor solo si es corto, de máximo dos palabras y con menos de
    4 dígitos; si no, solo sus primeras letras. La fila siempre se indica.
    """
    texto = str(texto)
    digitos = sum(c.isdigit() for c in texto)
    if len(texto) <= 20 and texto.count(" ") <= 1 and digitos < 4:
        return texto
    return texto[:2] + "… (oculto por privacidad)"


def _ejemplos(serie: pd.Series, maximo: int = 3, seguro: bool = True) -> str:
    vistos: list[str] = []
    for v in serie:
        texto = texto_seguro(v) if seguro else str(v)
        if not seguro and (len(texto) > 20 or texto.count(" ") > 1):
            texto = texto_seguro(texto)        # no parece fecha: se oculta
        if texto not in vistos:
            vistos.append(texto)
        if len(vistos) == maximo:
            break
    return ", ".join(f"'{t}'" for t in vistos)


def _normalizar_valor(v) -> str:
    return _sin_acentos(str(v)).strip().lower()


# ------------------------------------------------------------ Fechas
def _convertir_fecha(v):
    """Devuelve (fecha o NaT, es_invalida)."""
    if _vacio_valor(v):
        return pd.NaT, False
    if isinstance(v, str):
        texto = v.strip()
        for formato in FORMATOS_FECHA:
            try:
                return pd.Timestamp(datetime.strptime(texto, formato)), False
            except (ValueError, OverflowError):
                continue
        return pd.NaT, True
    if isinstance(v, (datetime, date)):
        try:
            return pd.Timestamp(v).normalize(), False
        except (ValueError, OverflowError):
            return pd.NaT, True
    return pd.NaT, True  # números u otros tipos: no se adivina


def parsear_fechas(serie: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Convierte una columna a fechas SIN adivinar formatos.

    Devuelve (fechas, invalidas):
      fechas    Serie datetime64; NaT donde la celda está vacía o es inválida.
      invalidas Serie bool; True donde HAY un valor pero no es una fecha válida.
    Acepta AAAA-MM-DD, DD/MM/AAAA y fechas reales de Excel (se descarta la hora).
    """
    if pd.api.types.is_datetime64_any_dtype(serie):
        return serie.dt.normalize(), pd.Series(False, index=serie.index)
    resultados = [_convertir_fecha(v) for v in serie]
    fechas = pd.to_datetime(pd.Series([r[0] for r in resultados], index=serie.index))
    invalidas = pd.Series([r[1] for r in resultados], index=serie.index, dtype=bool)
    return fechas, invalidas


# ------------------------------------------------- Validaciones por tema
def _validar_categoria(df, col, permitidos, res, vacios_permitidos=None) -> None:
    serie = df[col]
    vacio = _es_vacio(serie)
    vacio_error = vacio if vacios_permitidos is None else (vacio & ~vacios_permitidos)
    if vacio_error.any():
        res.errores.append(
            f"Columna '{col}': {int(vacio_error.sum())} valor(es) vacío(s) "
            f"({_formato_filas(vacio_error)}). Complete esas celdas."
        )
    malos = ~vacio & ~serie.isin(permitidos)
    if malos.any():
        por_normalizado = {_normalizar_valor(p): p for p in permitidos}
        sugerencias = []
        for v in dict.fromkeys(serie[malos].tolist()):
            correcto = por_normalizado.get(_normalizar_valor(v))
            if correcto:
                sugerencias.append(f"'{v}' → '{correcto}'")
        extra = f" Posible corrección: {'; '.join(sugerencias)}." if sugerencias else ""
        res.errores.append(
            f"Columna '{col}': {int(malos.sum())} valor(es) no permitido(s) "
            f"{_ejemplos(serie[malos])} ({_formato_filas(malos)}). "
            f"Valores permitidos: {', '.join(permitidos)}.{extra}"
        )


def _validar_responsable(df, res, vacios_permitidos=None) -> None:
    vacio = _es_vacio(df[cfg.COL_RESPONSABLE])
    if vacios_permitidos is not None:
        vacio = vacio & ~vacios_permitidos
    if vacio.any():
        res.errores.append(
            f"Columna '{cfg.COL_RESPONSABLE}': {int(vacio.sum())} valor(es) vacío(s) "
            f"({_formato_filas(vacio)}). Indique el responsable de atención."
        )


def _validar_id(df, res) -> None:
    ids = df[cfg.COL_ID].map(lambda v: "" if _vacio_valor(v) else str(v).strip())
    vacio = ids == ""
    if vacio.any():
        res.errores.append(
            f"Columna '{cfg.COL_ID}': {int(vacio.sum())} valor(es) vacío(s) "
            f"({_formato_filas(vacio)})."
        )
    repetido = ~vacio & ids.duplicated(keep=False)
    if repetido.any():
        res.errores.append(
            f"Columna '{cfg.COL_ID}': {int(repetido.sum())} fila(s) con ID repetido "
            f"{_ejemplos(ids[repetido])} ({_formato_filas(repetido)}). "
            "Cada solicitud debe tener un ID único."
        )


def _validar_fechas_y_espera(df, res) -> None:
    fs_col, fa_col = cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION
    fechas, invalidas, vacias = {}, {}, {}
    for col in COLUMNAS_FECHA:
        fechas[col], invalidas[col] = parsear_fechas(df[col])
        vacias[col] = _es_vacio(df[col])

        if invalidas[col].any():
            res.errores.append(
                f"Columna '{col}': {int(invalidas[col].sum())} fecha(s) con formato "
                f"incorrecto {_ejemplos(df[col][invalidas[col]], seguro=False)} "
                f"({_formato_filas(invalidas[col])}). "
                "Use AAAA-MM-DD (ej. 2026-03-15) o DD/MM/AAAA (ej. 15/03/2026), con el "
                "año en 4 dígitos. No se adivinan fechas ambiguas."
            )
        anio = fechas[col].dt.year
        fuera = fechas[col].notna() & ((anio < ANIO_MINIMO) | (anio > ANIO_MAXIMO))
        if fuera.any():
            res.errores.append(
                f"Columna '{col}': {int(fuera.sum())} fecha(s) fuera del rango "
                f"{ANIO_MINIMO}-{ANIO_MAXIMO} ({_formato_filas(fuera)}). "
                "Revise si el año está mal escrito."
            )

    # Fecha de solicitud: siempre obligatoria
    if vacias[fs_col].any():
        res.errores.append(
            f"Columna '{fs_col}': {int(vacias[fs_col].sum())} valor(es) vacío(s) "
            f"({_formato_filas(vacias[fs_col])}). No se inventan fechas."
        )
    # Fecha de atención vacía = solicitud pendiente (advertencia)
    if vacias[fa_col].any():
        res.advertencias.append(
            f"{int(vacias[fa_col].sum())} solicitud(es) sin '{fa_col}' "
            f"({_formato_filas(vacias[fa_col])}): se tratan como pendientes. "
            "No se les inventa fecha ni espera y no se usarán para entrenar."
        )

    hoy = pd.Timestamp.now().normalize()
    for col in COLUMNAS_FECHA:
        futura = fechas[col].notna() & (fechas[col] > hoy)
        if futura.any():
            res.advertencias.append(
                f"Columna '{col}': {int(futura.sum())} fecha(s) posteriores a hoy "
                f"({_formato_filas(futura)}). Verifique que sean correctas."
            )

    fs, fa = fechas[fs_col], fechas[fa_col]
    ambas = fs.notna() & fa.notna()
    calculada = (fa - fs).dt.days
    negativa = ambas & (calculada < 0)
    if negativa.any():
        res.errores.append(
            f"'{fa_col}' es anterior a '{fs_col}' en {int(negativa.sum())} fila(s) "
            f"({_formato_filas(negativa)}): la espera sería negativa. "
            "Revise ambas fechas."
        )
    alta = ambas & (calculada > ESPERA_ALTA_DIAS)
    if alta.any():
        res.advertencias.append(
            f"{int(alta.sum())} fila(s) con espera mayor a {ESPERA_ALTA_DIAS} días "
            f"({_formato_filas(alta)}). Verifique que las fechas sean correctas."
        )
    res.n_filas_entrenables = int((ambas & ~negativa).sum())

    # Si el archivo ya trae espera_dias, debe coincidir con las fechas
    if cfg.COL_ESPERA in df.columns:
        col = cfg.COL_ESPERA
        numero = pd.to_numeric(df[col], errors="coerce")
        no_numerico = ~_es_vacio(df[col]) & numero.isna()
        if no_numerico.any():
            res.errores.append(
                f"Columna '{col}': {int(no_numerico.sum())} valor(es) no numérico(s) "
                f"{_ejemplos(df[col][no_numerico])} ({_formato_filas(no_numerico)})."
            )
        # Las filas con espera negativa ya se reportaron arriba; no se repiten
        distinta = ambas & ~negativa & numero.notna() & (numero != calculada)
        if distinta.any():
            res.errores.append(
                f"Columna '{col}': no coincide con '{fa_col}' - '{fs_col}' en "
                f"{int(distinta.sum())} fila(s) ({_formato_filas(distinta)}). "
                "Corrija el valor o elimine la columna (se calcula sola)."
            )


# ------------------------------------------------------------ Principal
def validar_dataframe(df: pd.DataFrame) -> ResultadoValidacion:
    """Valida un DataFrame ya leído (con nombres de columna internos).

    No modifica `df`. Devuelve un `ResultadoValidacion`.
    """
    res = ResultadoValidacion(n_filas=len(df))
    token = _FILAS_ARCHIVO.set(df.attrs.get("filas_archivo"))
    try:
        return _validar(df, res)
    finally:
        _FILAS_ARCHIVO.reset(token)


def _validar(df: pd.DataFrame, res: ResultadoValidacion) -> ResultadoValidacion:
    cols = list(df.columns)

    if len(df) == 0:
        res.errores.append(
            "El archivo no contiene filas de datos (solo encabezados o está vacío)."
        )
        return res

    repetidas = sorted({str(c) for c in cols if cols.count(c) > 1})
    if repetidas:
        res.errores.append(
            f"Hay columnas repetidas: {', '.join(repetidas)}. Deje una sola de cada una."
        )
        return res

    # --- Tipo de archivo según las columnas
    faltantes = [c for c in cfg.COLUMNAS_REQUERIDAS if c not in cols]
    if not faltantes:
        res.tipo = TIPO_HISTORICO
    elif not any(c in cols for c in COLUMNAS_FECHA) and all(
        c in cols for c in COLUMNAS_MINIMAS_IAJU
    ):
        res.tipo = TIPO_SOLO_IAJU
        res.advertencias.append(
            "El archivo no trae fechas, por lo que NO se puede calcular el tiempo de "
            "espera ni entrenar el modelo. Se usará solo para análisis de asistencia, "
            "responsable y turno. No se inventan fechas ni esperas."
        )
    else:
        res.errores.append(
            f"Faltan columnas obligatorias: {', '.join(faltantes)}. "
            f"Para entrenar el modelo el archivo debe traer: "
            f"{', '.join(cfg.COLUMNAS_REQUERIDAS)}. "
            f"Para solo análisis (sin fechas) debe traer: "
            f"{', '.join(COLUMNAS_MINIMAS_IAJU)}. "
            f"Columnas encontradas: {', '.join(str(c) for c in cols)}."
        )
        return res

    desconocidas = [str(c) for c in cols if c not in COLUMNAS_CONOCIDAS]
    if desconocidas:
        res.advertencias.append(
            f"Columnas no reconocidas (no se usan): {', '.join(desconocidas)}. "
            "Verifique que no contengan datos personales."
        )

    # --- Valores
    if res.tipo == TIPO_HISTORICO:
        pendientes = _es_vacio(df[cfg.COL_FECHA_ATENCION])
        _validar_id(df, res)
        _validar_categoria(df, cfg.COL_AREA, cfg.AREAS, res)
        _validar_categoria(df, cfg.COL_TURNO, cfg.TURNOS, res)
        # La asistencia solo puede faltar en solicitudes aún pendientes
        _validar_categoria(df, cfg.COL_ASISTENCIA, cfg.ASISTENCIA_VALORES, res,
                           vacios_permitidos=pendientes)
        # El responsable puede asignarse después (S2): puede faltar en pendientes
        _validar_responsable(df, res, vacios_permitidos=pendientes)
        _validar_fechas_y_espera(df, res)
        if res.es_valido and res.n_filas_entrenables < cfg.MIN_FILAS_ENTRENAMIENTO:
            res.advertencias.append(
                f"Solo {res.n_filas_entrenables} solicitud(es) tienen ambas fechas; "
                f"se recomiendan al menos {cfg.MIN_FILAS_ENTRENAMIENTO} para entrenar."
            )
    else:  # SOLO_IAJU
        for col in (cfg.COL_AREA, cfg.COL_TURNO, cfg.COL_ASISTENCIA):
            if col in cols:
                _validar_categoria(df, col, CATEGORIAS_PERMITIDAS[col], res)
        _validar_responsable(df, res)

    return res
