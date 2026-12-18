"""
Exportación de resultados ANONIMIZADOS a Excel y PDF (IAJU - módulo predictivo).

Solo se exportan tablas agregadas que ya calcula `src/analytics.py`: conteos,
porcentajes y estadísticos. Nunca se exportan registros individuales, nombres,
teléfonos ni nombres de responsables (aparecen como "Responsable N"). Tampoco se
incluye el nombre del archivo cargado, que podría contener datos personales.
El PDF se genera con Matplotlib, sin dependencias adicionales.
"""
from __future__ import annotations

import io
import sys
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src import graficas as gr  # noqa: E402
from src.analytics import NOTA_ESPERA, NOTA_UNIDAD, InformeAnalisis  # noqa: E402

NOMBRES = {
    cfg.COL_AREA: "Área", cfg.COL_TURNO: "Turno", cfg.COL_ASISTENCIA: "Asistencia",
    cfg.COL_RESPONSABLE: "Responsable", "solicitudes": "Solicitudes",
    "porcentaje": "Porcentaje (%)", "n": "Solicitudes (n)", "promedio": "Promedio (días)",
    "mediana": "Mediana (días)", "minimo": "Mínimo (días)", "maximo": "Máximo (días)",
    "observacion": "Observación", "total": "Total",
}
ETIQUETA_ORIGEN = {cfg.ORIGEN_REAL: "Real", cfg.ORIGEN_SINTETICO: "Sintético (ficticio)",
                   cfg.ORIGEN_DESCONOCIDO: "Desconocido"}


def _tabla(df: pd.DataFrame) -> pd.DataFrame:
    t = df.copy()
    for c in t.columns:
        if pd.api.types.is_float_dtype(t[c]):
            t[c] = t[c].round(1)
    return t.rename(columns=lambda c: NOMBRES.get(c, c))


def _tablas(informe: InformeAnalisis) -> list[tuple[str, pd.DataFrame]]:
    tablas = []
    for nombre, r in (("Asistencia", informe.asistencia), ("Responsables", informe.responsables),
                      ("Turnos", informe.turnos), ("Tiempos de espera", informe.espera)):
        if r.disponible and r.tabla is not None:
            tablas.append((nombre, _tabla(r.tabla)))
        if r.disponible and getattr(r, "desglose", None) is not None:
            tablas.append((f"{nombre} por área", _tabla(r.desglose)))
    return tablas


def _info(informe: InformeAnalisis, filtro: str, modo: str) -> list[tuple[str, str]]:
    filas = [
        ("Generado", datetime.now().strftime("%d/%m/%Y %H:%M")),
        ("Modo", "Demostración" if modo == cfg.MODO_DEMOSTRACION else "Institucional"),
        ("Origen de los datos", ETIQUETA_ORIGEN.get(informe.origen, informe.origen)),
        ("Solicitudes analizadas", str(informe.n_filas)),
        ("Filtro", filtro),
        ("Nota", NOTA_UNIDAD),
        ("Tiempos de espera", NOTA_ESPERA),
        ("Privacidad", "Resultados agregados y anonimizados; no incluye registros individuales."),
    ]
    if informe.origen == cfg.ORIGEN_SINTETICO:
        filas.insert(0, ("AVISO", cfg.AVISO_SINTETICO))
    for nombre, r in (("Asistencia", informe.asistencia), ("Responsables", informe.responsables),
                      ("Turnos", informe.turnos), ("Tiempos de espera", informe.espera)):
        if not r.disponible:
            filas.append((f"{nombre} (no disponible)", r.motivo))
    return filas


