"""
Generador de datos SINTÉTICOS (ficticios) para probar el sistema.

IMPORTANTE
----------
Estos datos NO provienen del IAJU ni representan su comportamiento real.
Los patrones de abajo son INVENTADOS por el desarrollador solo para que el
modelo tenga algo que aprender. Cualquier métrica obtenida con estos datos
sirve para comprobar que el flujo funciona, NO para evaluar al IAJU.

No se generan nombres, teléfonos ni otros datos personales. Los
responsables son códigos genéricos (por ejemplo "RESP-NUT-1").

Patrones simulados (todos inventados)
-------------------------------------
P1. Espera base por área (días): ver ESPERA_BASE_DIAS.
P2. Turno vespertino: espera ligeramente mayor (x FACTOR_TURNO).
P3. Estacionalidad por mes de solicitud: ver FACTOR_MES.
P4. Ruido aleatorio multiplicativo (log-normal) para que no sea determinista.
P5. La fecha de primera atención cae en día hábil (lunes a viernes).
P6. Asistencia: la probabilidad baja un poco cuando la espera es larga.
    La asistencia se genera SOLO para el análisis; no depende de datos
    futuros y no se usa como predictor.
P7. Los responsables se asignan al azar dentro de cada área, con carga
    desigual entre ellos.

Supuesto de interpretación: "fecha de primera atención" es la fecha de la
primera cita; "asistencia" indica si la persona acudió a ella.

Uso (desde la raíz del proyecto)
--------------------------------
    python -m src.synthetic --n 1000 --semilla 42
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Permite ejecutar también como "python src/synthetic.py"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402

# ------------------------------------------------------------ Parámetros
# (valores inventados; ver P1-P7)
PROPORCION_AREA = {"Nutrición": 0.35, "Fisioterapia": 0.25, "Psicología": 0.40}
ESPERA_BASE_DIAS = {"Nutrición": 7, "Fisioterapia": 14, "Psicología": 21}
PROPORCION_TURNO = {"Matutino": 0.55, "Vespertino": 0.45}
FACTOR_TURNO = {"Matutino": 1.0, "Vespertino": 1.15}
FACTOR_MES = {1: 1.25, 8: 1.20, 12: 0.85}  # el resto de los meses: 1.0
SIGMA_RUIDO = 0.35

# Responsables genéricos por área, con peso de carga desigual (P7)
RESPONSABLES = {
    "Nutrición": {"RESP-NUT-1": 0.5, "RESP-NUT-2": 0.3, "RESP-NUT-3": 0.2},
    "Fisioterapia": {"RESP-FIS-1": 0.4, "RESP-FIS-2": 0.3,
                     "RESP-FIS-3": 0.2, "RESP-FIS-4": 0.1},
    "Psicología": {"RESP-PSI-1": 0.45, "RESP-PSI-2": 0.35, "RESP-PSI-3": 0.2},
}

N_POR_DEFECTO = 1000
FECHA_INICIO_POR_DEFECTO = "2025-01-01"
N_PENDIENTES_POR_DEFECTO = 60
DIAS_PERIODO_POR_DEFECTO = 365

ORDEN_COLUMNAS = [
    cfg.COL_ID,
    cfg.COL_AREA,
    cfg.COL_TURNO,
    cfg.COL_ASISTENCIA,
    cfg.COL_RESPONSABLE,
    cfg.COL_FECHA_SOLICITUD,
    cfg.COL_FECHA_ATENCION,
    cfg.COL_ESPERA,
]


def _elegir(rng, proporciones: dict, n: int) -> np.ndarray:
    """Elige n valores según un diccionario {valor: probabilidad}."""
    valores = list(proporciones.keys())
    probs = np.array(list(proporciones.values()), dtype=float)
    return rng.choice(valores, size=n, p=probs / probs.sum())


def generar_datos_sinteticos(
    n: int = N_POR_DEFECTO,
    semilla: int = cfg.RANDOM_SEED,
    fecha_inicio: str = FECHA_INICIO_POR_DEFECTO,
    dias_periodo: int = DIAS_PERIODO_POR_DEFECTO,
    n_pendientes: int = 0,
) -> pd.DataFrame:
    """Devuelve un DataFrame ficticio con las columnas definidas en config.py.

    Misma semilla + mismos parámetros = exactamente los mismos datos.
    n_pendientes: solicitudes adicionales SIN primera atención (pendientes),
    con fecha en el último mes del periodo; sin asistencia, sin espera y, en
    algunos casos, sin responsable asignado. Se agregan al final, de modo que
    las n solicitudes atendidas son idénticas con o sin pendientes.
    """
    if n < 1:
        raise ValueError("n debe ser al menos 1.")
    if dias_periodo < 1:
        raise ValueError("dias_periodo debe ser al menos 1.")

    rng = np.random.default_rng(semilla)

    # Área y turno (S1: se conocen al solicitar)
    area = _elegir(rng, PROPORCION_AREA, n)
    turno = _elegir(rng, PROPORCION_TURNO, n)

    # Fecha de solicitud: días hábiles dentro del periodo, ordenadas en el tiempo
    dias_habiles = pd.bdate_range(
        start=fecha_inicio, periods=dias_periodo, freq="B"
    )
    fecha_solicitud = pd.DatetimeIndex(
        np.sort(rng.choice(dias_habiles.values, size=n, replace=True))
    )

    # Espera simulada (P1-P4)
    base = np.array([ESPERA_BASE_DIAS[a] for a in area], dtype=float)
    f_turno = np.array([FACTOR_TURNO[t] for t in turno], dtype=float)
    f_mes = np.array([FACTOR_MES.get(m, 1.0) for m in fecha_solicitud.month])
    ruido = rng.lognormal(mean=0.0, sigma=SIGMA_RUIDO, size=n)
    espera_simulada = np.maximum(1, np.round(base * f_turno * f_mes * ruido))

    # Fecha de primera atención = solicitud + espera; si cae en fin de
    # semana se pasa al lunes (P5)
    fecha_atencion = fecha_solicitud + pd.to_timedelta(espera_simulada, unit="D")
    dia_semana = fecha_atencion.day_of_week.to_numpy()  # sáb=5, dom=6
    ajuste = np.where(dia_semana >= 5, 7 - dia_semana, 0)
    fecha_atencion = fecha_atencion + pd.to_timedelta(ajuste, unit="D")

    # Tiempo de espera REAL del dataset: se calcula con la diferencia de fechas
    espera_dias = (fecha_atencion - fecha_solicitud).days.to_numpy()

    # Asistencia (P6): menos probable con esperas largas
    p_asiste = np.clip(0.92 - 0.006 * espera_dias, 0.55, 0.95)
    asiste = rng.random(n) < p_asiste
    asistencia = np.where(
        asiste, cfg.ASISTENCIA_VALORES[0], cfg.ASISTENCIA_VALORES[1]
    )

    # Responsable genérico dentro de cada área (P7)
    responsable = np.empty(n, dtype=object)
    for a, proporciones in RESPONSABLES.items():
        idx = np.where(area == a)[0]
        if len(idx) > 0:
            responsable[idx] = _elegir(rng, proporciones, len(idx))

    df = pd.DataFrame(
        {
            cfg.COL_ID: [f"SOL-{i:05d}" for i in range(1, n + 1)],
            cfg.COL_AREA: area,
            cfg.COL_TURNO: turno,
            cfg.COL_ASISTENCIA: asistencia,
            cfg.COL_RESPONSABLE: responsable,
            cfg.COL_FECHA_SOLICITUD: fecha_solicitud.normalize(),
            cfg.COL_FECHA_ATENCION: fecha_atencion.normalize(),
            cfg.COL_ESPERA: espera_dias,
        }
    )[ORDEN_COLUMNAS]

    _verificar(df)
    if n_pendientes > 0:
        df = pd.concat([df, _pendientes(n_pendientes, n, semilla, dias_habiles)],
                       ignore_index=True)
        df[cfg.COL_ESPERA] = df[cfg.COL_ESPERA].astype("Int64")   # enteros con vacíos
    return df


def _pendientes(k: int, n: int, semilla: int, dias_habiles) -> pd.DataFrame:
    """Solicitudes pendientes ficticias (su espera aún no se conoce)."""
    rng = np.random.default_rng(semilla + 1000)
    area = _elegir(rng, PROPORCION_AREA, k)
    responsable = np.empty(k, dtype=object)
    for a, proporciones in RESPONSABLES.items():
        idx = np.where(area == a)[0]
        if len(idx) > 0:
            responsable[idx] = _elegir(rng, proporciones, len(idx))
    responsable[rng.random(k) < 0.5] = None        # aún sin responsable asignado
    fechas = pd.DatetimeIndex(np.sort(rng.choice(dias_habiles[-22:].values, size=k)))
    return pd.DataFrame({
        cfg.COL_ID: [f"SOL-{i:05d}" for i in range(n + 1, n + k + 1)],
        cfg.COL_AREA: area,
        cfg.COL_TURNO: _elegir(rng, PROPORCION_TURNO, k),
        cfg.COL_ASISTENCIA: None,
        cfg.COL_RESPONSABLE: responsable,
        cfg.COL_FECHA_SOLICITUD: fechas.normalize(),
        cfg.COL_FECHA_ATENCION: pd.NaT,
        cfg.COL_ESPERA: np.nan,
    })[ORDEN_COLUMNAS]


def _verificar(df: pd.DataFrame) -> None:
    """Comprueba que el resultado cumple el esquema de config.py."""
    assert list(df.columns) == ORDEN_COLUMNAS
    assert df.notna().all().all(), "Hay valores vacíos."
    assert df[cfg.COL_AREA].isin(cfg.AREAS).all(), "Área fuera de config."
    assert df[cfg.COL_TURNO].isin(cfg.TURNOS).all(), "Turno fuera de config."
    assert df[cfg.COL_ASISTENCIA].isin(cfg.ASISTENCIA_VALORES).all()
    assert (df[cfg.COL_ESPERA] >= 0).all(), "Espera negativa."
    diferencia = (df[cfg.COL_FECHA_ATENCION] - df[cfg.COL_FECHA_SOLICITUD]).dt.days
    assert (diferencia == df[cfg.COL_ESPERA]).all(), "Espera mal calculada."
    assert not set(cfg.COLUMNAS_PERSONALES) & set(df.columns), "Datos personales."


def guardar_csv(df: pd.DataFrame, ruta: Path = cfg.SYNTHETIC_CSV) -> Path:
    """Guarda en CSV (UTF-8 con BOM para que Excel en Windows lea los acentos)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(ruta, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    return ruta


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Genera datos FICTICIOS de solicitudes para probar el sistema."
    )
    parser.add_argument("--n", type=int, default=N_POR_DEFECTO,
                        help="Cantidad de registros (por defecto 1000).")
    parser.add_argument("--semilla", type=int, default=cfg.RANDOM_SEED,
                        help="Semilla para reproducir los mismos datos.")
    parser.add_argument("--pendientes", type=int, default=N_PENDIENTES_POR_DEFECTO,
                        help="Solicitudes pendientes adicionales (por defecto 60).")
    parser.add_argument("--salida", type=Path, default=cfg.SYNTHETIC_CSV,
                        help="Ruta del CSV de salida.")
    args = parser.parse_args()

    df = generar_datos_sinteticos(n=args.n, semilla=args.semilla,
                                  n_pendientes=args.pendientes)
    ruta = guardar_csv(df, args.salida)

    print(cfg.AVISO_SINTETICO)
    print(f"Registros generados: {len(df)} (semilla={args.semilla})")
    print(f"Archivo guardado en: {ruta}")
    print("\nEspera promedio por área (días):")
    print(df.groupby(cfg.COL_AREA)[cfg.COL_ESPERA].mean().round(1).to_string())


if __name__ == "__main__":
    main()
