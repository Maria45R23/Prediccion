"""
Análisis descriptivo de solicitudes (IAJU - módulo predictivo).

Cuatro análisis, todos con pandas y a partir de un archivo ya cargado y validado
con `src/loader.py`:

  1. Asistencia      cantidad y porcentaje de "Asistió" / "No asistió".
  2. Responsables    solicitudes por responsable, SIN mostrar nombres:
                     se usan etiquetas "Responsable 1", "Responsable 2", ...
  3. Turnos          Matutino frente a Vespertino (y desglose por área si hay área).
  4. Tiempos de espera   promedio, mediana, mínimo y máximo por área y turno.

Reglas
------
- Cada fila es una SOLICITUD. El sistema no identifica personas únicas, así que
  una persona con varias solicitudes cuenta varias veces.
- Porcentajes: se calculan solo sobre las solicitudes que tienen el campo
  correspondiente. Los datos faltantes se cuentan y se muestran APARTE; nunca se
  rellenan ni se suponen.
- Responsables: las etiquetas se asignan por orden de cantidad (de mayor a menor;
  en empate, por orden de aparición en el archivo). Son propias de cada análisis:
  no son estables entre archivos ni permiten identificar a nadie. Los nombres
  originales nunca aparecen en ninguna salida. Solo se ignoran espacios sobrantes
  al inicio o al final de cada valor para agrupar.
- Esperas: SOLO solicitudes con fechas válidas y primera atención registrada.
  NO representan a las personas que siguen esperando (ver NOTA_ESPERA).
  Cada solicitud excluida se cuenta una sola vez, según el primer motivo que
  aplique. No se inventan fechas ni esperas.
- Si faltan columnas o datos, el análisis correspondiente se informa como
  "no disponible" y se explica por qué. Un archivo no válido no se analiza.
- Origen: cada análisis lleva la etiqueta del origen (REAL, SINTÉTICO u ORIGEN
  DESCONOCIDO). Con datos sintéticos se muestra el aviso de datos ficticios.
  Por defecto el origen es DESCONOCIDO: nunca se asume que sean datos reales.
- Ninguna función modifica el DataFrame recibido ni el archivo original.

Uso (desde la raíz del proyecto)
--------------------------------
    python -m src.analytics --origen sintetico
    python -m src.analytics --archivo RUTA_DEL_ARCHIVO --origen real
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

# Permite ejecutar también como script suelto desde cualquier carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.loader import ETIQUETA_ORIGEN, ORIGENES_VALIDOS, ResultadoCarga, cargar_archivo  # noqa: E402
from src.validation import DESCRIPCION_TIPO  # noqa: E402

# ------------------------------------------------------------ Constantes
MIN_CASOS_GRUPO = 10   # por debajo, el grupo se marca como "pocos casos"
TODAS_LAS_AREAS = "Todas las áreas"
TODOS_LOS_TURNOS = "Todos los turnos"
COL_SOLICITUDES = "solicitudes"
COL_PORCENTAJE = "porcentaje"
COL_OBSERVACION = "observacion"

ETIQUETA_CORTA = {
    cfg.ORIGEN_REAL: "REAL",
    cfg.ORIGEN_SINTETICO: "SINTÉTICO (ficticio)",
    cfg.ORIGEN_DESCONOCIDO: "ORIGEN DESCONOCIDO",
}
AVISO_ORIGEN_DESCONOCIDO = (
    "El origen de los datos no se declaró: se analizan sin asumir que sean reales."
)
NOTA_UNIDAD = (
    "Cada fila es una solicitud; el sistema no identifica personas únicas "
    "(una persona con varias solicitudes cuenta varias veces)."
)
NOTA_ESPERA = (
    "IMPORTANTE: estos resultados corresponden ÚNICAMENTE a solicitudes con fechas "
    "válidas y primera atención registrada. NO representan a las personas que siguen "
    "esperando: su espera aún no se conoce y no está incluida, por lo que estos "
    "valores pueden subestimar la espera real del servicio."
)


def avisos_origen(origen: str) -> list[str]:
    if origen == cfg.ORIGEN_SINTETICO:
        return [cfg.AVISO_SINTETICO]
    if origen == cfg.ORIGEN_DESCONOCIDO:
        return [AVISO_ORIGEN_DESCONOCIDO]
    return []


def _verificar_origen(origen: str) -> None:
    if origen not in ORIGENES_VALIDOS:
        raise ValueError(
            "origen debe ser uno de: " + ", ".join(f"'{o}'" for o in ORIGENES_VALIDOS)
        )


# ------------------------------------------------------------ Resultado
@dataclass
class ResultadoAnalisis:
    """Resultado de un análisis. Si `disponible` es False, `motivo` explica por qué."""

    nombre: str
    origen: str
    disponible: bool = False
    motivo: str = ""
    tabla: pd.DataFrame | None = None
    desglose: pd.DataFrame | None = None
    titulo_desglose: str = ""
    resumen: dict = field(default_factory=dict)       # conteos de apoyo
    lineas: list[str] = field(default_factory=list)   # texto antes de la tabla
    notas: list[str] = field(default_factory=list)    # texto después de la tabla
    advertencia_principal: str = ""                   # se muestra antes de los datos

    def texto(self) -> str:
        partes = [f"== {self.nombre.upper()} [{ETIQUETA_CORTA[self.origen]}] =="]
        if not self.disponible:
            partes.append(f"No disponible: {self.motivo}")
        if self.advertencia_principal:
            partes.append(self.advertencia_principal)
        partes += self.lineas
        if self.disponible and self.tabla is not None:
            partes += ["", _tabla_a_texto(self.tabla)]
        if self.disponible and self.desglose is not None:
            partes += ["", self.titulo_desglose, _tabla_a_texto(self.desglose)]
        partes += self.notas
        return "\n".join(partes)


def _tabla_a_texto(tabla: pd.DataFrame) -> str:
    """Texto con 1 decimal. Solo se redondea la copia que se muestra."""
    return "\n".join("  " + f for f in tabla.round(1).to_string(index=False, na_rep="").splitlines())


def _no_disponible(nombre, origen, motivo, resumen=None, lineas=None) -> ResultadoAnalisis:
    return ResultadoAnalisis(nombre=nombre, origen=origen, disponible=False, motivo=motivo,
                             resumen=resumen or {}, lineas=lineas or [])


# ------------------------------------------------------------ Utilidades
def _vacios(serie: pd.Series) -> pd.Series:
    """True donde la celda está vacía (None, NaN, NaT o solo espacios)."""
    def es_vacio(v):
        if v is None:
            return True
        if isinstance(v, str):
            return v.strip() == ""
        try:
            return bool(pd.isna(v))
        except (TypeError, ValueError):
            return False
    return serie.map(es_vacio).astype(bool)


def _motivo_columnas(df, columnas: list[str]) -> str:
    """Texto explicando por qué no se puede analizar, o '' si todo está bien."""
    if df is None:
        return ("No hay datos para analizar (el archivo no se pudo leer o no es válido).")
    faltan = [c for c in columnas if c not in df.columns]
    if faltan:
        return f"el archivo no tiene la columna {', '.join(repr(c) for c in faltan)}."
    return ""


def _lineas_conteo(campo: str, n_con: int, n_sin: int, n_no_rec: int) -> list[str]:
    lineas = [
        f"Solicitudes con dato de {campo}: {n_con} (base de los porcentajes)",
        f"Sin dato de {campo}: {n_sin} (se cuentan aparte; no entran en los porcentajes)",
    ]
    if n_no_rec:
        lineas.append(f"Con un valor no reconocido en {campo}: {n_no_rec} "
                      "(se cuentan aparte; no entran en los porcentajes)")
    return lineas


def _porcentajes(conteos: pd.Series, base: int) -> pd.Series:
    return conteos / base * 100 if base else pd.Series(float("nan"), index=conteos.index)


def _analizar_categorica(df, origen, nombre, campo, categorias) -> ResultadoAnalisis:
    """Asistencia y turnos comparten la misma lógica: categorías fijas de config."""
    _verificar_origen(origen)
    motivo = _motivo_columnas(df, [campo])
    if motivo:
        return _no_disponible(nombre, origen, motivo)

    serie = df[campo]
    vacio = _vacios(serie)
    presentes = serie[~vacio]
    reconocido = presentes.isin(categorias)
    n_con, n_no_rec, n_sin = int(reconocido.sum()), int((~reconocido).sum()), int(vacio.sum())
    resumen = {"n_filas": len(df), "n_con_dato": n_con, "n_sin_dato": n_sin,
               "n_no_reconocidos": n_no_rec}
    lineas = _lineas_conteo(campo, n_con, n_sin, n_no_rec)
    if n_con == 0:
        return _no_disponible(nombre, origen,
                              f"ninguna solicitud tiene el dato de {campo} registrado.",
                              resumen, lineas)

    conteos = pd.Series({c: int((presentes[reconocido] == c).sum()) for c in categorias})
    tabla = pd.DataFrame({campo: categorias,
                          COL_SOLICITUDES: conteos.to_numpy(),
                          COL_PORCENTAJE: _porcentajes(conteos, n_con).to_numpy()})
    return ResultadoAnalisis(nombre=nombre, origen=origen, disponible=True, tabla=tabla,
                             resumen=resumen, lineas=lineas)


# ------------------------------------------------------------ 1. Asistencia
def analizar_asistencia(df, origen: str = cfg.ORIGEN_DESCONOCIDO) -> ResultadoAnalisis:
    """Cantidad y porcentaje de solicitudes que asistieron y no asistieron."""
    r = _analizar_categorica(df, origen, "Asistencia", cfg.COL_ASISTENCIA,
                             cfg.ASISTENCIA_VALORES)
    if r.disponible:
        r.notas.append("Los porcentajes se calculan sobre las solicitudes con asistencia "
                       "registrada. Las solicitudes sin asistencia (por ejemplo, pendientes) "
                       "se informan aparte.")
    return r


# ------------------------------------------------------------ 2. Responsables
def analizar_responsables(df, origen: str = cfg.ORIGEN_DESCONOCIDO) -> ResultadoAnalisis:
    """Solicitudes por responsable, con etiquetas anónimas 'Responsable N'."""
    _verificar_origen(origen)
    nombre, campo = "Responsables", cfg.COL_RESPONSABLE
    motivo = _motivo_columnas(df, [campo])
    if motivo:
        return _no_disponible(nombre, origen, motivo)

    serie = df[campo]
    vacio = _vacios(serie)
    valores = serie[~vacio].map(lambda v: str(v).strip())   # copia: el original no cambia
    n_con, n_sin = len(valores), int(vacio.sum())
    resumen = {"n_filas": len(df), "n_con_dato": n_con, "n_sin_dato": n_sin,
               "n_no_reconocidos": 0, "n_responsables": int(valores.nunique())}
    lineas = _lineas_conteo(campo, n_con, n_sin, 0)
    if n_con == 0:
        return _no_disponible(nombre, origen,
                              "ninguna solicitud tiene responsable registrado.", resumen, lineas)

    # sort=False conserva el orden de aparición; el orden estable lo respeta en empates
    conteos = valores.groupby(valores, sort=False).size().sort_values(
        ascending=False, kind="stable")
    tabla = pd.DataFrame({
        campo: [f"Responsable {i}" for i in range(1, len(conteos) + 1)],
        COL_SOLICITUDES: conteos.to_numpy(),
        COL_PORCENTAJE: _porcentajes(conteos, n_con).to_numpy(),
    })
    lineas.append(f"Responsables distintos: {resumen['n_responsables']}")
    notas = ["Los nombres no se muestran. Las etiquetas se asignan por cantidad de "
             "solicitudes en este archivo; no son estables entre archivos.",
             "Los porcentajes se calculan sobre las solicitudes con responsable registrado."]
    return ResultadoAnalisis(nombre=nombre, origen=origen, disponible=True, tabla=tabla,
                             resumen=resumen, lineas=lineas, notas=notas)


# ------------------------------------------------------------ 3. Turnos
def analizar_turnos(df, origen: str = cfg.ORIGEN_DESCONOCIDO) -> ResultadoAnalisis:
    """Matutino frente a Vespertino; con desglose por área si el archivo trae área."""
    r = _analizar_categorica(df, origen, "Turnos", cfg.COL_TURNO, cfg.TURNOS)
    if not r.disponible:
        return r

    primero, segundo = cfg.TURNOS[0], cfg.TURNOS[1]
    n = dict(zip(r.tabla[cfg.COL_TURNO], r.tabla[COL_SOLICITUDES]))
    diferencia = int(n[primero] - n[segundo])
    r.resumen["diferencia"] = diferencia
    r.lineas.append(f"Diferencia ({primero} - {segundo}): {diferencia:+d} solicitudes")
    r.notas.append("Los porcentajes se calculan sobre las solicitudes con turno registrado.")

    if cfg.COL_AREA in df.columns:
        d = pd.DataFrame({cfg.COL_AREA: df[cfg.COL_AREA], cfg.COL_TURNO: df[cfg.COL_TURNO]})
        usable = d[cfg.COL_AREA].isin(cfg.AREAS) & d[cfg.COL_TURNO].isin(cfg.TURNOS)
        r.resumen["n_sin_area_o_turno_en_desglose"] = int((~usable).sum())
        cuenta = (d[usable].groupby([cfg.COL_AREA, cfg.COL_TURNO]).size()
                  .unstack(fill_value=0)
                  .reindex(index=cfg.AREAS, columns=cfg.TURNOS, fill_value=0))
        cuenta = cuenta[cuenta.sum(axis=1) > 0]
        if len(cuenta):
            total = cuenta.sum(axis=1)
            desglose = cuenta.copy()
            desglose["total"] = total
            for t in cfg.TURNOS:
                desglose[f"% {t}"] = cuenta[t] / total * 100
            r.desglose = desglose.reset_index().rename_axis(columns=None)
            r.titulo_desglose = ("Turnos por área (porcentaje dentro de cada área; solo "
                                 "solicitudes con área y turno registrados):")
            sin = r.resumen["n_sin_area_o_turno_en_desglose"]
            r.notas.append(f"Desglose por área: {sin} solicitud(es) sin área o turno "
                           "válidos no están incluidas.")
    return r


# ------------------------------------------------------------ 4. Tiempos de espera
def _numero(x):
    """Entero si el valor es entero; si no, decimal. No altera el valor."""
    x = float(x)
    return int(x) if x.is_integer() else x


def _estadisticos(esperas: pd.Series) -> dict:
    return {"n": int(len(esperas)), "promedio": float(esperas.mean()),
            "mediana": float(esperas.median()),
            "minimo": _numero(esperas.min()), "maximo": _numero(esperas.max())}


def analizar_espera(df, origen: str = cfg.ORIGEN_DESCONOCIDO) -> ResultadoAnalisis:
    """Promedio, mediana, mínimo y máximo de espera (en días) por área y turno.

    Solo cuenta solicitudes con fechas válidas y primera atención registrada.
    Espera un DataFrame cargado con `cargar_archivo` (que calcula `espera_dias`).
    """
    _verificar_origen(origen)
    nombre = "Tiempos de espera"
    if df is None:
        return _no_disponible(nombre, origen, _motivo_columnas(df, []))

    fechas = [cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION]
    if [c for c in fechas if c not in df.columns]:
        return _no_disponible(
            nombre, origen,
            "el archivo no trae las fechas de solicitud y de primera atención, por lo que "
            "no se puede calcular el tiempo de espera. No se inventan fechas ni esperas.")
    motivo = _motivo_columnas(df, [cfg.COL_AREA, cfg.COL_TURNO, cfg.COL_ESPERA])
    if motivo:
        extra = (" (cargue el archivo con cargar_archivo(), que la calcula a partir de las "
                 "fechas)" if cfg.COL_ESPERA in motivo else "")
        return _no_disponible(nombre, origen, motivo.rstrip(".") + extra + ".")

    # --- Cada solicitud excluida se cuenta una sola vez (primer motivo que aplique)
    sin_fs = _vacios(df[cfg.COL_FECHA_SOLICITUD])
    sin_fa = ~sin_fs & _vacios(df[cfg.COL_FECHA_ATENCION])
    grupo_ok = df[cfg.COL_AREA].isin(cfg.AREAS) & df[cfg.COL_TURNO].isin(cfg.TURNOS)
    sin_grupo = ~sin_fs & ~sin_fa & ~grupo_ok
    espera = pd.to_numeric(df[cfg.COL_ESPERA], errors="coerce")
    espera_mala = ~sin_fs & ~sin_fa & grupo_ok & (espera.isna() | (espera < 0))
    incluidas = ~(sin_fs | sin_fa | sin_grupo | espera_mala)

    resumen = {
        "n_filas": len(df), "n_incluidas": int(incluidas.sum()),
        "n_sin_fecha_solicitud": int(sin_fs.sum()),
        "n_sin_fecha_atencion": int(sin_fa.sum()),
        "n_sin_area_o_turno": int(sin_grupo.sum()),
        "n_espera_invalida": int(espera_mala.sum()),
    }
    lineas = [
        f"Solicitudes incluidas (fechas válidas y atención registrada): {resumen['n_incluidas']}",
        "Solicitudes excluidas (cada una se cuenta una sola vez):",
        f"  - Sin fecha de primera atención (pendientes o sin registro): {resumen['n_sin_fecha_atencion']}",
        f"  - Sin fecha de solicitud: {resumen['n_sin_fecha_solicitud']}",
        f"  - Sin área o turno válidos: {resumen['n_sin_area_o_turno']}",
        f"  - Con espera vacía o negativa: {resumen['n_espera_invalida']}",
    ]
    if resumen["n_incluidas"] == 0:
        r = _no_disponible(nombre, origen,
                           "ninguna solicitud tiene fechas válidas y atención registrada.",
                           resumen, lineas)
        r.advertencia_principal = NOTA_ESPERA
        return r

    d = pd.DataFrame({cfg.COL_AREA: df.loc[incluidas, cfg.COL_AREA],
                      cfg.COL_TURNO: df.loc[incluidas, cfg.COL_TURNO],
                      cfg.COL_ESPERA: espera[incluidas]})
    filas = []
    areas = [a for a in cfg.AREAS if (d[cfg.COL_AREA] == a).any()] + [TODAS_LAS_AREAS]
    for a in areas:
        sub_a = d if a == TODAS_LAS_AREAS else d[d[cfg.COL_AREA] == a]
        turnos = [t for t in cfg.TURNOS if (sub_a[cfg.COL_TURNO] == t).any()] + [TODOS_LOS_TURNOS]
        for t in turnos:
            sub = sub_a if t == TODOS_LOS_TURNOS else sub_a[sub_a[cfg.COL_TURNO] == t]
            est = _estadisticos(sub[cfg.COL_ESPERA])
            filas.append({cfg.COL_AREA: a, cfg.COL_TURNO: t, **est,
                          COL_OBSERVACION: (f"pocos casos (n<{MIN_CASOS_GRUPO})"
                                            if est["n"] < MIN_CASOS_GRUPO else "")})
    notas = ["Espera medida en días entre la solicitud y la primera atención registrada.",
             f"Los grupos con menos de {MIN_CASOS_GRUPO} casos se marcan como 'pocos casos': "
             "sus estadísticos son poco fiables."]
    return ResultadoAnalisis(nombre=nombre, origen=origen, disponible=True,
                             tabla=pd.DataFrame(filas), resumen=resumen, lineas=lineas,
                             notas=notas, advertencia_principal=NOTA_ESPERA)


# ------------------------------------------------------------ Informe completo
@dataclass
class InformeAnalisis:
    nombre_archivo: str
    origen: str
    tipo_archivo: str
    n_filas: int
    valido: bool
    asistencia: ResultadoAnalisis
    responsables: ResultadoAnalisis
    turnos: ResultadoAnalisis
    espera: ResultadoAnalisis
    errores: list[str] = field(default_factory=list)

    def analisis(self) -> list[ResultadoAnalisis]:
        return [self.asistencia, self.responsables, self.turnos, self.espera]

    def texto(self) -> str:
        lineas = ["ANÁLISIS DESCRIPTIVO",
                  f"Archivo: {self.nombre_archivo}",
                  f"Origen de los datos: {ETIQUETA_ORIGEN[self.origen]}"]
        lineas += avisos_origen(self.origen)
        lineas.append(f"Tipo de archivo: {DESCRIPCION_TIPO[self.tipo_archivo]}")
        if self.valido:
            lineas += [f"Solicitudes (filas): {self.n_filas}", NOTA_UNIDAD]
        else:
            lineas.append("El archivo no es válido: corríjalo antes de analizarlo.")
            lineas += [f"  - {e}" for e in self.errores[:5]]
            if len(self.errores) > 5:
                lineas.append(f"  ... y {len(self.errores) - 5} error(es) más")
        for a in self.analisis():
            lineas += ["", a.texto()]
        return "\n".join(lineas)


def analizar_todo(carga: ResultadoCarga) -> InformeAnalisis:
    """Ejecuta los cuatro análisis sobre un archivo cargado con `cargar_archivo`.

    Si el archivo no es válido no se analiza ningún dato.
    """
    origen = carga.origen
    df = carga.df if carga.valido else None
    return InformeAnalisis(
        nombre_archivo=carga.nombre_archivo, origen=origen,
        tipo_archivo=carga.validacion.tipo,
        n_filas=0 if df is None else len(df), valido=carga.valido,
        asistencia=analizar_asistencia(df, origen),
        responsables=analizar_responsables(df, origen),
        turnos=analizar_turnos(df, origen),
        espera=analizar_espera(df, origen),
        errores=list(carga.validacion.errores),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Análisis descriptivo de solicitudes.")
    parser.add_argument("--archivo", type=Path, default=cfg.SYNTHETIC_CSV,
                        help="CSV o Excel (por defecto, los datos sintéticos).")
    parser.add_argument("--origen", choices=list(ORIGENES_VALIDOS),
                        default=cfg.ORIGEN_DESCONOCIDO,
                        help="real, sintetico o desconocido (por defecto desconocido; "
                             "nunca se asume real).")
    args = parser.parse_args()

    carga = cargar_archivo(args.archivo, origen_datos=args.origen)
    print(analizar_todo(carga).texto())
    sys.exit(0 if carga.valido else 1)


if __name__ == "__main__":
    main()
