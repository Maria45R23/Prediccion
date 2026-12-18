"""
Plantilla de Excel para capturar solicitudes (IAJU - módulo predictivo).

La plantilla usa encabezados en español que el cargador reconoce y listas
desplegables con los valores permitidos de `config.py`. No contiene datos
personales: la hoja "Ejemplo" tiene filas FICTICIAS solo como guía.

Uso:  python -m src.plantilla            (crea plantillas/plantilla_solicitudes_IAJU.xlsx)
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402

RUTA_PLANTILLA = cfg.BASE_DIR / "plantillas" / "plantilla_solicitudes_IAJU.xlsx"
FILAS_CON_FORMATO = 5000

ENCABEZADOS = [
    ("ID de solicitud", 18), ("Área", 16), ("Turno", 14), ("Asistencia", 14),
    ("Responsable de atención", 28), ("Fecha de solicitud", 20),
    ("Fecha de primera atención", 26),
]

def _instrucciones() -> list[str]:
    """Se arma al crear la plantilla para incluir las áreas agregadas."""
    return [
        "PLANTILLA DE SOLICITUDES - IAJU (análisis y predicción de tiempos de espera)",
        "",
        "1. Capture una solicitud por fila en la hoja «Solicitudes». No cambie los encabezados.",
        "2. ID de solicitud: un folio único por solicitud (no use CURP, nombre ni teléfono).",
        f"3. Área: {', '.join(cfg.AREAS)} (lista desplegable).",
        f"4. Turno: {', '.join(cfg.TURNOS)}.",
        f"5. Asistencia: {', '.join(cfg.ASISTENCIA_VALORES)}. Déjela vacía si la solicitud aún no se atiende.",
        "6. Responsable de atención: puede quedar vacío si aún no se asigna. En los resultados se",
        "   muestra de forma anónima (Responsable 1, Responsable 2, ...).",
        "7. Fechas: use formato de fecha de Excel o DD/MM/AAAA con el año en 4 dígitos.",
        "8. Si la solicitud aún no recibe su primera atención, deje vacía esa fecha (pendiente).",
        "9. No agregue columnas con nombre, teléfono, CURP, correo ni domicilio: el sistema las",
        "   descarta, pero es mejor no incluirlas.",
        "",
        "La hoja «Ejemplo» contiene filas FICTICIAS solo como guía; no las copie.",
    ]

EJEMPLO = [
    ["EJ-0001", "Nutrición", "Matutino", "Asistió", "Responsable A", "03/02/2026", "10/02/2026"],
    ["EJ-0002", "Psicología", "Vespertino", "No asistió", "Responsable B", "04/02/2026", "02/03/2026"],
    ["EJ-0003", "Fisioterapia", "Matutino", "", "", "20/02/2026", ""],
]


def _encabezar(ws) -> None:
    relleno = PatternFill("solid", fgColor="1F4E79")
    for i, (texto, ancho) in enumerate(ENCABEZADOS, start=1):
        celda = ws.cell(row=1, column=i, value=texto)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = relleno
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[celda.column_letter].width = ancho
    ws.freeze_panes = "A2"


def crear_plantilla() -> bytes:
    """Devuelve la plantilla como bytes (.xlsx)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Solicitudes"           # debe ser la primera hoja: es la que se lee
    _encabezar(ws)
    ultima = FILAS_CON_FORMATO + 1
    listas = wb.create_sheet("Listas")       # valores de las listas desplegables
    listas.sheet_state = "hidden"
    for i, area in enumerate(cfg.AREAS, start=1):
        listas.cell(row=i, column=1, value=area)
    for col, valores in (("B", cfg.AREAS), ("C", cfg.TURNOS), ("D", cfg.ASISTENCIA_VALORES)):
        formula = ('"' + ",".join(valores) + '"' if col != "B"
                   else f"Listas!$A$1:$A${len(cfg.AREAS)}")   # sin límite de 255 caracteres
        dv = DataValidation(type="list", formula1=formula,
                            allow_blank=True, showErrorMessage=True,
                            errorTitle="Valor no permitido",
                            error="Elija un valor de la lista.")
        ws.add_data_validation(dv)
        dv.add(f"{col}2:{col}{ultima}")
    for col in ("F", "G"):
        for fila in range(2, ultima + 1):
            ws[f"{col}{fila}"].number_format = "DD/MM/YYYY"

    ins = wb.create_sheet("Instrucciones")
    ins.column_dimensions["A"].width = 100
    for i, linea in enumerate(_instrucciones(), start=1):
        ins.cell(row=i, column=1, value=linea).font = Font(bold=(i == 1))

    ej = wb.create_sheet("Ejemplo")
    _encabezar(ej)
    for fila in EJEMPLO:
        ej.append(fila)

    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def guardar_plantilla(ruta: Path = RUTA_PLANTILLA) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(crear_plantilla())
    return ruta


if __name__ == "__main__":
    print(f"Plantilla guardada en: {guardar_plantilla()}")
