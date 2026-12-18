"""
Predictor del tiempo de espera hasta la primera atención (IAJU - módulo predictivo).

Qué hace
--------
Estima cuántos DÍAS esperará una persona hasta su primera atención, a partir de
dos datos que se conocen al registrar la solicitud: `area` y `turno` (S1).

NO se usan como predictores: id, responsable, asistencia, fecha de solicitud,
fecha de primera atención, espera_dias (es el objetivo) ni datos personales.
Este módulo solo recibe del DataFrame las columnas que necesita; el resto
(responsable, asistencia, id, etc.) nunca se toca.

Tres métodos que se comparan (del más simple al más complejo)
-------------------------------------------------------------
BASE        Mediana de la espera por área (referencia mínima).
MEDIANA_AT  Mediana de la espera por área y turno (tabla simple y explicable).
MODELO      Gradient Boosting (scikit-learn) con pérdida de error absoluto sobre
            área y turno codificados con categorías fijas de `config.py`.
Se elige el de menor MAE en la validación temporal; en empate, el más simple.

Evaluación sin fuga de información
----------------------------------
1. Separación TEMPORAL: se ordena por fecha de solicitud; el 20 % más reciente
   es la prueba (`config.TEST_FRACTION`); el resto, el entrenamiento.
2. Purga: se quitan del entrenamiento las solicitudes cuya primera atención
   ocurre en o después de la fecha de corte. Al llegar la primera solicitud de
   prueba, esos resultados todavía no se conocerían.
3. Se calcula el MAE (error medio absoluto, en días) de los tres métodos sobre
   la prueba y se elige automáticamente el de menor MAE. En empate se usa el
   método más simple. Opcionalmente se entrena solo con los últimos N meses.
4. Con el método ya elegido, el modelo final se reajusta con todos los datos
   disponibles para aprovechar los registros más recientes. Las métricas
   guardadas son las de la evaluación temporal del paso 3.

Rango orientativo
-----------------
Percentiles 10 y 90 de las esperas observadas en los datos de ajuste: por área
si el método es la base, por área y turno si es el modelo (con respaldo por área
cuando el grupo tiene pocos casos). NO es un intervalo de confianza garantizado;
la "cobertura" medida en la prueba indica qué tan bien funcionó en ese periodo.

Origen de los datos
-------------------
Solo se entrena si el origen se declara explícitamente como REAL o SINTÉTICO.
DESCONOCIDO se rechaza. Las métricas con datos sintéticos NO son resultados del
IAJU, y el modelo no está validado para el IAJU hasta probarse con historia real.

Seguridad
---------
El modelo se guarda con joblib (formato pickle): cargue solo archivos de modelo
que haya generado usted mismo.

Uso (desde la raíz del proyecto)
--------------------------------
    python -m src.model entrenar --origen sintetico
    python -m src.model predecir --area Nutrición --turno Matutino
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

# Permite ejecutar también como script suelto desde cualquier carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.loader import ETIQUETA_ORIGEN, ResultadoCarga, cargar_archivo  # noqa: E402
from src.validation import TIPO_HISTORICO, normalizar_nombre_columna  # noqa: E402

# ------------------------------------------------------------ Constantes
METODO_BASE = "baseline_mediana_por_area"
METODO_MEDIANA_AT = "mediana_por_area_y_turno"
METODO_MODELO = "modelo_gradient_boosting"
NOMBRE_METODO = {
    METODO_BASE: "Predicción base (mediana de espera por área)",
    METODO_MEDIANA_AT: "Mediana de espera por área y turno",
    METODO_MODELO: "Modelo de aprendizaje automático (Gradient Boosting)",
}
NOMBRE_CORTO_METODO = {
    METODO_BASE: "Mediana por área",
    METODO_MEDIANA_AT: "Mediana por área y turno",
    METODO_MODELO: "Gradient Boosting",
}

FEATURES = list(cfg.FEATURES_CATEGORICAS)          # ["area", "turno"]
CATEGORIAS = {cfg.COL_AREA: cfg.AREAS, cfg.COL_TURNO: cfg.TURNOS}
ORIGENES_ENTRENABLES = (cfg.ORIGEN_REAL, cfg.ORIGEN_SINTETICO)

PERCENTILES_RANGO = (10, 90)
MIN_FILAS_ENTRENAMIENTO_SPLIT = 30   # mínimo en la parte de entrenamiento
MIN_FILAS_PRUEBA = 10                # mínimo en la parte de prueba
MIN_FILAS_AREA = 10                  # mínimo por área en el entrenamiento
MIN_FILAS_GRUPO_RANGO = 10           # mínimo para usar el rango de área+turno
VERSION_ARTEFACTO = 2
VERSIONES_COMPATIBLES = (1, 2)

NOTA_RANGO = (
    "El rango es orientativo: va del percentil 10 al 90 de las esperas históricas "
    "de ese grupo. No garantiza que la espera real quede dentro de él."
)


class ErrorModelo(ValueError):
    """Entrenamiento rechazado, entrada inválida o modelo no disponible.
    El mensaje está pensado para mostrarse a la persona usuaria."""


def _verificar_sin_fuga(columnas) -> None:
    prohibidas = set(columnas) & set(cfg.COLUMNAS_PROHIBIDAS_COMO_PREDICTORAS)
    if prohibidas:
        raise ErrorModelo(
            f"Fuga de información: no se pueden usar como predictores {sorted(prohibidas)}."
        )


_verificar_sin_fuga(FEATURES)


# ------------------------------------------------------------ Origen
def exigir_origen_explicito(origen: str) -> None:
    """El entrenamiento solo se permite con origen REAL o SINTÉTICO declarado."""
    if origen in ORIGENES_ENTRENABLES:
        return
    if origen == cfg.ORIGEN_DESCONOCIDO:
        raise ErrorModelo(
            "El origen de los datos es DESCONOCIDO. Declare de forma explícita si "
            "son REALES o SINTÉTICOS (por ejemplo: --origen sintetico) antes de entrenar."
        )
    raise ErrorModelo(f"Origen de datos no válido: {origen!r}. Use 'real' o 'sintetico'.")


def _avisos(origen: str) -> list[str]:
    avisos = []
    if origen == cfg.ORIGEN_SINTETICO:
        avisos.append(cfg.AVISO_SINTETICO)
    avisos.append(cfg.AVISO_NO_VALIDADO)
    return avisos


# ------------------------------------------------------------ Datos
def preparar_datos(df: pd.DataFrame) -> pd.DataFrame:
    """Toma SOLO las columnas necesarias y deja las filas con espera registrada.

    Una fila es utilizable si tiene fecha de solicitud, fecha de primera atención
    y espera (S7). La asistencia no se usa para filtrar. Orden: por fecha de
    solicitud (estable).
    """
    requeridas = [cfg.COL_AREA, cfg.COL_TURNO, cfg.COL_FECHA_SOLICITUD,
                  cfg.COL_FECHA_ATENCION, cfg.COL_ESPERA]
    faltan = [c for c in requeridas if c not in df.columns]
    if faltan:
        raise ErrorModelo(f"Faltan columnas para entrenar: {', '.join(faltan)}.")

    d = df[requeridas].copy()  # responsable, asistencia, id, etc. nunca entran
    for c in (cfg.COL_FECHA_SOLICITUD, cfg.COL_FECHA_ATENCION):
        if not pd.api.types.is_datetime64_any_dtype(d[c]):
            raise ErrorModelo(
                f"La columna '{c}' debe ser de tipo fecha. "
                "Cargue el archivo con src.loader.cargar_archivo()."
            )
    d[cfg.COL_ESPERA] = pd.to_numeric(d[cfg.COL_ESPERA], errors="coerce")
    d = d[d[cfg.COL_FECHA_SOLICITUD].notna() & d[cfg.COL_FECHA_ATENCION].notna()
          & d[cfg.COL_ESPERA].notna()]

    for col, permitidos in CATEGORIAS.items():
        malos = ~d[col].isin(permitidos)
        if malos.any():
            ejemplos = ", ".join(f"'{v}'" for v in d.loc[malos, col].unique()[:3])
            raise ErrorModelo(
                f"Columna '{col}': valores no permitidos ({ejemplos}). "
                f"Permitidos: {', '.join(permitidos)}."
            )
    calculada = (d[cfg.COL_FECHA_ATENCION] - d[cfg.COL_FECHA_SOLICITUD]).dt.days
    if (calculada != d[cfg.COL_ESPERA]).any():
        raise ErrorModelo(f"'{cfg.COL_ESPERA}' no coincide con la diferencia de fechas.")
    if (d[cfg.COL_ESPERA] < 0).any():
        raise ErrorModelo(f"'{cfg.COL_ESPERA}' tiene valores negativos.")

    return d.sort_values(cfg.COL_FECHA_SOLICITUD, kind="stable").reset_index(drop=True)


def separar_temporal(d: pd.DataFrame, fraccion_prueba: float = cfg.TEST_FRACTION):
    """Separación temporal con purga. Devuelve (entrenamiento, prueba, corte, n_purgadas).

    - prueba: solicitudes desde la fecha de corte en adelante (el 20 % más reciente;
      si varias comparten la fecha de corte, todas van a prueba).
    - entrenamiento: solicitudes ANTERIORES al corte cuya primera atención también
      ocurrió ANTES del corte (su resultado ya se conocía en ese momento).
    - n_purgadas: solicitudes anteriores al corte que se excluyen por esa regla.
    """
    n = len(d)
    idx = min(max(int(np.floor(n * (1 - fraccion_prueba))), 1), n - 1)
    corte = d[cfg.COL_FECHA_SOLICITUD].iloc[idx]
    prueba = d[d[cfg.COL_FECHA_SOLICITUD] >= corte]
    previas = d[d[cfg.COL_FECHA_SOLICITUD] < corte]
    entrenamiento = previas[previas[cfg.COL_FECHA_ATENCION] < corte]
    return entrenamiento, prueba, corte, len(previas) - len(entrenamiento)


# ------------------------------------------------------------ Ajuste
def calcular_medianas_area(d: pd.DataFrame) -> dict[str, float]:
    return {a: float(v) for a, v in d.groupby(cfg.COL_AREA)[cfg.COL_ESPERA].median().items()}


def ajustar_modelo_ml(d: pd.DataFrame) -> Pipeline:
    """Gradient Boosting sobre área y turno (solo FEATURES) con categorías fijas."""
    _verificar_sin_fuga(FEATURES)
    modelo = Pipeline([
        ("codificar", OneHotEncoder(
            categories=[list(CATEGORIAS[c]) for c in FEATURES],   # copia fija al entrenar
            handle_unknown="error",
            sparse_output=False,
        )),
        ("regresor", GradientBoostingRegressor(
            loss="absolute_error",      # optimiza el error absoluto, como el MAE
            n_estimators=150,
            learning_rate=0.05,
            max_depth=2,
            random_state=cfg.RANDOM_SEED,
        )),
    ])
    modelo.fit(d[FEATURES], d[cfg.COL_ESPERA])
    return modelo


def _fila_rango(valores) -> dict:
    p_min, p_max = np.percentile(valores, PERCENTILES_RANGO)
    return {"min": int(max(0, np.floor(p_min))), "max": int(np.ceil(p_max)),
            "n": int(len(valores))}


def calcular_rangos(d: pd.DataFrame) -> tuple[dict, dict]:
    """Devuelve (rangos por área, rangos por 'área|turno')."""
    por_area = {a: _fila_rango(g[cfg.COL_ESPERA].to_numpy())
                for a, g in d.groupby(cfg.COL_AREA)}
    por_area_turno = {f"{a}|{t}": _fila_rango(g[cfg.COL_ESPERA].to_numpy())
                      for (a, t), g in d.groupby([cfg.COL_AREA, cfg.COL_TURNO])}
    return por_area, por_area_turno


def calcular_medianas_area_turno(d: pd.DataFrame) -> dict[str, dict]:
    """{'área|turno': {'mediana': x, 'n': n}}."""
    return {f"{a}|{t}": {"mediana": float(g[cfg.COL_ESPERA].median()), "n": int(len(g))}
            for (a, t), g in d.groupby([cfg.COL_AREA, cfg.COL_TURNO])}


def elegir_metodo(mae_base: float, mae_modelo: float, mae_area_turno: float | None = None) -> str:
    """Elige el método de menor MAE. En empate gana el más simple:
    mediana por área, luego mediana por área y turno, luego Gradient Boosting."""
    candidatos = [(mae_base, 0, METODO_BASE)]
    if mae_area_turno is not None:
        candidatos.append((mae_area_turno, 1, METODO_MEDIANA_AT))
    candidatos.append((mae_modelo, 2, METODO_MODELO))
    return min(candidatos)[2]


# ------------------------------------------------------------ Predicción
def validar_entrada(area, turno) -> None:
    """Rechaza cualquier área o turno fuera de los valores permitidos."""
    for columna, valor, permitidos in (
        (cfg.COL_AREA, area, cfg.AREAS),
        (cfg.COL_TURNO, turno, cfg.TURNOS),
    ):
        if not isinstance(valor, str) or valor not in permitidos:
            sugerencia = ""
            if isinstance(valor, str):
                por_normal = {normalizar_nombre_columna(p): p for p in permitidos}
                correcto = por_normal.get(normalizar_nombre_columna(valor))
                if correcto:
                    sugerencia = f" ¿Quiso decir '{correcto}'?"
            raise ErrorModelo(
                f"Valor no permitido para '{columna}': {valor!r}. "
                f"Valores permitidos: {', '.join(permitidos)}.{sugerencia}"
            )


def _dias(n: int) -> str:
    return f"{n} día" if n == 1 else f"{n} días"


@dataclass
class Prediccion:
    """Resultado de estimar la espera de una nueva solicitud."""

    area: str
    turno: str
    dias_estimados: int          # estimación puntual (días enteros)
    dias_exactos: float          # valor sin redondear
    rango_min: int               # rango orientativo (días)
    rango_max: int
    metodo: str
    origen: str
    avisos: list[str] = field(default_factory=list)

    def texto(self) -> str:
        return (f"Estimación de espera: {_dias(self.dias_estimados)} "
                f"(rango orientativo: {self.rango_min} a {self.rango_max} días).")

    def texto_completo(self) -> str:
        lineas = [f"Área: {self.area} | Turno: {self.turno}", self.texto(),
                  f"Método: {NOMBRE_METODO[self.metodo]}", NOTA_RANGO, ""]
        lineas += self.avisos
        return "\n".join(lineas)


@dataclass
class ModeloEspera:
    """Modelo entrenado, listo para predecir o guardar."""

    metodo: str
    origen: str
    medianas_area: dict
    rangos_area: dict
    rangos_area_turno: dict
    modelo_ml: object | None = None
    metricas: dict = field(default_factory=dict)
    medianas_area_turno: dict = field(default_factory=dict)
    fecha_entrenamiento: str = ""
    versiones: dict = field(default_factory=dict)
    features: list[str] = field(default_factory=lambda: list(FEATURES))

    def _rango(self, area: str, turno: str) -> dict:
        if self.metodo in (METODO_MODELO, METODO_MEDIANA_AT):
            grupo = self.rangos_area_turno.get(f"{area}|{turno}")
            if grupo is not None and grupo["n"] >= MIN_FILAS_GRUPO_RANGO:
                return grupo
        return self.rangos_area[area]

    def estimar(self, area: str, turno: str) -> tuple[float, int, int]:
        """(estimación exacta, rango mínimo, rango máximo) sin validar entradas."""
        if self.metodo == METODO_BASE:
            exacto = self.medianas_area[area]
        elif self.metodo == METODO_MEDIANA_AT:
            grupo = self.medianas_area_turno.get(f"{area}|{turno}")
            exacto = (grupo["mediana"] if grupo and grupo["n"] >= MIN_FILAS_GRUPO_RANGO
                      else self.medianas_area[area])
        else:
            entrada = pd.DataFrame({cfg.COL_AREA: [area], cfg.COL_TURNO: [turno]})[self.features]
            exacto = float(self.modelo_ml.predict(entrada)[0])
        exacto = max(0.0, exacto)
        rango = self._rango(area, turno)
        punto = int(round(exacto))
        # La estimación puntual siempre queda dentro del rango que se muestra
        return exacto, min(rango["min"], punto), max(rango["max"], punto)

    @property
    def areas_disponibles(self) -> list[str]:
        """Áreas con datos suficientes en el entrenamiento (las únicas que se predicen)."""
        return [a for a in cfg.AREAS if a in self.medianas_area]

    def predecir(self, area: str, turno: str) -> Prediccion:
        validar_entrada(area, turno)
        if area not in self.medianas_area:
            raise ErrorModelo(
                f"No hay datos históricos suficientes del área '{area}' en este modelo; no se "
                "genera predicción. Cargue un histórico con al menos "
                f"{MIN_FILAS_AREA} solicitudes atendidas de esa área y vuelva a entrenar.")
        exacto, minimo, maximo = self.estimar(area, turno)
        return Prediccion(
            area=area, turno=turno, dias_estimados=int(round(exacto)),
            dias_exactos=exacto, rango_min=minimo, rango_max=maximo,
            metodo=self.metodo, origen=self.origen, avisos=_avisos(self.origen),
        )

    # --- Guardado: se usa un diccionario simple (no una clase propia) para que
    # --- el archivo no dependa de cómo se importe este módulo.
    def a_diccionario(self) -> dict:
        return {
            "version": VERSION_ARTEFACTO, "metodo": self.metodo, "origen": self.origen,
            "features": list(self.features), "medianas_area": self.medianas_area,
            "rangos_area": self.rangos_area, "rangos_area_turno": self.rangos_area_turno,
            "modelo_ml": self.modelo_ml, "metricas": self.metricas,
            "fecha_entrenamiento": self.fecha_entrenamiento, "versiones": self.versiones,
            "medianas_area_turno": self.medianas_area_turno,
        }

    @classmethod
    def desde_diccionario(cls, d: dict) -> "ModeloEspera":
        return cls(
            metodo=d["metodo"], origen=d["origen"], medianas_area=d["medianas_area"],
            rangos_area=d["rangos_area"], rangos_area_turno=d["rangos_area_turno"],
            modelo_ml=d["modelo_ml"], metricas=d["metricas"],
            fecha_entrenamiento=d["fecha_entrenamiento"], versiones=d["versiones"],
            features=list(d["features"]),
            medianas_area_turno=d.get("medianas_area_turno", {}),
        )

    def metadatos_legibles(self) -> dict:
        return {
            "origen_de_los_datos": self.origen,
            "metodo_elegido": self.metodo,
            "variables_predictoras": self.features,
            "fecha_entrenamiento": self.fecha_entrenamiento,
            "metricas_evaluacion_temporal": self.metricas,
            "avisos": _avisos(self.origen),
            "versiones": self.versiones,
            "nota": ("Las métricas provienen de la separación temporal (entrenamiento "
                     "antiguo, prueba reciente). El modelo final se reajustó con todos "
                     "los datos disponibles. " + NOTA_RANGO),
        }


# ------------------------------------------------------------ Entrenamiento
@dataclass
class ResultadoEntrenamiento:
    modelo: ModeloEspera
    metricas: dict

    def informe(self) -> str:
        m, origen = self.metricas, self.modelo.origen
        lineas = [
            "ENTRENAMIENTO DEL PREDICTOR DE TIEMPO DE ESPERA",
            f"Origen de los datos: {ETIQUETA_ORIGEN[origen]}",
        ]
        if origen == cfg.ORIGEN_SINTETICO:
            lineas += [cfg.AVISO_SINTETICO,
                       "Estas métricas solo comprueban que el sistema funciona; "
                       "NO son resultados del IAJU."]
        lineas += [
            "",
            f"Variables usadas para predecir: {', '.join(self.modelo.features)}",
            f"Entrenamiento: {m['n_entrenamiento']} solicitudes (anteriores a {m['fecha_corte']})",
            f"Prueba: {m['n_prueba']} solicitudes (desde {m['fecha_corte']})",
            f"Excluidas del entrenamiento para evitar fuga de información: {m['n_purgadas']}",
            "",
            "MAE en el periodo de prueba (error medio absoluto, en días):",
            f"  {NOMBRE_METODO[METODO_BASE]}: {m['mae_baseline']:.2f}",
            f"  {NOMBRE_METODO[METODO_MEDIANA_AT]}: {m['mae_mediana_area_turno']:.2f}",
            f"  {NOMBRE_METODO[METODO_MODELO]}: {m['mae_modelo']:.2f}",
            f"Método elegido automáticamente: {NOMBRE_METODO[m['metodo_elegido']]}",
        ]
        if m["metodo_elegido"] != METODO_MODELO:
            lineas.append("  (el modelo de aprendizaje automático no superó a un método más simple)")
        lineas += [
            f"Cobertura del rango orientativo en la prueba: {m['cobertura_rango_prueba'] * 100:.0f} %",
            "",
        ]
        lineas += _avisos(origen)
        return "\n".join(lineas)


def resumen_pendientes(df: pd.DataFrame) -> dict:
    """Solicitudes sin primera atención y cuántos días llevan esperando, contados
    hasta la fecha más reciente del archivo (no hasta hoy, para no depender del
    día en que se abre). Sirve para advertir el sesgo: el modelo solo aprende de
    solicitudes ya atendidas."""
    fs = df[cfg.COL_FECHA_SOLICITUD] if cfg.COL_FECHA_SOLICITUD in df else pd.Series(dtype="datetime64[ns]")
    fa = df[cfg.COL_FECHA_ATENCION] if cfg.COL_FECHA_ATENCION in df else pd.Series(dtype="datetime64[ns]")
    if not (pd.api.types.is_datetime64_any_dtype(fs) and pd.api.types.is_datetime64_any_dtype(fa)):
        return {"n_pendientes": 0, "proporcion_pendientes": 0.0, "pendientes_mediana_dias": None,
                "pendientes_max_dias": None}
    pend = fs.notna() & fa.isna()
    referencia = max(fs.max(), fa.max()) if fa.notna().any() else fs.max()
    dias = (referencia - fs[pend]).dt.days
    total = int(fs.notna().sum())
    return {
        "n_pendientes": int(pend.sum()),
        "proporcion_pendientes": round(float(pend.sum()) / total, 4) if total else 0.0,
        "pendientes_mediana_dias": float(dias.median()) if len(dias) else None,
        "pendientes_max_dias": int(dias.max()) if len(dias) else None,
    }


def entrenar_con_dataframe(df: pd.DataFrame, origen: str,
                           meses_recientes: int | None = None) -> ResultadoEntrenamiento:
    """Entrena y evalúa con un DataFrame ya cargado. No guarda nada en disco.

    meses_recientes: si se indica, solo se usan las solicitudes de los últimos N
    meses (contados desde la solicitud más reciente) para adaptarse a cambios.
    """
    exigir_origen_explicito(origen)
    d = preparar_datos(df)
    if meses_recientes:
        limite = d[cfg.COL_FECHA_SOLICITUD].max() - pd.DateOffset(months=int(meses_recientes))
        d = d[d[cfg.COL_FECHA_SOLICITUD] >= limite].reset_index(drop=True)
    if len(d) < cfg.MIN_FILAS_ENTRENAMIENTO:
        raise ErrorModelo(
            f"Hay {len(d)} solicitudes con espera registrada; se necesitan al menos "
            f"{cfg.MIN_FILAS_ENTRENAMIENTO} para entrenar."
        )

    entrenamiento, prueba, corte, n_purgadas = separar_temporal(d)
    if len(entrenamiento) < MIN_FILAS_ENTRENAMIENTO_SPLIT or len(prueba) < MIN_FILAS_PRUEBA:
        raise ErrorModelo(
            f"Tras la separación temporal quedan {len(entrenamiento)} solicitudes de "
            f"entrenamiento y {len(prueba)} de prueba; se necesitan al menos "
            f"{MIN_FILAS_ENTRENAMIENTO_SPLIT} y {MIN_FILAS_PRUEBA}. Se requieren más datos."
        )
    pocas = [a for a in cfg.AREAS_BASE
             if (entrenamiento[cfg.COL_AREA] == a).sum() < MIN_FILAS_AREA]
    if pocas:
        raise ErrorModelo(
            f"Hay menos de {MIN_FILAS_AREA} solicitudes de entrenamiento en: "
            f"{', '.join(pocas)}. Se necesitan datos de todas las áreas."
        )
    # Áreas agregadas por el IAJU: se incluyen solo si tienen datos suficientes;
    # si no, se excluyen del modelo y NO tendrán predicción.
    excluidas = [a for a in cfg.AREAS if a not in cfg.AREAS_BASE
                 and (entrenamiento[cfg.COL_AREA] == a).sum() < MIN_FILAS_AREA]
    if excluidas:
        d = d[~d[cfg.COL_AREA].isin(excluidas)].reset_index(drop=True)
        entrenamiento = entrenamiento[~entrenamiento[cfg.COL_AREA].isin(excluidas)]
        prueba = prueba[~prueba[cfg.COL_AREA].isin(excluidas)]
        if len(prueba) < MIN_FILAS_PRUEBA:
            raise ErrorModelo("Sin las áreas con pocos datos quedan muy pocas solicitudes de prueba.")

    # --- Evaluación: ambos métodos se ajustan SOLO con el entrenamiento
    medianas = calcular_medianas_area(entrenamiento)
    medianas_at = calcular_medianas_area_turno(entrenamiento)
    modelo_ml = ajustar_modelo_ml(entrenamiento)
    real = prueba[cfg.COL_ESPERA]
    mae_base = float(mean_absolute_error(real, prueba[cfg.COL_AREA].map(medianas)))
    aux = ModeloEspera(metodo=METODO_MEDIANA_AT, origen=origen, medianas_area=medianas,
                       rangos_area={}, rangos_area_turno={}, medianas_area_turno=medianas_at)
    pred_at = [_mediana_at(aux, a, t)
               for a, t in zip(prueba[cfg.COL_AREA], prueba[cfg.COL_TURNO])]
    mae_at = float(mean_absolute_error(real, pred_at))
    mae_ml = float(mean_absolute_error(real, modelo_ml.predict(prueba[FEATURES])))
    metodo = elegir_metodo(mae_base, mae_ml, mae_at)
    mae_elegido = {METODO_BASE: mae_base, METODO_MEDIANA_AT: mae_at, METODO_MODELO: mae_ml}[metodo]

    # --- Cobertura del rango en la prueba (rangos calculados solo con entrenamiento)
    r_area, r_area_turno = calcular_rangos(entrenamiento)
    evaluado = ModeloEspera(
        metodo=metodo, origen=origen, medianas_area=medianas, rangos_area=r_area,
        rangos_area_turno=r_area_turno,
        modelo_ml=modelo_ml if metodo == METODO_MODELO else None,
        medianas_area_turno=medianas_at,
    )
    limites = {(a, t): evaluado.estimar(a, t)[1:]
               for a, t in prueba[FEATURES].drop_duplicates().itertuples(index=False)}
    minimos = np.array([limites[(a, t)][0] for a, t in zip(prueba[cfg.COL_AREA], prueba[cfg.COL_TURNO])])
    maximos = np.array([limites[(a, t)][1] for a, t in zip(prueba[cfg.COL_AREA], prueba[cfg.COL_TURNO])])
    cobertura = float(((real.to_numpy() >= minimos) & (real.to_numpy() <= maximos)).mean())

    metricas = {
        "mae_baseline": round(mae_base, 4),
        "mae_modelo": round(mae_ml, 4),
        "mae_mediana_area_turno": round(mae_at, 4),
        "mae_metodo_elegido": round(mae_elegido, 4),
        "metodo_elegido": metodo,
        "mejora_del_modelo_vs_base_dias": round(mae_base - mae_ml, 4),
        "mejora_elegido_vs_base_dias": round(mae_base - mae_elegido, 4),
        "n_entrenamiento": int(len(entrenamiento)),
        "n_prueba": int(len(prueba)),
        "n_purgadas": int(n_purgadas),
        "fecha_corte": corte.date().isoformat(),
        "cobertura_rango_prueba": round(cobertura, 4),
        "rango": f"percentiles {PERCENTILES_RANGO[0]}-{PERCENTILES_RANGO[1]}",
        "n_total": int(len(d)),
        "areas_modelo": [a for a in cfg.AREAS if a in set(d[cfg.COL_AREA])],
        "areas_excluidas": excluidas,
        "periodo_meses": int(meses_recientes) if meses_recientes else None,
        "datos_desde": d[cfg.COL_FECHA_SOLICITUD].min().date().isoformat(),
        "datos_hasta": max(d[cfg.COL_FECHA_SOLICITUD].max(),
                           d[cfg.COL_FECHA_ATENCION].max()).date().isoformat(),
        **resumen_pendientes(df),
    }

    # --- Modelo final: se reajusta con todos los datos disponibles
    medianas_f = calcular_medianas_area(d)
    r_area_f, r_area_turno_f = calcular_rangos(d)
    final = ModeloEspera(
        metodo=metodo, origen=origen, medianas_area=medianas_f, rangos_area=r_area_f,
        rangos_area_turno=r_area_turno_f,
        modelo_ml=ajustar_modelo_ml(d) if metodo == METODO_MODELO else None,
        medianas_area_turno=calcular_medianas_area_turno(d),
        metricas=metricas,
        fecha_entrenamiento=datetime.now().isoformat(timespec="seconds"),
        versiones={"scikit-learn": sklearn.__version__, "pandas": pd.__version__,
                   "numpy": np.__version__},
    )
    return ResultadoEntrenamiento(modelo=final, metricas=metricas)


def _mediana_at(m: ModeloEspera, area: str, turno: str) -> float:
    grupo = m.medianas_area_turno.get(f"{area}|{turno}")
    return grupo["mediana"] if grupo and grupo["n"] >= MIN_FILAS_GRUPO_RANGO else m.medianas_area[area]


def evaluar_criterios_institucionales(modelo: ModeloEspera, hoy: datetime | None = None) -> list[str]:
    """Motivos por los que el modelo NO puede usarse en modo institucional.
    Lista vacía = cumple los criterios de `config.CRITERIOS_MODELO_INSTITUCIONAL`."""
    c = cfg.CRITERIOS_MODELO_INSTITUCIONAL
    m = modelo.metricas or {}
    motivos = []
    if modelo.origen != cfg.ORIGEN_REAL:
        motivos.append("El modelo no se entrenó con datos REALES.")
    n_total = m.get("n_total", m.get("n_entrenamiento", 0) + m.get("n_prueba", 0))
    if n_total < c["min_solicitudes_con_espera"]:
        motivos.append(f"Se usaron {n_total} solicitudes con espera; se requieren al menos "
                       f"{c['min_solicitudes_con_espera']}.")
    if m.get("n_prueba", 0) < c["min_solicitudes_prueba"]:
        motivos.append(f"El periodo de prueba tiene {m.get('n_prueba', 0)} solicitudes; se "
                       f"requieren al menos {c['min_solicitudes_prueba']}.")
    if m.get("cobertura_rango_prueba", 0) < c["min_cobertura_rango"]:
        motivos.append(f"El rango orientativo acertó en {m.get('cobertura_rango_prueba', 0) * 100:.0f} % "
                       f"de la prueba; se requiere al menos {c['min_cobertura_rango'] * 100:.0f} %.")
    hasta = m.get("datos_hasta")
    if not hasta:
        motivos.append("El modelo no registra la fecha de sus datos más recientes.")
    else:
        hoy = hoy or datetime.now()
        dias = (pd.Timestamp(hoy).normalize() - pd.Timestamp(hasta)).days
        if dias > c["max_dias_desde_ultimos_datos"]:
            motivos.append(f"Los datos más recientes son de hace {dias} días; se requieren datos "
                           f"de los últimos {c['max_dias_desde_ultimos_datos']} días.")
    return motivos


def entrenar(
    carga: ResultadoCarga,
    guardar: bool = True,
    ruta_modelo: Path = cfg.MODEL_PATH,
    ruta_meta: Path | None = None,
    meses_recientes: int | None = None,
) -> ResultadoEntrenamiento:
    """Entrena a partir del resultado del cargador (`cargar_archivo`).

    Se rechaza si el origen es DESCONOCIDO, si el archivo no es válido, si no es
    un histórico completo (con fechas) o si tiene muy pocos registros.
    """
    exigir_origen_explicito(carga.origen)
    if not carga.valido:
        detalle = "\n".join(f"  - {e}" for e in carga.validacion.errores)
        raise ErrorModelo(f"El archivo no es válido; corríjalo antes de entrenar:\n{detalle}")
    if carga.validacion.tipo != TIPO_HISTORICO:
        raise ErrorModelo(
            "El archivo solo trae las columnas originales del IAJU, sin fechas: no se "
            "puede calcular el tiempo de espera ni entrenar. No se inventan fechas."
        )
    if not carga.apto_entrenamiento:
        raise ErrorModelo(
            f"Solo {carga.validacion.n_filas_entrenables} solicitudes tienen ambas fechas; "
            f"se necesitan al menos {cfg.MIN_FILAS_ENTRENAMIENTO} para entrenar."
        )
    resultado = entrenar_con_dataframe(carga.df, carga.origen, meses_recientes)
    if guardar:
        guardar_modelo(resultado.modelo, ruta_modelo, ruta_meta)
    return resultado


# ------------------------------------------------------------ Guardar / cargar
def _ruta_meta_por_defecto(ruta_modelo: Path) -> Path:
    return ruta_modelo.with_name(ruta_modelo.stem + "_meta.json")


def guardar_modelo(
    modelo: ModeloEspera,
    ruta_modelo: Path = cfg.MODEL_PATH,
    ruta_meta: Path | None = None,
) -> tuple[Path, Path]:
    """Guarda el modelo (joblib) y sus metadatos legibles (JSON)."""
    ruta_modelo = Path(ruta_modelo)
    ruta_meta = Path(ruta_meta) if ruta_meta else _ruta_meta_por_defecto(ruta_modelo)
    ruta_modelo.parent.mkdir(parents=True, exist_ok=True)
    ruta_meta.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(modelo.a_diccionario(), ruta_modelo)
    ruta_meta.write_text(
        json.dumps(modelo.metadatos_legibles(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return ruta_modelo, ruta_meta


def cargar_modelo(ruta_modelo: Path = cfg.MODEL_PATH) -> ModeloEspera:
    """Carga un modelo guardado para predecir sin volver a entrenar."""
    ruta_modelo = Path(ruta_modelo)
    if not ruta_modelo.is_file():
        raise ErrorModelo(
            f"No hay un modelo guardado en {ruta_modelo}. Entrénelo primero con: "
            "python -m src.model entrenar --origen sintetico"
        )
    try:
        contenido = joblib.load(ruta_modelo)
    except Exception as e:
        raise ErrorModelo(
            f"No se pudo leer el modelo ({type(e).__name__}: {e}). Si cambió la versión "
            "de scikit-learn, vuelva a entrenarlo."
        ) from e
    if not isinstance(contenido, dict) or contenido.get("version") not in VERSIONES_COMPATIBLES:
        raise ErrorModelo("El archivo del modelo tiene un formato desconocido; vuelva a entrenarlo.")
    if list(contenido.get("features", [])) != FEATURES:
        raise ErrorModelo("El modelo guardado usa otras variables que las configuradas; "
                          "vuelva a entrenarlo.")
    if contenido.get("origen") not in ORIGENES_ENTRENABLES:
        raise ErrorModelo("El modelo guardado no declara un origen de datos válido; "
                          "vuelva a entrenarlo.")
    return ModeloEspera.desde_diccionario(contenido)


# ------------------------------------------------------------ Línea de comandos
def _cmd_entrenar(args) -> None:
    carga = cargar_archivo(args.archivo, origen_datos=args.origen)
    resultado = entrenar(carga, guardar=True, ruta_modelo=args.modelo)
    ruta_modelo = Path(args.modelo)
    print(resultado.informe())
    print(f"\nModelo guardado en: {ruta_modelo}")
    print(f"Metadatos: {_ruta_meta_por_defecto(ruta_modelo)}")


def _cmd_predecir(args) -> None:
    modelo = cargar_modelo(args.modelo)
    print(modelo.predecir(args.area, args.turno).texto_completo())


def main() -> None:
    parser = argparse.ArgumentParser(description="Predictor de tiempo de espera (IAJU).")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_ent = sub.add_parser("entrenar", help="Entrena, evalúa y guarda el modelo.")
    p_ent.add_argument("--archivo", type=Path, default=cfg.SYNTHETIC_CSV,
                       help="CSV o Excel de solicitudes (por defecto, los datos sintéticos).")
    p_ent.add_argument("--origen", choices=list(ORIGENES_ENTRENABLES + (cfg.ORIGEN_DESCONOCIDO,)),
                       default=cfg.ORIGEN_DESCONOCIDO,
                       help="Obligatorio en la práctica: real o sintetico. "
                            "'desconocido' (por defecto) se rechaza.")
    p_ent.add_argument("--modelo", type=Path, default=cfg.MODEL_PATH,
                       help="Ruta donde guardar el modelo.")
    p_ent.set_defaults(funcion=_cmd_entrenar)

    p_pre = sub.add_parser("predecir", help="Estima la espera de una nueva solicitud.")
    p_pre.add_argument("--area", required=True, help=f"Una de: {', '.join(cfg.AREAS)}")
    p_pre.add_argument("--turno", required=True, help=f"Uno de: {', '.join(cfg.TURNOS)}")
    p_pre.add_argument("--modelo", type=Path, default=cfg.MODEL_PATH,
                       help="Ruta del modelo guardado.")
    p_pre.set_defaults(funcion=_cmd_predecir)

    args = parser.parse_args()
    try:
        args.funcion(args)
    except ErrorModelo as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
