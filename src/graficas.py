"""
Gráficas de la interfaz (IAJU - módulo predictivo, Etapa 6).

Cada función recibe las tablas que ya calcula `src/analytics.py` o las métricas
de `src/model.py` y devuelve una figura de Matplotlib, o `None` cuando no hay
datos que graficar (así la interfaz no muestra gráficas vacías). No se calcula
ningún estadístico nuevo: solo se dibuja lo que ya está calculado.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # sin ventanas: apto para Streamlit y pruebas
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.analytics import COL_PORCENTAJE, COL_SOLICITUDES, TODAS_LAS_AREAS, TODOS_LOS_TURNOS  # noqa: E402

# Colores consistentes en toda la aplicación
COLOR_PRINCIPAL = "#1F4E79"
COLOR_SECUNDARIO = "#5B8DB8"
COLORES_TURNO = {"Matutino": "#2E86AB", "Vespertino": "#E07A1F"}
COLORES_ASISTENCIA = {"Asistió": "#2E7D4F", "No asistió": "#B23A3A"}
COLOR_BASE = "#8C8C8C"
COLOR_MODELO = COLOR_PRINCIPAL


def _estilo(ax, titulo: str, ylabel: str) -> None:
    ax.set_title(titulo, fontsize=12, fontweight="bold", loc="left")
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    ax.set_axisbelow(True)


def _sin_datos(tabla) -> bool:
    return tabla is None or len(tabla) == 0


def grafica_categorias(tabla: pd.DataFrame | None, campo: str, titulo: str,
                       colores: dict | None = None):
    """Barras de solicitudes por categoría, con el porcentaje encima."""
    if _sin_datos(tabla) or tabla[COL_SOLICITUDES].sum() == 0:
        return None
    fig, ax = plt.subplots(figsize=(6, 3.4))
    etiquetas = tabla[campo].astype(str).tolist()
    colores = colores or {}
    barras = ax.bar(etiquetas, tabla[COL_SOLICITUDES],
                    color=[colores.get(e, COLOR_PRINCIPAL) for e in etiquetas])
    for barra, n, pct in zip(barras, tabla[COL_SOLICITUDES], tabla[COL_PORCENTAJE]):
        texto = f"{int(n)}" + ("" if pd.isna(pct) else f"\n({pct:.1f} %)")
        ax.annotate(texto, (barra.get_x() + barra.get_width() / 2, barra.get_height()),
                    ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, tabla[COL_SOLICITUDES].max() * 1.25)
    _estilo(ax, titulo, "Solicitudes")
    if len(etiquetas) > 6:
        ax.tick_params(axis="x", rotation=45)
        for t in ax.get_xticklabels():
            t.set_ha("right")
    fig.tight_layout()
    return fig


def grafica_turnos_por_area(desglose: pd.DataFrame | None):
    """Barras agrupadas: solicitudes por área y turno."""
    if _sin_datos(desglose):
        return None
    turnos = [t for t in cfg.TURNOS if t in desglose.columns]
    if not turnos or desglose[turnos].to_numpy().sum() == 0:
        return None
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    x = range(len(desglose))
    ancho = 0.8 / len(turnos)
    for i, t in enumerate(turnos):
        pos = [p + (i - (len(turnos) - 1) / 2) * ancho for p in x]
        ax.bar(pos, desglose[t], width=ancho, label=t, color=COLORES_TURNO.get(t, COLOR_SECUNDARIO))
    ax.set_xticks(list(x))
    ax.set_xticklabels(desglose[cfg.COL_AREA].tolist())
    _estilo(ax, "Solicitudes por área y turno", "Solicitudes")
    ax.legend(frameon=False)
    fig.tight_layout()
    return fig


def grafica_espera(tabla: pd.DataFrame | None, estadistico: str = "mediana"):
    """Barras agrupadas de la espera (mediana o promedio) por área y turno.

    Solo usa las filas por área y turno concretos (no los totales).
    """
    if _sin_datos(tabla) or estadistico not in tabla.columns:
        return None
    d = tabla[(tabla[cfg.COL_AREA] != TODAS_LAS_AREAS) & (tabla[cfg.COL_TURNO] != TODOS_LOS_TURNOS)]
    if d.empty:
        return None
    areas = [a for a in cfg.AREAS if a in set(d[cfg.COL_AREA])]
    turnos = [t for t in cfg.TURNOS if t in set(d[cfg.COL_TURNO])]
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ancho = 0.8 / max(len(turnos), 1)
    for i, t in enumerate(turnos):
        valores, posiciones = [], []
        for j, a in enumerate(areas):
            fila = d[(d[cfg.COL_AREA] == a) & (d[cfg.COL_TURNO] == t)]
            if fila.empty:
                continue
            valores.append(float(fila[estadistico].iloc[0]))
            posiciones.append(j + (i - (len(turnos) - 1) / 2) * ancho)
        barras = ax.bar(posiciones, valores, width=ancho, label=t,
                        color=COLORES_TURNO.get(t, COLOR_SECUNDARIO))
        for b, v in zip(barras, valores):
            ax.annotate(f"{v:.1f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=8)
    ax.set_xticks(range(len(areas)))
    ax.set_xticklabels(areas)
    nombre = "Mediana" if estadistico == "mediana" else "Promedio"
    _estilo(ax, f"{nombre} de días de espera por área y turno", "Días")
    ax.legend(frameon=False)
    fig.tight_layout()
    return fig


def grafica_mae(metricas: dict | None):
    """Compara el MAE de la predicción base y del Gradient Boosting."""
    if not metricas or metricas.get("mae_baseline") is None or metricas.get("mae_modelo") is None:
        return None
    etiquetas = ["Baseline\n(mediana por área)", "Gradient Boosting"]
    valores = [float(metricas["mae_baseline"]), float(metricas["mae_modelo"])]
    fig, ax = plt.subplots(figsize=(5.5, 3.2))
    barras = ax.bar(etiquetas, valores, color=[COLOR_BASE, COLOR_MODELO], width=0.55)
    for b, v in zip(barras, valores):
        ax.annotate(f"{v:.2f} días", (b.get_x() + b.get_width() / 2, b.get_height()),
                    ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, max(valores) * 1.25)
    _estilo(ax, "MAE en el periodo de prueba (menor es mejor)", "Días")
    fig.tight_layout()
    return fig


def cerrar(fig) -> None:
    """Libera la memoria de una figura ya mostrada."""
    if fig is not None:
        plt.close(fig)
