"""
Carga de archivos CSV / Excel (IAJU - módulo predictivo).

Flujo de `cargar_archivo`:
  1. Lee el archivo (CSV o .xlsx). El archivo original NUNCA se modifica.
  2. Solo se cargan las columnas que el sistema reconoce. Las personales
     (Nombre, Teléfono y variantes) y cualquier otra columna desconocida se
     excluyen en la propia lectura: nunca entran al DataFrame y nunca se
     guardan. Cada descarte queda en `resultado.cambios`.
  3. Reconoce los nombres de columnas del IAJU ("Responsable de atención" ->
     "responsable") ignorando mayúsculas y acentos.
  4. Valida con `src/validation.py`.
  5. Solo si es válido: convierte las fechas a tipo fecha y, si el archivo es
     histórico completo y no trae `espera_dias`, la CALCULA con las fechas que
     ya existen. Nunca se inventan fechas ni esperas.

Principio "nada silencioso": cada cambio queda anotado en `resultado.cambios`.

Los valores se leen como texto/objeto, sin que pandas los reinterprete (por
ejemplo, "NA" no se vuelve vacío). Solo las celdas realmente vacías son vacías.

Uso desde la línea de comandos (raíz del proyecto):
    python -m src.loader RUTA_DEL_ARCHIVO [--origen real|sintetico|desconocido]

Origen de los datos: si no se indica, es DESCONOCIDO. Un archivo solo se
etiqueta como REAL si quien lo carga lo declara de forma explícita.
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

# Permite ejecutar también como script suelto desde cualquier carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.validation import (  # noqa: E402
    COLUMNAS_CONOCIDAS,
    COLUMNAS_FECHA,
    TIPO_HISTORICO,
    TIPO_INVALIDO,
    ResultadoValidacion,
    es_columna_personal,
    normalizar_nombre_columna,
    parsear_fechas,
    validar_dataframe,
    _normalizar_valor,
    _vacio_valor,
)

EXTENSIONES_CSV = (".csv",)
EXTENSIONES_EXCEL = (".xlsx", ".xlsm")
FILAS_BUSQUEDA_ENCABEZADO = 15      # el encabezado puede estar debajo de un título
SEPARADORES_CSV = (",", ";", "\t", "|")


ORIGENES_VALIDOS = (cfg.ORIGEN_REAL, cfg.ORIGEN_SINTETICO, cfg.ORIGEN_DESCONOCIDO)
ETIQUETA_ORIGEN = {
    cfg.ORIGEN_REAL: "REAL",
    cfg.ORIGEN_SINTETICO: "SINTÉTICO (ficticio)",
    cfg.ORIGEN_DESCONOCIDO: "DESCONOCIDO (no se indicó; no se asume que sean datos reales)",
}


class ErrorLectura(Exception):
    """Problema al leer el archivo; el mensaje está pensado para mostrarse."""


# ------------------------------------------------------------ Resultado
@dataclass
class ResultadoCarga:
    """Resultado de cargar un archivo.

    df           DataFrame sin columnas personales (None si no se pudo leer).
                 Solo debe usarse si `valido` es True.
    validacion   Informe de errores y advertencias.
    origen       cfg.ORIGEN_REAL, cfg.ORIGEN_SINTETICO o cfg.ORIGEN_DESCONOCIDO.
    cambios      Lista de todo lo que el cargador cambió respecto al archivo.
    """

    df: pd.DataFrame | None
    validacion: ResultadoValidacion
    origen: str
    nombre_archivo: str
    cambios: list[str] = field(default_factory=list)

    @property
    def valido(self) -> bool:
        return self.df is not None and self.validacion.es_valido

    @property
    def apto_entrenamiento(self) -> bool:
        return self.valido and self.validacion.apto_entrenamiento

    def informe(self) -> str:
        etiqueta = ETIQUETA_ORIGEN.get(self.origen, self.origen)
        lineas = [f"Archivo: {self.nombre_archivo}", f"Origen de los datos: {etiqueta}"]
        if self.origen == cfg.ORIGEN_SINTETICO:
            lineas.append(cfg.AVISO_SINTETICO)
        lineas.append("")
        lineas.append(self.validacion.resumen())
        if self.cambios:
            lineas.append("\nCambios realizados al cargar (el archivo original no se modifica):")
            lineas += [f"  - {c}" for c in self.cambios]
        return "\n".join(lineas)


def _resultado_error(nombre: str, origen: str, mensaje: str,
                     cambios: list[str] | None = None) -> ResultadoCarga:
    return ResultadoCarga(
        df=None,
        validacion=ResultadoValidacion(tipo=TIPO_INVALIDO, errores=[mensaje]),
        origen=origen,
        nombre_archivo=nombre,
        cambios=cambios or [],
    )


# ------------------------------------------------------------ Lectura
def _obtener_bytes(origen_archivo, nombre_archivo: str | None) -> tuple[str, bytes]:
    """Acepta una ruta o un objeto tipo archivo (por ejemplo, de Streamlit)."""
    if isinstance(origen_archivo, (str, Path)):
        ruta = Path(origen_archivo)
        if not ruta.is_file():
            raise ErrorLectura(f"No se encontró el archivo: {ruta}")
        return ruta.name, ruta.read_bytes()
    if hasattr(origen_archivo, "read"):
        nombre = nombre_archivo or getattr(origen_archivo, "name", None)
        if not nombre:
            raise ErrorLectura(
                "No se pudo saber el nombre del archivo; indique nombre_archivo "
                "con su extensión (.csv o .xlsx)."
            )
        if hasattr(origen_archivo, "seek"):
            origen_archivo.seek(0)
        contenido = origen_archivo.read()
        if not isinstance(contenido, (bytes, bytearray)):
            raise ErrorLectura("El archivo debe leerse en modo binario.")
        return Path(str(nombre)).name, bytes(contenido)
    raise ErrorLectura("Tipo de origen no soportado: use una ruta o un archivo abierto.")


def _construir_mapa_nombres() -> dict[str, str]:
    """{nombre normalizado: nombre interno} para columnas e alias del IAJU."""
    mapa = {normalizar_nombre_columna(c): c for c in COLUMNAS_CONOCIDAS}
    for alias, interno in cfg.ALIAS_COLUMNAS_IAJU.items():
        mapa[normalizar_nombre_columna(alias)] = interno
    for interno, alias in cfg.ALIAS_COLUMNAS_NATURALES.items():
        for a in alias:
            mapa[normalizar_nombre_columna(a)] = interno
    return mapa


_DESTINO_POR_NOMBRE = _construir_mapa_nombres()


def _es_columna_reconocida(nombre) -> bool:
    """Solo estas columnas se cargan; todas las demás se descartan al leer."""
    return normalizar_nombre_columna(nombre) in _DESTINO_POR_NOMBRE


def _registrar_descartes(encabezado, cambios: list[str]) -> list[str]:
    """Anota en `cambios` las columnas que NO se van a cargar.

    Devuelve los nombres de las columnas desconocidas (no personales) descartadas.
    Solo se registran nombres de columna, nunca su contenido.
    """
    desconocidas: list[str] = []
    for c in encabezado:
        if es_columna_personal(c):
            cambios.append(
                f"Columna personal descartada al leer (no se carga ni se guarda): '{c}'."
            )
        elif not _es_columna_reconocida(c):
            desconocidas.append(str(c))
            cambios.append(
                f"Columna no reconocida descartada al leer "
                f"(no se carga ni se guarda): '{c}'."
            )
    if not any(_es_columna_reconocida(c) for c in encabezado):
        raise ErrorLectura(
            "Ninguna columna del archivo es reconocida. "
            f"Columnas encontradas: {', '.join(str(c) for c in encabezado)}. "
            f"Columnas esperadas: {', '.join(COLUMNAS_CONOCIDAS)} "
            "(o, para listas del IAJU: turno, asistencia, responsable)."
        )
    return desconocidas


def _buscar_fila_encabezado(filas: list[list]) -> int:
    """Índice (0 = primera fila) de la primera fila con al menos 2 columnas
    reconocidas. Si ninguna cumple, 0 (y el error se explica después)."""
    for i, fila in enumerate(filas[:FILAS_BUSQUEDA_ENCABEZADO]):
        if sum(1 for c in fila if not _vacio_valor(c) and _es_columna_reconocida(c)) >= 2:
            return i
    return 0


def _anotar_encabezado(fila: int, cambios: list[str]) -> None:
    if fila > 0:
        cambios.append(
            f"El encabezado se encontró en la fila {fila + 1}; se ignoraron las "
            f"{fila} fila(s) anteriores (títulos o notas; su contenido no se carga)."
        )


def _decodificar(contenido: bytes, cambios: list[str]) -> str:
    try:
        return contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        texto = contenido.decode("cp1252")
        nombre = "Windows-1252 (latin-1 de Excel)"
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
        nombre = "latin-1"
    cambios.append(
        f"El CSV no estaba en UTF-8; se leyó como {nombre}. "
        "Revise que los acentos se vean bien."
    )
    return texto


def _detectar_separador(lineas: list[str]) -> str:
    muestra = "\n".join(lineas[:FILAS_BUSQUEDA_ENCABEZADO])
    try:
        return csv.Sniffer().sniff(muestra, delimiters="".join(SEPARADORES_CSV)).delimiter
    except csv.Error:
        conteos = {s: muestra.count(s) for s in SEPARADORES_CSV}
        return max(conteos, key=conteos.get) if max(conteos.values()) else ","


def _leer_csv(contenido: bytes, cambios: list[str]) -> tuple[pd.DataFrame, list[str], int]:
    texto = _decodificar(contenido, cambios)
    if not texto.strip():
        raise ErrorLectura("El archivo está vacío.")

    lineas = texto.splitlines()
    sep = _detectar_separador(lineas)
    if sep == "\t":
        cambios.append("El CSV usa tabuladores como separador.")
    filas = list(csv.reader(lineas[:FILAS_BUSQUEDA_ENCABEZADO], delimiter=sep))
    fila_enc = _buscar_fila_encabezado(filas)
    _anotar_encabezado(fila_enc, cambios)

    encabezado = pd.read_csv(io.StringIO(texto), sep=sep, nrows=0, dtype=str,
                             skiprows=fila_enc).columns
    desconocidas = _registrar_descartes(list(encabezado), cambios)

    df = pd.read_csv(
        io.StringIO(texto),
        sep=sep,
        skiprows=fila_enc,
        dtype=str,                 # nada se reinterpreta
        keep_default_na=False,     # "NA", "null", etc. NO se vuelven vacíos
        na_values=[""],            # solo las celdas realmente vacías
        skip_blank_lines=False,    # las filas vacías se cuentan y se ignoran después
        usecols=_es_columna_reconocida,   # personales y desconocidas: nunca se cargan
    )
    return df, desconocidas, fila_enc


def _leer_excel(contenido: bytes, cambios: list[str]) -> tuple[pd.DataFrame, list[str]]:
    try:
        libro = pd.ExcelFile(io.BytesIO(contenido), engine="openpyxl")
    except ImportError as e:
        raise ErrorLectura(
            "Falta la librería 'openpyxl' para leer Excel. "
            "Instálela con: pip install openpyxl"
        ) from e
    hojas = libro.sheet_names
    hoja = hojas[0]
    if len(hojas) > 1:
        cambios.append(
            f"El libro tiene {len(hojas)} hojas; se leyó solo la primera ('{hoja}')."
        )
    primeras = pd.read_excel(libro, sheet_name=hoja, header=None,
                             nrows=FILAS_BUSQUEDA_ENCABEZADO, dtype=object)
    fila_enc = _buscar_fila_encabezado(primeras.values.tolist())
    _anotar_encabezado(fila_enc, cambios)
    encabezado = pd.read_excel(libro, sheet_name=hoja, nrows=0, header=fila_enc).columns
    desconocidas = _registrar_descartes(list(encabezado), cambios)

    df = pd.read_excel(
        libro,
        sheet_name=hoja,
        header=fila_enc,
        dtype=object,              # conserva fechas y números tal como están
        keep_default_na=False,
        na_values=[""],
        usecols=_es_columna_reconocida,   # personales y desconocidas: nunca se cargan
    )
    return df, desconocidas, fila_enc


# ------------------------------------------------- Nombres de columnas
def _estandarizar_columnas(df: pd.DataFrame, cambios: list[str]) -> pd.DataFrame:
    """Renombra columnas reconocidas al nombre interno y registra cada cambio."""
    nuevos = []
    for c in df.columns:
        interno = _DESTINO_POR_NOMBRE.get(normalizar_nombre_columna(c), c)
        if interno != c:
            cambios.append(f"Columna renombrada: '{c}' → '{interno}'.")
        nuevos.append(interno)

    repetidos = sorted({n for n in nuevos if nuevos.count(n) > 1})
    if repetidos:
        raise ErrorLectura(
            f"Hay columnas que significan lo mismo: {', '.join(repetidos)}. "
            "Deje una sola de cada una."
        )
    df.columns = nuevos
    return df


# ------------------------------------------------ Filas vacías y valores
def _quitar_filas_vacias(df: pd.DataFrame, fila_enc: int, cambios: list[str]) -> pd.DataFrame:
    """Ignora filas totalmente vacías y guarda el número de fila original del
    archivo (para que los mensajes indiquen la fila que se ve en Excel).

    Nota: en Excel, pandas ya omite las filas vacías del final; en medio del
    archivo la numeración se calcula con la posición leída.
    """
    numeros = [fila_enc + 2 + i for i in range(len(df))]
    vacia = pd.Series([all(_vacio_valor(v) for v in fila) for fila in df.itertuples(index=False)],
                      index=df.index, dtype=bool)
    n = int(vacia.sum())
    if n:
        cambios.append(f"Se ignoraron {n} fila(s) completamente vacía(s).")
    df = df.loc[~vacia.to_numpy()].reset_index(drop=True)
    df.attrs["filas_archivo"] = [x for x, v in zip(numeros, vacia.to_numpy()) if not v]
    return df


def _limpiar_texto(v):
    if isinstance(v, str):
        limpio = " ".join(v.split())
        return limpio if limpio else None
    return v


def _normalizar_valores(df: pd.DataFrame, cambios: list[str]) -> pd.DataFrame:
    """Corrige solo diferencias NO ambiguas y anota cada corrección:
    espacios sobrantes, mayúsculas/minúsculas, acentos y sinónimos de config.py.
    Un valor que no coincide con ninguno permitido se deja igual (la validación
    lo reporta): nunca se adivina."""
    permitidos = {cfg.COL_AREA: cfg.AREAS, cfg.COL_TURNO: cfg.TURNOS,
                  cfg.COL_ASISTENCIA: cfg.ASISTENCIA_VALORES}
    texto_cols = [c for c in df.columns if c != cfg.COL_ESPERA]
    espacios = 0
    for col in texto_cols:
        antes = df[col]
        despues = antes.map(_limpiar_texto)
        cambiados = antes.notna() & (antes.astype(str) != despues.astype(str))
        espacios += int(cambiados.sum())
        df[col] = despues
    if espacios:
        cambios.append(f"Se quitaron espacios sobrantes en {espacios} celda(s).")
    for col, valores in permitidos.items():
        if col not in df.columns:
            continue
        mapa = {_normalizar_valor(v): v for v in valores}
        mapa.update({k: v for k, v in cfg.SINONIMOS_VALORES.get(col, {}).items()})
        conteo: dict[tuple, int] = {}

        def corregir(v, valores=valores, mapa=mapa, conteo=conteo):
            if not isinstance(v, str) or v in valores:
                return v
            correcto = mapa.get(_normalizar_valor(v))
            if correcto:
                conteo[(v, correcto)] = conteo.get((v, correcto), 0) + 1
                return correcto
            return v

        df[col] = df[col].map(corregir)
        for (orig, nuevo), n in conteo.items():
            cambios.append(f"Columna '{col}': '{orig}' → '{nuevo}' en {n} celda(s).")
    return df


# ------------------------------------------------ Conversión post-validación
def _convertir_tipos(df: pd.DataFrame, cambios: list[str]) -> pd.DataFrame:
    """Solo se llama con un archivo histórico VÁLIDO."""
    for col in COLUMNAS_FECHA:
        df[col] = parsear_fechas(df[col])[0]
    cambios.append("Columnas de fecha convertidas a tipo fecha (se descarta la hora).")

    fs, fa = df[cfg.COL_FECHA_SOLICITUD], df[cfg.COL_FECHA_ATENCION]
    if cfg.COL_ESPERA in df.columns:
        df[cfg.COL_ESPERA] = pd.to_numeric(df[cfg.COL_ESPERA], errors="coerce")
        cambios.append(f"'{cfg.COL_ESPERA}' convertida a número "
                       "(coincide con las fechas; se conserva).")
    else:
        df[cfg.COL_ESPERA] = (fa - fs).dt.days
        cambios.append(
            f"Se calculó '{cfg.COL_ESPERA}' = '{cfg.COL_FECHA_ATENCION}' - "
            f"'{cfg.COL_FECHA_SOLICITUD}' con las fechas existentes. Las solicitudes "
            "sin fecha de atención quedan con espera vacía (no se inventa)."
        )
    return df


# ------------------------------------------------------------ Principal
def cargar_archivo(
    origen_archivo,
    nombre_archivo: str | None = None,
    origen_datos: str = cfg.ORIGEN_DESCONOCIDO,
) -> ResultadoCarga:
    """Lee, limpia (solo columnas personales) y valida un archivo CSV o Excel.

    origen_archivo  Ruta (str o Path) u objeto de archivo abierto.
    nombre_archivo  Obligatorio si se pasa un objeto sin atributo `name`.
    origen_datos    cfg.ORIGEN_DESCONOCIDO (por defecto), cfg.ORIGEN_SINTETICO o
                    cfg.ORIGEN_REAL. Un archivo NUNCA se considera real salvo que
                    quien lo carga lo declare de forma explícita.

    No lanza errores por problemas del archivo: devuelve un `ResultadoCarga`
    cuyo `validacion.errores` explica qué corregir. Revise `resultado.valido`.
    """
    if origen_datos not in ORIGENES_VALIDOS:
        raise ValueError(
            "origen_datos debe ser uno de: " + ", ".join(f"'{o}'" for o in ORIGENES_VALIDOS)
        )

    cambios: list[str] = []
    desconocidas: list[str] = []
    nombre = str(nombre_archivo or getattr(origen_archivo, "name", origen_archivo))
    try:
        nombre, contenido = _obtener_bytes(origen_archivo, nombre_archivo)
        extension = Path(nombre).suffix.lower()
        if extension in EXTENSIONES_CSV:
            df, desconocidas, fila_enc = _leer_csv(contenido, cambios)
        elif extension in EXTENSIONES_EXCEL:
            df, desconocidas, fila_enc = _leer_excel(contenido, cambios)
        elif extension == ".xls":
            raise ErrorLectura(
                "El formato .xls (Excel antiguo) no es compatible. "
                "Abra el archivo en Excel y guárdelo como .xlsx o .csv."
            )
        else:
            raise ErrorLectura(
                f"Formato '{extension or 'sin extensión'}' no soportado. "
                "Use un archivo .csv o .xlsx."
            )
        df = _estandarizar_columnas(df, cambios)
        df = _quitar_filas_vacias(df, fila_enc, cambios)
        df = _normalizar_valores(df, cambios)
    except ErrorLectura as e:
        return _resultado_error(nombre, origen_datos, str(e), cambios)
    except Exception as e:  # archivo dañado, hoja ilegible, etc.
        return _resultado_error(
            nombre, origen_datos,
            f"No se pudo leer el archivo ({type(e).__name__}). "
            "Verifique que no esté dañado ni protegido con contraseña.",
            cambios,
        )

    validacion = validar_dataframe(df)
    if desconocidas:
        validacion.advertencias.append(
            f"Se descartaron {len(desconocidas)} columna(s) no reconocida(s): "
            f"{', '.join(desconocidas)}. Si alguna era una columna obligatoria mal "
            "escrita, corrija su nombre y cargue el archivo de nuevo."
        )
    if validacion.es_valido and validacion.tipo == TIPO_HISTORICO:
        df = _convertir_tipos(df, cambios)
    df.attrs.pop("filas_archivo", None)

    return ResultadoCarga(df=df, validacion=validacion, origen=origen_datos,
                          nombre_archivo=nombre, cambios=cambios)


def cargar_sinteticos(ruta: Path = cfg.SYNTHETIC_CSV) -> ResultadoCarga:
    """Carga el CSV ficticio de la Etapa 2, marcado como origen sintético."""
    if not Path(ruta).is_file():
        return _resultado_error(
            Path(ruta).name, cfg.ORIGEN_SINTETICO,
            f"No existe {ruta}. Genere los datos ficticios con: python -m src.synthetic",
        )
    return cargar_archivo(ruta, origen_datos=cfg.ORIGEN_SINTETICO)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Lee y valida un archivo CSV/Excel de solicitudes."
    )
    parser.add_argument("archivo", type=Path, help="Ruta del archivo .csv o .xlsx")
    parser.add_argument("--origen", choices=list(ORIGENES_VALIDOS),
                        default=cfg.ORIGEN_DESCONOCIDO,
                        help="Origen de los datos: real, sintetico o desconocido "
                             "(por defecto desconocido; nunca se asume real).")
    args = parser.parse_args()

    resultado = cargar_archivo(args.archivo, origen_datos=args.origen)
    print(resultado.informe())
    sys.exit(0 if resultado.valido else 1)


if __name__ == "__main__":
    main()
