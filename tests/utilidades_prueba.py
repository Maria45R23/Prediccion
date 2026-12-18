"""Utilidades compartidas por las pruebas de integración (Etapa 7).

Todos los datos son SINTÉTICOS. Los "datos personales" son marcadores ficticios
(no corresponden a ninguna persona) que sirven para comprobar que nunca
aparecen en ninguna salida.
"""
import io

import pandas as pd

import config as cfg
from src.synthetic import generar_datos_sinteticos

# Marcadores ficticios: si aparecen en una salida, hubo una fuga
NOMBRE_FICTICIO = "PERSONA_FICTICIA_ZZQX"
TELEFONO_FICTICIO = "000-FICTICIO-9137"
RESPONSABLE_FICTICIO = "RESPONSABLE_NOMBRE_FICTICIO_WQK"
MARCADORES_PERSONALES = (NOMBRE_FICTICIO, TELEFONO_FICTICIO, RESPONSABLE_FICTICIO)


def df_sintetico(n: int = 400, semilla: int = 7) -> pd.DataFrame:
    return generar_datos_sinteticos(n=n, semilla=semilla)


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False, date_format="%Y-%m-%d").encode("utf-8-sig")


def xlsx_bytes(df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False, engine="openpyxl")
    return buffer.getvalue()


def archivo(contenido: bytes, nombre: str) -> io.BytesIO:
    """Simula el objeto que entrega st.file_uploader (tiene name y read)."""
    f = io.BytesIO(contenido)
    f.name = nombre
    return f


def df_con_datos_personales(n: int = 300, semilla: int = 11) -> pd.DataFrame:
    """Histórico sintético con columnas personales y nombres de responsables."""
    df = df_sintetico(n, semilla)
    df.insert(1, "Nombre", [f"{NOMBRE_FICTICIO}_{i}" for i in range(len(df))])
    df.insert(2, "Teléfono", [TELEFONO_FICTICIO] * len(df))
    df[cfg.COL_RESPONSABLE] = [f"{RESPONSABLE_FICTICIO}_{i % 4}" for i in range(len(df))]
    return df


def df_solo_iaju(n: int = 120, semilla: int = 3) -> pd.DataFrame:
    """Lista con las columnas originales del IAJU, sin fechas."""
    d = df_sintetico(n, semilla)
    return pd.DataFrame({
        "Nombre": [NOMBRE_FICTICIO] * len(d),
        "Teléfono": [TELEFONO_FICTICIO] * len(d),
        "Turno": d[cfg.COL_TURNO],
        "Asistencia": d[cfg.COL_ASISTENCIA],
        "Responsable de atención": [f"{RESPONSABLE_FICTICIO}_{i % 3}" for i in range(len(d))],
    })


def contiene_marcador(texto: str) -> bool:
    return any(m in texto for m in MARCADORES_PERSONALES)