def exportar_excel(informe: InformeAnalisis, filtro: str = "Sin filtros",
                   modo: str = cfg.MODO_INSTITUCIONAL) -> bytes:
    salida = io.BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as w:
        pd.DataFrame(_info(informe, filtro, modo), columns=["Concepto", "Detalle"]) \
            .to_excel(w, sheet_name="Información", index=False)
        for nombre, t in _tablas(informe):
            t.to_excel(w, sheet_name=nombre[:31], index=False)
        for hoja in w.sheets.values():
            for columna in hoja.columns:
                ancho = max(len(str(c.value or "")) for c in columna)
                hoja.column_dimensions[columna[0].column_letter].width = min(max(12, ancho + 2), 90)
    return salida.getvalue()


def _pagina_texto(pdf: PdfPages, titulo: str, filas: list[tuple[str, str]]) -> None:
    fig = plt.figure(figsize=(8.5, 11))
    fig.text(0.08, 0.95, titulo, fontsize=15, fontweight="bold", color=gr.COLOR_PRINCIPAL)
    y = 0.90
    import textwrap
    for concepto, detalle in filas:
        lineas = textwrap.wrap(str(detalle), 70) or [""]
        fig.text(0.08, y, concepto + ":", fontsize=9.5, fontweight="bold")
        for linea in lineas:
            fig.text(0.36, y, linea, fontsize=9.5)
            y -= 0.022
        y -= 0.01
    pdf.savefig(fig)
    plt.close(fig)


def _pagina_tabla(pdf: PdfPages, titulo: str, tabla: pd.DataFrame, figura=None) -> None:
    fig = plt.figure(figsize=(8.5, 11))
    fig.text(0.08, 0.95, titulo, fontsize=14, fontweight="bold", color=gr.COLOR_PRINCIPAL)
    alto = min(0.6, 0.05 + 0.03 * (len(tabla) + 1))
    ax = fig.add_axes([0.06, 0.92 - alto, 0.88, alto])
    ax.axis("off")
    t = ax.table(cellText=tabla.astype(str).values, colLabels=list(tabla.columns),
                 loc="upper center", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    for (fila, _), celda in t.get_celld().items():
        if fila == 0:
            celda.set_facecolor("#D9E2EC")
            celda.set_text_props(fontweight="bold")
    if figura is not None:
        buf = io.BytesIO()
        figura.savefig(buf, format="png", dpi=110)
        gr.cerrar(figura)
        buf.seek(0)
        img = plt.imread(buf)
        ax2 = fig.add_axes([0.1, 0.05, 0.8, max(0.2, 0.85 - alto - 0.1)])
        ax2.imshow(img)
        ax2.axis("off")
    pdf.savefig(fig)
    plt.close(fig)


def exportar_pdf(informe: InformeAnalisis, filtro: str = "Sin filtros",
                 modo: str = cfg.MODO_INSTITUCIONAL) -> bytes:
    salida = io.BytesIO()
    graficas = {
        "Asistencia": lambda: gr.grafica_categorias(informe.asistencia.tabla, cfg.COL_ASISTENCIA,
                                                    "Asistencia", gr.COLORES_ASISTENCIA),
        "Responsables": lambda: gr.grafica_categorias(informe.responsables.tabla,
                                                      cfg.COL_RESPONSABLE, "Solicitudes por responsable"),
        "Turnos": lambda: gr.grafica_categorias(informe.turnos.tabla, cfg.COL_TURNO,
                                                "Solicitudes por turno", gr.COLORES_TURNO),
        "Tiempos de espera": lambda: gr.grafica_espera(informe.espera.tabla, "mediana"),
    }
    with PdfPages(salida) as pdf:
        _pagina_texto(pdf, "Resumen del análisis descriptivo - IAJU", _info(informe, filtro, modo))
        for nombre, tabla in _tablas(informe):
            figura = graficas[nombre]() if nombre in graficas else None
            _pagina_tabla(pdf, nombre, tabla, figura)
        meta = pdf.infodict()
        meta["Title"] = "Análisis descriptivo de solicitudes (anonimizado)"
        meta["Author"] = "Módulo de análisis y predicción - prototipo"
    return salida.getvalue()
